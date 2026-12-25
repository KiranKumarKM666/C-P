"""Comprehensive regression & acceptance tests for BITM AI & ML Sem III B timetable, migration, and security hardening."""
import datetime as dt
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.auth import create_token, hash_password
from app.database import Base, get_db
from app.main import app, login_attempts
from app.models import (
    Advisory,
    Attendance,
    AttendanceAuditLog,
    AuditEvent,
    Complaint,
    Course,
    CourseOffering,
    GuardianLink,
    Mark,
    MarksAuditLog,
    Student,
    StudentCredential,
    StudentCredentialFolder,
    TimetableSlot,
    User,
)
from app.sanitize import escape_pdf_text, sanitize_csv_cell
from app.seed import (
    ACADEMIC_YEAR,
    ANCHOR_COURSE_CODE,
    BITM_SUBJECTS,
    DEFAULT_ROOM,
    DEPARTMENT,
    INSTITUTION,
    SECTION,
    TIMEZONE,
    WEF,
    ensure_bitm_curriculum,
    seed_if_empty,
)
from app.services import analytics, policy_calc

ADMIN_PW = os.getenv("SEED_ADMIN_PASSWORD", "BitmAdmin@2026")
FACULTY_PW = os.getenv("SEED_FACULTY_PASSWORD", "BitmFaculty@2026")
STUDENT_PW = os.getenv("SEED_STUDENT_PASSWORD", "BitmStudent@2026")


@pytest.fixture()
def bitm_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SEED_DEMO_DATA", "true")
    monkeypatch.setenv("SEED_ADMIN_PASSWORD", ADMIN_PW)
    monkeypatch.setenv("SEED_FACULTY_PASSWORD", FACULTY_PW)
    monkeypatch.setenv("SEED_STUDENT_PASSWORD", STUDENT_PW)

    db_path = tmp_path / "bitm_reg.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)

    def override_get_db():
        with Session(engine, autoflush=False) as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    login_attempts.clear()

    with Session(engine) as db:
        seed_if_empty(db)

    try:
        with TestClient(app) as client:
            yield client, engine
    finally:
        login_attempts.clear()
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    login_attempts.clear()
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_bitm_weekly_and_today_timetable_exact_contract(bitm_env):
    client, engine = bitm_env
    stu_hdr = _login(client, "3br25ai001@student.college.edu", STUDENT_PW)

    res = client.get("/api/timetable/weekly", headers=stu_hdr)
    assert res.status_code == 200, res.text
    data = res.json()

    assert data["institution"] == INSTITUTION
    assert data["department"] == DEPARTMENT
    assert data["department_full"] == "DEPARTMENT OF ARTIFICIAL INTELLIGENCE & MACHINE LEARNING"
    assert data["academic_year"] == ACADEMIC_YEAR
    assert data["branch"] == "AI & ML"
    assert data["semester"] == 3
    assert data["section"] == SECTION
    assert data["room"] == DEFAULT_ROOM
    assert data["wef"] == WEF
    assert data["wef_display"] == "07.09.2026"
    assert data["timezone"] == TIMEZONE

    # Periods & breaks
    assert len(data["periods"]) == 8
    assert data["periods"][4]["display_time"] == "01:15 - 02:05"
    assert [(b["key"], b["display_time"]) for b in data["breaks"]] == [
        ("break_1", "10:40 - 10:45"),
        ("lunch", "12:25 - 01:15"),
        ("break_2", "02:55 - 03:00"),
    ]

    # All 12 subjects & exact legend expectations
    legend_by_code = {s["course_code"]: s for s in data["subjects_legend"]}
    assert set(legend_by_code.keys()) == {s["course_code"] for s in BITM_SUBJECTS}
    assert legend_by_code["1BAI308L"]["staff_display"] == "Ms. Shruthi A / Ms. Ashwini"
    assert legend_by_code["1BAI30CP"]["display_code"] == ""
    assert legend_by_code["1BAI30CP"]["course_name"] == "Community Project"
    assert legend_by_code["1BAI30CP"]["staff_display"] == "Mr. B Aravind"
    assert legend_by_code["1BAI30PR"]["display_code"] == ""
    assert legend_by_code["1BAI30PR"]["staff_display"] == ""
    assert legend_by_code["1BAI30NY"]["display_code"] == ""
    assert legend_by_code["1BAI30NY"]["staff_display"] == "Mr. Lakshmi Reddy / Mr. Ashok Bhupal / Dr. Chidananda H"

    # Monday (0) slots + merged P6-P8 B1/B2/B3 labs
    mon = data["days"]["0"]
    assert [s["course_code"] for s in mon[:5]] == ["1BAI303", "1BAI302", "1BAI305", "1BMDA301", "1BAI304"]
    mon_lab = mon[5]
    assert mon_lab["is_merged_lab"] is True
    assert (mon_lab["period_start"], mon_lab["period_end"]) == (6, 8)
    assert mon_lab["display_time"] == "02:05 - 04:40"
    assert {sub["batch"]: sub["course_code"] for sub in mon_lab["sub_sessions"]} == {
        "B1": "1BAI306L",
        "B2": "1BAI308L",
        "B3": "1BAI307L",
    }

    # Tuesday (1) & Wednesday (2) labs
    tue_lab = data["days"]["1"][5]
    assert {sub["batch"]: sub["course_code"] for sub in tue_lab["sub_sessions"]} == {
        "B1": "1BAI307L",
        "B2": "1BAI306L",
        "B3": "1BAI308L",
    }
    wed_lab = data["days"]["2"][5]
    assert {sub["batch"]: sub["course_code"] for sub in wed_lab["sub_sessions"]} == {
        "B1": "1BAI308L",
        "B2": "1BAI307L",
        "B3": "1BAI306L",
    }

    # Thursday (3) 8 theory slots
    assert [s["course_code"] for s in data["days"]["3"]] == [
        "1BAI302", "1BAI304", "1BAI305", "1BBFE309", "1BAI303", "1BMDA301", "1BAI302", "1BAI305"
    ]

    # Friday (4) CP (P5-P6), Proctoring (P7), NSS/PE/YOGA (P8)
    fri = data["days"]["4"]
    assert [s["course_code"] for s in fri] == [
        "1BMDA301", "1BAI302", "1BAI303", "1BAI304", "1BAI30CP", "1BAI30PR", "1BAI30NY"
    ]
    assert (fri[4]["period_start"], fri[4]["period_end"], fri[4]["display_code"]) == (5, 6, "")
    assert (fri[5]["display_code"], fri[5]["staff_display"]) == ("", "")
    assert fri[6]["display_code"] == ""

    # Saturday (5) empty
    assert data["days"]["5"] == []

    # Batch filter B2 on weekly & /me/today
    b2_weekly = client.get("/api/timetable/weekly?batch=B2", headers=stu_hdr).json()
    b2_mon_lab = b2_weekly["days"]["0"][5]
    assert b2_mon_lab["is_merged_lab"] is False
    assert b2_mon_lab["batch"] == "B2"
    assert b2_mon_lab["course_code"] == "1BAI308L"

    mon_today = client.get("/api/me/today?target_date=2026-09-07&batch=B2", headers=stu_hdr)
    assert mon_today.status_code == 200
    today_json = mon_today.json()
    assert today_json["institution"] == INSTITUTION
    assert today_json["department"] == DEPARTMENT
    assert today_json["department_full"] == "DEPARTMENT OF ARTIFICIAL INTELLIGENCE & MACHINE LEARNING"
    assert today_json["room"] == DEFAULT_ROOM
    assert today_json["wef"] == WEF
    assert today_json["wef_display"] == "07.09.2026"
    assert today_json["periods"][5]["course_code"] == "1BAI308L"
    assert today_json["periods"][5]["batch"] == "B2"

    # Multi-period override duration preservation (Fri Community Project P5-P6 moved to P3 -> period_start=3, period_end=4)
    hod_hdr = _login(client, "hod@college.edu", ADMIN_PW)
    cp_slot_id = fri[4]["slot_id"]
    with Session(engine) as db:
        aravind = db.query(User).filter(User.email == "aravind@bitm.edu").first()
        cp_off = db.query(CourseOffering).filter(CourseOffering.offering_id == fri[4]["offering_id"]).first()
        assert aravind is not None and cp_off is not None
        ov_res = client.post("/api/schedule-overrides", headers=hod_hdr, json={
            "slot_id": cp_slot_id,
            "date": "2026-09-11",
            "actual_period": 3,
            "actual_offering_id": cp_off.offering_id,
            "actual_faculty_id": aravind.user_id,
            "reason": "Rescheduled Community Project block",
        })
        assert ov_res.status_code == 201, ov_res.text

    fri_today = client.get("/api/me/today?target_date=2026-09-11", headers=stu_hdr).json()
    moved_cp = next(p for p in fri_today["periods"] if p["slot_id"] == cp_slot_id)
    assert moved_cp["is_swapped"] is True
    assert moved_cp["period_start"] == 3
    assert moved_cp["period_end"] == 4


def test_idempotent_migration_preserves_students_and_retires_legacy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SEED_DEMO_DATA", "true")
    monkeypatch.setenv("SEED_ADMIN_PASSWORD", ADMIN_PW)
    monkeypatch.setenv("SEED_FACULTY_PASSWORD", FACULTY_PW)

    db_path = tmp_path / "legacy_migrate.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)

    with Session(engine) as db:
        meera = User(name="Prof. Meera", email="meera@college.edu", role="faculty", password_hash=hash_password("OldFac@2026"))
        ravi = User(name="Prof. Ravi", email="ravi@college.edu", role="faculty", password_hash=hash_password("OldFac@2026"))
        s_user1 = User(name="Asha Rao", email="asha@college.edu", role="student", password_hash=hash_password("LegacyStu@1"))
        s_user2 = User(name="Legacy Two", email="1xx23cs102@student.college.edu", role="student", password_hash=hash_password("LegacyStu@2"))
        db.add_all([meera, ravi, s_user1, s_user2])
        db.flush()

        cs301 = Course(course_name="DSA Legacy", course_code="CS301", semester=3, faculty_id=meera.user_id)
        cs302 = Course(course_name="OS Legacy", course_code="CS302", semester=4, faculty_id=ravi.user_id)
        db.add_all([cs301, cs302])
        db.flush()

        off301 = CourseOffering(course_id=cs301.course_id, department="CSE", term="2026-Odd", section="A", faculty_id=meera.user_id)
        off302 = CourseOffering(course_id=cs302.course_id, department="CSE", term="2026-Odd", section="A", faculty_id=ravi.user_id)
        db.add_all([off301, off302])
        db.flush()

        db.add(TimetableSlot(offering_id=off301.offering_id, weekday=0, period_start=1, period_end=1, room="CSE-204", default_faculty_id=meera.user_id))
        st1 = Student(usn="1XX23CS001", name="Asha Rao", email="asha@college.edu", course_id=cs301.course_id)
        st2 = Student(usn="1XX23CS102", name="Legacy Two", email="1xx23cs102@student.college.edu", course_id=cs302.course_id)
        db.add_all([st1, st2])
        db.flush()

        db.add(Attendance(student_id=st1.student_id, course_id=cs301.course_id, date=dt.date(2026, 8, 1), status="Present"))
        db.add(AuditEvent(actor_id=meera.user_id, actor_role="faculty", action="legacy.action", entity_type="Course", entity_id=str(cs301.course_id)))
        folder = StudentCredentialFolder(usn="1XX23CS001", roll_number="001", display_name="Asha Rao", student_id=st1.student_id)
        db.add(folder)
        db.flush()
        db.add(StudentCredential(
            folder_id=folder.folder_id, usn="1XX23CS001", student_id=st1.student_id, category="documents",
            original_filename="doc.txt", stored_filename="doc.txt", file_path="1XX23CS001/documents/doc.txt",
            file_type="text/plain", file_ext=".txt", file_size=5, sha256="a" * 64,
            uploaded_by_id=meera.user_id, uploaded_by_name=meera.name, uploaded_by_role="faculty",
        ))
        db.commit()

        meera_old_token = create_token(meera)

    # Run ensure_bitm_curriculum twice to verify idempotency
    with Session(engine) as db:
        ensure_bitm_curriculum(db)
        ensure_bitm_curriculum(db)

        assert db.query(Course).filter(Course.course_code.in_(["CS301", "CS302"])).count() == 0
        assert db.query(Course).filter(Course.course_code.in_([s["course_code"] for s in BITM_SUBJECTS])).count() == 12
        assert db.query(TimetableSlot).count() == 39

        # Preserved students & credentials
        preserved_users = {u.email for u in db.query(User).filter(User.role == "student").all()}
        assert {"asha@college.edu", "1xx23cs102@student.college.edu"} <= preserved_users
        anchor_after = db.query(Course).filter(Course.course_code == ANCHOR_COURSE_CODE).first()
        assert anchor_after is not None
        assert db.query(Student).filter(
            Student.course_id == anchor_after.course_id,
            Student.usn.in_(["1XX23CS001", "1XX23CS102"]),
        ).count() == 2
        assert db.query(Student).filter(Student.usn.in_(["1XX23CS001", "1XX23CS102"])).count() == 24
        assert db.query(StudentCredential).filter(StudentCredential.usn == "1XX23CS001").count() == 1

        # Referenced meera deactivated; unreferenced ravi deleted
        meera_after = db.query(User).filter(User.email == "meera@college.edu").first()
        assert meera_after is not None and meera_after.is_active is False
        assert db.query(User).filter(User.email == "ravi@college.edu").first() is None

    def override_get_db():
        with Session(engine, autoflush=False) as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    login_attempts.clear()
    try:
        with TestClient(app) as client:
            assert client.post("/api/auth/login", json={"email": "meera@college.edu", "password": "OldFac@2026"}).status_code == 401
            assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {meera_old_token}"}).status_code == 401
            assert client.post("/api/auth/login", json={"email": "asha@college.edu", "password": "LegacyStu@1"}).status_code == 200
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def test_migration_autoflush_false_deduplicates_cs301_cs302_marks_and_attendance(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SEED_DEMO_DATA", "false")
    monkeypatch.setenv("SEED_ADMIN_PASSWORD", ADMIN_PW)
    monkeypatch.setenv("SEED_FACULTY_PASSWORD", FACULTY_PW)

    db_path = tmp_path / "legacy_autoflush_false.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)

    with Session(engine) as db:
        meera = User(name="Prof. Meera", email="meera@college.edu", role="faculty", password_hash=hash_password("OldFac@2026"))
        ravi = User(name="Prof. Ravi", email="ravi@college.edu", role="faculty", password_hash=hash_password("OldFac@2026"))
        db.add_all([meera, ravi])
        db.flush()

        cs301 = Course(course_name="DSA Legacy", course_code="CS301", semester=3, faculty_id=meera.user_id)
        cs302 = Course(course_name="OS Legacy", course_code="CS302", semester=4, faculty_id=ravi.user_id)
        db.add_all([cs301, cs302])
        db.flush()

        st_301 = Student(usn="1XX23CS001", name="Asha Rao", email="asha@college.edu", course_id=cs301.course_id)
        st_302 = Student(usn="1XX23CS001", name="Asha Rao", email="asha@college.edu", course_id=cs302.course_id)
        db.add_all([st_301, st_302])
        db.flush()

        # Overlapping Attendance & Mark ("Test 1") across both CS301 and CS302 for the same student
        att_301 = Attendance(student_id=st_301.student_id, course_id=cs301.course_id, date=dt.date(2026, 8, 1), period=1, status="Present")
        att_302 = Attendance(student_id=st_302.student_id, course_id=cs302.course_id, date=dt.date(2026, 8, 1), period=1, status="Absent")
        mk_301 = Mark(student_id=st_301.student_id, course_id=cs301.course_id, assessment_name="Test 1", max_marks=25, marks_obtained=20)
        mk_302 = Mark(student_id=st_302.student_id, course_id=cs302.course_id, assessment_name="Test 1", max_marks=25, marks_obtained=18)
        db.add_all([att_301, att_302, mk_301, mk_302])
        db.flush()

        db.add_all([
            AttendanceAuditLog(
                attendance_id=att_302.attendance_id, student_id=st_302.student_id, course_id=cs302.course_id,
                old_status="Present", new_status="Absent", reason="Legacy edit", editor_id=meera.user_id, editor_name=meera.name,
            ),
            MarksAuditLog(
                mark_id=mk_302.mark_id, student_id=st_302.student_id, course_id=cs302.course_id,
                assessment_name="Test 1", old_marks=15, new_marks=18, reason="Legacy mark edit", editor_id=meera.user_id, editor_name=meera.name,
            ),
            Complaint(
                reference_code="CMP-REG-1", student_user_id=ravi.user_id, category="studies",
                description="Ensure _is_user_referenced detects student_user_id", status="Open",
            ),
        ])
        db.commit()

    # Exact SessionLocal configuration: autoflush=False, autocommit=False
    with Session(engine, autoflush=False, autocommit=False) as db:
        ensure_bitm_curriculum(db)

        anchor = db.query(Course).filter(Course.course_code == ANCHOR_COURSE_CODE).first()
        assert anchor is not None
        surviving_in_anchor = db.query(Student).filter(
            Student.course_id == anchor.course_id,
            Student.usn == "1XX23CS001",
        ).all()
        assert len(surviving_in_anchor) == 1
        sid = surviving_in_anchor[0].student_id
        assert db.query(Student).filter(Student.usn == "1XX23CS001").count() == 12

        atts = db.query(Attendance).filter(Attendance.student_id == sid, Attendance.course_id == anchor.course_id).all()
        assert len(atts) == 1
        marks = db.query(Mark).filter(Mark.student_id == sid, Mark.course_id == anchor.course_id, Mark.assessment_name == "Test 1").all()
        assert len(marks) == 1

        # Audit logs re-pointed cleanly onto surviving rows
        att_logs = db.query(AttendanceAuditLog).all()
        mark_logs = db.query(MarksAuditLog).all()
        assert len(att_logs) == 1 and att_logs[0].attendance_id == atts[0].attendance_id and att_logs[0].course_id == anchor.course_id
        assert len(mark_logs) == 1 and mark_logs[0].mark_id == marks[0].mark_id and mark_logs[0].course_id == anchor.course_id

        # ravi is referenced via Complaint.student_user_id so must be deactivated, not deleted
        ravi_after = db.query(User).filter(User.email == "ravi@college.edu").first()
        assert ravi_after is not None and ravi_after.is_active is False
    engine.dispose()


def test_auth_hardening_profile_sanitization_headers_and_rate_limit(bitm_env):
    client, engine = bitm_env

    # 1. Registration hardening: weak password, role escalation (422), XSS sanitization, duplicate 409
    assert client.post("/api/auth/register", json={
        "name": "Weak User", "usn": "3BR25AI080", "email": "weak@student.college.edu", "password": "password",
    }).status_code == 422
    assert client.post("/api/auth/register", json={
        "name": "Weak Blocklist", "usn": "3BR25AI080", "email": "weak2@student.college.edu", "password": "student123",
    }).status_code == 422
    assert client.post("/api/auth/register", json={
        "name": "Escalator", "usn": "3BR25AI081", "email": "esc@student.college.edu", "password": "StrongPass@2026", "role": "admin",
    }).status_code == 422

    reg_ok = client.post("/api/auth/register", json={
        "name": "<script>alert(1)</script>Riya\x00 Verma",
        "usn": "3BR25AI082",
        "email": "riya082@student.college.edu",
        "password": "StrongPass@2026",
    })
    assert reg_ok.status_code == 201, reg_ok.text
    reg_body = reg_ok.json()
    assert reg_body["user"]["role"] == "student"
    assert reg_body["user"]["name"] == "Riya Verma"
    reg_tok = reg_body["token"]

    assert client.post("/api/auth/register", json={
        "name": "Dup", "usn": "3BR25AI082", "email": "other@student.college.edu", "password": "StrongPass@2026",
    }).status_code == 409

    # 2. Profile editing (PUT /api/auth/me): name-only ok, password/email change requires current_password & revokes old JWT
    old_hdr = {"Authorization": f"Bearer {reg_tok}"}
    name_only = client.put("/api/auth/me", headers=old_hdr, json={
        "name": "Riya V", "email": "riya082@student.college.edu",
    })
    assert name_only.status_code == 200
    assert name_only.json()["user"]["name"] == "Riya V"

    no_curr_pw = client.put("/api/auth/me", headers=old_hdr, json={
        "name": "Riya V", "email": "riya082@student.college.edu", "new_password": "NewStrong@2026",
    })
    assert no_curr_pw.status_code == 400

    pw_change = client.put("/api/auth/me", headers=old_hdr, json={
        "name": "Riya V",
        "email": "riya082@student.college.edu",
        "current_password": "StrongPass@2026",
        "new_password": "NewStrong@2026",
    })
    assert pw_change.status_code == 200
    new_tok = pw_change.json()["token"]
    assert client.get("/api/auth/me", headers=old_hdr).status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {new_tok}"}).status_code == 200

    # 3. Student-creation endpoints do not expose hardcoded plaintext default passwords
    hod_hdr = _login(client, "hod@college.edu", ADMIN_PW)
    with Session(engine) as db:
        anchor = db.query(Course).filter(Course.course_code == ANCHOR_COURSE_CODE).first()
        assert anchor is not None
        anchor_cid = anchor.course_id
    add_stu = client.post(f"/api/courses/{anchor_cid}/students", headers=hod_hdr, json={
        "usn": "3BR25AI083", "name": "Temp Student", "email": "temp083@student.college.edu",
    })
    assert add_stu.status_code == 201
    assert add_stu.json()["activation_mode"] == "generated_temp_password"
    assert "default_password" not in add_stu.json()
    assert "student123" not in add_stu.text

    # 4. Security headers + Cache-Control: no-store on /api/auth/*
    me_resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {new_tok}"})
    assert me_resp.headers["x-content-type-options"] == "nosniff"
    assert me_resp.headers["x-frame-options"] == "DENY"
    csp = me_resp.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "'unsafe-inline'" not in csp.split("script-src")[1].split(";")[0]
    assert me_resp.headers["cache-control"] == "no-store"

    # 5. Case-insensitive student email login & lookup
    ci_hdr = _login(client, "3BR25AI001@STUDENT.COLLEGE.EDU", STUDENT_PW)
    assert client.get("/api/student-portal", headers=ci_hdr).status_code == 200
    assert client.get("/api/me/today?target_date=2026-09-07", headers=ci_hdr).status_code == 200

    # 6. Rate limiting on /api/auth/login and /api/auth/register
    login_attempts.clear()
    for _ in range(10):
        client.post("/api/auth/login", json={"email": "nobody@college.edu", "password": "wrong"})
    assert client.post("/api/auth/login", json={"email": "nobody@college.edu", "password": "wrong"}).status_code == 429

    login_attempts.clear()
    for i in range(10):
        client.post("/api/auth/register", json={"name": f"Rate{i}", "usn": f"3BR25AI9{i:02d}", "email": f"rate{i}@x.edu", "password": "weak"})
    assert client.post("/api/auth/register", json={"name": "Rate10", "usn": "3BR25AI910", "email": "rate10@x.edu", "password": "weak"}).status_code == 429


def test_csv_pdf_escaping_excused_parity_safe_delete_and_untouched_forgot_password(bitm_env):
    client, engine = bitm_env
    hod_hdr = _login(client, "hod@college.edu", ADMIN_PW)
    fac_hdr = _login(client, "vidyavathi@bitm.edu", FACULTY_PW)

    # 1. CSV formula escaping & PDF XML escaping
    for prefix in ("=", "+", "-", "@"):
        assert sanitize_csv_cell(f"{prefix}SUM(A1)") == f"'{prefix}SUM(A1)"
    assert "&amp;" in escape_pdf_text('Ravi & "Test" <B>')

    with Session(engine) as db:
        anchor = db.query(Course).filter(Course.course_code == ANCHOR_COURSE_CODE).first()
        assert anchor is not None
        anchor_cid = anchor.course_id

    formula_stu = client.post(f"/api/courses/{anchor_cid}/students", headers=hod_hdr, json={
        "usn": "3BR25AI088", "name": "=cmd|'/C calc'!A0 & <B>", "email": "f088@student.college.edu",
    })
    assert formula_stu.status_code == 201
    sid_88 = formula_stu.json()["student_id"]

    # Record 3 Present, 1 Absent, 2 Excused -> 75.0% in both analytics and policy_calc
    att_r = client.post("/api/attendance", headers=fac_hdr, json={
        "course_id": anchor_cid,
        "date": "2026-09-07",
        "period": 1,
        "records": [{"student_id": sid_88, "status": "Present"}],
    })
    assert att_r.status_code == 200
    for per, st in [(2, "Present"), (3, "Present"), (4, "Absent"), (5, "Excused"), (6, "Excused")]:
        assert client.post("/api/attendance", headers=fac_hdr, json={
            "course_id": anchor_cid, "date": "2026-09-07", "period": per,
            "records": [{"student_id": sid_88, "status": st}],
        }).status_code == 200

    with Session(engine) as db:
        stats = analytics.attendance_stats(db, anchor_cid)[sid_88]
        assert stats == (3, 4)
        pol = policy_calc.get_effective_policy(db, DEPARTMENT)
        recs = db.query(Attendance).filter(Attendance.student_id == sid_88, Attendance.course_id == anchor_cid).all()
        assert policy_calc.compute_attendance_with_policy(recs, set(), set(), pol) == (3.0, 4.0, 75.0)

    csv_r = client.get(f"/api/reports/attendance.csv?course_id={anchor_cid}", headers=fac_hdr)
    assert csv_r.status_code == 200
    assert "'=cmd|'/C calc'!A0" in csv_r.text

    pdf_r = client.get(f"/api/reports/deficits.pdf?course_id={anchor_cid}", headers=fac_hdr)
    assert pdf_r.status_code == 200 and pdf_r.content.startswith(b"%PDF")

    # 2. Safe cascade delete_student with child rows across multiple tables + unlinked StudentCredential
    with Session(engine) as db:
        hod = db.query(User).filter(User.email == "hod@college.edu").first()
        assert hod is not None
        att_row = db.query(Attendance).filter(Attendance.student_id == sid_88, Attendance.course_id == anchor_cid).first()
        assert att_row is not None
        db.add(Mark(student_id=sid_88, course_id=anchor_cid, assessment_name="Quiz X", max_marks=10, marks_obtained=7))
        db.add(Advisory(student_id=sid_88, course_id=anchor_cid, issue_type="attendance", ai_draft="Draft"))
        db.add(AttendanceAuditLog(
            attendance_id=att_row.attendance_id,
            course_id=anchor_cid,
            student_id=sid_88,
            editor_id=hod.user_id,
            editor_name=hod.name,
            old_status="Absent",
            new_status="Present",
            reason="Test cascade",
        ))
        db.add(GuardianLink(student_id=sid_88, guardian_name="Parent 88", phone="+919800000088"))
        folder = StudentCredentialFolder(usn="3BR25AI088", roll_number="088", display_name="Test", student_id=sid_88)
        db.add(folder)
        db.flush()
        db.add(StudentCredential(
            folder_id=folder.folder_id, usn="3BR25AI088", student_id=sid_88, category="documents",
            original_filename="note.txt", stored_filename="note.txt", file_path="3BR25AI088/documents/note.txt",
            file_type="text/plain", file_ext=".txt", file_size=4, sha256="b" * 64,
            uploaded_by_id=hod.user_id, uploaded_by_name=hod.name, uploaded_by_role="admin",
        ))
        db.commit()

    del_r = client.delete(f"/api/courses/{anchor_cid}/students/{sid_88}", headers=hod_hdr)
    assert del_r.status_code == 200 and del_r.json() == {"deleted": sid_88}
    with Session(engine) as db:
        assert db.get(Student, sid_88) is None
        cred = db.query(StudentCredential).filter(StudentCredential.usn == "3BR25AI088").first()
        assert cred is not None and cred.student_id is None

    # 3. Untouched password reset flow works identically (including Governance quick-reset payload)
    fp = client.post("/api/auth/forgot-password", json={"email": "3br25ai001@student.college.edu", "reason": "Forgot pass"})
    assert fp.status_code == 202 and fp.json()["submitted"] is True
    reqs = client.get("/api/auth/password-requests", headers=hod_hdr)
    assert reqs.status_code == 200
    pending = next(r for r in reqs.json() if r["email"] == "3br25ai001@student.college.edu" and r["status"] == "Pending")
    res = client.post(f"/api/auth/password-requests/{pending['request_id']}/resolve", headers=hod_hdr, json={"new_password": "student123"})
    assert res.status_code == 200 and res.json() == {"resolved": True, "status": "Resolved"}
    assert client.post("/api/auth/login", json={"email": "3br25ai001@student.college.edu", "password": "student123"}).status_code == 200


def test_dsa_cohort_sync_across_all_subjects_and_mark_all_subjects_absent(bitm_env):
    client, engine = bitm_env
    hod_hdr = _login(client, "hod@college.edu", ADMIN_PW)
    likitha_hdr = _login(client, "likitha@bitm.edu", FACULTY_PW)

    with Session(engine) as db:
        bitm_courses = db.query(Course).filter(Course.course_code.in_([s["course_code"] for s in BITM_SUBJECTS])).all()
        assert len(bitm_courses) == 12
        anchor = next(c for c in bitm_courses if c.course_code == ANCHOR_COURSE_CODE)
        other_course = next(c for c in bitm_courses if c.course_code == "1BAI302")
        maths_course = next(c for c in bitm_courses if c.course_code == "1BMDA301")
        anchor_cid = anchor.course_id
        other_cid = other_course.course_id
        maths_cid = maths_course.course_id

        # 1. All 12 BITM courses are pre-enrolled from 1BAI305 (DSA)
        for c in bitm_courses:
            assert db.query(Student).filter(Student.course_id == c.course_id).count() == 15

    # 2. Enrolling a student in 1BAI305 without sync_all_subjects, then syncing from DSA
    r_add = client.post(f"/api/courses/{anchor_cid}/students", headers=hod_hdr, json={
        "usn": "3BR25AI066", "name": "Cohort Student 66", "sync_all_subjects": False,
    })
    assert r_add.status_code == 201 and r_add.json()["synced_courses"] == 1
    r_sync = client.post("/api/courses/sync-from-anchor", headers=hod_hdr)
    assert r_sync.status_code == 200
    assert r_sync.json()["added"] == 11 and r_sync.json()["courses_updated"] == 11
    # Idempotent repeat
    r_sync2 = client.post("/api/courses/sync-from-anchor", headers=hod_hdr)
    assert r_sync2.status_code == 200 and r_sync2.json()["added"] == 0

    # 3. Direct enroll with sync_all_subjects=True propagates immediately across all 12 courses
    r_add_all = client.post(f"/api/courses/{anchor_cid}/students", headers=hod_hdr, json={
        "usn": "3BR25AI075", "name": "Cohort Student 75", "sync_all_subjects": True,
    })
    assert r_add_all.status_code == 201 and r_add_all.json()["synced_courses"] == 12
    assert len(client.get(f"/api/courses/{other_cid}/students", headers=hod_hdr).json()) == 17

    # 4. Mark all enrolled students Absent across ALL 12 subjects on 2026-09-07
    all_abs = client.post("/api/attendance/all-subjects", headers=hod_hdr, json={
        "date": "2026-09-07",
        "period": 2,
        "mark_all_students_absent": True,
        "reason": "Department seminar absence",
    })
    assert all_abs.status_code == 200, all_abs.text
    abs_json = all_abs.json()
    assert abs_json["courses_updated"] == 12
    assert abs_json["absent_saved"] == 12 * 17
    assert abs_json["present_saved"] == 0

    other_recs = client.get(f"/api/attendance/records?course_id={other_cid}&date=2026-09-07&period=2", headers=hod_hdr).json()
    assert len(other_recs) == 17 and all(r["status"] == "Absent" for r in other_recs)

    # 5. Update specific Absent/Present USNs with remaining Present across all 12 subjects + verify audit trail
    upd_all = client.post("/api/attendance/all-subjects", headers=hod_hdr, json={
        "date": "2026-09-07",
        "period": 2,
        "absent_usns": ["066", "3BR25AI075"],
        "present_usns": ["001"],
        "mark_remaining_present": True,
    })
    assert upd_all.status_code == 200, upd_all.text
    assert upd_all.json()["absent_saved"] == 12 * 2
    assert upd_all.json()["present_saved"] == 12 * 15
    assert len(client.get(f"/api/attendance/audit-logs?course_id={other_cid}", headers=hod_hdr).json()) == 15

    # 6. Faculty ownership check & scheduled-periods mode
    assert client.post("/api/attendance/all-subjects", headers=likitha_hdr, json={
        "date": "2026-09-07", "period": 3, "mark_all_students_absent": True, "course_ids": [other_cid],
    }).status_code == 403

    fac_only = client.post("/api/attendance/all-subjects", headers=likitha_hdr, json={
        "date": "2026-09-07", "period": 1, "mark_all_students_absent": True, "use_scheduled_periods": True,
    })
    assert fac_only.status_code == 200
    assert fac_only.json()["course_codes"] == ["1BMDA301"]
    assert client.post(f"/api/courses/{maths_cid}/attendance/lock?date=2026-09-07", headers=hod_hdr).status_code == 200
    assert client.post("/api/attendance/all-subjects", headers=likitha_hdr, json={
        "date": "2026-09-07", "period": 1, "present_usns": ["001"], "use_scheduled_periods": True,
    }).status_code == 400


def test_password_reset_token_revocation_and_entrypoint_demo_reset(bitm_env, monkeypatch: pytest.MonkeyPatch):
    client, engine = bitm_env
    hod_hdr = _login(client, "hod@college.edu", ADMIN_PW)
    stu_hdr = _login(client, "3br25ai001@student.college.edu", STUDENT_PW)

    # 1. Resolving a password reset revokes prior JWTs and rejects >72-byte passwords
    fp = client.post("/api/auth/forgot-password", json={"email": "3br25ai001@student.college.edu", "reason": "Reset"})
    assert fp.status_code == 202
    reqs = client.get("/api/auth/password-requests", headers=hod_hdr).json()
    pending = next(r for r in reqs if r["email"] == "3br25ai001@student.college.edu" and r["status"] == "Pending")

    too_long = client.post(
        f"/api/auth/password-requests/{pending['request_id']}/resolve",
        headers=hod_hdr,
        json={"new_password": "A" * 73},
    )
    assert too_long.status_code == 422

    ok_res = client.post(
        f"/api/auth/password-requests/{pending['request_id']}/resolve",
        headers=hod_hdr,
        json={"new_password": "NewStudent@2026"},
    )
    assert ok_res.status_code == 200
    assert ok_res.json()["resolved"] is True
    # Old student JWT must now be rejected (token_version incremented)
    assert client.get("/api/auth/me", headers=stu_hdr).status_code == 401
    _login(client, "3br25ai001@student.college.edu", "NewStudent@2026")

    # 2. RESET_DEMO_PASSWORDS=true in entrypoint.init_db() synchronizes admin, faculty, and student defaults
    import app.database as app_db
    import app.seed as app_seed
    import entrypoint as ep
    from sqlalchemy.orm import sessionmaker

    monkeypatch.delenv("SEED_ADMIN_PASSWORD", raising=False)
    monkeypatch.delenv("SEED_FACULTY_PASSWORD", raising=False)
    monkeypatch.delenv("SEED_STUDENT_PASSWORD", raising=False)
    monkeypatch.setattr(app_seed, "SEED_ADMIN_PASSWORD", "")
    monkeypatch.setattr(app_seed, "SEED_FACULTY_PASSWORD", "")
    monkeypatch.setattr(app_seed, "SEED_STUDENT_PASSWORD", "")
    monkeypatch.setenv("RESET_DEMO_PASSWORDS", "true")
    monkeypatch.setattr(app_db, "engine", engine)
    monkeypatch.setattr(app_db, "SessionLocal", sessionmaker(bind=engine, autoflush=False, autocommit=False))

    ep.init_db()

    _login(client, "hod@college.edu", "BitmAdmin@2026")
    _login(client, "likitha@bitm.edu", "BitmFaculty@2026")
    _login(client, "3br25ai001@student.college.edu", "BitmStudent@2026")

    # 3. ensure_bitm_curriculum upgrades legacy weak hashes (admin123/student123) even in production without RESET_DEMO_PASSWORDS
    with Session(engine) as db:
        hod_row = db.query(User).filter(User.email == "hod@college.edu").first()
        stu_row = db.query(User).filter(User.email == "3br25ai001@student.college.edu").first()
        assert hod_row is not None and stu_row is not None
        hod_row.password_hash = hash_password("admin123")
        stu_row.password_hash = hash_password("student123")
        db.commit()

    monkeypatch.setenv("RESET_DEMO_PASSWORDS", "false")
    monkeypatch.setenv("SEED_DEMO_DATA", "true")
    monkeypatch.setattr(app_seed, "ENVIRONMENT", "production")
    ep.init_db()

    _login(client, "hod@college.edu", "BitmAdmin@2026")
    _login(client, "3br25ai001@student.college.edu", "BitmStudent@2026")

    # 4. Forgot-password rejects invalid email with 422
    assert client.post("/api/auth/forgot-password", json={"email": "not-an-email", "reason": "test"}).status_code == 422


