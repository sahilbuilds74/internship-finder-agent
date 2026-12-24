"""Outreach Agent — builds tailored cold email drafts and sends via Gmail SMTP.

Safety guarantees:
- Never auto-sends without explicit manual confirmation (`confirmed=True`).
- Reads Gmail credentials strictly from Flask config / .env (never hardcoded).
- Validates recipient email format, strips CR/LF header injection, and checks
  optional resume attachment size before sending.
"""

from __future__ import annotations

import mimetypes
import re
import smtplib
from pathlib import Path
from typing import Any

from flask_mail import Mail, Message

EMAIL_RE = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")
MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024  # 10 MB


def is_mail_configured(config: dict[str, Any]) -> bool:
    """Return True when both MAIL_USERNAME and MAIL_PASSWORD are present."""
    username = str(config.get("MAIL_USERNAME", "")).strip()
    password = str(config.get("MAIL_PASSWORD", "")).strip()
    return bool(username and password)


def _has_header_injection(value: str) -> bool:
    return "\r" in value or "\n" in value


def build_email_draft(
    internship: dict[str, Any],
    sender_name: str = "Your Name",
) -> dict[str, str]:
    """Generate a tailored application email draft from an internship record."""
    title = str(internship.get("title", "Internship")).strip()
    company = str(internship.get("company", "your team")).strip()
    location = str(internship.get("location", "")).strip()
    duration = str(internship.get("duration", "")).strip()
    skills = list(internship.get("matched_skills") or [])
    skills_str = ", ".join(skills) if skills else "Python, AI/ML, and backend development"
    clean_sender = sender_name.strip() or "Your Name"

    duration_line = (
        f"I am available for a {duration.lower()} internship"
        if duration and duration.lower() != "unspecified"
        else "I am available for a 1–3 month internship"
    )
    if location and location.lower() != "unspecified":
        duration_line += f" ({location})"
    duration_line += " and can start immediately."

    subject = f"Application: {title} — {company}"
    body = (
        f"Hi {company} Team,\n\n"
        f"I came across the {title} opportunity and would love to apply. "
        f"My hands-on experience aligns closely with {skills_str}, and I am excited "
        f"about contributing to practical engineering projects with your team.\n\n"
        f"{duration_line}\n\n"
        f"I have attached my resume for your review (or can share project links and GitHub "
        f"repositories right away). Would you be open to a quick 10-minute intro call this week?\n\n"
        f"Best regards,\n"
        f"{clean_sender}"
    )
    return {
        "recipient": str(internship.get("contact_email", "")).strip(),
        "subject": subject,
        "body": body,
    }


def _load_attachment(attachment_path: str | None) -> tuple[str, str, bytes]:
    """Validate and read an optional resume attachment from disk."""
    if not attachment_path:
        raise ValueError("Attachment path is empty.")
    path = Path(attachment_path).expanduser()
    if not path.exists() or not path.is_file():
        raise ValueError(f"Resume file not found: {path}")
    size = path.stat().st_size
    if size > MAX_ATTACHMENT_BYTES:
        raise ValueError("Resume attachment exceeds the 10 MB safety limit.")
    mime_type, _ = mimetypes.guess_type(str(path))
    return path.name, mime_type or "application/octet-stream", path.read_bytes()


def send_application_email(
    recipient: str,
    subject: str,
    body: str,
    *,
    mail: Mail | None = None,
    app_config: dict[str, Any] | None = None,
    attachment_path: str | None = None,
    confirmed: bool = False,
) -> dict[str, Any]:
    """Send a single manually confirmed email via Flask-Mail / Gmail SMTP."""
    if not confirmed:
        return {
            "ok": False,
            "status": "confirmation_required",
            "message": "Manual confirmation is required before sending any email.",
        }

    clean_recipient = str(recipient or "").strip()
    clean_subject = str(subject or "").strip()
    clean_body = str(body or "").strip()

    if _has_header_injection(clean_recipient) or _has_header_injection(clean_subject):
        return {
            "ok": False,
            "status": "invalid_input",
            "message": "Recipient and subject cannot contain line breaks.",
        }
    if not EMAIL_RE.match(clean_recipient):
        return {
            "ok": False,
            "status": "invalid_input",
            "message": "Please enter a valid recipient email address.",
        }
    if not clean_subject:
        return {
            "ok": False,
            "status": "invalid_input",
            "message": "Email subject cannot be empty.",
        }
    if not clean_body:
        return {
            "ok": False,
            "status": "invalid_input",
            "message": "Email body cannot be empty.",
        }

    if mail is None or app_config is None:
        return {
            "ok": False,
            "status": "not_configured",
            "message": "Flask-Mail is not initialized. Configure Gmail credentials in .env.",
        }

    if not is_mail_configured(app_config):
        return {
            "ok": False,
            "status": "not_configured",
            "message": "Gmail credentials missing. Set MAIL_USERNAME and MAIL_PASSWORD in .env first.",
        }

    sender = str(app_config.get("MAIL_DEFAULT_SENDER") or app_config.get("MAIL_USERNAME")).strip()
    msg = Message(
        subject=clean_subject,
        sender=sender,
        recipients=[clean_recipient],
        body=clean_body,
    )

    if attachment_path:
        try:
            filename, content_type, data = _load_attachment(attachment_path)
            msg.attach(filename, content_type, data)
        except ValueError as exc:
            return {"ok": False, "status": "attachment_error", "message": str(exc)}

    try:
        mail.send(msg)
    except Exception as exc:
        return {
            "ok": False,
            "status": "smtp_error",
            "message": f"SMTP send failed: {exc}",
        }

    return {
        "ok": True,
        "status": "sent",
        "message": f"Email sent to {clean_recipient}.",
        "recipient": clean_recipient,
        "subject": clean_subject,
    }


def test_smtp_connection(config: dict[str, Any]) -> dict[str, Any]:
    """Verify Gmail SMTP authentication without sending an email."""
    if not is_mail_configured(config):
        return {
            "ok": False,
            "status": "not_configured",
            "message": "Set MAIL_USERNAME and MAIL_PASSWORD in your local .env file first.",
        }

    host = str(config.get("MAIL_SERVER", "smtp.gmail.com"))
    port = int(config.get("MAIL_PORT", 587))
    use_tls = bool(config.get("MAIL_USE_TLS", True))
    username = str(config.get("MAIL_USERNAME", "")).strip()
    password = str(config.get("MAIL_PASSWORD", "")).strip()

    try:
        with smtplib.SMTP(host, port, timeout=10) as smtp:
            smtp.ehlo()
            if use_tls:
                smtp.starttls()
                smtp.ehlo()
            smtp.login(username, password)
        return {
            "ok": True,
            "status": "connected",
            "message": f"Gmail SMTP connection successful ({username}).",
        }
    except Exception as exc:
        return {
            "ok": False,
            "status": "smtp_error",
            "message": f"Connection failed: {exc}",
        }
