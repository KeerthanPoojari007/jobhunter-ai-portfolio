"""Application configuration and presentation constants."""
import os
from pathlib import Path

APP_NAME = "JobHunter AI"
PAGE_ICON = "✳"
ROOT_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("JOBHUNTER_DATA_DIR", ROOT_DIR / "data")).expanduser()
DB_PATH = Path(os.environ.get("JOBHUNTER_DB_PATH", DATA_DIR / "jobhunter.db")).expanduser()
RESUME_DIR = Path(os.environ.get("JOBHUNTER_RESUME_DIR", ROOT_DIR / "resumes")).expanduser()
PUBLIC_DEMO_MODE = os.environ.get("JOBHUNTER_PUBLIC_DEMO", "").strip().casefold() in {"1", "true", "yes", "on"}
MAX_RESUME_UPLOAD_BYTES = 15 * 1024 * 1024
NAV_ITEMS = [
    ("Dashboard", "⌂"), ("Find Jobs", "⌕"), ("Matched Jobs", "✧"),
    ("Saved Jobs", "♡"), ("Application Tracker", "▤"),
    ("Resume Profile", "◉"), ("JD Analyzer", "▧"), ("Settings", "⚙"), ("About", "ⓘ"),
]
APPLICATION_STATUSES = ["Interested", "Applied", "Interviewing", "Offer", "Rejected", "Withdrawn"]


def setup_page() -> None:
    import streamlit as st
    st.set_page_config(page_title=APP_NAME, page_icon=PAGE_ICON, layout="wide", initial_sidebar_state="expanded")
LINKEDIN_ALERTS_FEED_URL = os.environ.get("LINKEDIN_ALERTS_FEED_URL", "").strip()
