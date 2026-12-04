"""
Configuration: reads API keys and paths from environment variables.
Owner: Zina Assali (D)

Contract:
    get(name) -> str | None      read a key from the environment (.env loaded via python-dotenv)
    has(name) -> bool            True if the key is set (use this to show "key missing" messages
                                 without ever touching the value)
    ROOT, DATA_DIR, OUTPUT_DIR, CACHE_DIR, EVAL_DIR   pathlib.Path constants
    CITY, MAIN_PROVIDER, MAIN_MODEL                    project-wide constants

Keys: SOCRATA_APP_TOKEN, GROQ_API_KEY, GEMINI_API_KEY, OPENROUTER_API_KEY, SERPAPI_KEY.
Never print or display key values.
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
OUTPUT_DIR = ROOT / "output"
CACHE_DIR = ROOT / "cache"
EVAL_DIR = ROOT / "eval"

CITY = "San Francisco"
MAIN_PROVIDER = "groq"
MAIN_MODEL = "openai/gpt-oss-120b"

KEY_NAMES = ("SOCRATA_APP_TOKEN", "GROQ_API_KEY", "GEMINI_API_KEY",
             "OPENROUTER_API_KEY", "SERPAPI_KEY")

# Load .env from the repo root if python-dotenv is installed. Values already set in the real
# environment win (override=False), so a key exported in the shell is never replaced.
try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", override=False)
except ImportError:  # dotenv is optional; plain environment variables still work
    pass


def get(name: str):
    """Return the value of an environment variable, or None if it is unset or empty."""
    value = os.environ.get(name, "").strip()
    return value or None


def has(name: str) -> bool:
    """True if the variable is set. Safe to show on screen (never reveals the value)."""
    return get(name) is not None


def secret_values():
    """All key values currently set. Used by common.cache to keep keys out of saved files."""
    return [v for v in (get(k) for k in KEY_NAMES) if v]
