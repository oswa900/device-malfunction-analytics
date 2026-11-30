"""Paths, API limits, and the API key."""

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
OUTPUT_DIR = PROJECT_ROOT / "output"
SQL_DIR = PROJECT_ROOT / "sql"
WEB_FILE = PROJECT_ROOT / "web" / "public" / "data" / "dashboard.json"

API_HOST = "api.fda.gov"
API_PATH = "/device/event.json"
API_URL = f"https://{API_HOST}{API_PATH}"
PAGE_SIZE = 1000  # documented maximum for each request

# The documented limit is 240 requests per minute. We use at most half of it.
SECONDS_BETWEEN_REQUESTS = 0.5
# The documented limit is 120,000 requests per day with a key. This lower limit
# for each run prevents an accidental large download.
DEFAULT_MAX_REQUESTS = 2000


class AppError(Exception):
    """An expected problem with a clear message for the user."""


def load_api_key() -> str:
    """Read the key from an environment variable or .env. Never print it."""
    load_dotenv(PROJECT_ROOT / ".env")
    key = os.getenv("OPENFDA_API_KEY", "").strip()
    if not key:
        raise AppError(
            "OPENFDA_API_KEY is missing. Copy .env.example to .env and add your free key."
        )
    return key
