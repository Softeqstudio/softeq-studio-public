"""Application configuration.

Values come from environment variables, optionally loaded from a `.env` file
in the project root. Nothing secret is stored in source code.
"""
import os
import secrets
from pathlib import Path
from sqlalchemy.engine import make_url

APP_DIR = Path(__file__).resolve().parent
BASE_DIR = APP_DIR.parent


def _load_dotenv() -> None:
    env_file = BASE_DIR / ".env"
    if not env_file.is_file():
        return
    for raw in env_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()


def _flag(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


ENV = os.getenv("SOFTEQ_ENV", "development").strip().lower()
IS_PRODUCTION = ENV == "production"

# Vercel's application directory is read-only; /tmp is writable but temporary.
_RUNTIME_DIR = Path("/tmp/softeq-studio") if (os.getenv("VERCEL") or IS_PRODUCTION) else BASE_DIR

DATA_DIR = Path(os.getenv("SOFTEQ_DATA_DIR", _RUNTIME_DIR / "data"))
UPLOAD_DIR = Path(os.getenv("SOFTEQ_UPLOAD_DIR", _RUNTIME_DIR / "uploads"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

_raw_database_url = os.getenv(
    "SOFTEQ_DATABASE_URL", f"sqlite:///{(DATA_DIR / 'softeq.db').as_posix()}"
).strip()

if _raw_database_url.startswith("postgres://"):
    _raw_database_url = "postgresql://" + _raw_database_url[len("postgres://"):]

if _raw_database_url.startswith(("postgresql://", "postgresql+")):
    _db_url = make_url(_raw_database_url)

    if _db_url.drivername in {"postgresql", "postgresql+psycopg2"}:
        _db_url = _db_url.set(drivername="postgresql+psycopg")

    if _db_url.drivername == "postgresql+psycopg":
        query = dict(_db_url.query)
        query.setdefault("sslmode", "require")
        _db_url = _db_url.set(query=query)

    DATABASE_URL = _db_url.render_as_string(hide_password=False)
else:
    DATABASE_URL = _raw_database_url
SITE_URL = os.getenv("SOFTEQ_SITE_URL", "http://localhost:8000").rstrip("/")

# Media storage
STORAGE_BACKEND = os.getenv(
    "SOFTEQ_STORAGE_BACKEND",
    "supabase" if IS_PRODUCTION else "local",
).strip().lower()

SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_SECRET_KEY = (
    os.getenv("SUPABASE_SECRET_KEY", "")
    or os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
).strip()
SUPABASE_BUCKET = os.getenv("SUPABASE_BUCKET", "softeq-media").strip()

if STORAGE_BACKEND not in {"local", "supabase"}:
    raise RuntimeError("SOFTEQ_STORAGE_BACKEND must be local or supabase.")

if STORAGE_BACKEND == "supabase":
    if not SUPABASE_URL.startswith("https://"):
        raise RuntimeError("SUPABASE_URL must be a valid HTTPS URL.")
    if not SUPABASE_SECRET_KEY:
        raise RuntimeError("SUPABASE_SECRET_KEY must be configured.")
    if not SUPABASE_BUCKET:
        raise RuntimeError("SUPABASE_BUCKET must be configured.")


def _secret_key() -> str:
    key = os.getenv("SOFTEQ_SECRET_KEY", "").strip()
    if key:
        if IS_PRODUCTION and len(key) < 32:
            raise RuntimeError("SOFTEQ_SECRET_KEY must be at least 32 characters in production.")
        return key
    if IS_PRODUCTION:
        raise RuntimeError("SOFTEQ_SECRET_KEY must be set in production.")
    # Development: generate once and keep so sessions survive reloads.
    dev_file = DATA_DIR / ".dev_secret"
    if not dev_file.exists():
        dev_file.write_text(secrets.token_urlsafe(48), encoding="utf-8")
        try:
            dev_file.chmod(0o600)
        except OSError:
            pass
    return dev_file.read_text(encoding="utf-8").strip()


SECRET_KEY = _secret_key()

# Sessions
SESSION_COOKIE = "softeq_session"
SESSION_MAX_AGE = _int("SOFTEQ_SESSION_HOURS", 8) * 3600  # sliding idle limit
SESSION_ABSOLUTE_MAX = 12 * 3600  # hard limit since login
HTTPS_ONLY = _flag("SOFTEQ_HTTPS_ONLY", IS_PRODUCTION)
FORCE_HTTPS = _flag("SOFTEQ_FORCE_HTTPS", IS_PRODUCTION)
TRUST_PROXY_HEADERS = _flag("SOFTEQ_TRUST_PROXY_HEADERS", False)

# First-run administrator
ADMIN_USERNAME = os.getenv("SOFTEQ_ADMIN_USERNAME", "admin").strip() or "admin"
ADMIN_PASSWORD = os.getenv("SOFTEQ_ADMIN_PASSWORD", "")

# Uploads
MAX_UPLOAD_MB = _int("SOFTEQ_MAX_UPLOAD_MB", 8)
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024
MAX_FILES_PER_UPLOAD = 20
MAX_REQUEST_BYTES = 90 * 1024 * 1024

# Abuse limits
LOGIN_MAX_FAILURES = 5
LOGIN_WINDOW_SECONDS = 15 * 60
INQUIRY_MAX_PER_HOUR = 5

# Email (SMTP). Credentials stay in the environment — never in the database.
SMTP_HOST = os.getenv("SOFTEQ_SMTP_HOST", "").strip()
SMTP_PORT = _int("SOFTEQ_SMTP_PORT", 587)
SMTP_USERNAME = os.getenv("SOFTEQ_SMTP_USERNAME", "").strip()
SMTP_PASSWORD = os.getenv("SOFTEQ_SMTP_PASSWORD", "")
SMTP_ENCRYPTION = os.getenv("SOFTEQ_SMTP_ENCRYPTION", "starttls").strip().lower() or "starttls"
SMTP_FROM_EMAIL = os.getenv("SOFTEQ_SMTP_FROM_EMAIL", "").strip()
SMTP_FROM_NAME = os.getenv("SOFTEQ_SMTP_FROM_NAME", "SofTeq Studio").strip() or "SofTeq Studio"
SMTP_TIMEOUT = _int("SOFTEQ_SMTP_TIMEOUT", 10)
