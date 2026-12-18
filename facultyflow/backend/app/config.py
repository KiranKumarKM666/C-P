import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ENVIRONMENT = os.getenv("ENVIRONMENT", "development").strip().lower()
_raw_secret = os.getenv("SECRET_KEY")
if not _raw_secret:
    if ENVIRONMENT in ("production", "staging", "railway"):
        raise RuntimeError("SECRET_KEY is required in production")
    SECRET_KEY: str = "development-only-secret-change-before-deployment"
else:
    SECRET_KEY = _raw_secret

ALGORITHM = "HS256"
TOKEN_MINUTES = int(os.getenv("TOKEN_MINUTES", "480"))
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./facultyflow.db")
# Fix Heroku/Render/Railway postgres:// URL prefix for SQLAlchemy 2.0+
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)
if "+psycopg://" in DATABASE_URL:
    DATABASE_URL = DATABASE_URL.replace("+psycopg://", "+psycopg2://", 1)

FRONTEND_ORIGIN = os.getenv("FRONTEND_ORIGIN", "").strip()
_raw_cors = os.getenv("CORS_ORIGINS", "").strip()
if _raw_cors:
    CORS_ORIGINS = [o.strip() for o in _raw_cors.split(",") if o.strip()]
elif FRONTEND_ORIGIN:
    CORS_ORIGINS = [FRONTEND_ORIGIN]
elif ENVIRONMENT in ("production", "staging", "railway"):
    CORS_ORIGINS = []
else:
    CORS_ORIGINS = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ]

PORT = int(os.getenv("PORT", "8000"))
TRUST_PROXY_HEADERS = os.getenv("TRUST_PROXY_HEADERS", "").strip().lower() in ("1", "true", "yes")
WHATSAPP_ALLOW_INSECURE_DEV = os.getenv("WHATSAPP_ALLOW_INSECURE_DEV", "").strip().lower() in ("1", "true", "yes")

SEED_ADMIN_PASSWORD = os.getenv("SEED_ADMIN_PASSWORD", "").strip()
SEED_FACULTY_PASSWORD = os.getenv("SEED_FACULTY_PASSWORD", "").strip()
SEED_STUDENT_PASSWORD = os.getenv("SEED_STUDENT_PASSWORD", "").strip()

AI_PROVIDER = os.getenv("AI_PROVIDER", "mock").lower()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-4-hydrogen")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2")
AI_TIMEOUT = float(os.getenv("AI_TIMEOUT", "20"))

# Configurable rule thresholds (admin/HOD can change via PUT /settings)
SETTINGS: dict[str, float] = {
    "critical_below": 75.0,   # attendance below this -> Critical / minimum attendance %
    "advisory_upto": 85.0,    # attendance up to this (inclusive) -> Yellow/Advisory
    "cie_cutoff": 40.0,       # CIE % below this -> low marks
    "drop_points": 20.0,      # fall of more than this between assessments
}

# Student Credentials (PoC) configuration
CREDENTIALS_USN_PREFIX = (os.getenv("CREDENTIALS_USN_PREFIX", "3BR25AI").strip().upper() or "3BR25AI")
_DEFAULT_CREDENTIALS_DIR = Path(__file__).resolve().parents[1] / "private_uploads" / "student_credentials"
_raw_credentials_dir = os.getenv("STUDENT_CREDENTIALS_DIR", "").strip()
STUDENT_CREDENTIALS_DIR = Path(_raw_credentials_dir) if _raw_credentials_dir else _DEFAULT_CREDENTIALS_DIR
CREDENTIALS_BASE_DIR = STUDENT_CREDENTIALS_DIR

_raw_max_cred_bytes = os.getenv("MAX_CREDENTIAL_FILE_BYTES", "").strip()
try:
    _parsed_max_cred_bytes = int(_raw_max_cred_bytes) if _raw_max_cred_bytes else 5 * 1024 * 1024
except ValueError:
    _parsed_max_cred_bytes = 5 * 1024 * 1024
MAX_CREDENTIAL_FILE_BYTES = min(max(1, _parsed_max_cred_bytes), 10 * 1024 * 1024)
