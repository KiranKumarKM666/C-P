import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ENVIRONMENT = os.getenv("ENVIRONMENT", "development").strip().lower()
SECRET_KEY = os.getenv("SECRET_KEY")
if not SECRET_KEY:
    if ENVIRONMENT in ("production", "staging", "railway"):
        raise RuntimeError("SECRET_KEY is required in production")
    SECRET_KEY = "development-only-secret-change-before-deployment"
ALGORITHM = "HS256"
TOKEN_MINUTES = int(os.getenv("TOKEN_MINUTES", "480"))
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./facultyflow.db")
# Fix Heroku/Render/Railway postgres:// URL prefix for SQLAlchemy 2.0+
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)
if "+psycopg://" in DATABASE_URL:
    DATABASE_URL = DATABASE_URL.replace("+psycopg://", "+psycopg2://", 1)

CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]
PORT = int(os.getenv("PORT", "8000"))


AI_PROVIDER = os.getenv("AI_PROVIDER", "mock").lower()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2")
AI_TIMEOUT = float(os.getenv("AI_TIMEOUT", "20"))

# Configurable rule thresholds (admin/HOD can change via PUT /settings)
SETTINGS = {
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
