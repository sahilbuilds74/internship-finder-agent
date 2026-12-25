"""Application configuration loaded from environment variables (.env)."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _resolve_db_path(raw_path: str | None) -> str:
    if not raw_path:
        return str(BASE_DIR / "internships.db")
    path = Path(raw_path)
    if not path.is_absolute():
        path = BASE_DIR / path
    return str(path)


class Config:
    """Central Flask and agent configuration."""

    BASE_DIR = BASE_DIR
    SECRET_KEY = os.getenv("FLASK_SECRET_KEY", "dev-secret-key-change-me")
    DEBUG = _as_bool(os.getenv("FLASK_DEBUG"), default=False)
    DATABASE_PATH = _resolve_db_path(os.getenv("DATABASE_PATH"))
    BROWSER_STORAGE = _as_bool(os.getenv("BROWSER_STORAGE"), default=False)

    # Gmail SMTP (Flask-Mail) — configured in Step 4
    MAIL_SERVER = os.getenv("MAIL_SERVER", "smtp.gmail.com")
    MAIL_PORT = int(os.getenv("MAIL_PORT", "587"))
    MAIL_USE_TLS = _as_bool(os.getenv("MAIL_USE_TLS"), default=True)
    MAIL_USERNAME = os.getenv("MAIL_USERNAME", "")
    MAIL_PASSWORD = os.getenv("MAIL_PASSWORD", "")
    MAIL_DEFAULT_SENDER = os.getenv("MAIL_DEFAULT_SENDER", "") or MAIL_USERNAME

    # Default internship search criteria
    TARGET_LOCATIONS = ("Pune", "Remote")
    TARGET_KEYWORDS = ("AI/ML", "Computer Vision", "OpenCV", "Python", "Flask")
    TARGET_DURATION_MIN_MONTHS = 1
    TARGET_DURATION_MAX_MONTHS = 3
