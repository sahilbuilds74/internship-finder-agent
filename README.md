# Internship Finder Agent Website

A local, low-budget full-stack internship discovery, scoring, tracking, and outreach command center built with **Python, Flask, SQLite, and Gmail SMTP (`Flask-Mail`)**.

Target focus: **Paid 1–3 Month Internships** (`AI/ML`, `Computer Vision`, `OpenCV`, `Python`, `Flask`) in **Pune / Remote**.

---

## Features

- **Command Center (`/`):**
  - `Run Scout Agent Now` button with live loading state & last-run timestamp
  - Summary counters (`Total Found`, `High Match 80%+`, `Saved`, `Applied`)
  - Live SQLite filters: search bar, Location (`All` / `Pune` / `Remote`), Duration (`Any` / `1–3 Months`), Compensation (`All` / `Paid Only`), Stack Keywords, Status, and Minimum Match Score
  - Cards with match score badge, stipend/duration/location chips, skill tags, **Save / Status Dropdown**, **Draft Email**, and **Open Link**
- **Application Tracker (`/tracker`):**
  - Status pill counts and table view of `Saved`, `Drafted`, `Applied`, `Interview`, and `Rejected` internships with inline status updates
- **Sources & Agent Logs (`/sources`):**
  - Add, enable, pause, or delete free discovery sources (`rss`, `search_api`, `webpage`)
  - Pre-seeded free public APIs (paused by default): Remotive Python Remote API & Arbeitnow Public Job Board API
  - Full run history (`fetched`, `new`, `duplicates`, `status`, details) and **Re-score All Listings** button
- **Email Studio (`/outreach/<id>`):**
  - Side-by-side internship summary + editable draft (`Recipient`, `Subject`, `Body`)
  - **Regenerate Draft**, **Save Draft**, optional resume attachment, and **Send via Gmail** (strictly requires manual confirmation — never auto-sends)
- **Settings (`/settings`):**
  - Manage target keywords, locations, min/max duration, sender name, and resume attachment path
  - View safe Gmail SMTP status (password is never displayed) and run **Test Gmail Connection**

---

## Project Structure

```text
internship-finder/
├── app.py              # Flask routes & APIs
├── config.py           # Loads .env settings & default criteria
├── models.py           # SQLite schema, helpers & idempotent seed data
├── requirements.txt    # flask, requests, beautifulsoup4, flask-mail, python-dotenv
├── .env.example        # Safe template for local secrets
├── .env                # Local config (gitignored — never commit!)
├── .gitignore
├── agents/
│   ├── __init__.py
│   ├── scout.py        # Fetches, normalizes, deduplicates & logs listings
│   ├── matcher.py      # Scores listings (0–100%) against criteria
│   └── outreach.py     # Builds tailored drafts & sends via Gmail SMTP
├── templates/
│   ├── base.html
│   ├── index.html
│   ├── tracker.html
│   ├── sources.html
│   ├── outreach.html
│   └── settings.html
└── static/
    ├── style.css
    └── app.js
```

---

## Run Locally

```powershell
# Activate virtual environment (optional if calling venv\Scripts\python.exe directly)
.\venv\Scripts\Activate.ps1

# Start the Flask app
.\venv\Scripts\python.exe app.py
```

Open **`http://127.0.0.1:5000`** in your browser.

For a Windows production-style local server:

```powershell
.\venv\Scripts\python.exe -m waitress --host 127.0.0.1 --port 5000 app:app
```

---

## Deploy with Render

The project includes `render.yaml` and a Gunicorn production start command.

1. Create a GitHub repository and push this project.
2. In Render, select **New > Blueprint** and connect the GitHub repository.
3. Render will create `internship-finder-agent` from `render.yaml`.
4. Open the generated `https://...onrender.com` link and share it.

Optional environment variables:

- `FLASK_SECRET_KEY`: generated automatically by the Render blueprint.
- `MAIL_USERNAME`, `MAIL_PASSWORD`, `MAIL_DEFAULT_SENDER`: Gmail SMTP credentials.
- `DATABASE_PATH`: use `internships.db` for the demo deployment.

SQLite data on ephemeral hosting can reset after a service restart or redeploy. Use a persistent disk or migrate to PostgreSQL for permanent application/tracker data.

---

## Enable Gmail SMTP Sending (Optional, ~3 Minutes)

1. Enable **2-Step Verification** on your Google Account.
2. Create a 16-character **App Password** for Mail.
3. Open `.env` (already gitignored) and set:
   ```env
   MAIL_USERNAME=yourname@gmail.com
   MAIL_PASSWORD=your16charapppassword
   MAIL_DEFAULT_SENDER=yourname@gmail.com
   ```
4. Restart Flask, go to **`/settings`**, click **Test Gmail Connection**, and send your first test draft to your own inbox from **`/outreach/1`**.

---

## Security Notes

- `.env` and `*.db` files are ignored by `.gitignore`.
- `agents/outreach.py` enforces manual confirmation (`confirmed=True`), validates emails, blocks CRLF header injection, and caps resume attachments at `10 MB`.
- `agents/scout.py` blocks non-public/local URLs (`file://`, `localhost`, private IPs), enforces a `10s` timeout, and caps responses at `2 MB`.
- Client-side card rendering escapes HTML (`escapeHtml()`) and allows only `http:` / `https:` links (`safeUrl()`).
