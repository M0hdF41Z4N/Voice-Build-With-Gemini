"""Environment → constants. Fails fast when a required variable is missing."""
import os

from dotenv import load_dotenv

load_dotenv()


def _required(name: str) -> str:
    value = os.environ.get(name, "")
    if not value:
        raise RuntimeError(f"Missing required env var {name} (see .env.example)")
    return value


BRAIN = os.environ.get("BRAIN", "stub")
ACCESS_CODE = _required("ACCESS_CODE")
DATABASE_URL = _required("DATABASE_URL")

FINERACT_URL = _required("FINERACT_URL")
FINERACT_USER = _required("FINERACT_USER")
FINERACT_PASSWORD = _required("FINERACT_PASSWORD")
FINERACT_ADMIN_PASSWORD = _required("FINERACT_ADMIN_PASSWORD")
FINERACT_TENANT = os.environ.get("FINERACT_TENANT", "default")

MAX_SESSIONS = int(os.environ.get("MAX_SESSIONS", "5"))
MAX_SESSION_MIN = int(os.environ.get("MAX_SESSION_MIN", "10"))

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
_VERTEX = BRAIN == "gemini" and not GEMINI_API_KEY  # no key: Vertex AI, billed to Google Cloud (credits apply)
GOOGLE_CLOUD_PROJECT = _required("GOOGLE_CLOUD_PROJECT") if _VERTEX else os.environ.get("GOOGLE_CLOUD_PROJECT", "")
GOOGLE_CLOUD_LOCATION = _required("GOOGLE_CLOUD_LOCATION") if _VERTEX else os.environ.get("GOOGLE_CLOUD_LOCATION", "")
GEMINI_LIVE_MODEL = _required("GEMINI_LIVE_MODEL") if BRAIN == "gemini" else os.environ.get("GEMINI_LIVE_MODEL", "")
# USD per 1M tokens
PRICE_IN_TEXT = float(os.environ.get("PRICE_IN_TEXT") or 0)
PRICE_IN_AUDIO = float(os.environ.get("PRICE_IN_AUDIO") or 0)
PRICE_OUT_TEXT = float(os.environ.get("PRICE_OUT_TEXT") or 0)
PRICE_OUT_AUDIO = float(os.environ.get("PRICE_OUT_AUDIO") or 0)
