"""Flask application entry point for the Internship Finder Agent Website."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from uuid import uuid4
from datetime import timedelta
from threading import Lock

from flask import Flask, abort, g, jsonify, render_template, request, session, url_for
from flask_mail import Mail

from agents.matcher import rescore_all
from agents.outreach import (
    build_email_draft,
    is_mail_configured,
    send_application_email,
    test_smtp_connection,
)
from agents.scout import is_safe_url, run_scout
from config import Config
from models import (
    VALID_STATUSES,
    add_source,
    delete_source,
    get_agent_runs,
    get_dashboard_stats,
    get_internship_by_id,
    get_internships,
    get_settings,
    get_sources,
    init_db,
    log_agent_run,
    save_internship_draft,
    save_settings,
    seed_db,
    toggle_source,
    update_internship_status,
)


def _extract_filters() -> dict[str, str]:
    """Read and normalize homepage/API filter query parameters."""
    return {
        "q": request.args.get("q", "").strip(),
        "location": request.args.get("location", "All").strip() or "All",
        "duration": request.args.get("duration", "any").strip() or "any",
        "paid_only": request.args.get("paid_only", "").strip(),
        "keyword": request.args.get("keyword", "All").strip() or "All",
        "status": request.args.get("status", "All").strip() or "All",
        "min_score": request.args.get("min_score", "").strip(),
    }


def _enrich_for_api(items: list[dict]) -> list[dict]:
    """Attach computed outreach URLs for safe client-side card rendering."""
    enriched: list[dict] = []
    for item in items:
        copy = dict(item)
        copy["outreach_url"] = url_for("outreach", internship_id=item["id"])
        enriched.append(copy)
    return enriched


def _parse_json_list(raw: str | None, fallback: tuple[str, ...]) -> list[str]:
    if not raw:
        return list(fallback)
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list) and parsed:
            return [str(x).strip() for x in parsed if str(x).strip()]
    except (ValueError, TypeError):
        pass
    return list(fallback)


def create_app(config_object: type[Config] = Config) -> Flask:
    """Create and configure the Flask application instance."""
    flask_app = Flask(__name__)
    flask_app.config.from_object(config_object)

    mail = Mail(flask_app)
    db_path = flask_app.config["DATABASE_PATH"]
    browser_storage = flask_app.config["BROWSER_STORAGE"]
    init_lock = Lock()
    flask_app.permanent_session_lifetime = timedelta(days=365)
    init_db(db_path)
    seed_db(db_path)

    @flask_app.before_request
    def select_database():
        if request.endpoint == "static" or request.path == "/api/health":
            return
        if not browser_storage:
            g.db_path = db_path
            return
        if "workspace_id" not in session:
            session["workspace_id"] = uuid4().hex
            session.permanent = True
        path = Path(db_path).parent / "workspaces" / (session["workspace_id"] + ".db")
        with init_lock:
            if not path.exists():
                seed_db(path)
        g.db_path = str(path)

    @flask_app.route("/")
    def index() -> str:
        """Command Center homepage with live SQLite filters and quick actions."""
        filters = _extract_filters()
        settings = get_settings(db_path=g.db_path)
        keywords = _parse_json_list(
            settings.get("target_keywords"),
            flask_app.config["TARGET_KEYWORDS"],
        )
        internships = get_internships(filters=filters, db_path=g.db_path)
        stats = get_dashboard_stats(db_path=g.db_path)
        return render_template(
            "index.html",
            internships=internships,
            stats=stats,
            filters=filters,
            locations=("All", "Pune", "Remote"),
            keywords=keywords,
            statuses=VALID_STATUSES,
        )

    @flask_app.route("/tracker")
    def tracker() -> str:
        """Application tracker showing saved and active internships."""
        tracked = get_internships(filters={"status": "tracked"}, db_path=g.db_path)
        stats = get_dashboard_stats(db_path=g.db_path)
        status_counts: dict[str, int] = {status: 0 for status in VALID_STATUSES if status != "New"}
        for item in tracked:
            if item["status"] in status_counts:
                status_counts[item["status"]] += 1
        return render_template(
            "tracker.html",
            internships=tracked,
            stats=stats,
            status_counts=status_counts,
            statuses=VALID_STATUSES,
        )

    @flask_app.route("/sources")
    def sources_page() -> str:
        """Agent Logs & Sources management page."""
        sources = get_sources(db_path=g.db_path)
        runs = get_agent_runs(limit=30, db_path=g.db_path)
        stats = get_dashboard_stats(db_path=g.db_path)
        return render_template(
            "sources.html",
            sources=sources,
            runs=runs,
            stats=stats,
        )

    @flask_app.route("/outreach/<int:internship_id>")
    def outreach(internship_id: int) -> str:
        """Email Studio — side-by-side preview, draft editor, and manual Gmail send."""
        internship = get_internship_by_id(internship_id, db_path=g.db_path)
        if internship is None:
            abort(404)

        settings = get_settings(db_path=g.db_path)
        sender_name = settings.get("sender_name", "").strip() or "Your Name"
        resume_path = settings.get("resume_path", "").strip()
        generated = build_email_draft(internship, sender_name=sender_name)

        draft = {
            "recipient": internship.get("contact_email") or generated["recipient"],
            "subject": internship.get("email_subject") or generated["subject"],
            "body": (
                internship["email_body"]
                if internship.get("email_body")
                and "Draft generated in Step 4" not in internship["email_body"]
                else generated["body"]
            ),
        }

        return render_template(
            "outreach.html",
            internship=internship,
            draft=draft,
            resume_path=resume_path,
            mail_configured=is_mail_configured(flask_app.config),
            mail_username=flask_app.config.get("MAIL_USERNAME", ""),
        )

    @flask_app.route("/settings")
    def settings_page() -> str:
        """Settings page for target criteria, resume path, and Gmail connection check."""
        settings = get_settings(db_path=g.db_path)
        keywords = _parse_json_list(
            settings.get("target_keywords"),
            flask_app.config["TARGET_KEYWORDS"],
        )
        locations = _parse_json_list(
            settings.get("target_locations"),
            flask_app.config["TARGET_LOCATIONS"],
        )
        return render_template(
            "settings.html",
            settings={
                "target_keywords": ", ".join(keywords),
                "target_locations": ", ".join(locations),
                "duration_min_months": settings.get("duration_min_months", "1"),
                "duration_max_months": settings.get("duration_max_months", "3"),
                "sender_name": settings.get("sender_name", ""),
                "resume_path": settings.get("resume_path", ""),
            },
            mail_configured=is_mail_configured(flask_app.config),
            mail_server=flask_app.config.get("MAIL_SERVER", "smtp.gmail.com"),
            mail_port=flask_app.config.get("MAIL_PORT", 587),
            mail_username=flask_app.config.get("MAIL_USERNAME", ""),
        )

    @flask_app.route("/api/internships", methods=["GET"])
    def api_internships():
        """JSON endpoint returning filtered internships and summary counters."""
        filters = _extract_filters()
        internships = _enrich_for_api(get_internships(filters=filters, db_path=g.db_path))
        stats = get_dashboard_stats(db_path=g.db_path)
        return jsonify(
            {
                "stats": stats,
                "count": len(internships),
                "total": stats["total_found"],
                "internships": internships,
            }
        )

    @flask_app.route("/api/internships/<int:internship_id>/status", methods=["POST", "PATCH"])
    def api_update_status(internship_id: int):
        """Persist a status change in SQLite and return refreshed counters."""
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"ok": False, "error": "Expected JSON body with 'status'."}), 400

        new_status = str(payload.get("status", "")).strip()
        if new_status not in VALID_STATUSES:
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": f"Invalid status '{new_status}'. Allowed: {', '.join(VALID_STATUSES)}.",
                    }
                ),
                400,
            )

        updated = update_internship_status(internship_id, new_status, db_path=g.db_path)
        if not updated:
            return jsonify({"ok": False, "error": "Internship not found."}), 404

        stats = get_dashboard_stats(db_path=g.db_path)
        return jsonify(
            {
                "ok": True,
                "id": internship_id,
                "status": new_status,
                "stats": stats,
            }
        )

    @flask_app.route("/api/outreach/<int:internship_id>/draft", methods=["POST"])
    def api_save_draft(internship_id: int):
        """Save an edited email draft to SQLite and mark status as Drafted."""
        internship = get_internship_by_id(internship_id, db_path=g.db_path)
        if internship is None:
            return jsonify({"ok": False, "error": "Internship not found."}), 404

        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"ok": False, "error": "Expected JSON body."}), 400

        recipient = str(payload.get("recipient", "")).strip()
        subject = str(payload.get("subject", "")).strip()
        body = str(payload.get("body", ""))
        next_status = "Drafted" if internship["status"] in ("New", "Saved") else None

        save_internship_draft(
            internship_id,
            contact_email=recipient,
            email_subject=subject,
            email_body=body,
            mark_status=next_status,
            db_path=g.db_path,
        )
        updated = get_internship_by_id(internship_id, db_path=g.db_path)
        return jsonify(
            {
                "ok": True,
                "status": updated["status"] if updated else "Drafted",
                "message": "Draft saved to SQLite.",
            }
        )

    @flask_app.route("/api/outreach/<int:internship_id>/regenerate", methods=["POST"])
    def api_regenerate_draft(internship_id: int):
        """Regenerate a tailored draft from internship details and sender name."""
        internship = get_internship_by_id(internship_id, db_path=g.db_path)
        if internship is None:
            return jsonify({"ok": False, "error": "Internship not found."}), 404
        settings = get_settings(db_path=g.db_path)
        sender_name = settings.get("sender_name", "").strip() or "Your Name"
        draft = build_email_draft(internship, sender_name=sender_name)
        return jsonify({"ok": True, "draft": draft})

    @flask_app.route("/api/outreach/<int:internship_id>/send", methods=["POST"])
    def api_send_email(internship_id: int):
        """Send an email via Gmail SMTP only after explicit manual confirmation."""
        internship = get_internship_by_id(internship_id, db_path=g.db_path)
        if internship is None:
            return jsonify({"ok": False, "error": "Internship not found."}), 404

        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"ok": False, "error": "Expected JSON body."}), 400

        confirmed = payload.get("confirmed") is True
        recipient = str(payload.get("recipient", "")).strip()
        subject = str(payload.get("subject", "")).strip()
        body = str(payload.get("body", ""))
        attach_resume = bool(payload.get("attach_resume", False))

        attachment_path = None
        if attach_resume:
            settings = get_settings(db_path=g.db_path)
            attachment_path = settings.get("resume_path", "").strip() or None

        result = send_application_email(
            recipient=recipient,
            subject=subject,
            body=body,
            mail=mail,
            app_config=flask_app.config,
            attachment_path=attachment_path,
            confirmed=confirmed,
        )

        if result["ok"]:
            save_internship_draft(
                internship_id,
                contact_email=recipient,
                email_subject=subject,
                email_body=body,
                mark_status="Applied",
                db_path=g.db_path,
            )
            log_agent_run(
                agent_name="outreach",
                source_name=internship["company"],
                fetched_count=1,
                inserted_count=1,
                deduplicated_count=0,
                status="success",
                message=f"Sent email to {recipient} ({subject[:80]})",
                db_path=g.db_path,
            )
            return jsonify({**result, "new_status": "Applied"})

        status_code = 400 if result["status"] in ("confirmation_required", "invalid_input", "attachment_error") else 502
        if result["status"] == "not_configured":
            status_code = 400
        return jsonify(result), status_code

    @flask_app.route("/api/scout/run", methods=["POST"])
    def api_run_scout():
        """Run Scout -> Normalize -> Matcher -> Dedup -> SQLite pipeline."""
        result = run_scout(db_path=g.db_path)
        stats = get_dashboard_stats(db_path=g.db_path)
        is_ok = result.get("status") in ("success", "partial")
        return jsonify(
            {
                "ok": is_ok,
                "status": result.get("status", "unknown"),
                "message": result.get("message", "Scout agent finished."),
                "fetched": result.get("fetched", 0),
                "inserted": result.get("inserted", 0),
                "deduplicated": result.get("deduplicated", 0),
                "errors": result.get("errors", []),
                "stats": stats,
            }
        )

    @flask_app.route("/api/matcher/rescore", methods=["POST"])
    def api_rescore():
        """Re-score every listing in SQLite using the Matcher agent."""
        result = rescore_all(db_path=g.db_path)
        stats = get_dashboard_stats(db_path=g.db_path)
        return jsonify({**result, "stats": stats})

    @flask_app.route("/api/sources", methods=["GET", "POST"])
    def api_sources():
        """List or add discovery sources."""
        if request.method == "GET":
            return jsonify({"sources": get_sources(db_path=g.db_path)})

        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"ok": False, "error": "Expected JSON body."}), 400

        name = str(payload.get("name", "")).strip()
        source_type = str(payload.get("source_type", "")).strip()
        url = str(payload.get("url", "")).strip()
        is_active = bool(payload.get("is_active", True))

        if not name or not url:
            return jsonify({"ok": False, "error": "Name and URL are required."}), 400
        if source_type not in ("rss", "webpage", "search_api"):
            return jsonify({"ok": False, "error": "source_type must be rss, webpage, or search_api."}), 400
        if not is_safe_url(url):
            return jsonify({"ok": False, "error": "Please enter a valid public http:// or https:// URL."}), 400

        try:
            source_id = add_source(name, source_type, url, is_active=is_active, db_path=g.db_path)
        except sqlite3.IntegrityError:
            return jsonify({"ok": False, "error": "A source with that URL already exists."}), 409
        except ValueError as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400

        return jsonify({"ok": True, "id": source_id, "sources": get_sources(db_path=g.db_path)}), 201

    @flask_app.route("/api/sources/<int:source_id>/toggle", methods=["POST"])
    def api_toggle_source(source_id: int):
        """Enable or disable a discovery source."""
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or "is_active" not in payload:
            return jsonify({"ok": False, "error": "Expected JSON body with 'is_active'."}), 400
        is_active = bool(payload["is_active"])
        updated = toggle_source(source_id, is_active=is_active, db_path=g.db_path)
        if not updated:
            return jsonify({"ok": False, "error": "Source not found."}), 404
        return jsonify({"ok": True, "id": source_id, "is_active": is_active})

    @flask_app.route("/api/sources/<int:source_id>", methods=["DELETE"])
    def api_delete_source(source_id: int):
        """Delete a configured discovery source."""
        deleted = delete_source(source_id, db_path=g.db_path)
        if not deleted:
            return jsonify({"ok": False, "error": "Source not found."}), 404
        return jsonify({"ok": True, "id": source_id})

    @flask_app.route("/api/settings", methods=["POST"])
    def api_save_settings():
        """Validate and save user target criteria and resume path."""
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"ok": False, "error": "Expected JSON body."}), 400

        raw_keywords = str(payload.get("target_keywords", ""))
        raw_locations = str(payload.get("target_locations", ""))
        keywords = [k.strip() for k in raw_keywords.split(",") if k.strip()]
        locations = [l.strip() for l in raw_locations.split(",") if l.strip()]
        if not keywords:
            return jsonify({"ok": False, "error": "Provide at least one target keyword."}), 400
        if not locations:
            return jsonify({"ok": False, "error": "Provide at least one target location."}), 400

        try:
            min_mo = max(1, min(12, int(payload.get("duration_min_months", 1))))
            max_mo = max(min_mo, min(24, int(payload.get("duration_max_months", 3))))
        except (ValueError, TypeError):
            return jsonify({"ok": False, "error": "Duration values must be whole numbers."}), 400

        save_settings(
            {
                "target_keywords": json.dumps(keywords),
                "target_locations": json.dumps(locations),
                "duration_min_months": str(min_mo),
                "duration_max_months": str(max_mo),
                "sender_name": str(payload.get("sender_name", "")).strip(),
                "resume_path": str(payload.get("resume_path", "")).strip(),
            },
            db_path=g.db_path,
        )
        return jsonify({"ok": True, "message": "Settings saved. Use Re-score on /sources to refresh match scores."})

    @flask_app.route("/api/settings/test-mail", methods=["POST"])
    def api_test_mail():
        """Test Gmail SMTP login using .env credentials without sending mail."""
        result = test_smtp_connection(flask_app.config)
        return jsonify(result), (200 if result["ok"] else 400)

    @flask_app.route("/api/health", methods=["GET"])
    def api_health():
        """Lightweight health check confirming Flask + SQLite connectivity."""
        stats = get_dashboard_stats(db_path=db_path)
        return jsonify(
            {
                "status": "ok",
                "database": "connected",
                "internships": stats["total_found"],
                "active_sources": stats["active_sources"],
                "mail_configured": is_mail_configured(flask_app.config),
            }
        )

    return flask_app


app = create_app()

if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(__import__("os").environ.get("PORT", "5000")),
        debug=app.config["DEBUG"],
    )
