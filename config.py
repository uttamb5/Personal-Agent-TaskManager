"""Central configuration for Uttam's Personal Agent.

All secrets and environment-specific settings are read from environment
variables (loaded from .env when running locally).
"""

from pathlib import Path
import os

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
LOG_DIR = DATA_DIR / "logs"

load_dotenv(BASE_DIR / ".env")

# --- Files inside data/ (mounted into Docker) ---
GOOGLE_CREDENTIALS_FILE = Path(
    os.getenv("GOOGLE_CREDENTIALS_FILE", str(DATA_DIR / "credentials.json"))
)
GOOGLE_TOKEN_FILE = Path(
    os.getenv("GOOGLE_TOKEN_FILE", str(DATA_DIR / "token.json"))
)
TOOL_LOG_FILE = LOG_DIR / "tool_calls.jsonl"

# --- LLM ---
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-3-5-haiku-latest").strip()
MAX_TOKENS = int(os.getenv("MAX_TOKENS", "1024"))
MAX_TOOL_ITERATIONS = int(os.getenv("MAX_TOOL_ITERATIONS", "10"))

# --- Google OAuth scopes (least privilege) ---
GOOGLE_SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/calendar.readonly",
    "https://www.googleapis.com/auth/documents.readonly",
    "https://www.googleapis.com/auth/drive.readonly",
    "https://www.googleapis.com/auth/spreadsheets",
]

# --- Tasks Google Sheet schema ---
GOOGLE_TASKS_SHEET_ID = os.getenv("GOOGLE_TASKS_SHEET_ID", "").strip()
GOOGLE_TASKS_SHEET_NAME = os.getenv("GOOGLE_TASKS_SHEET_NAME", "Tasks").strip()
TASK_SHEET_COLUMNS = [
    "Task ID",
    "Task",
    "Source",
    "Due date",
    "Status",
    "Notes",
    "Last updated",
]
ALLOWED_TASK_STATUSES = [
    "Not started",
    "In progress",
    "Done",
    "Blocked",
]

# --- Telegram ---
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
_tg_user = os.getenv("TELEGRAM_ALLOWED_USER_ID", "").strip()
TELEGRAM_ALLOWED_USER_ID = int(_tg_user) if _tg_user.isdigit() else None

# --- Slack ---
SLACK_BOT_TOKEN = os.getenv("SLACK_BOT_TOKEN", "").strip()
SLACK_APP_TOKEN = os.getenv("SLACK_APP_TOKEN", "").strip()
SLACK_ALLOWED_USER_ID = os.getenv("SLACK_ALLOWED_USER_ID", "").strip()
SLACK_ALLOWED_CHANNEL_IDS = [
    cid.strip()
    for cid in os.getenv("SLACK_ALLOWED_CHANNEL_IDS", "").split(",")
    if cid.strip()
]

# --- Runtime environment ---
RUNNING_IN_DOCKER = os.getenv("RUNNING_IN_DOCKER", "").lower() in {"1", "true", "yes"}
