"""SQLite schema, database helpers, and mock seed data for Internship Finder."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from config import Config

VALID_STATUSES: tuple[str, ...] = (
    "New",
    "Saved",
    "Drafted",
    "Applied",
    "Interview",
    "Rejected",
)

TRACKED_STATUSES: tuple[str, ...] = (
    "Saved",
    "Drafted",
    "Applied",
    "Interview",
    "Rejected",
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS internships (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    company TEXT NOT NULL,
    location TEXT NOT NULL,
    duration TEXT NOT NULL,
    duration_months REAL,
    stipend TEXT NOT NULL DEFAULT 'Unpaid',
    stipend_amount INTEGER,
    is_paid INTEGER NOT NULL DEFAULT 0 CHECK (is_paid IN (0, 1)),
    description TEXT NOT NULL DEFAULT '',
    apply_url TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'Mock Seed',
    posted_date TEXT,
    match_score INTEGER NOT NULL DEFAULT 0 CHECK (match_score >= 0 AND match_score <= 100),
    matched_skills TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'New'
        CHECK (status IN ('New', 'Saved', 'Drafted', 'Applied', 'Interview', 'Rejected')),
    contact_email TEXT NOT NULL DEFAULT '',
    email_subject TEXT NOT NULL DEFAULT '',
    email_body TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    follow_up_date TEXT,
    dedup_key TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_internships_status ON internships (status);
CREATE INDEX IF NOT EXISTS idx_internships_match_score ON internships (match_score DESC);
CREATE INDEX IF NOT EXISTS idx_internships_is_paid ON internships (is_paid);
CREATE INDEX IF NOT EXISTS idx_internships_location ON internships (location);

CREATE TABLE IF NOT EXISTS sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    source_type TEXT NOT NULL CHECK (source_type IN ('rss', 'webpage', 'search_api')),
    url TEXT NOT NULL UNIQUE,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    last_run_at TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS agent_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_name TEXT NOT NULL CHECK (agent_name IN ('scout', 'matcher', 'outreach')),
    source_name TEXT,
    fetched_count INTEGER NOT NULL DEFAULT 0,
    inserted_count INTEGER NOT NULL DEFAULT 0,
    deduplicated_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'success' CHECK (status IN ('success', 'partial', 'error')),
    message TEXT NOT NULL DEFAULT '',
    started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""

# Realistic mock seed entries for immediate Step 1 preview and Step 2 filter testing.
# Fictional companies and example.com URLs are used so there are no broken external links.
MOCK_INTERNSHIPS: list[dict[str, Any]] = [
    {
        "title": "Computer Vision & OpenCV Intern",
        "company": "Sahyadri Vision Labs",
        "location": "Pune",
        "duration": "3 Months",
        "duration_months": 3,
        "stipend": "₹18,000/month",
        "stipend_amount": 18000,
        "is_paid": 1,
        "description": (
            "Build real-time object detection and quality inspection pipelines using "
            "Python, OpenCV, and lightweight deep learning models deployed via Flask APIs."
        ),
        "apply_url": "https://example.com/internships/sahyadri-cv-opencv",
        "source": "Mock Seed",
        "posted_date": "2026-12-22",
        "match_score": 96,
        "matched_skills": ["AI/ML", "Computer Vision", "OpenCV", "Python", "Flask"],
        "status": "New",
        "contact_email": "careers@sahyadrivision.example.com",
    },
    {
        "title": "AI/ML Engineering Intern",
        "company": "Deccan Neural Systems",
        "location": "Pune (Hybrid)",
        "duration": "2 Months",
        "duration_months": 2,
        "stipend": "₹15,000/month",
        "stipend_amount": 15000,
        "is_paid": 1,
        "description": (
            "Assist with dataset curation, model evaluation, and REST microservice "
            "integration in Python and Flask for industrial document AI workflows."
        ),
        "apply_url": "https://example.com/internships/deccan-neural-aiml",
        "source": "Mock Seed",
        "posted_date": "2026-12-21",
        "match_score": 91,
        "matched_skills": ["AI/ML", "Python", "Flask"],
        "status": "Saved",
        "contact_email": "hiring@deccanneural.example.com",
        "notes": "Strong match — tailor email with Flask + ML API project.",
        "follow_up_date": "2026-12-28",
    },
    {
        "title": "Python & Computer Vision Research Intern",
        "company": "Kestrel Robotics India",
        "location": "Remote",
        "duration": "3 Months",
        "duration_months": 3,
        "stipend": "₹20,000/month",
        "stipend_amount": 20000,
        "is_paid": 1,
        "description": (
            "Work remotely on camera calibration, lane segmentation, and frame-rate "
            "optimization in OpenCV and Python for autonomous indoor robots."
        ),
        "apply_url": "https://example.com/internships/kestrel-robotics-cv",
        "source": "Mock Seed",
        "posted_date": "2026-12-20",
        "match_score": 93,
        "matched_skills": ["Computer Vision", "OpenCV", "Python"],
        "status": "Drafted",
        "contact_email": "founders@kestrelrobotics.example.com",
        "email_subject": "Application: Python & Computer Vision Research Intern",
        "email_body": "Draft generated in Step 4 Outreach Studio.",
        "notes": "Ready to send after Gmail App Password setup.",
    },
    {
        "title": "Flask Backend & ML Deployment Intern",
        "company": "Hinjewadi CloudWorks",
        "location": "Pune",
        "duration": "2 Months",
        "duration_months": 2,
        "stipend": "₹12,000/month",
        "stipend_amount": 12000,
        "is_paid": 1,
        "description": (
            "Build clean Flask endpoints, SQLite/PostgreSQL data pipelines, and batch "
            "inference runners for customer analytics models."
        ),
        "apply_url": "https://example.com/internships/hinjewadi-flask-ml",
        "source": "Mock Seed",
        "posted_date": "2026-12-19",
        "match_score": 84,
        "matched_skills": ["AI/ML", "Python", "Flask"],
        "status": "Applied",
        "contact_email": "talent@hinjewadicloud.example.com",
        "notes": "Applied on portal; follow up in 5 days.",
        "follow_up_date": "2026-12-27",
    },
    {
        "title": "Medical Imaging OpenCV Intern",
        "company": "Prabhat HealthAI",
        "location": "Pune",
        "duration": "3 Months",
        "duration_months": 3,
        "stipend": "₹16,000/month",
        "stipend_amount": 16000,
        "is_paid": 1,
        "description": (
            "Develop preprocessing and annotation tools using OpenCV, NumPy, and Python "
            "for diagnostic imaging research teams."
        ),
        "apply_url": "https://example.com/internships/prabhat-healthai-opencv",
        "source": "Mock Seed",
        "posted_date": "2026-12-18",
        "match_score": 89,
        "matched_skills": ["AI/ML", "Computer Vision", "OpenCV", "Python"],
        "status": "New",
        "contact_email": "internships@prabhathealthai.example.com",
    },
    {
        "title": "Remote AI Automation Intern (Python / Flask)",
        "company": "Verve Stack Studio",
        "location": "Remote",
        "duration": "1 Month",
        "duration_months": 1,
        "stipend": "₹10,000/month",
        "stipend_amount": 10000,
        "is_paid": 1,
        "description": (
            "Short 1-month sprint building internal web scrapers, LLM prompt evaluators, "
            "and a lightweight Flask dashboard."
        ),
        "apply_url": "https://example.com/internships/verve-stack-automation",
        "source": "Mock Seed",
        "posted_date": "2026-12-17",
        "match_score": 82,
        "matched_skills": ["AI/ML", "Python", "Flask"],
        "status": "New",
        "contact_email": "hello@vervestack.example.com",
    },
    {
        "title": "Video Analytics Intern",
        "company": "Mula Retail Tech",
        "location": "Pune",
        "duration": "2 Months",
        "duration_months": 2,
        "stipend": "₹14,000/month",
        "stipend_amount": 14000,
        "is_paid": 1,
        "description": (
            "Prototype people-counting and heatmap tracking demos using OpenCV and "
            "YOLOv8 on retail CCTV footage."
        ),
        "apply_url": "https://example.com/internships/mula-retail-video",
        "source": "Mock Seed",
        "posted_date": "2026-12-16",
        "match_score": 87,
        "matched_skills": ["Computer Vision", "OpenCV", "Python"],
        "status": "Interview",
        "contact_email": "hr@mularetail.example.com",
        "notes": "Technical screening scheduled — revise OpenCV contours & tracking.",
        "follow_up_date": "2026-12-26",
    },
    {
        "title": "Open Source Computer Vision Fellow",
        "company": "CampusAI Collective",
        "location": "Remote",
        "duration": "2 Months",
        "duration_months": 2,
        "stipend": "Unpaid",
        "stipend_amount": 0,
        "is_paid": 0,
        "description": (
            "Contribute tutorials and benchmark scripts for OpenCV image segmentation "
            "models. Included as an unpaid sample to verify Paid Only filtering."
        ),
        "apply_url": "https://example.com/internships/campusai-cv-fellow",
        "source": "Mock Seed",
        "posted_date": "2026-12-15",
        "match_score": 58,
        "matched_skills": ["Computer Vision", "OpenCV", "Python"],
        "status": "New",
        "contact_email": "team@campusai.example.com",
    },
    {
        "title": "Applied ML Platform Intern",
        "company": "Indus Compute",
        "location": "Bengaluru",
        "duration": "6 Months",
        "duration_months": 6,
        "stipend": "₹25,000/month",
        "stipend_amount": 25000,
        "is_paid": 1,
        "description": (
            "Longer 6-month on-site internship in Bengaluru building model training "
            "pipelines. Included to verify location and duration filters."
        ),
        "apply_url": "https://example.com/internships/indus-compute-ml",
        "source": "Mock Seed",
        "posted_date": "2026-12-14",
        "match_score": 52,
        "matched_skills": ["AI/ML", "Python"],
        "status": "New",
        "contact_email": "jobs@induscompute.example.com",
    },
    {
        "title": "Python Backend API Intern",
        "company": "Baner FinTools",
        "location": "Pune (Remote OK)",
        "duration": "3 Months",
        "duration_months": 3,
        "stipend": "₹15,000/month",
        "stipend_amount": 15000,
        "is_paid": 1,
        "description": (
            "Design REST APIs in Flask, write unit tests, and optimize SQLite/SQL "
            "queries for an early-stage fintech analytics product."
        ),
        "apply_url": "https://example.com/internships/baner-fintools-flask",
        "source": "Mock Seed",
        "posted_date": "2026-12-13",
        "match_score": 76,
        "matched_skills": ["Python", "Flask"],
        "status": "Saved",
        "contact_email": "eng@banerfintools.example.com",
    },
]

DEFAULT_SOURCES: list[dict[str, Any]] = [
    {
        "name": "Remotive Internship Search API (Free)",
        "source_type": "search_api",
        "url": "https://remotive.com/api/remote-jobs?search=internship",
        "is_active": 1,
    },
    {
        "name": "Arbeitnow Internship & Job Board API (Free)",
        "source_type": "search_api",
        "url": "https://www.arbeitnow.com/api/job-board-api",
        "is_active": 1,
    },
    {
        "name": "Jobicy Python Remote Jobs API (Free)",
        "source_type": "search_api",
        "url": "https://jobicy.com/api/v2/remote-jobs?count=50&tag=python",
        "is_active": 1,
    },
    {
        "name": "Internshala Python Internships in Pune",
        "source_type": "webpage",
        "url": "https://internshala.com/internships/python-internship-in-pune/",
        "is_active": 1,
    },
]

DEFAULT_SETTINGS: dict[str, str] = {
    "target_keywords": json.dumps(list(Config.TARGET_KEYWORDS)),
    "target_locations": json.dumps(list(Config.TARGET_LOCATIONS)),
    "duration_min_months": str(Config.TARGET_DURATION_MIN_MONTHS),
    "duration_max_months": str(Config.TARGET_DURATION_MAX_MONTHS),
    "resume_path": "",
}


def _resolve_path(db_path: str | Path | None = None) -> str:
    return str(db_path or Config.DATABASE_PATH)


@contextmanager
def get_connection(db_path: str | Path | None = None) -> Iterator[sqlite3.Connection]:
    """Yield a SQLite connection with row access and foreign keys enabled."""
    path = _resolve_path(db_path)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def make_dedup_key(title: str, company: str, apply_url: str) -> str:
    """Build a stable SHA-256 deduplication key from normalized listing fields."""
    normalized = "|".join(
        part.strip().lower() for part in (title, company, apply_url)
    )
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def init_db(db_path: str | Path | None = None) -> None:
    """Create database tables and indexes if they do not exist."""
    with get_connection(db_path) as conn:
        conn.executescript(SCHEMA_SQL)


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    """Convert a SQLite Row to a plain dict with parsed matched_skills list."""
    if row is None:
        return None
    data = dict(row)
    raw_skills = data.get("matched_skills", "[]")
    try:
        parsed_skills = json.loads(raw_skills) if isinstance(raw_skills, str) else list(raw_skills)
    except (ValueError, TypeError):
        parsed_skills = []
    data["matched_skills"] = parsed_skills
    data["is_paid"] = bool(data.get("is_paid", 0))
    return data


def upsert_internship(
    listing: dict[str, Any],
    db_path: str | Path | None = None,
) -> tuple[bool, int]:
    """Insert a new internship if its dedup_key is unseen.

    Returns (inserted, internship_id).
    """
    title = str(listing["title"]).strip()
    company = str(listing["company"]).strip()
    apply_url = str(listing["apply_url"]).strip()
    dedup_key = listing.get("dedup_key") or make_dedup_key(title, company, apply_url)

    status = str(listing.get("status", "New"))
    if status not in VALID_STATUSES:
        raise ValueError(f"Invalid status '{status}'. Expected one of {VALID_STATUSES}.")

    skills = listing.get("matched_skills", [])
    skills_json = skills if isinstance(skills, str) else json.dumps(list(skills))

    match_score = max(0, min(100, int(listing.get("match_score", 0))))
    is_paid = 1 if listing.get("is_paid") else 0

    with get_connection(db_path) as conn:
        existing = conn.execute(
            "SELECT id FROM internships WHERE dedup_key = ?",
            (dedup_key,),
        ).fetchone()
        if existing:
            return False, int(existing["id"])

        cursor = conn.execute(
            """
            INSERT INTO internships (
                title, company, location, duration, duration_months,
                stipend, stipend_amount, is_paid, description, apply_url,
                source, posted_date, match_score, matched_skills, status,
                contact_email, email_subject, email_body, notes,
                follow_up_date, dedup_key
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                title,
                company,
                str(listing.get("location", "Remote")).strip(),
                str(listing.get("duration", "Unspecified")).strip(),
                listing.get("duration_months"),
                str(listing.get("stipend", "Unpaid")).strip(),
                listing.get("stipend_amount"),
                is_paid,
                str(listing.get("description", "")).strip(),
                apply_url,
                str(listing.get("source", "Manual")).strip(),
                listing.get("posted_date"),
                match_score,
                skills_json,
                status,
                str(listing.get("contact_email", "")).strip(),
                str(listing.get("email_subject", "")),
                str(listing.get("email_body", "")),
                str(listing.get("notes", "")),
                listing.get("follow_up_date"),
                dedup_key,
            ),
        )
        return True, int(cursor.lastrowid)


def get_internships(
    filters: dict[str, Any] | None = None,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Query internships with optional filters, sorted by match score descending."""
    filters = filters or {}
    clauses: list[str] = []
    params: list[Any] = []

    query_text = str(filters.get("q", "")).strip()
    if query_text:
        like = f"%{query_text}%"
        clauses.append(
            "(title LIKE ? OR company LIKE ? OR description LIKE ? OR matched_skills LIKE ?)"
        )
        params.extend([like, like, like, like])

    location = str(filters.get("location", "")).strip()
    if location and location.lower() != "all":
        clauses.append("LOWER(location) LIKE ?")
        params.append(f"%{location.lower()}%")

    duration = str(filters.get("duration", "")).strip()
    if duration == "1-3":
        clauses.append("duration_months IS NOT NULL AND duration_months >= 1 AND duration_months <= 3")

    paid_only = filters.get("paid_only")
    if str(paid_only).lower() in {"1", "true", "yes", "paid"}:
        clauses.append("is_paid = 1")

    keyword = str(filters.get("keyword", "")).strip()
    if keyword and keyword.lower() != "all":
        like_kw = f"%{keyword}%"
        clauses.append("(matched_skills LIKE ? OR title LIKE ? OR description LIKE ?)")
        params.extend([like_kw, like_kw, like_kw])

    status = str(filters.get("status", "")).strip()
    if status and status.lower() != "all":
        if status == "tracked":
            placeholders = ", ".join("?" for _ in TRACKED_STATUSES)
            clauses.append(f"status IN ({placeholders})")
            params.extend(TRACKED_STATUSES)
        elif status in VALID_STATUSES:
            clauses.append("status = ?")
            params.append(status)

    min_score = filters.get("min_score")
    if min_score is not None and str(min_score).strip() != "":
        try:
            score_val = max(0, min(100, int(min_score)))
        except (ValueError, TypeError):
            score_val = None
        if score_val is not None:
            clauses.append("match_score >= ?")
            params.append(score_val)

    sql = "SELECT * FROM internships"
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY match_score DESC, posted_date DESC, id DESC"

    with get_connection(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [row_to_dict(row) for row in rows if row is not None]


def get_internship_by_id(
    internship_id: int,
    db_path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Fetch a single internship record by primary key."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM internships WHERE id = ?",
            (internship_id,),
        ).fetchone()
    return row_to_dict(row)


def update_internship_status(
    internship_id: int,
    status: str,
    db_path: str | Path | None = None,
) -> bool:
    """Update an internship's application status. Returns True if a row changed."""
    if status not in VALID_STATUSES:
        raise ValueError(f"Invalid status '{status}'. Expected one of {VALID_STATUSES}.")
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            UPDATE internships
            SET status = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (status, internship_id),
        )
        return cursor.rowcount > 0


def get_dashboard_stats(db_path: str | Path | None = None) -> dict[str, Any]:
    """Compute summary counters for the Command Center top bar."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_found,
                COALESCE(SUM(CASE WHEN match_score >= 80 THEN 1 ELSE 0 END), 0) AS high_match,
                COALESCE(SUM(CASE WHEN status = 'Saved' THEN 1 ELSE 0 END), 0) AS saved,
                COALESCE(SUM(CASE WHEN status IN ('Applied', 'Interview') THEN 1 ELSE 0 END), 0) AS applied,
                COALESCE(SUM(CASE WHEN is_paid = 1 THEN 1 ELSE 0 END), 0) AS paid_count,
                COALESCE(ROUND(AVG(match_score)), 0) AS avg_score
            FROM internships
            """
        ).fetchone()
        last_run = conn.execute(
            """
            SELECT started_at, finished_at, status, message, fetched_count, inserted_count, deduplicated_count
            FROM agent_runs
            WHERE agent_name = 'scout'
            ORDER BY id DESC
            LIMIT 1
            """
        ).fetchone()
        active_sources_row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM sources WHERE is_active = 1"
        ).fetchone()

    stats = dict(row) if row else {
        "total_found": 0,
        "high_match": 0,
        "saved": 0,
        "applied": 0,
        "paid_count": 0,
        "avg_score": 0,
    }
    stats["avg_score"] = int(stats["avg_score"] or 0)
    stats["last_scout_run"] = dict(last_run) if last_run else None
    stats["active_sources"] = int(active_sources_row["cnt"]) if active_sources_row else 0
    return stats


def get_sources(
    active_only: bool = False,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return configured discovery sources ordered by active status then name."""
    sql = "SELECT * FROM sources"
    if active_only:
        sql += " WHERE is_active = 1"
    sql += " ORDER BY is_active DESC, id DESC"
    with get_connection(db_path) as conn:
        rows = conn.execute(sql).fetchall()
    return [dict(row) for row in rows]


def add_source(
    name: str,
    source_type: str,
    url: str,
    is_active: bool = True,
    db_path: str | Path | None = None,
) -> int:
    """Add a new discovery source (rss, webpage, or search_api). Returns its id."""
    if source_type not in ("rss", "webpage", "search_api"):
        raise ValueError("source_type must be one of: rss, webpage, search_api")
    clean_name = name.strip()
    clean_url = url.strip()
    if not clean_name or not clean_url:
        raise ValueError("Source name and URL are required.")
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO sources (name, source_type, url, is_active)
            VALUES (?, ?, ?, ?)
            """,
            (clean_name, source_type, clean_url, 1 if is_active else 0),
        )
        return int(cursor.lastrowid)


def toggle_source(
    source_id: int,
    is_active: bool,
    db_path: str | Path | None = None,
) -> bool:
    """Enable or disable a source by id."""
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            "UPDATE sources SET is_active = ? WHERE id = ?",
            (1 if is_active else 0, source_id),
        )
        return cursor.rowcount > 0


def delete_source(
    source_id: int,
    db_path: str | Path | None = None,
) -> bool:
    """Remove a source by id."""
    with get_connection(db_path) as conn:
        cursor = conn.execute("DELETE FROM sources WHERE id = ?", (source_id,))
        return cursor.rowcount > 0


def update_source_last_run(
    source_id: int,
    timestamp: str,
    db_path: str | Path | None = None,
) -> None:
    """Record the last execution timestamp for a source."""
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE sources SET last_run_at = ? WHERE id = ?",
            (timestamp, source_id),
        )


def log_agent_run(
    agent_name: str,
    source_name: str | None,
    fetched_count: int,
    inserted_count: int,
    deduplicated_count: int,
    status: str,
    message: str,
    started_at: str | None = None,
    finished_at: str | None = None,
    db_path: str | Path | None = None,
) -> int:
    """Persist an execution summary row in agent_runs."""
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO agent_runs (
                agent_name, source_name, fetched_count, inserted_count,
                deduplicated_count, status, message, started_at, finished_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                agent_name,
                source_name,
                int(fetched_count),
                int(inserted_count),
                int(deduplicated_count),
                status,
                message,
                started_at or now_iso,
                finished_at or now_iso,
            ),
        )
        return int(cursor.lastrowid)


def get_agent_runs(
    limit: int = 25,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return recent agent execution logs newest first."""
    safe_limit = max(1, min(200, int(limit)))
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT * FROM agent_runs
            ORDER BY id DESC
            LIMIT ?
            """,
            (safe_limit,),
        ).fetchall()
    return [dict(row) for row in rows]


def update_internship_score(
    internship_id: int,
    match_score: int,
    matched_skills: list[str],
    is_paid: bool | None = None,
    db_path: str | Path | None = None,
) -> bool:
    """Update match score, matched skills, and optionally paid flag for a row."""
    clamped = max(0, min(100, int(match_score)))
    skills_json = json.dumps(list(matched_skills))
    with get_connection(db_path) as conn:
        if is_paid is None:
            cursor = conn.execute(
                """
                UPDATE internships
                SET match_score = ?, matched_skills = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (clamped, skills_json, internship_id),
            )
        else:
            cursor = conn.execute(
                """
                UPDATE internships
                SET match_score = ?, matched_skills = ?, is_paid = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (clamped, skills_json, 1 if is_paid else 0, internship_id),
            )
        return cursor.rowcount > 0


def get_settings(db_path: str | Path | None = None) -> dict[str, str]:
    """Load key-value settings from SQLite."""
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
    return {str(row["key"]): str(row["value"]) for row in rows}


def save_settings(updates: dict[str, str], db_path: str | Path | None = None) -> None:
    """Persist multiple key-value settings cleanly in SQLite."""
    with get_connection(db_path) as conn:
        for key, value in updates.items():
            conn.execute(
                """
                INSERT INTO settings (key, value, updated_at)
                VALUES (?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (str(key), str(value)),
            )


def save_internship_draft(
    internship_id: int,
    contact_email: str,
    email_subject: str,
    email_body: str,
    mark_status: str | None = None,
    db_path: str | Path | None = None,
) -> bool:
    """Save recipient, subject, and body for an internship outreach draft."""
    if mark_status is not None and mark_status not in VALID_STATUSES:
        raise ValueError(f"Invalid status '{mark_status}'.")
    with get_connection(db_path) as conn:
        if mark_status is None:
            cursor = conn.execute(
                """
                UPDATE internships
                SET contact_email = ?, email_subject = ?, email_body = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (contact_email.strip(), email_subject.strip(), email_body, internship_id),
            )
        else:
            cursor = conn.execute(
                """
                UPDATE internships
                SET contact_email = ?, email_subject = ?, email_body = ?, status = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (contact_email.strip(), email_subject.strip(), email_body, mark_status, internship_id),
            )
        return cursor.rowcount > 0


def seed_db(db_path: str | Path | None = None) -> int:
    """Create default settings/sources and remove legacy mock seed listings.

    Returns the number of new mock rows inserted (always 0 for live deployments).
    """
    init_db(db_path)
    inserted_count = 0

    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM internships WHERE source = 'Mock Seed'")
        conn.execute("DELETE FROM agent_runs WHERE source_name = 'Mock Seed'")
        conn.execute(
            """
            DELETE FROM internships
            WHERE source != 'Mock Seed'
              AND lower(title) NOT LIKE '%intern%'
              AND lower(title) NOT LIKE '%trainee%'
              AND lower(title) NOT LIKE '%apprentice%'
              AND lower(title) NOT LIKE '%co-op%'
              AND lower(title) NOT LIKE '%coop%'
              AND lower(title) NOT LIKE '%graduate%'
            """
        )
        conn.execute(
            """
            UPDATE internships
            SET source = 'Remotive Internship Search API (Free)'
            WHERE source = 'Remotive Python Remote API (Free)'
            """
        )
        conn.execute(
            "DELETE FROM sources WHERE url IN (?, ?, ?, ?)",
            (
                "https://remotive.com/api/remote-jobs?search=python",
                "https://remotive.com/api/remote-jobs?search=internship",
                "https://www.arbeitnow.com/api/job-board-api",
                "https://jobicy.com/api/v2/remote-jobs?count=50&tag=python",
            ),
        )
        for source in DEFAULT_SOURCES:
            conn.execute(
                """
                INSERT OR IGNORE INTO sources (name, source_type, url, is_active)
                VALUES (?, ?, ?, ?)
                """,
                (source["name"], source["source_type"], source["url"], source["is_active"]),
            )
        for key, value in DEFAULT_SETTINGS.items():
            conn.execute(
                """
                INSERT OR IGNORE INTO settings (key, value)
                VALUES (?, ?)
                """,
                (key, value),
            )
    return inserted_count
