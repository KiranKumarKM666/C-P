import datetime as dt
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
            SEED_STUDENTS_COHORT,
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

            reset_demo_pws = os.getenv("RESET_DEMO_PASSWORDS", "").strip().lower() in ("1", "true", "yes")
            if reset_demo_pws or seed_enabled:
                now_utc = dt.datetime.now(dt.UTC)
                admin_pw = resolve_seed_password("SEED_ADMIN_PASSWORD", "BitmAdmin@2026", allow_default=True)
                faculty_pw = resolve_seed_password("SEED_FACULTY_PASSWORD", "BitmFaculty@2026", allow_default=True)
                student_pw = resolve_seed_password("SEED_STUDENT_PASSWORD", "BitmStudent@2026", allow_default=True)

                hod = db.query(User).filter(func.lower(func.trim(User.email)) == "hod@college.edu").first()
                if not hod:
                    hod = User(
                        name="Dr. HOD — AI & ML",
                        email="hod@college.edu",
                        role="admin",
                        password_hash=hash_password(admin_pw),
                        is_active=True,
                        token_version=1,
                        password_changed_at=now_utc,
                    )
                    db.add(hod)
                elif reset_demo_pws:
                    hod.password_hash = hash_password(admin_pw)
                    hod.role = "admin"
                    hod.is_active = True
                    hod.token_version = int(hod.token_version or 1) + 1
                    hod.password_changed_at = now_utc

                seen_emails: set[str] = set()
                for subj in BITM_SUBJECTS:
                    em = subj["staff_email"].strip().lower()
                    if em in seen_emails:
                        continue
                    seen_emails.add(em)
                    fac = db.query(User).filter(func.lower(func.trim(User.email)) == em).first()
                    if not fac:
                        fac = User(
                            name=subj["user_name"],
                            email=em,
                            role="faculty",
                            password_hash=hash_password(faculty_pw),
                            is_active=True,
                            token_version=1,
                            password_changed_at=now_utc,
                        )
                        db.add(fac)
                    elif reset_demo_pws:
                        fac.password_hash = hash_password(faculty_pw)
                        fac.role = "faculty"
                        fac.is_active = True
                        fac.token_version = int(fac.token_version or 1) + 1
                        fac.password_changed_at = now_utc

                for idx, (usn, nm) in enumerate(SEED_STUDENTS_COHORT):
                    stu_em = f"{usn.lower()}@student.college.edu"
                    stu_user = db.query(User).filter(func.lower(func.trim(User.email)) == stu_em).first()
                    if stu_user is None and idx == 0:
                        stu_user = User(
                            name=nm,
                            email=stu_em,
                            role="student",
                            password_hash=hash_password(student_pw),
                            is_active=True,
                            token_version=1,
                            password_changed_at=now_utc,
                        )
                        db.add(stu_user)
                    elif stu_user is not None and reset_demo_pws:
                        stu_user.password_hash = hash_password(student_pw)
                        stu_user.role = "student"
                        stu_user.is_active = True
                        stu_user.token_version = int(stu_user.token_version or 1) + 1
                        stu_user.password_changed_at = now_utc

                db.commit()
                if reset_demo_pws:
                    print("[DEPLOY] Seeded admin/faculty/student passwords synchronized explicitly.")
                else:
                    print("[DEPLOY] Demo admin/faculty/student accounts ensured cleanly.")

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
