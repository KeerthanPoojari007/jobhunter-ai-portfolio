# JobHunter AI
**Live demo:** [Open JobHunter AI](https://keerthanpoojari007-jobhunter-ai-portfolio-app-hr919s.streamlit.app)

> **Public read-only demo:** Uses a fictional sample profile. Live search results stay in your session. Profile edits, resume uploads, saved jobs, and application tracking are disabled.

A local-first job search workspace built with Python, Streamlit, SQLite, Pandas, and OpenPyXL. It combines permitted public job feeds and employer career-board listings with India/Bengaluru eligibility filters, local resume matching, saved jobs, application tracking, and Excel export.

> **Demo data:** The included sample roles are fictional and are explicitly marked as demo records. They are not live vacancies. No applications are submitted automatically.

## Requirements

- Windows 10 or 11
- Python 3.10 or newer installed from [python.org](https://www.python.org/downloads/windows/) with **Add python.exe to PATH** enabled
- PowerShell


## Install and run (PowerShell)

Open PowerShell in the project folder, then run:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m streamlit run app.py --server.address 127.0.0.1 --server.port 8504
```

If PowerShell blocks virtual-environment activation, run the environment's executable directly instead:

```powershell
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Open the app at http://127.0.0.1:8503 in your browser. Stop the app with **Ctrl+C**.

## Project layout

```text
app.py                 Streamlit entry point and navigation
config.py              App settings and shared constants
database.py            SQLite schema, demo seed, and data access
pages/views.py          Dashboard and feature pages
sources/                Permitted-source adapter contracts
matching/scoring.py     Local, explainable match scoring
exports/excel.py        Formatted .xlsx export
resume_parsing/         Offline PDF text extraction and conservative field parsing
tests/                  Synthetic-PDF parser and database tests
data/                   Created at runtime; local database is gitignored
```

## Features

- Eight destinations: Dashboard, Find Jobs, Matched Jobs, Saved Jobs, Application Tracker, Resume Profile, Settings, and About.
- Search by title, company, description, or skill, with location, work-mode, and employment-type filters.
- Save or unsave a record, track its status, and export job lists or the tracker to Excel.
- Match scores use available skill, role, experience, and location evidence. Each component is shown separately when scored; missing information is left unscored. This is a local heuristic, not a hiring prediction.
- Resume profile fields are stored in the local SQLite database. Resume notes are optional plain text.
- The Resume Profile page accepts PDF and DOCX files up to 15 MB. Files are saved under `resumes/`, and each save gets a unique filename so an earlier resume is preserved. Upload metadata is recorded in SQLite.
- Saved PDFs can be parsed locally with PyMuPDF, and DOCX files with Python's built-in ZIP/XML support. Extracted text is classified with deterministic rules, then shown in an editable review before anything is stored in the profile. Existing manual name, email, skills, and target roles are preserved by default; replacing them requires an explicit checkbox. OCR for scanned PDFs and automatic AI interpretation are not included.
- Confirmed structured resume details and field-source metadata are stored in additive SQLite tables/columns. Parsing and review stay on this computer and do not call external AI services.

## Data sources and safety

The app fetches from Youth4work, Jobicy, Remote OK, YubHub, the free Himalayas remote-jobs API, and configured employer career boards, handling source failures independently. Himalayas results are queried with an India country restriction, exclude worldwide-only listings, retain visible source attribution and Himalayas application links, and treat its update timestamp as an update rather than a posting date. It keeps employer-provided posting dates and does not treat import time as the posting date. Onsite and hybrid roles are limited to Bengaluru/Bangalore; remote roles must explicitly establish India eligibility. LinkedIn, Naukri, Indeed, Glassdoor, and Google Jobs are external search links only: the app does not scrape or sign in to them. Follow each source's terms. Never commit credentials.

Application tracking is manual. The app does not apply to jobs, send messages, or automate external sites.

## Isolated demo mode

Create the read-only public demo database containing four fictional jobs and one fictional candidate profile:

```powershell
if (-not (Test-Path .\demo_data\jobhunter_public_demo.db)) { python create_demo_database.py }
$env:JOBHUNTER_PUBLIC_DEMO = "1"
$env:JOBHUNTER_DATA_DIR = Join-Path (Get-Location) "demo_data"
$env:JOBHUNTER_DB_PATH = Join-Path (Get-Location) "demo_data\jobhunter_public_demo.db"
$env:JOBHUNTER_RESUME_DIR = Join-Path (Get-Location) "demo_data\resumes"
python -m streamlit run app.py --server.address 127.0.0.1 --server.port 8504
```

The public-demo switch opens the validated fictional database in immutable read-only mode. Search and matching work over the fictional samples and on-demand public-feed results. Match cards identify the fictional profile explicitly. Raw public-feed responses are cached in server memory for five minutes. Eligible results are displayed in the visitor’s Streamlit session and never written to SQLite; visitor or profile data is not cached. Profile edits, resume uploads, saved jobs, and application tracking are disabled. The database contains one fictional sample profile and has no real resume, saved jobs, applications, settings, or uploaded files. The dedicated public-demo database is safe to include in the portfolio repository; other generated databases and personal data remain excluded. The normal local app continues to use `data/jobhunter.db` and `resumes/` when `JOBHUNTER_PUBLIC_DEMO` is unset.

## Local data

The database is created at `data/jobhunter.db` on first launch. It contains job records, saved-job state, applications, profile details, settings, and resume upload metadata. Resume files are stored under `resumes/`. Personal local data folders are excluded from Git. The dedicated fictional public-demo database is the only database permitted in the portfolio repository.
