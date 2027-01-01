"""Central settings, read from .env."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
# On Render the same .env can be added once as a Secret File (Environment > Secret Files);
# Render places it at /etc/secrets/.env. Values set as normal variables still win.
load_dotenv("/etc/secrets/.env")


def _bool(name, default):
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


def _first(*names, default=""):
    """First non-empty value among several variable names (supports the older .env names too)."""
    for n in names:
        v = os.getenv(n)
        if v is not None and v.strip() != "":
            return v.strip()
    return default


TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "")
TWILIO_WHATSAPP_FROM = os.getenv("TWILIO_WHATSAPP_FROM", "whatsapp:+14155238886")
# Public address of this app (your tunnel address), no trailing slash
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")
# 1 = reject webhook calls that aren't signed by Twilio (needs PUBLIC_BASE_URL to match the tunnel)
TWILIO_VALIDATE = _bool("TWILIO_VALIDATE", False)

# AI providers (free tiers). Wafir tries them in AI_ORDER and fails over automatically.
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODELS = [m.strip() for m in os.getenv("GROQ_MODELS", "openai/gpt-oss-120b,openai/gpt-oss-20b").split(",")
               if m.strip()]
GROQ_WHISPER_MODEL = os.getenv("GROQ_WHISPER_MODEL", "whisper-large-v3")
NVIDIA_API_KEY = os.getenv("NVIDIA_API_KEY", "").strip()
NVIDIA_MODEL = os.getenv("NVIDIA_MODEL", "meta/llama-3.3-70b-instruct")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-flash-latest").strip()
AI_ORDER = [x.strip().lower() for x in os.getenv("AI_ORDER", "groq,nvidia,gemini").split(",") if x.strip()]
# Optional: any other OpenAI-compatible endpoint, tried last
LLM_API_KEY = os.getenv("LLM_API_KEY", "").strip()
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "").strip()
LLM_MODEL = os.getenv("LLM_MODEL", "").strip()

WHISPER_MODEL = os.getenv("WHISPER_MODEL", "small")

STORES = [s.strip() for s in os.getenv(
    "STORES", "carrefour,lulu,noon,amazon,talabat,careem").split(",") if s.strip()]
# Optional: your delivery location, for sites with a "locate me" button
DELIVERY_LAT = float(os.getenv("DELIVERY_LAT", "0") or 0) or None
DELIVERY_LNG = float(os.getenv("DELIVERY_LNG", "0") or 0) or None
HEADLESS = _first("BROWSER_HEADLESS", "HEADLESS", default="1").lower() in ("1", "true", "yes", "on")
BROWSER_CHANNEL = os.getenv("BROWSER_CHANNEL", "").strip() or None
SCRAPE_CONCURRENCY = int(os.getenv("SCRAPE_CONCURRENCY", "4"))
# Longest a whole price check may take before Wafir answers with what it has (seconds).
SEARCH_DEADLINE = int(os.getenv("SEARCH_DEADLINE", "300"))
# How long scraped prices are reused. PRICE_MAX_AGE_DAYS (days) or CACHE_HOURS (hours).
CACHE_HOURS = (float(_first("PRICE_MAX_AGE_DAYS")) * 24 if _first("PRICE_MAX_AGE_DAYS")
               else float(_first("CACHE_HOURS", default="6")))
# 1 = open store websites for fresh prices; 0 = use only prices already saved (any age), no browser
COLLECT_LIVE = _bool("COLLECT_LIVE", True)

# When a store's website can't be read right now (some block cloud servers), use the closest
# search saved for that store in the last N days (by any Wafir server sharing the database).
SAVED_FALLBACK_DAYS = float(os.getenv("SAVED_FALLBACK_DAYS", "7"))
# Stores read over HTTP/1.1 in the cloud: their bot protection resets cloud HTTP/2 connections.
# Stores the laptop's browser ("home browser") reads for the cloud, because they refuse cloud servers.
HOME_STORES = [s.strip() for s in os.getenv("HOME_STORES", "carrefour,lulu,noon,talabat,instashop").split(",")
               if s.strip()]
# On the laptop: 1 = also work as the cloud's home browser while server.py runs (needs the shared DATABASE_URL)
HOME_BROWSER = _bool("HOME_BROWSER", True)
# (Off by default: tested on Render on 1 Jan 2027, Carrefour then hangs instead of refusing.)
HTTP1_STORES = [s.strip() for s in os.getenv("HTTP1_STORES", "").split(",") if s.strip()]
# A store that refused this server is not retried live for this many minutes: saved prices are
# used straight away, so answers come faster.
REFUSED_RETRY_MINUTES = float(os.getenv("REFUSED_RETRY_MINUTES", "60"))

SPLIT_MIN_SAVING_AED = float(_first("SPLIT_MIN_EXTRA_SAVING_AED", "SPLIT_MIN_SAVING_AED", default="10"))
MAX_ITEMS = int(os.getenv("MAX_ITEMS", "15"))
PORT = int(os.getenv("PORT", "5000"))
# Running on a cloud host (Render sets RENDER=true). No .env file there: settings come from the host.
IN_CLOUD = os.getenv("RENDER", "").lower() == "true" or os.getenv("WAFIR_CLOUD", "") == "1"
if IN_CLOUD:
    # Laptop-only settings pasted from .env must not break the server: there is no screen
    # (always headless), no installed Chrome (use the bundled Chromium), and the address is
    # the host's own permanent one, not the laptop's ngrok tunnel.
    HEADLESS = True
    BROWSER_CHANNEL = None
    # Small cloud machines: one store page at a time, and always answer within ~3 minutes.
    SCRAPE_CONCURRENCY = int(os.getenv("SCRAPE_CONCURRENCY", "1"))
    SEARCH_DEADLINE = int(os.getenv("SEARCH_DEADLINE", "180"))
    PUBLIC_BASE_URL = (os.getenv("RENDER_EXTERNAL_URL") or PUBLIC_BASE_URL).rstrip("/")

# Any long random text. Used to scramble phone numbers before storing them.
# Left empty, Wafir creates one on first run and saves it to .env.
PHONE_HASH_SALT = os.getenv("PHONE_HASH_SALT", "").strip()
# Key that Muse (or any AI agent) must send to use Wafir's tools at /mcp. Created for you if empty.
WAFIR_API_KEY = os.getenv("WAFIR_API_KEY", "").strip()

TIMEZONE = "Asia/Dubai"
DATA_DIR = BASE_DIR / "data"
DB_PATH = Path(os.getenv("DB_PATH", str(DATA_DIR / "wafir.db")))
# SQLite file by default; set a Postgres URL (e.g. Supabase) to use that instead
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()

# The card optimisation app (separate service). Wafir asks it for personal wallet advice.
CARD_APP_URL = os.getenv("CARD_APP_URL", "https://uae-credit-card-intelligence.onrender.com").rstrip("/")
# Render's free plan sleeps; the first call after a nap can take about a minute.
CARD_APP_TIMEOUT = float(os.getenv("CARD_APP_TIMEOUT", "75"))

# Render's free plan gives 750 hours a month for ALL free services together. Wafir keeps itself
# awake only between AWAKE_FROM and AWAKE_TO (Dubai time) and until AWAKE_UNTIL, so the month's
# hours are never used up (that would switch both services off). Outside those hours the first
# visit takes about a minute to wake it.
AWAKE_FROM = int(os.getenv("AWAKE_FROM", "7"))
AWAKE_TO = int(os.getenv("AWAKE_TO", "1"))
AWAKE_UNTIL = os.getenv("AWAKE_UNTIL", "2027-01-30")
# Answer only in this language (e.g. "en"); empty = answer in the language the person writes in.
FORCE_LANGUAGE = os.getenv("FORCE_LANGUAGE", "").strip().lower()
# The web demo (/try) checks at most this many items, so an answer comes in about two minutes.
WEB_MAX_ITEMS = int(os.getenv("WEB_MAX_ITEMS", "6"))
GITHUB_URL = os.getenv("GITHUB_URL", "https://github.com/DevinderKaurLabs/wafir")
