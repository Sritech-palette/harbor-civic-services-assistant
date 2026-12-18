import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
KB_PATH = BASE_DIR / "kb" / "services.json"
STATIC_DIR = BASE_DIR / "static"
CURSOR_WORKSPACE = BASE_DIR / "runtime" / "cursor_workspace"

_PLACEHOLDER_KEYS = {"", "your_api_key_here", "changeme", "your_cursor_key_here"}


def _clean_key(value: str | None) -> str:
    key = (value or "").strip()
    if key.lower() in _PLACEHOLDER_KEYS:
        return ""
    return key


LLM_API_KEY = _clean_key(
    os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY") or os.getenv("GROQ_API_KEY")
)
CURSOR_API_KEY = _clean_key(os.getenv("CURSOR_API_KEY"))

_default_base_url = "https://api.openai.com/v1"
if (
    not os.getenv("LLM_BASE_URL")
    and os.getenv("GROQ_API_KEY")
    and not os.getenv("OPENAI_API_KEY")
    and not os.getenv("LLM_API_KEY")
):
    _default_base_url = "https://api.groq.com/openai/v1"

LLM_BASE_URL = os.getenv("LLM_BASE_URL", _default_base_url).strip()
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4o-mini").strip()
CURSOR_MODEL = os.getenv("CURSOR_MODEL", "composer-2.5").strip()
LLM_TIMEOUT_SECONDS = float(os.getenv("LLM_TIMEOUT_SECONDS", "45"))


def active_provider() -> str:
    if LLM_API_KEY:
        return "openai_compatible"
    if CURSOR_API_KEY:
        return "cursor"
    return "none"


def active_model() -> str:
    provider = active_provider()
    if provider == "openai_compatible":
        return LLM_MODEL
    if provider == "cursor":
        return CURSOR_MODEL
    return ""
