import os
import subprocess
import sys

from sqlalchemy import func


def init_db() -> None:
    try:
        print("[DEPLOY] Running Alembic migrations...")
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            check=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired as e:
        print(f"[DEPLOY] Database migration timed out: {e}")
    except subprocess.CalledProcessError as e:
        print(f"[DEPLOY] Database migration could not run (exit {e.returncode}); using metadata initialization.")

    try:
        from app import models  # noqa: F401 - register all models with Base.metadata
        from app.auth import hash_password
        from app.database import Base, SessionLocal, engine
        from app.models import User
        from app.seed import (
            BITM_SUBJECTS,
            ensure_bitm_curriculum,
            resolve_seed_password,
            seed_if_empty,
        )

        Base.metadata.create_all(bind=engine)

        db = SessionLocal()
        try:
            seed_enabled = os.getenv("SEED_DEMO_DATA", "").strip().lower() in ("1", "true", "yes")
            if seed_enabled:
                seed_if_empty(db)
            else:
                ensure_bitm_curriculum(db)

            if os.getenv("RESET_DEMO_PASSWORDS", "").strip().lower() in ("1", "true", "yes"):
                admin_pw = resolve_seed_password("SEED_ADMIN_PASSWORD", "BitmAdmin@2026")
                faculty_pw = resolve_seed_password("SEED_FACULTY_PASSWORD", "BitmFaculty@2026")
                hod = db.query(User).filter(func.lower(User.email) == "hod@college.edu").first()
                if hod:
                    hod.password_hash = hash_password(admin_pw)
                    hod.role = "admin"
                    hod.is_active = True
                seen_emails = set()
                for subj in BITM_SUBJECTS:
                    em = subj["staff_email"].strip().lower()
                    if em in seen_emails:
                        continue
                    seen_emails.add(em)
                    fac = db.query(User).filter(func.lower(User.email) == em).first()
                    if fac:
                        fac.password_hash = hash_password(faculty_pw)
                        fac.role = "faculty"
                        fac.is_active = True
                db.commit()
                print("[DEPLOY] Seeded admin/faculty passwords synchronized explicitly.")

            # Auto-provision a default CourseOffering for any Course missing one so resources/sessions never fail
            from app.models import Course, CourseOffering
            from app.seed import DEPARTMENT, SECTION, TERM

            created_any = False
            for c in db.query(Course).all():
                if not db.query(CourseOffering).filter(CourseOffering.course_id == c.course_id).first():
                    db.add(CourseOffering(
                        course_id=c.course_id,
                        department=DEPARTMENT,
                        term=TERM,
                        section=SECTION,
                        faculty_id=c.faculty_id,
                        policy_version="v1.0",
                        lab_attendance_rule="single_session",
                    ))
                    created_any = True
            if created_any:
                db.commit()

            user_count = db.query(User).count()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
        print(f"[DEPLOY] Database initialized ({user_count} users present).")
    except Exception as e:
        raise RuntimeError(f"Database initialization failed: {e}") from e


if __name__ == "__main__":
    init_db()
    port = int(os.getenv("PORT", "8000"))
    host = os.getenv("HOST", "0.0.0.0")
    print(f"[DEPLOY] Starting FacultyFlow server on {host}:{port}...")
    import uvicorn
    uvicorn.run("app.main:app", host=host, port=port)
