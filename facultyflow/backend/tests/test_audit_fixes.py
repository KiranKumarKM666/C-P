"""Isolated API regressions covering Notes Upload, Attendance Flow, Complaints Visibility, and Security Headers."""
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.auth import hash_password
from app.database import Base, get_db
from app.main import app, login_attempts
from app.models import AttendanceAuditLog, Course, CourseOffering, Student, User


@pytest.fixture()
def iso_env(tmp_path: Path):
    db_path = tmp_path / "audit_fixes.db"
    eng = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(eng)
    LocalSession = sessionmaker(bind=eng, autoflush=False)

    def override_get_db():
        with LocalSession() as db:
            yield db

    prev = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = override_get_db
    login_attempts.clear()

    with LocalSession() as db:
        hod = User(name="Dr. HOD", email="hod@college.edu", role="admin", password_hash=hash_password("BitmAdmin@2026"))
        fac = User(name="Dr. B M Vidyavathi", email="vidyavathi@bitm.edu", role="faculty", password_hash=hash_password("BitmFaculty@2026"))
        stu = User(name="Aarav Sharma", email="3br25ai001@student.college.edu", role="student", password_hash=hash_password("StrongPass!1"))
        db.add_all([hod, fac, stu])
        db.flush()

        c1 = Course(course_name="Data Structures and Applications", course_code="1BAI305", semester=3, faculty_id=fac.user_id)
        db.add(c1)
        db.flush()
        db.add(CourseOffering(
            course_id=c1.course_id, department="AI & ML", term="2026-2027 Odd", section="III B",
            faculty_id=fac.user_id, policy_version="v1.0", lab_attendance_rule="single_session",
        ))
        db.add(Student(usn="3BR25AI001", name="Aarav Sharma", email="3br25ai001@student.college.edu", course_id=c1.course_id))
        db.add(Student(usn="3BR25AI002", name="Bhavana Rao", email="3br25ai002@student.college.edu", course_id=c1.course_id))
        db.add(Student(usn="3BR25AI003", name="Chetan Gowda", email="3br25ai003@student.college.edu", course_id=c1.course_id))
        db.commit()

    try:
        yield TestClient(app), LocalSession
    finally:
        if prev is not None:
            app.dependency_overrides[get_db] = prev
        else:
            app.dependency_overrides.pop(get_db, None)
        login_attempts.clear()
        eng.dispose()


def _login(client: TestClient, email: str, pw: str) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"email": email, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}


def test_security_headers_present(iso_env):
    client, _ = iso_env
    r = client.get("/health")
    assert r.status_code == 200
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("x-frame-options") == "DENY"
    assert r.headers.get("referrer-policy") == "strict-origin-when-cross-origin"

    hod = _login(client, "hod@college.edu", "BitmAdmin@2026")
    api_r = client.get("/api/auth/me", headers=hod)
    assert api_r.status_code == 200
    assert "no-store" in api_r.headers.get("cache-control", "")


def test_notes_upload_accepts_docx_and_autoprovisions_missing_offering(iso_env):
    client, LocalSession = iso_env
    hod = _login(client, "hod@college.edu", "BitmAdmin@2026")
    fac = _login(client, "vidyavathi@bitm.edu", "BitmFaculty@2026")
    stu = _login(client, "3br25ai001@student.college.edu", "StrongPass!1")

    with LocalSession() as db:
        fac_user = db.query(User).filter(User.email == "vidyavathi@bitm.edu").first()
        c = Course(
            course_name="Legacy Course No Offering",
            course_code="LCN901",
            semester=4,
            faculty_id=fac_user.user_id,
        )
        db.add(c)
        db.flush()
        db.add(Student(usn="3BR25AI001", name="Aarav Sharma", email="3br25ai001@student.college.edu", course_id=c.course_id))
        db.commit()
        cid = c.course_id

    # Verify /course-offerings auto-provisions default offering
    offs = client.get("/api/course-offerings", headers=fac).json()
    assert any(o["course_id"] == cid for o in offs)

    # Remove the offering again to verify POST /resources with course_id auto-recovers
    with LocalSession() as db:
        db.query(CourseOffering).filter(CourseOffering.course_id == cid).delete()
        db.commit()

    up = client.post(
        "/api/resources",
        headers=fac,
        data={
            "course_id": str(cid),
            "semester": "4",
            "subject_code": "LCN901",
            "resource_type": "notes",
            "title": "Unit 1 Lecture Notes",
        },
        files={"file": ("unit1_notes.docx", b"PK\x03\x04dummy-docx-content", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert up.status_code == 201, up.text
    rid = up.json()["resource_id"]
    assert up.json()["file_ext"] == ".docx"

    res_list = client.get(f"/api/resources?course_id={cid}", headers=stu)
    assert res_list.status_code == 200
    assert any(r["resource_id"] == rid and r["file_ext"] == ".docx" for r in res_list.json())

    dl = client.get(f"/api/resources/{rid}/download", headers=stu)
    assert dl.status_code == 200
    assert ".docx" in dl.headers.get("content-disposition", "")
    assert dl.headers.get("x-content-type-options") == "nosniff"
    assert any(r["resource_id"] == rid for r in client.get("/api/resources", headers=hod).json())


def test_attendance_iso_date_preview_default_period_audit_and_mark_remaining(iso_env):
    client, LocalSession = iso_env
    fac = _login(client, "vidyavathi@bitm.edu", "BitmFaculty@2026")

    # Ambiguous ISO date 2026-04-05 must NOT swap to 2026-05-04
    csv_bytes = b"usn,date,status,reason\n3BR25AI001,2026-04-05,Present,\n3BR25AI002,2026-04-05,Absent,Fever\n"
    prev = client.post(
        "/api/attendance/preview?course_id=1&default_period=3",
        headers=fac,
        files={"file": ("sheet.csv", csv_bytes, "text/csv")},
    )
    assert prev.status_code == 200, prev.text
    pj = prev.json()
    assert pj["valid_rows"] == 2
    assert pj["valid_records"][0]["date"] == "2026-04-05"
    assert pj["valid_records"][0]["period"] == 3

    com = client.post("/api/attendance/commit?course_id=1", headers=fac, json=pj["valid_records"])
    assert com.status_code == 200 and com.json()["imported"] == 2

    # Re-commit with changed status must write AttendanceAuditLog
    changed = [dict(pj["valid_records"][0], status="Absent", reason="Late correction")]
    com2 = client.post("/api/attendance/commit?course_id=1", headers=fac, json=changed)
    assert com2.status_code == 200 and com2.json()["updated"] == 1
    with LocalSession() as db:
        assert db.query(AttendanceAuditLog).filter(
            AttendanceAuditLog.course_id == 1,
            AttendanceAuditLog.old_status == "Present",
            AttendanceAuditLog.new_status == "Absent",
        ).count() >= 1

    # /attendance/sync with mark_remaining_present=True marks unlisted students Present atomically
    sync_r = client.post(
        "/api/attendance/sync",
        headers=fac,
        json={
            "course_id": 1,
            "date": "2026-04-06",
            "period": 2,
            "present_usns": [],
            "absent_usns": ["3BR25AI003"],
            "mark_remaining_present": True,
        },
    )
    assert sync_r.status_code == 200, sync_r.text
    assert sync_r.json()["absent_saved"] == 1
    assert sync_r.json()["present_saved"] == 2


def test_complaints_visibility_hod_fallback_principal_and_isolation(iso_env):
    client, LocalSession = iso_env
    hod = _login(client, "hod@college.edu", "BitmAdmin@2026")
    fac = _login(client, "vidyavathi@bitm.edu", "BitmFaculty@2026")
    stu = _login(client, "3br25ai001@student.college.edu", "StrongPass!1")

    with LocalSession() as db:
        fac_user = db.query(User).filter(User.email == "vidyavathi@bitm.edu").first()
        fac_id = fac_user.user_id

    c1 = client.post(
        "/api/complaints",
        headers=stu,
        json={"category": "studies", "against_faculty_id": fac_id, "escalate_to_principal": False, "description": "Syllabus pacing issue"},
    ).json()
    c2 = client.post(
        "/api/complaints",
        headers=stu,
        json={"category": "facilities", "escalate_to_principal": True, "description": "Urgent escalated grievance"},
    ).json()

    assert client.get("/api/complaints", headers=fac).status_code == 403

    # HOD sees BOTH when no principal account exists (fallback prevents complaint black hole)
    hod_cmps = client.get("/api/complaints", headers=hod).json()
    ids_seen = {c["complaint_id"] for c in hod_cmps}
    assert c1["complaint_id"] in ids_seen
    assert c2["complaint_id"] in ids_seen
    escalated_item = next(c for c in hod_cmps if c["complaint_id"] == c2["complaint_id"])
    assert escalated_item["routed_via_fallback"] is True
    assert escalated_item["student_name"] == "Aarav Sharma"

    # Dedicated Principal user & role="hod" user
    p_email = f"principal_{uuid.uuid4().hex[:6]}@college.edu"
    create_p = client.post(
        "/api/users",
        headers=hod,
        json={"name": "Dr. Principal", "email": p_email, "password": "StrongPass!1", "role": "principal"},
    )
    assert create_p.status_code == 201, create_p.text
    prin = _login(client, p_email, "StrongPass!1")

    p_cmps = client.get("/api/complaints", headers=prin).json()
    assert any(c["complaint_id"] == c2["complaint_id"] for c in p_cmps)
    assert not any(c["complaint_id"] == c1["complaint_id"] for c in p_cmps)
    st_upd = client.patch(f"/api/complaints/{c2['complaint_id']}/status", headers=prin, json={"status": "Resolved"})
    assert st_upd.status_code == 200 and st_upd.json()["status"] == "Resolved"

    # Once Principal exists, HOD stops seeing Principal-escalated complaint
    hod_after = client.get("/api/complaints", headers=hod).json()
    assert not any(c["complaint_id"] == c2["complaint_id"] for c in hod_after)

    h_email = f"hod2_{uuid.uuid4().hex[:6]}@college.edu"
    assert client.post(
        "/api/users",
        headers=hod,
        json={"name": "Dept HOD", "email": h_email, "password": "StrongPass!1", "role": "hod"},
    ).status_code == 201
    hod2 = _login(client, h_email, "StrongPass!1")
    assert client.get("/api/hod/inbox", headers=hod2).status_code == 200
    assert any(c["complaint_id"] == c1["complaint_id"] for c in client.get("/api/complaints", headers=hod2).json())


def test_student_delete_cleans_up_interventions_and_logs(iso_env):
    client, LocalSession = iso_env
    hod = _login(client, "hod@college.edu", "BitmAdmin@2026")
    with LocalSession() as db:
        stu = Student(usn="3BR25AI998", name="Temp Delete", email="tempdel@college.edu", course_id=1)
        db.add(stu)
        db.commit()
        sid = stu.student_id

    adv_r = client.post("/api/advisories/draft", headers=hod, json={
        "student_id": sid, "course_id": 1, "issue_type": "attendance",
    })
    assert adv_r.status_code == 201, adv_r.text
    inv_r = client.post("/api/interventions", headers=hod, json={
        "advisory_id": adv_r.json()["advisory_id"],
        "student_id": sid, "course_id": 1, "issue": "Test",
        "risk_level": "High", "action": "Mentor chat", "assigned_to": "Faculty",
    })
    assert inv_r.status_code == 201, inv_r.text

    del_r = client.delete(f"/api/courses/1/students/{sid}", headers=hod)
    assert del_r.status_code == 200 and del_r.json()["deleted"] == sid
