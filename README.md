# Internship Finder

A Flask dashboard for finding internships, comparing matches and tracking applications. It gathers listings from public sources and provides an optional email drafting workflow.

## Features

- Live listing discovery through configurable sources
- Filters for location, skills, duration, pay and application status
- Match scores and skill tags
- Application tracker and saved listings
- Editable outreach drafts and optional Gmail integration
- Browser dashboard with automatic source refresh

## Demo

[Download the dashboard walkthrough (MP4)](https://raw.githubusercontent.com/sahilbuilds74/internship-finder-agent/main/docs/demo.mp4)

### Command Center

![Internship dashboard and filters](docs/screenshots/dashboard.png)

### Listing cards

![Internship listing cards and match scores](docs/screenshots/listing-cards.png)

### Application Tracker

![Application tracker](docs/screenshots/application-tracker.png)

### Sources and activity

![Configured discovery sources](docs/screenshots/sources.png)

![Scout run history](docs/screenshots/run-history.png)

### Settings

![Matching preferences and optional mail settings](docs/screenshots/settings.png)
## Technology

Python, Flask, SQLite, HTML, CSS and JavaScript. Waitress is used for local production-style serving and Gunicorn for the optional hosted configuration.

## Run locally

Python 3.10 or newer is required.

```sh
python -m venv .venv
```

Activate the environment, then install dependencies and start the app.

```sh
python -m pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000. Select **Run Scout Agent Now** to refresh listings manually. Source availability depends on the external providers.

## Project layout

- `app.py` contains the Flask routes and API endpoints.
- `models.py` manages SQLite data and initial settings.
- `agents/` contains discovery, matching and outreach logic.
- `templates/` and `static/` contain the dashboard interface.
- `config.py` loads environment settings.

## Configuration

Copy `.env.example` to `.env` for local configuration. Gmail is optional and requires your own mail settings. Local databases and environment files are excluded from Git.

## Hosting

The local address only works on the machine running Flask. A temporary tunnel can provide a shareable link while the machine and server are running. For independent hosting, see [DEPLOYMENT.md](DEPLOYMENT.md) for the optional Render configuration and its paid hosting requirements.
