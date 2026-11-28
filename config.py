"""Call Pickle settings.

Keys and webhook URLs are left empty on purpose. Fill them in `.env` (recommended,
git-ignored), directly in this file, or as environment variables. A value set in
this file wins over `.env` / the environment.
"""

import os
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent / ".env")
except ImportError:  # python-dotenv is optional
    pass

ROOT = Path(__file__).resolve().parent

# --- Keys (keep empty in git) ----------------------------------------------
VAPI_API_KEY = ""

# --- Make.com webhook URLs: one per scenario (see docs/make-scenarios.md) -----
MAKE_MENU_WEBHOOK_URL = ""
MAKE_ORDER_WEBHOOK_URL = ""
MAKE_STATUS_WEBHOOK_URL = ""
MAKE_CALL_LOG_WEBHOOK_URL = ""

# Optional: a staff phone number in E.164 format (e.g. +15551234567).
# When set, the AI can transfer callers with complaints or special requests.
TRANSFER_NUMBER = ""

# --- Restaurant data ---------------------------------------------------------
RESTAURANT_FILE = ROOT / "menu" / "restaurant.json"
MENU_FILE = ROOT / "menu" / "menu.csv"
PROMPT_FILE = ROOT / "assistant" / "system_prompt.md"

# --- Voice assistant (Vapi) ------------------------------------------------
ASSISTANT_NAME = "Call Pickle"
LLM_PROVIDER = "openai"          # the model Vapi uses during the call
LLM_MODEL = "gpt-4o-mini"
VOICE_PROVIDER = "vapi"
VOICE_ID = "Elliot"
TRANSCRIBER_PROVIDER = "deepgram"
TRANSCRIBER_MODEL = "nova-2"
LANGUAGE = "en"

# --- Dev server (local stand-in for the Make scenarios) ----------------------
DATA_DIR = ROOT / "data"


def setting(name: str) -> str:
    """Return a key/URL from this file, falling back to the environment / .env."""
    value = globals().get(name, "")
    return str(value) if value else os.getenv(name, "")
