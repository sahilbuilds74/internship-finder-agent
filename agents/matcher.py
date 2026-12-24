"""Analyst / Matcher Agent — scores internships (0-100%) against target criteria."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from config import Config
from models import get_internships, get_settings, update_internship_score

# Keyword aliases map canonical blueprint skill labels to lowercase regex patterns.
SKILL_PATTERNS: dict[str, tuple[str, ...]] = {
    "AI/ML": (
        r"\bai\s*/\s*ml\b",
        r"\bartificial intelligence\b",
        r"\bmachine learning\b",
        r"\bdeep learning\b",
        r"\bneural net",
        r"\bpytorch\b",
        r"\btensorflow\b",
        r"\bscikit[- ]?learn\b",
        r"\bllm\b",
        r"\bnlp\b",
        r"\bdata scien",
        r"\bml\b",
        r"\bai\b",
    ),
    "Computer Vision": (
        r"\bcomputer vision\b",
        r"\bimage processing\b",
        r"\bvideo analytics\b",
        r"\bobject detection\b",
        r"\bimage segmentation\b",
        r"\byolo(?:v\d+)?\b",
        r"\bmedical imaging\b",
    ),
    "OpenCV": (
        r"\bopencv\b",
        r"\bcv2\b",
    ),
    "Python": (
        r"\bpython\b",
        r"\bnumpy\b",
        r"\bpandas\b",
    ),
    "Flask": (
        r"\bflask\b",
    ),
}

UNPAID_PATTERN = re.compile(r"\b(unpaid|no stipend|volunteer|without pay|nil)\b", re.IGNORECASE)
PAID_PATTERN = re.compile(
    r"(₹|rs\.?\s*\d|inr\s*\d|\$\s*\d|€\s*\d|£\s*\d|\bstipend\b|\bpaid\b|\d{1,3}[,\d]*\s*/\s*(?:mo|month))",
    re.IGNORECASE,
)


def _extract_duration_months(listing: dict[str, Any]) -> float | None:
    """Return numeric duration in months from listing or text fallback."""
    raw = listing.get("duration_months")
    if raw is not None and str(raw).strip() != "":
        try:
            return float(raw)
        except (ValueError, TypeError):
            pass

    text = f"{listing.get('duration', '')} {listing.get('description', '')}"
    range_match = re.search(r"(\d+(?:\.\d+)?)\s*[-–to]+\s*(\d+(?:\.\d+)?)\s*months?", text, re.IGNORECASE)
    if range_match:
        return (float(range_match.group(1)) + float(range_match.group(2))) / 2.0
    single_match = re.search(r"(\d+(?:\.\d+)?)\s*months?", text, re.IGNORECASE)
    if single_match:
        return float(single_match.group(1))
    week_match = re.search(r"(\d+)\s*weeks?", text, re.IGNORECASE)
    if week_match:
        return round(int(week_match.group(1)) / 4.0, 1)
    return None


def _detect_paid(listing: dict[str, Any]) -> tuple[bool, int, str]:
    """Determine (is_paid, points_out_of_15, reason)."""
    stipend_text = str(listing.get("stipend", "")).strip()
    stipend_amount = listing.get("stipend_amount")
    if stipend_amount is not None:
        try:
            if float(stipend_amount) > 0:
                return True, 15, f"Paid stipend ({stipend_text or stipend_amount})"
            if float(stipend_amount) == 0 and UNPAID_PATTERN.search(stipend_text):
                return False, 0, "Explicitly unpaid"
        except (ValueError, TypeError):
            pass

    combined = f"{stipend_text} {listing.get('description', '')}"
    if UNPAID_PATTERN.search(stipend_text):
        return False, 0, "Explicitly unpaid"
    if listing.get("is_paid") is True or listing.get("is_paid") == 1:
        return True, 15, "Marked as paid"
    if stipend_text and PAID_PATTERN.search(stipend_text):
        return True, 15, f"Paid ({stipend_text})"
    if UNPAID_PATTERN.search(combined):
        return False, 0, "Mentions unpaid"
    if PAID_PATTERN.search(combined):
        return True, 12, "Mentions paid/stipend"
    return False, 4, "Compensation unspecified"


def _match_skills(text: str, target_keywords: list[str] | tuple[str, ...]) -> list[str]:
    """Match canonical blueprint skill tags against combined listing text."""
    lowered = text.lower()
    matched: list[str] = []
    for kw in target_keywords:
        patterns = SKILL_PATTERNS.get(kw)
        if patterns:
            if any(re.search(pat, lowered) for pat in patterns):
                matched.append(kw)
        elif re.search(rf"\b{re.escape(kw.lower())}\b", lowered):
            matched.append(kw)
    return matched


def _load_criteria(db_path: str | Path | None = None) -> tuple[list[str], list[str], float, float]:
    """Load scoring criteria from SQLite settings with Config defaults."""
    keywords = list(Config.TARGET_KEYWORDS)
    locations = list(Config.TARGET_LOCATIONS)
    min_months = float(Config.TARGET_DURATION_MIN_MONTHS)
    max_months = float(Config.TARGET_DURATION_MAX_MONTHS)

    if db_path is not None:
        settings = get_settings(db_path=db_path)
        try:
            if settings.get("target_keywords"):
                parsed_kw = json.loads(settings["target_keywords"])
                if isinstance(parsed_kw, list) and parsed_kw:
                    keywords = [str(k) for k in parsed_kw]
            if settings.get("target_locations"):
                parsed_loc = json.loads(settings["target_locations"])
                if isinstance(parsed_loc, list) and parsed_loc:
                    locations = [str(l) for l in parsed_loc]
            if settings.get("duration_min_months"):
                min_months = float(settings["duration_min_months"])
            if settings.get("duration_max_months"):
                max_months = float(settings["duration_max_months"])
        except (ValueError, TypeError):
            pass

    return keywords, locations, min_months, max_months


def analyze_internship(
    listing: dict[str, Any],
    target_keywords: list[str] | tuple[str, ...] | None = None,
    target_locations: list[str] | tuple[str, ...] | None = None,
    min_months: float = 1.0,
    max_months: float = 3.0,
) -> dict[str, Any]:
    """Score a listing from 0-100 with matched skills, paid flag, and breakdown.

    Weights (total 100):
    - Skills / keywords: 45 pts
    - Location (Pune / Remote): 25 pts
    - Duration (1-3 months): 15 pts
    - Compensation (Paid): 15 pts
    """
    keywords = list(target_keywords or Config.TARGET_KEYWORDS)
    locations = [loc.lower() for loc in (target_locations or Config.TARGET_LOCATIONS)]

    combined_text = " ".join(
        str(listing.get(field, ""))
        for field in ("title", "company", "description", "location")
    )
    existing_skills = listing.get("matched_skills")
    if isinstance(existing_skills, list) and existing_skills:
        combined_text += " " + " ".join(str(s) for s in existing_skills)

    matched_skills = _match_skills(combined_text, keywords)
    reasons: list[str] = []

    # 1. Skill score (up to 45 pts) — strong reward for 2-3+ relevant skills
    if matched_skills:
        skill_ratio = min(1.0, len(matched_skills) / max(1, min(len(keywords), 4)))
        skill_points = round(45 * skill_ratio)
        # Bonus boost when matching core CV/OpenCV/AI terms directly in title
        title_lower = str(listing.get("title", "")).lower()
        if any(term in title_lower for term in ("computer vision", "opencv", "ai/ml", "machine learning", "flask")):
            skill_points = min(45, skill_points + 4)
        reasons.append(f"Matched {len(matched_skills)} skill(s): {', '.join(matched_skills)}")
    else:
        skill_points = 0
        reasons.append("No target skills detected")

    # 2. Location score (up to 25 pts)
    loc_text = str(listing.get("location", "")).lower()
    if "pune" in loc_text and "pune" in locations:
        loc_points = 25
        reasons.append("Location matches Pune (+25)")
    elif any(tok in loc_text for tok in ("remote", "work from home", "wfh", "anywhere")) and "remote" in locations:
        loc_points = 23
        reasons.append("Remote-friendly (+23)")
    elif any(target in loc_text for target in locations):
        loc_points = 22
        reasons.append("Matches target location (+22)")
    elif "hybrid" in loc_text:
        loc_points = 8
        reasons.append("Hybrid outside target city (+8)")
    else:
        loc_points = 0
        reasons.append(f"Location '{listing.get('location', 'Unknown')}' outside targets (+0)")

    # 3. Duration score (up to 15 pts)
    months = _extract_duration_months(listing)
    if months is None:
        duration_points = 6
        reasons.append("Duration unspecified (+6)")
    elif min_months <= months <= max_months:
        duration_points = 15
        reasons.append(f"Duration {months:g} mo in target range (+15)")
    elif months <= max_months + 1:
        duration_points = 7
        reasons.append(f"Duration {months:g} mo slightly over target (+7)")
    else:
        duration_points = 0
        reasons.append(f"Duration {months:g} mo outside 1-3 mo target (+0)")

    # 4. Compensation / Paid score (up to 15 pts)
    is_paid, paid_points, paid_reason = _detect_paid(listing)
    reasons.append(f"{paid_reason} (+{paid_points})")

    # Slight penalty for explicitly unpaid roles so paid roles rank higher
    total = skill_points + loc_points + duration_points + paid_points
    if not is_paid and UNPAID_PATTERN.search(str(listing.get("stipend", ""))):
        total = max(0, total - 10)
    total = max(0, min(100, int(total)))

    return {
        "match_score": total,
        "matched_skills": matched_skills,
        "is_paid": is_paid,
        "duration_months": months,
        "breakdown": {
            "skills": skill_points,
            "location": loc_points,
            "duration": duration_points,
            "compensation": paid_points,
        },
        "reasons": reasons,
    }


def score_internship(listing: dict[str, Any]) -> tuple[int, list[str]]:
    """Return (match_score, matched_skills) using default target criteria."""
    analysis = analyze_internship(listing)
    return int(analysis["match_score"]), list(analysis["matched_skills"])


def rescore_all(db_path: str | Path | None = None) -> dict[str, Any]:
    """Re-score every internship in SQLite using current settings criteria."""
    keywords, locations, min_months, max_months = _load_criteria(db_path=db_path)
    items = get_internships(db_path=db_path)
    updated_count = 0
    for item in items:
        analysis = analyze_internship(
            item,
            target_keywords=keywords,
            target_locations=locations,
            min_months=min_months,
            max_months=max_months,
        )
        ok = update_internship_score(
            item["id"],
            match_score=analysis["match_score"],
            matched_skills=analysis["matched_skills"],
            is_paid=analysis["is_paid"],
            db_path=db_path,
        )
        if ok:
            updated_count += 1
    return {
        "ok": True,
        "updated": updated_count,
        "message": f"Re-scored {updated_count} internship(s) against current criteria.",
    }
