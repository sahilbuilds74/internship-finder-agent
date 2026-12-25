"""Scout Agent — fetches, normalizes, scores, deduplicates, and stores listings.

Supports three free source types stored in SQLite (`sources` table):
- `rss`: RSS 2.0 or Atom XML feeds
- `webpage`: Public job board / company careers pages (requests + BeautifulSoup)
- `search_api`: Public JSON APIs (e.g., Remotive / Arbeitnow style payloads)
"""

from __future__ import annotations

import ipaddress
import re
import socket
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from agents.matcher import _load_criteria, analyze_internship
from models import (
    get_sources,
    log_agent_run,
    make_dedup_key,
    update_source_last_run,
    upsert_internship,
)

REQUEST_TIMEOUT = 10
MAX_RESPONSE_BYTES = 10 * 1024 * 1024  # 10 MB cap per source
MAX_ITEMS_PER_SOURCE = 40
USER_AGENT = "InternshipFinderAgent/1.0 (+local-personal-tracker)"

EMAIL_REGEX = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
STIPEND_REGEX = re.compile(
    r"((?:₹|rs\.?|inr|\$|€|£)\s*[\d,]+(?:\s*(?:k|/month|/mo|per\s+month|pm))?|\bunpaid\b)",
    re.IGNORECASE,
)
DURATION_REGEX = re.compile(
    r"(\d+(?:\.\d+)?(?:\s*[-–to]+\s*\d+(?:\.\d+)?)?\s*(?:months?|weeks?))",
    re.IGNORECASE,
)


def is_safe_url(raw_url: str) -> bool:
    """Allow only public http/https URLs (blocks file://, localhost, private IPs)."""
    try:
        parsed = urlparse(raw_url.strip())
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    host = parsed.hostname.lower()
    if host in ("localhost", "127.0.0.1", "::1") or host.endswith(".local"):
        return False
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            return False
    except ValueError:
        # Hostname, not literal IP; resolve best-effort without failing offline unit tests
        try:
            resolved = socket.getaddrinfo(host, None)[0][4][0]
            ip = ipaddress.ip_address(resolved)
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                return False
        except OSError:
            pass
    return True


def _clean_text(raw: str | None, max_len: int = 360) -> str:
    """Strip HTML tags and collapse whitespace cleanly."""
    if not raw:
        return ""
    text = BeautifulSoup(str(raw), "html.parser").get_text(" ", strip=True)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > max_len:
        text = text[: max_len - 1].rstrip() + "…"
    return text


def _normalize_date(raw_date: str | None) -> str | None:
    """Convert common RSS / ISO dates into YYYY-MM-DD."""
    if not raw_date:
        return None
    raw_str = str(raw_date).strip()
    if not raw_str:
        return None
    if re.match(r"^\d{4}-\d{2}-\d{2}", raw_str):
        return raw_str[:10]
    try:
        return parsedate_to_datetime(raw_str).strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return None


def _extract_duration(text: str) -> tuple[str, float | None]:
    match = DURATION_REGEX.search(text)
    if not match:
        return "Unspecified", None
    label = match.group(1).strip()
    range_match = re.search(r"(\d+(?:\.\d+)?)\s*[-–to]+\s*(\d+(?:\.\d+)?)\s*months?", label, re.IGNORECASE)
    if range_match:
        return label.title(), (float(range_match.group(1)) + float(range_match.group(2))) / 2.0
    mo_match = re.search(r"(\d+(?:\.\d+)?)\s*months?", label, re.IGNORECASE)
    if mo_match:
        return label.title(), float(mo_match.group(1))
    wk_match = re.search(r"(\d+)\s*weeks?", label, re.IGNORECASE)
    if wk_match:
        return label.title(), round(int(wk_match.group(1)) / 4.0, 1)
    return label.title(), None


def _extract_stipend(raw_stipend: str | None, fallback_text: str) -> tuple[str, int | None, bool]:
    source_text = raw_stipend.strip() if raw_stipend else ""
    if not source_text:
        found = STIPEND_REGEX.search(fallback_text)
        source_text = found.group(1).strip() if found else "Not specified"

    lowered = source_text.lower()
    if "unpaid" in lowered or "no stipend" in lowered:
        return "Unpaid", 0, False

    digits = re.search(r"[\d,]+", source_text)
    if digits:
        try:
            amount = int(digits.group(0).replace(",", ""))
            if "k" in lowered and amount < 1000:
                amount *= 1000
            return source_text, amount, amount > 0
        except ValueError:
            pass
    if any(tok in lowered for tok in ("paid", "stipend", "₹", "inr", "$", "€", "£")):
        return source_text, None, True
    return source_text, None, False


def is_internship_listing(raw: dict[str, Any]) -> bool:
    """Keep Scout results focused on internships and comparable entry-level roles."""
    combined = " ".join(
        str(raw.get(key, "") or "")
        for key in ("title", "description", "role", "position", "jobType")
    ).lower()
    return bool(re.search(r"\b(intern(?:ship|s)?|trainee|apprentice|co[- ]?op|graduate)\b", combined))


def normalize_listing(raw: dict[str, Any], source: str) -> dict[str, Any]:
    """Normalize a raw scraped/API/RSS listing into the strict database schema."""
    title = _clean_text(raw.get("title"), max_len=140)
    company = _clean_text(raw.get("company"), max_len=100) or "Unknown Company"
    description = _clean_text(raw.get("description"), max_len=360)
    apply_url = str(raw.get("apply_url", "")).strip()
    if apply_url and not apply_url.lower().startswith(("http://", "https://")):
        apply_url = ""

    combined = f"{title} {description} {raw.get('location', '')} {raw.get('stipend', '')}"

    raw_location = _clean_text(raw.get("location"), max_len=80)
    if not raw_location:
        if "pune" in combined.lower():
            raw_location = "Pune"
        elif any(tok in combined.lower() for tok in ("remote", "wfh", "work from home")):
            raw_location = "Remote"
        else:
            raw_location = "Unspecified"

    raw_duration = _clean_text(raw.get("duration"), max_len=40)
    duration_months = raw.get("duration_months")
    if not raw_duration or raw_duration.lower() == "unspecified":
        raw_duration, inferred_months = _extract_duration(combined)
        if duration_months is None:
            duration_months = inferred_months

    stipend_str, stipend_amount, is_paid = _extract_stipend(
        str(raw.get("stipend", "") or ""),
        combined,
    )
    if raw.get("is_paid") is True:
        is_paid = True
    if raw.get("stipend_amount") is not None:
        stipend_amount = raw.get("stipend_amount")

    contact_email = str(raw.get("contact_email", "")).strip()
    if not contact_email:
        email_match = EMAIL_REGEX.search(combined)
        if email_match:
            contact_email = email_match.group(0)

    posted_date = _normalize_date(raw.get("posted_date")) or datetime.now(timezone.utc).strftime("%Y-%m-%d")

    return {
        "title": title,
        "company": company,
        "location": raw_location,
        "duration": raw_duration,
        "duration_months": duration_months,
        "stipend": stipend_str,
        "stipend_amount": stipend_amount,
        "is_paid": is_paid,
        "description": description,
        "apply_url": apply_url,
        "source": source,
        "posted_date": posted_date,
        "contact_email": contact_email,
    }


def _strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def parse_rss_feed(xml_text: str, source_name: str) -> list[dict[str, Any]]:
    """Parse RSS 2.0 or Atom XML text into raw listing dicts."""
    root = ET.fromstring(xml_text)
    raw_items: list[dict[str, Any]] = []

    for elem in root.iter():
        tag = _strip_ns(elem.tag).lower()
        if tag not in ("item", "entry"):
            continue
        title = ""
        link = ""
        desc = ""
        pub_date = ""
        company = ""
        for child in elem:
            ctag = _strip_ns(child.tag).lower()
            text = (child.text or "").strip()
            if ctag == "title" and not title:
                title = text
            elif ctag == "link" and not link:
                link = text or child.attrib.get("href", "").strip()
            elif ctag in ("description", "summary", "content") and not desc:
                desc = text
            elif ctag in ("pubdate", "published", "updated") and not pub_date:
                pub_date = text
            elif ctag in ("author", "creator") and not company:
                company = text

        if not title or not link:
            continue
        # Handle common "Role at Company" or "Company - Role" feed titles
        if not company and " at " in title:
            parts = title.rsplit(" at ", 1)
            title, company = parts[0].strip(), parts[1].strip()
        elif not company and " — " in title:
            parts = title.split(" — ", 1)
            company, title = parts[0].strip(), parts[1].strip()

        raw_items.append(
            {
                "title": title,
                "company": company or source_name,
                "description": desc,
                "apply_url": link,
                "posted_date": pub_date,
            }
        )
        if len(raw_items) >= MAX_ITEMS_PER_SOURCE:
            break
    return raw_items


def parse_webpage_html(html_text: str, base_url: str, source_name: str) -> list[dict[str, Any]]:
    """Extract internship/job cards from public HTML using BeautifulSoup."""
    soup = BeautifulSoup(html_text, "html.parser")
    raw_items: list[dict[str, Any]] = []

    internshala_cards = soup.select(".individual_internship")
    if internshala_cards:
        for card in internshala_cards:
            link_el = card.select_one("a.job-title-href") or card.find("a", href=True)
            if not link_el:
                continue
            title = link_el.get_text(" ", strip=True)
            company_el = card.select_one(".company-name")
            location_el = card.select_one(".location_names")
            stipend_el = card.select_one(".stipend")
            duration_el = card.select_one(".duration")
            description_el = card.select_one(".internship-details")
            raw_items.append(
                {
                    "title": title,
                    "company": company_el.get_text(" ", strip=True) if company_el else source_name,
                    "location": location_el.get_text(" ", strip=True) if location_el else "Pune",
                    "stipend": stipend_el.get_text(" ", strip=True) if stipend_el else "",
                    "duration": duration_el.get_text(" ", strip=True) if duration_el else "",
                    "description": description_el.get_text(" ", strip=True) if description_el else card.get_text(" ", strip=True),
                    "apply_url": urljoin(base_url, link_el["href"].strip()),
                }
            )
            if len(raw_items) >= MAX_ITEMS_PER_SOURCE:
                break
        return raw_items

    # Try structured job card containers first
    containers = soup.select(
        "article, .job, .job-card, .internship, .listing, .posting, [data-job], [data-internship]"
    )
    if not containers:
        containers = soup.select("li")

    for card in containers:
        link_el = card.find("a", href=True)
        if not link_el:
            continue
        href = urljoin(base_url, link_el["href"].strip())
        if not href.lower().startswith(("http://", "https://")):
            continue

        heading = card.find(["h1", "h2", "h3", "h4"])
        title = heading.get_text(" ", strip=True) if heading else link_el.get_text(" ", strip=True)
        if not title or len(title) < 4:
            continue

        company_el = card.select_one(".company, .org, .employer, [data-company]")
        location_el = card.select_one(".location, .city, [data-location]")
        stipend_el = card.select_one(".stipend, .salary, .pay, [data-stipend]")
        duration_el = card.select_one(".duration, .term, [data-duration]")

        card_text = card.get_text(" ", strip=True)
        # Skip generic nav/footer items unless inside a real job-card selector
        if card.name == "li" and not any(
            kw in card_text.lower() for kw in ("intern", "ai", "ml", "python", "flask", "opencv", "vision", "pune", "remote")
        ):
            continue

        raw_items.append(
            {
                "title": title,
                "company": company_el.get_text(" ", strip=True) if company_el else source_name,
                "location": location_el.get_text(" ", strip=True) if location_el else "",
                "stipend": stipend_el.get_text(" ", strip=True) if stipend_el else "",
                "duration": duration_el.get_text(" ", strip=True) if duration_el else "",
                "description": card_text,
                "apply_url": href,
            }
        )
        if len(raw_items) >= MAX_ITEMS_PER_SOURCE:
            break
    return raw_items


def parse_search_api_json(payload: Any, source_name: str) -> list[dict[str, Any]]:
    """Parse common free job-board JSON API schemas (Remotive, Arbeitnow, generic)."""
    records: list[dict[str, Any]] = []
    if isinstance(payload, dict):
        for key in ("jobs", "data", "results", "items"):
            if isinstance(payload.get(key), list):
                records = payload[key]
                break
    elif isinstance(payload, list):
        records = payload

    raw_items: list[dict[str, Any]] = []
    for rec in records:
        if not isinstance(rec, dict):
            continue
        title = rec.get("title") or rec.get("jobTitle") or rec.get("role") or rec.get("position") or ""
        url = rec.get("url") or rec.get("apply_url") or rec.get("link") or ""
        if not title or not url:
            continue

        raw_location = (
            rec.get("candidate_required_location")
            or rec.get("location")
            or rec.get("jobGeo")
            or ""
        )
        if rec.get("remote") is True and not raw_location:
            raw_location = "Remote"
        elif rec.get("remote") is True and "remote" not in str(raw_location).lower():
            raw_location = f"{raw_location} (Remote)"

        tags = rec.get("tags") or []
        tags_text = " ".join(str(t) for t in tags) if isinstance(tags, list) else str(tags)
        description = (
            f"{rec.get('description', '')} "
            f"{rec.get('jobExcerpt', '')} "
            f"{rec.get('jobIndustry', '')} "
            f"{tags_text}"
        ).strip()

        raw_items.append(
            {
                "title": title,
                "company": rec.get("company_name") or rec.get("companyName") or rec.get("company") or source_name,
                "location": raw_location,
                "stipend": rec.get("salary") or rec.get("stipend") or "",
                "duration": rec.get("duration") or rec.get("job_type") or rec.get("jobType") or "",
                "description": description,
                "apply_url": url,
                "posted_date": (
                    rec.get("publication_date")
                    or rec.get("created_at")
                    or rec.get("pubDate")
                    or rec.get("posted_date")
                ),
            }
        )
        if len(raw_items) >= MAX_ITEMS_PER_SOURCE:
            break
    return raw_items


def _fetch_url_text(url: str) -> str:
    if not is_safe_url(url):
        raise ValueError(f"Blocked unsafe or non-public URL: {url}")
    response = requests.get(
        url,
        headers={"User-Agent": USER_AGENT},
        timeout=REQUEST_TIMEOUT,
        stream=True,
    )
    response.raise_for_status()
    chunks: list[bytes] = []
    total = 0
    for chunk in response.iter_content(chunk_size=16384):
        total += len(chunk)
        if total > MAX_RESPONSE_BYTES:
            raise ValueError("Source response exceeded 2 MB safety limit.")
        chunks.append(chunk)
    encoding = response.encoding or "utf-8"
    return b"".join(chunks).decode(encoding, errors="replace")


def fetch_from_source(source: dict[str, Any]) -> list[dict[str, Any]]:
    """Fetch and parse raw listings from a single configured source."""
    url = str(source.get("url", "")).strip()
    source_type = str(source.get("source_type", "rss")).strip()
    source_name = str(source.get("name", "Unknown Source")).strip()
    text = _fetch_url_text(url)

    if source_type == "rss":
        return parse_rss_feed(text, source_name)
    if source_type == "webpage":
        return parse_webpage_html(text, url, source_name)
    if source_type == "search_api":
        import json

        return parse_search_api_json(json.loads(text), source_name)
    raise ValueError(f"Unsupported source type: {source_type}")


def run_scout(
    db_path: str | Path | None = None,
    source_fetcher=fetch_from_source,
) -> dict[str, Any]:
    """Execute the Scout -> Normalize -> Matcher -> Dedup -> SQLite pipeline."""
    started_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    active_sources = get_sources(active_only=True, db_path=db_path)

    if not active_sources:
        message = (
            "No active sources enabled. Open Sources & Logs (/sources) to enable "
            "or add an RSS feed, webpage, or free search API."
        )
        log_agent_run(
            agent_name="scout",
            source_name="All Sources",
            fetched_count=0,
            inserted_count=0,
            deduplicated_count=0,
            status="partial",
            message=message,
            started_at=started_at,
            finished_at=started_at,
            db_path=db_path,
        )
        return {
            "status": "no_sources",
            "message": message,
            "fetched": 0,
            "inserted": 0,
            "deduplicated": 0,
            "errors": [],
        }

    keywords, locations, min_months, max_months = _load_criteria(db_path=db_path)
    total_fetched = 0
    total_inserted = 0
    total_deduped = 0
    errors: list[str] = []
    seen_in_batch: set[str] = set()

    for source in active_sources:
        src_name = source["name"]
        src_id = int(source["id"])
        src_fetched = 0
        src_inserted = 0
        src_deduped = 0
        now_stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        try:
            raw_items = source_fetcher(source)
            src_fetched = len(raw_items)
            for raw in raw_items:
                if not is_internship_listing(raw):
                    src_deduped += 1
                    continue
                normalized = normalize_listing(raw, source=src_name)
                if not normalized["title"] or not normalized["apply_url"]:
                    src_deduped += 1
                    continue

                dedup_key = make_dedup_key(
                    normalized["title"],
                    normalized["company"],
                    normalized["apply_url"],
                )
                if dedup_key in seen_in_batch:
                    src_deduped += 1
                    continue
                seen_in_batch.add(dedup_key)

                analysis = analyze_internship(
                    normalized,
                    target_keywords=keywords,
                    target_locations=locations,
                    min_months=min_months,
                    max_months=max_months,
                )
                normalized["match_score"] = analysis["match_score"]
                normalized["matched_skills"] = analysis["matched_skills"]
                normalized["is_paid"] = normalized["is_paid"] or analysis["is_paid"]
                if normalized["duration_months"] is None:
                    normalized["duration_months"] = analysis["duration_months"]
                normalized["dedup_key"] = dedup_key

                inserted, _ = upsert_internship(normalized, db_path=db_path)
                if inserted:
                    src_inserted += 1
                else:
                    src_deduped += 1

            update_source_last_run(src_id, now_stamp, db_path=db_path)
            log_agent_run(
                agent_name="scout",
                source_name=src_name,
                fetched_count=src_fetched,
                inserted_count=src_inserted,
                deduplicated_count=src_deduped,
                status="success",
                message=f"Fetched {src_fetched}, saved {src_inserted} new, skipped {src_deduped} duplicate(s).",
                started_at=started_at,
                finished_at=now_stamp,
                db_path=db_path,
            )
            total_fetched += src_fetched
            total_inserted += src_inserted
            total_deduped += src_deduped
        except Exception as exc:
            err_msg = f"{src_name}: {exc}"
            errors.append(err_msg)
            log_agent_run(
                agent_name="scout",
                source_name=src_name,
                fetched_count=src_fetched,
                inserted_count=src_inserted,
                deduplicated_count=src_deduped,
                status="error",
                message=str(exc)[:300],
                started_at=started_at,
                finished_at=now_stamp,
                db_path=db_path,
            )

    if errors and total_fetched == 0 and total_inserted == 0:
        status = "error"
        summary = f"All {len(errors)} source(s) failed. Check Sources & Logs (/sources) for details."
    elif errors:
        status = "partial"
        summary = (
            f"Scout finished with warnings: {total_inserted} new, {total_deduped} duplicates "
            f"across {len(active_sources)} source(s) ({len(errors)} error)."
        )
    else:
        status = "success"
        summary = (
            f"Scout complete: fetched {total_fetched}, added {total_inserted} new, "
            f"skipped {total_deduped} duplicate(s)."
        )

    return {
        "status": status,
        "message": summary,
        "fetched": total_fetched,
        "inserted": total_inserted,
        "deduplicated": total_deduped,
        "errors": errors,
    }
