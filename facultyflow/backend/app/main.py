import logging
import time
from collections import defaultdict
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import inspect as sa_inspect
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from .config import CORS_ORIGINS, SETTINGS, TRUST_PROXY_HEADERS
from .database import Base, SessionLocal, engine
from .models import PolicySetting
from .routers import (
    advisories,
    assistant,
    attendance,
    auth_routes,
    courses,
    marks,
    ocr_attendance,
    parent_notifications,
    phase1_academic,
    phase2_schedule,
    phase3_academics,
    phase4_support,
    reports,
    student_credentials,
    whatsapp,
)
from .seed import DEPARTMENT

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("facultyflow")

Base.metadata.create_all(bind=engine)

# Ensure new columns exist on existing SQLite and Postgres tables.
try:
    _insp = sa_inspect(engine)
    _migrations = {
        "users": [
            ("is_active", "BOOLEAN NOT NULL DEFAULT TRUE"),
            ("token_version", "INTEGER NOT NULL DEFAULT 1"),
            ("password_changed_at", "TIMESTAMP"),
        ],
        "courses": [
            ("faculty_label", "VARCHAR(255)"),
            ("category", "VARCHAR(32) NOT NULL DEFAULT 'Theory'"),
        ],
        "timetable_slots": [
            ("batch", "VARCHAR(16)"),
            ("notes", "VARCHAR(255)"),
        ],
        "policy_settings": [
            ("advisory_upto", "FLOAT NOT NULL DEFAULT 85.0"),
            ("drop_points", "FLOAT NOT NULL DEFAULT 20.0"),
        ],
        "attendance": [
            ("reason", "VARCHAR(240)"),
            ("period", "INTEGER NOT NULL DEFAULT 1"),
            ("is_locked", "BOOLEAN NOT NULL DEFAULT FALSE"),
        ],
        "marks": [
            ("is_locked", "BOOLEAN NOT NULL DEFAULT FALSE"),
        ],
        "advisories": [
            ("risk_level", "VARCHAR(20) NOT NULL DEFAULT 'Yellow'"),
            ("why_flagged", "TEXT"),
            ("possible_impact", "TEXT"),
            ("recommended_actions", "TEXT"),
            ("generated_by", "VARCHAR(100)"),
            ("edited_by", "VARCHAR(100)"),
            ("approved_by", "VARCHAR(100)"),
            ("assigned_action", "VARCHAR(240)"),
            ("follow_up_completed", "BOOLEAN NOT NULL DEFAULT FALSE"),
        ],
    }
    with engine.begin() as conn:
        for tbl, cols_to_add in _migrations.items():
            if _insp.has_table(tbl):
                existing_cols = {c["name"] for c in _insp.get_columns(tbl)}
                for col_name, col_def in cols_to_add:
                    if col_name not in existing_cols:
                        conn.execute(text(f"ALTER TABLE {tbl} ADD COLUMN {col_name} {col_def}"))
except (SQLAlchemyError, OSError, ValueError) as _mig_err:
    logger.warning("Column migration check skipped: %s", _mig_err)

# Lightweight SQLite upgrade for installations created before absence reasons / per-course USNs existed.
if engine.dialect.name == "sqlite":
    try:
        with engine.begin() as conn:
            cols = conn.execute(text("PRAGMA table_info(attendance)")).fetchall()
            if cols and not any(row[1] == "reason" for row in cols):
                conn.execute(text("ALTER TABLE attendance ADD COLUMN reason VARCHAR(240)"))

            student_cols = conn.execute(text("PRAGMA table_info(students)")).fetchall()
            if student_cols:
                global_usn_unique = False
                for index in conn.execute(text("PRAGMA index_list(students)")).fetchall():
                    if index[2]:
                        index_name = str(index[1]).replace('"', '""')
                        index_columns = conn.execute(
                            text(f'PRAGMA index_info("{index_name}")')
                        ).fetchall()
                        if [row[2] for row in index_columns] == ["usn"]:
                            global_usn_unique = True
                            break

                if global_usn_unique:
                    conn.execute(text("""
                        CREATE TABLE students_course_specific (
                            student_id INTEGER PRIMARY KEY,
                            usn VARCHAR(30) NOT NULL,
                            name VARCHAR(100) NOT NULL,
                            email VARCHAR(120),
                            course_id INTEGER NOT NULL,
                            CONSTRAINT uq_student_usn_course UNIQUE (usn, course_id),
                            FOREIGN KEY(course_id) REFERENCES courses(course_id)
                        )
                    """))
                    conn.execute(text("""
                        INSERT INTO students_course_specific
                            (student_id, usn, name, email, course_id)
                        SELECT student_id, usn, name, email, course_id FROM students
                    """))
                    conn.execute(text("DROP TABLE students"))
                    conn.execute(text("ALTER TABLE students_course_specific RENAME TO students"))
                    conn.execute(text("CREATE INDEX ix_students_usn ON students(usn)"))
                    conn.execute(text("CREATE INDEX ix_students_course_id ON students(course_id)"))
    except Exception:
        logger.exception("Failed to apply SQLite schema upgrades")

# Load persisted effective PolicySetting into runtime SETTINGS
try:
    with SessionLocal() as _db:
        _pol = (
            _db.query(PolicySetting)
            .filter(PolicySetting.department == DEPARTMENT, PolicySetting.status == "Effective")
            .order_by(PolicySetting.policy_id.desc())
            .first()
        ) or (
            _db.query(PolicySetting)
            .filter(PolicySetting.status == "Effective")
            .order_by(PolicySetting.policy_id.desc())
            .first()
        )
        if _pol:
            SETTINGS["critical_below"] = float(_pol.min_attendance_pct)
            SETTINGS["advisory_upto"] = float(getattr(_pol, "advisory_upto", SETTINGS["advisory_upto"]))
            SETTINGS["cie_cutoff"] = float(_pol.cie_cutoff_pct)
            SETTINGS["drop_points"] = float(getattr(_pol, "drop_points", SETTINGS["drop_points"]))
except (SQLAlchemyError, ValueError, TypeError) as _pol_err:
    logger.warning("Startup policy load skipped: %s", _pol_err)

app = FastAPI(
    title="FacultyFlow",
    version="1.0",
    description="AI drafts; the teacher always decides.",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=bool(CORS_ORIGINS and CORS_ORIGINS != ["*"]),
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)

MAX_REQUEST_BYTES = 10 * 1024 * 1024

_CSP_POLICY = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; "
    "font-src 'self' data:; "
    "connect-src 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'"
)


@app.middleware("http")
async def security_headers(request: Request, call_next) -> Response:  # type: ignore[no-untyped-def]
    response: Response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "microphone=(self), camera=(), geolocation=()")
    response.headers.setdefault("Content-Security-Policy", _CSP_POLICY)
    path = request.url.path
    if path.startswith(("/api/auth/", "/auth/", "/api/student-credentials/", "/student-credentials/")):
        response.headers["Cache-Control"] = "no-store"
    elif path.startswith("/api/") or path == "/api":
        response.headers.setdefault("Cache-Control", "no-store")
    return response


@app.middleware("http")
async def limit_request_size(request: Request, call_next) -> Response:  # type: ignore[no-untyped-def]
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > MAX_REQUEST_BYTES:
                return JSONResponse(
                    status_code=413,
                    content={"detail": "Request payload exceeds the 10 MB limit"},
                )
        except ValueError:
            pass
    return await call_next(request)


# Bounded in-memory sliding-window rate limiter for authentication endpoints
login_attempts: dict[str, list[float]] = defaultdict(list)
LOGIN_LIMIT = 10
LOGIN_WINDOW_SEC = 60.0
MAX_RATE_KEYS = 10_000

_RATE_LIMITED_PATHS = {
    "/auth/login",
    "/api/auth/login",
    "/auth/register",
    "/api/auth/register",
    "/invitations/accept",
    "/api/invitations/accept",
}


def _client_ip(request: Request) -> str:
    if TRUST_PROXY_HEADERS:
        xff = request.headers.get("x-forwarded-for", "").strip()
        if xff:
            return xff.split(",")[0].strip() or "unknown"
    return request.client.host if request.client else "unknown"


def _prune_rate_buckets(now: float) -> None:
    stale = [k for k, ts_list in login_attempts.items() if not ts_list or now - ts_list[-1] >= LOGIN_WINDOW_SEC]
    for k in stale:
        login_attempts.pop(k, None)
    while len(login_attempts) >= MAX_RATE_KEYS:
        oldest_key = next(iter(login_attempts))
        login_attempts.pop(oldest_key, None)


@app.middleware("http")
async def rate_limit_login(request: Request, call_next) -> Response:  # type: ignore[no-untyped-def]
    if request.url.path in _RATE_LIMITED_PATHS and request.method == "POST":
        now = time.time()
        _prune_rate_buckets(now)
        rate_key = f"{_client_ip(request)}:{request.url.path}"
        recent = [t for t in login_attempts.get(rate_key, []) if now - t < LOGIN_WINDOW_SEC]
        if len(recent) >= LOGIN_LIMIT:
            login_attempts[rate_key] = recent
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many authentication attempts. Please wait a minute before trying again."},
            )
        recent.append(now)
        login_attempts[rate_key] = recent
    return await call_next(request)


@app.middleware("http")
async def request_logger(request: Request, call_next) -> Response:  # type: ignore[no-untyped-def]
    start = time.perf_counter()
    client_ip = _client_ip(request)
    try:
        response: Response = await call_next(request)
    except Exception:
        duration_ms = (time.perf_counter() - start) * 1000
        logger.exception("%s - %s %s -> 500 (%.1fms)", client_ip, request.method, request.url.path, duration_ms)
        raise
    duration_ms = (time.perf_counter() - start) * 1000
    logger.info("%s - %s %s -> %s (%.1fms)", client_ip, request.method, request.url.path, response.status_code, duration_ms)
    return response


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.error("Unhandled server error on %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


@app.get("/health", tags=["system"])
def health() -> JSONResponse:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_status = "connected"
    except Exception:
        logger.exception("Database health check failed")
        db_status = "unhealthy"
    is_ok = db_status == "connected"
    return JSONResponse(
        status_code=200 if is_ok else 503,
        content={"status": "ok" if is_ok else "degraded", "database": db_status},
    )


for r in (
    auth_routes,
    courses,
    attendance,
    marks,
    advisories,
    reports,
    assistant,
    whatsapp,
    ocr_attendance,
    phase1_academic,
    phase2_schedule,
    phase3_academics,
    phase4_support,
    parent_notifications,
    student_credentials,
):
    app.include_router(r.router, prefix="/api")


@app.middleware("http")
async def spa_fallback(request: Request, call_next) -> Response:  # type: ignore[no-untyped-def]
    response: Response = await call_next(request)
    if response.status_code != 404 or request.method != "GET":
        return response

    path = request.url.path
    if path.startswith("/api/") or path == "/api":
        return JSONResponse(status_code=404, content={"detail": "API endpoint not found"})

    accept = request.headers.get("accept", "")
    if "text/html" not in accept:
        return response

    frontend = Path(__file__).resolve().parents[2] / "frontend"
    if not frontend.exists():
        frontend = Path(__file__).resolve().parents[1] / "frontend"
    if not frontend.exists():
        frontend = Path("/app/frontend")
    index = frontend / "index.html"
    if index.exists():
        return FileResponse(index)
    return response


FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
if not FRONTEND.exists():
    FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
if not FRONTEND.exists():
    FRONTEND = Path("/app/frontend")
if FRONTEND.exists():
    app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
