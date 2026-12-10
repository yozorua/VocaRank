"""Runtime configuration, read once from the environment.

The repo-root .env is loaded first, but variables already set in the real
environment win (so a container or systemd unit can override any of them).
Every setting VocaRank reads lives here; nothing else should call os.getenv
or load_dotenv.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(REPO_ROOT / ".env", override=False)


def _str(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _list(name: str, default: str = "") -> list[str]:
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


# How VocaRank identifies itself to every external service (VocaDB, NicoNico, the dump host).
USER_AGENT = _str("USER_AGENT", "VocaRank/2.0 (+https://vocarank.live)")

# Database
DATABASE_URL = _str("DATABASE_URL", "postgresql://vocarank:password@localhost/vocarank")
# Disposable database for migration tests; defaults to DATABASE_URL with the
# database name replaced by vocarank_test.
TEST_DATABASE_URL = _str("TEST_DATABASE_URL", DATABASE_URL.rsplit("/", 1)[0] + "/vocarank_test")

# Auth
AUTH_GOOGLE_ID = _str("AUTH_GOOGLE_ID")
JWT_SECRET = _str("JWT_SECRET")

# Public base URL of the API, used to build absolute links (e.g. https://vocarank.live/api).
API_BASE_URL = _str("API_BASE_URL")

# Browser origins allowed to call the API directly. The website itself goes
# through the Next.js /api proxy (same origin), so this only matters for
# direct cross-origin callers.
CORS_ORIGINS = _list("CORS_ORIGINS", "https://vocarank.live,http://localhost:3000")

# YouTube Data API keys (comma-separated). YOUTUBE_KEY_POPULAR is the old singular name.
YOUTUBE_KEYS_GENERAL = _list("YOUTUBE_KEYS_GENERAL")
YOUTUBE_KEYS_POPULAR = _list("YOUTUBE_KEYS_POPULAR") or _list("YOUTUBE_KEY_POPULAR")

# VocaDB API (vocarank.sources.vocadb). Off until VocaDB lifts the block on this server: while
# off, the client refuses to send any request.
VOCADB_API_ENABLED = _str("VOCADB_API_ENABLED", "false").lower() in ("1", "true", "yes")
VOCADB_API_BASE = _str("VOCADB_API_BASE", "https://vocadb.net/api")
VOCADB_USER_AGENT = _str("VOCADB_USER_AGENT", USER_AGENT)
VOCADB_MIN_INTERVAL_S = float(_str("VOCADB_MIN_INTERVAL_S", "1.0"))   # at most one request per second
VOCADB_DAILY_BUDGET = int(_str("VOCADB_DAILY_BUDGET", "0"))           # requests per UTC day; 0 = no limit
                                                                     # (counted either way, in sync_state)
VOCADB_RUN_BUDGET = int(_str("VOCADB_RUN_BUDGET", "150"))             # requests per sync run (hourly)
