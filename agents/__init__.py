"""Three-stage internship pipeline: Scout -> Matcher -> Outreach."""

from agents.matcher import score_internship
from agents.outreach import build_email_draft, send_application_email
from agents.scout import run_scout

__all__ = [
    "run_scout",
    "score_internship",
    "build_email_draft",
    "send_application_email",
]
