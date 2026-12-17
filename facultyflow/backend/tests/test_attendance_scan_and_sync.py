"""Black-box integration tests for Attendance file scanning, USN verification, and atomic DB sync."""
import datetime as dt
import io
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.auth import create_token
from app.database import Base, get_db
from app.main import app, login_attempts
from app.models import Attendance, AttendanceAuditLog, Course, Student, User


def _build_xlsx(rows: list[list[object]]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@pytest.fixture()
def att_env(tmp_path: Path):
    db_path = tmp_path / "att_scan_sync.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)

    def override_get_db():
        with Session(engine, autoflush=False) as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    login_attempts.clear()

    with Session(engine) as db:
        admin = User(name="Dr. HOD", email="hod@college.edu", role="admin", password_hash="x")
        fac = User(name="Dr. B M Vidyavathi", email="vidyavathi@bitm.edu", role="faculty", password_hash="x")
        other_fac = User(name="Mr. Tukaram", email="tukaram@bitm.edu", role="faculty", password_hash="x")
        stu_user = User(name="Aarav Sharma", email="3br25ai001@student.college.edu", role="student", password_hash="x")
        db.add_all([admin, fac, other_fac, stu_user])
        db.flush()

        c1 = Course(course_name="Data Structures and Applications", course_code="1BAI305", semester=3, faculty_id=fac.user_id)
        c2 = Course(course_name="Object Oriented Programming with Java", course_code="1BAI303", semester=3, faculty_id=other_fac.user_id)
        c_empty = Course(course_name="Empty Seminar", course_code="1BAI399", semester=3, faculty_id=fac.user_id)
        db.add_all([c1, c2, c_empty])
        db.flush()

        students_c1 = [
            Student(usn="3BR25AI001", name="Aarav Sharma", email="3br25ai001@student.college.edu", course_id=c1.course_id),
            Student(usn="3BR25AI002", name="Bhavana Rao", email="3br25ai002@student.college.edu", course_id=c1.course_id),
            Student(usn="3BR25AI003", name="Chetan Gowda", email="3br25ai003@student.college.edu", course_id=c1.course_id),
            Student(usn="3BR25AI004", name="Divya Nair", email="3br25ai004@student.college.edu", course_id=c1.course_id),
            Student(usn="3BR25AI005", name="Eshan Verma", email="3br25ai005@student.college.edu", course_id=c1.course_id),
            Student(usn="3BR25AI102", name="Zoya Khan", email="zoya@student.college.edu", course_id=c1.course_id),
            Student(usn="3BR25AI021", name="Kiran AI", email="kiran.ai@student.college.edu", course_id=c1.course_id),
            Student(usn="3BR25EC021", name="Kiran EC", email="kiran.ec@student.college.edu", course_id=c1.course_id),
        ]
        db.add_all(students_c1)
        db.flush()

        student_ids = {s.usn: s.student_id for s in students_c1}
        headers = {
            "admin": {"Authorization": f"Bearer {create_token(admin)}"},
            "faculty": {"Authorization": f"Bearer {create_token(fac)}"},
            "other_faculty": {"Authorization": f"Bearer {create_token(other_fac)}"},
            "student": {"Authorization": f"Bearer {create_token(stu_user)}"},
        }
        c1_id = c1.course_id
        c2_id = c2.course_id
        c_empty_id = c_empty.course_id
        db.commit()

    try:
        with TestClient(app) as client:
            yield client, engine, headers, c1_id, c2_id, c_empty_id, student_ids
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def test_scan_txt_distinct_sections_late_od_excused_inline_and_empty_absent(att_env):
    client, _, headers, c1_id, _, _, _ = att_env
    fac = headers["faculty"]

    # 1. Distinct PRESENT & ABSENT sections with UTF-8 BOM and mixed delimiters
    bom_txt = "\ufeffPRESENT:\n001, 3BR25AI002\nABSENT:\n003; 004\n"
    r1 = client.post(
        "/api/attendance/scan",
        headers=fac,
        data={"course_id": str(c1_id)},
        files={"file": ("rollcall.txt", bom_txt.encode("utf-8"), "text/plain")},
    )
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["course_id"] == c1_id
    assert d1["source_type"] == "txt"
    assert [x["usn"] for x in d1["present_list"]] == ["3BR25AI001", "3BR25AI002"]
    assert [x["status"] for x in d1["present_list"]] == ["Present", "Present"]
    assert [x["usn"] for x in d1["absent_list"]] == ["3BR25AI003", "3BR25AI004"]
    assert [x["status"] for x in d1["absent_list"]] == ["Absent", "Absent"]
    assert d1["unmatched"] == []
    assert d1["duplicates"] == []
    assert d1["conflicts"] == []
    assert d1["ambiguous"] == []
    assert d1["summary"]["total_parsed"] == 4
    assert d1["summary"]["matched"] == 4
    assert d1["summary"]["present_count"] == 2
    assert d1["summary"]["absent_count"] == 2
    assert d1["summary"]["can_commit"] is True

    # 2. LATE:, OD: / ON DUTY:, EXCUSED: sections alongside PRESENT: & ABSENT:
    multi_sec_txt = (
        "PRESENT: 001\n"
        "LATE: 002\n"
        "OD: 003\n"
        "EXCUSED: 004\n"
        "ABSENTEES: 005\n"
    )
    r2 = client.post(
        "/api/attendance/scan",
        headers=fac,
        data={"course_id": str(c1_id)},
        files={"file": ("multi.txt", multi_sec_txt.encode("utf-8"), "text/plain")},
    )
    assert r2.status_code == 200, r2.text
    d2 = r2.json()
    assert d2["summary"]["can_commit"] is True
    statuses_p = {x["usn"]: x["status"] for x in d2["present_list"]}
    assert statuses_p == {
        "3BR25AI001": "Present",
        "3BR25AI002": "Late",
        "3BR25AI003": "On Duty",
        "3BR25AI004": "Excused",
    }
    assert [(x["usn"], x["status"]) for x in d2["absent_list"]] == [("3BR25AI005", "Absent")]

    # 3. Inline format (both per-line and slash-separated)
    inline_txt = "3BR25AI001 Present\n002 Absent\n003 P / 004 OD\n005 Late\n3BR25AI102 A\n"
    r3 = client.post(
        "/api/attendance/scan",
        headers=fac,
        data={"course_id": str(c1_id)},
        files={"file": ("inline.txt", inline_txt.encode("utf-8"), "text/plain")},
    )
    assert r3.status_code == 200, r3.text
    d3 = r3.json()
    assert d3["summary"]["can_commit"] is True
    assert {x["usn"]: x["status"] for x in d3["present_list"]} == {
        "3BR25AI001": "Present",
        "3BR25AI003": "Present",
        "3BR25AI004": "On Duty",
        "3BR25AI005": "Late",
    }
    assert {x["usn"] for x in d3["absent_list"]} == {"3BR25AI002", "3BR25AI102"}

    # 4. Empty ABSENT: section when PRESENT: has valid tokens
    empty_absent_txt = "PRESENT: 001, 002\nABSENT:\n"
    r4 = client.post(
        "/api/attendance/scan",
        headers=fac,
        data={"course_id": str(c1_id), "raw_text": empty_absent_txt},
    )
    assert r4.status_code == 200, r4.text
    d4 = r4.json()
    assert d4["summary"]["present_count"] == 2
    assert d4["summary"]["absent_count"] == 0
    assert d4["summary"]["can_commit"] is True


def test_scan_csv_sectioned_and_tabular(att_env):
    client, _, headers, c1_id, _, _, _ = att_env
    fac = headers["faculty"]

    # Sectioned CSV
    sectioned_csv = "PRESENT,001,002\nABSENT,003,004\n"
    r_sec = client.post(
        "/api/attendance/scan",
        headers=fac,
        data={"course_id": str(c1_id)},
        files={"file": ("sec.csv", sectioned_csv.encode("utf-8"), "text/csv")},
    )
    assert r_sec.status_code == 200, r_sec.text
    ds = r_sec.json()
    assert ds["source_type"] == "csv"
    assert ds["summary"]["can_commit"] is True
    assert [x["usn"] for x in ds["present_list"]] == ["3BR25AI001", "3BR25AI002"]
    assert [x["usn"] for x in ds["absent_list"]] == ["3BR25AI003", "3BR25AI004"]

    # Tabular CSV with header aliases
    tabular_csv = (
        "roll_no,status\n"
        "001,P\n"
        "002,Absent\n"
        "003,OD\n"
        "004,Late\n"
        "005,Excused\n"
    )
    r_tab = client.post(
        "/api/attendance/scan",
        headers=fac,
        data={"course_id": str(c1_id)},
        files={"file": ("tab.csv", tabular_csv.encode("utf-8"), "text/csv")},
    )
    assert r_tab.status_code == 200, r_tab.text
    dt_json = r_tab.json()
    assert dt_json["source_type"] == "csv"
    assert dt_json["summary"]["can_commit"] is True
    assert {x["usn"]: x["status"] for x in dt_json["present_list"]} == {
        "3BR25AI001": "Present",
        "3BR25AI003": "On Duty",
        "3BR25AI004": "Late",
        "3BR25AI005": "Excused",
    }
    assert [x["usn"] for x in dt_json["absent_list"]] == ["3BR25AI002"]

    # Dual-column CSV
    dual_csv = "present,absent\n001 002,003\n,004\n"
    r_dual = client.post(
        "/api/attendance/scan",
        headers=fac,
        data={"course_id": str(c1_id)},
        files={"file": ("dual.csv", dual_csv.encode("utf-8"), "text/csv")},
    )
    assert r_dual.status_code == 200, r_dual.text
    dd = r_dual.json()
    assert dd["summary"]["can_commit"] is True
    assert dd["summary"]["present_count"] == 2
    assert dd["summary"]["absent_count"] == 2


def test_scan_xlsx_openpyxl_string_leading_zeros_and_numeric_cells(att_env):
    client, _, headers, c1_id, _, _, _ = att_env
    fac = headers["faculty"]

    # String "001" preserves leading zeros (distinguishing 001 from 021/101),
    # numeric int 4 -> "4" matches 3BR25AI004, float 5.0 -> "5" matches 3BR25AI005,
    # full USN "3BR25AI002" matches 3BR25AI002.
    xlsx_bytes = _build_xlsx([
        ["usn", "status"],
        ["001", "Present"],
        ["3BR25AI002", "Absent"],
        [4, "Absent"],
        [5.0, "OD"],
    ])
    r = client.post(
        "/api/attendance/scan",
        headers=fac,
        data={"course_id": str(c1_id)},
        files={
            "file": (
                "roll.xlsx",
                xlsx_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["source_type"] == "xlsx"
    assert body["summary"]["can_commit"] is True
    assert {x["usn"]: x["status"] for x in body["present_list"]} == {
        "3BR25AI001": "Present",
        "3BR25AI005": "On Duty",
    }
    assert {x["usn"] for x in body["absent_list"]} == {"3BR25AI002", "3BR25AI004"}


def test_scan_and_verify_usn_errors_unmatched_duplicates_conflicts_ambiguous(att_env):
    client, _, headers, c1_id, _, _, _ = att_env
    fac = headers["faculty"]

    # 1. Unknown USNs including typo token O01 (letter O, not zero) and 999
    txt_unknown = "PRESENT: 001, O01\nABSENT: 003, 999\n"
    r_unk = client.post(
        "/api/attendance/scan",
        headers=fac,
        data={"course_id": str(c1_id)},
        files={"file": ("unk.txt", txt_unknown.encode("utf-8"), "text/plain")},
    )
    assert r_unk.status_code == 200, r_unk.text
    du = r_unk.json()
    assert du["summary"]["can_commit"] is False
    assert du["summary"]["unmatched"] == 2
    unk_tokens = {u["token"] for u in du["unmatched"]}
    assert unk_tokens == {"O01", "999"}
    assert "O01" in du["present_tokens"]
    assert "999" in du["absent_tokens"]

    # 2. Intra-list duplicates: raw duplicate ("001", "001") and distinct tokens resolving to same student ("003", "3BR25AI003")
    r_dup = client.post(
        "/api/attendance/verify",
        headers=fac,
        json={
            "course_id": c1_id,
            "present_tokens": ["001", "001"],
            "absent_tokens": ["003", "3BR25AI003"],
        },
    )
    assert r_dup.status_code == 200, r_dup.text
    dd = r_dup.json()
    assert dd["summary"]["can_commit"] is False
    assert dd["summary"]["duplicates"] == 2
    assert len(dd["duplicates"]) == 2

    # 3. Cross-status Present + Absent conflicts (same token and resolved same student_id)
    r_conf = client.post(
        "/api/attendance/verify",
        headers=fac,
        json={
            "course_id": c1_id,
            "present_tokens": ["001", "002"],
            "absent_tokens": ["3BR25AI001", "002"],
        },
    )
    assert r_conf.status_code == 200, r_conf.text
    dc = r_conf.json()
    assert dc["summary"]["can_commit"] is False
    assert dc["summary"]["conflicts"] == 2
    assert len(dc["conflicts"]) == 2

    # 4. Ambiguous suffix "02" across 3BR25AI002 & 3BR25AI102, and "021" across 3BR25AI021 & 3BR25EC021
    r_amb = client.post(
        "/api/attendance/verify",
        headers=fac,
        json={
            "course_id": c1_id,
            "present_tokens": ["02"],
            "absent_tokens": ["021"],
        },
    )
    assert r_amb.status_code == 200, r_amb.text
    da = r_amb.json()
    assert da["summary"]["can_commit"] is False
    assert da["summary"]["ambiguous"] == 2
    by_tok = {a["token"]: {c["usn"] for c in a["candidates"]} for a in da["ambiguous"]}
    assert by_tok["02"] == {"3BR25AI002", "3BR25AI102"}
    assert by_tok["021"] == {"3BR25AI021", "3BR25EC021"}


def test_scan_invalid_empty_oversized_and_rbac(att_env):
    client, _, headers, c1_id, c2_id, c_empty_id, _ = att_env
    fac = headers["faculty"]

    # Empty 0-byte file -> 400
    assert (
        client.post(
            "/api/attendance/scan",
            headers=fac,
            data={"course_id": str(c1_id)},
            files={"file": ("empty.txt", b"", "text/plain")},
        ).status_code
        == 400
    )

    # Whitespace-only raw_text -> 400
    assert (
        client.post(
            "/api/attendance/scan",
            headers=fac,
            data={"course_id": str(c1_id), "raw_text": "   \n\t  "},
        ).status_code
        == 400
    )

    # Unsupported extension -> 400
    assert (
        client.post(
            "/api/attendance/scan",
            headers=fac,
            data={"course_id": str(c1_id)},
            files={"file": ("bad.pdf", b"%PDF-1.4\n", "application/pdf")},
        ).status_code
        == 400
    )

    # Invalid / non-ZIP .xlsx -> 400
    assert (
        client.post(
            "/api/attendance/scan",
            headers=fac,
            data={"course_id": str(c1_id)},
            files={"file": ("fake.xlsx", b"not-a-zip", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        ).status_code
        == 400
    )

    # Invalid CSV missing required columns -> 400
    assert (
        client.post(
            "/api/attendance/scan",
            headers=fac,
            data={"course_id": str(c1_id)},
            files={"file": ("bad.csv", b"foo,bar\n1,2\n", "text/csv")},
        ).status_code
        == 400
    )

    # Unrecognized text without section header/status -> 400
    assert (
        client.post(
            "/api/attendance/scan",
            headers=fac,
            data={"course_id": str(c1_id), "raw_text": "hello world notes"},
        ).status_code
        == 400
    )

    # Empty course roster -> 400
    assert (
        client.post(
            "/api/attendance/scan",
            headers=fac,
            data={"course_id": str(c_empty_id), "raw_text": "PRESENT: 001"},
        ).status_code
        == 400
    )

    # Oversized (> 10 MB) -> 413
    huge = b"PRESENT: 001\n" + (b" " * (10 * 1024 * 1024 + 64))
    assert (
        client.post(
            "/api/attendance/scan",
            headers=fac,
            data={"course_id": str(c1_id)},
            files={"file": ("huge.txt", huge, "text/plain")},
        ).status_code
        == 413
    )

    # RBAC: 401 unauthenticated, 403 student, 403 other faculty's course, 404 nonexistent course
    assert client.post("/api/attendance/scan", data={"course_id": str(c1_id), "raw_text": "PRESENT: 001"}).status_code == 401
    assert (
        client.post(
            "/api/attendance/scan",
            headers=headers["student"],
            data={"course_id": str(c1_id), "raw_text": "PRESENT: 001"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/attendance/scan",
            headers=fac,
            data={"course_id": str(c2_id), "raw_text": "PRESENT: 001"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/attendance/scan",
            headers=fac,
            data={"course_id": "999999", "raw_text": "PRESENT: 001"},
        ).status_code
        == 404
    )


def test_sync_atomic_rejections_zero_db_writes(att_env):
    client, engine, headers, c1_id, _, _, student_ids = att_env
    fac = headers["faculty"]
    today = dt.date.today().isoformat()

    bad_payloads = [
        # Empty lists
        {"course_id": c1_id, "date": today, "period": 1, "present_usns": [], "absent_usns": []},
        # Unmatched USN alongside valid USN (must reject atomically)
        {"course_id": c1_id, "date": today, "period": 1, "present_usns": ["001"], "absent_usns": ["999"]},
        # Intra-list raw duplicate
        {"course_id": c1_id, "date": today, "period": 1, "present_usns": ["001", "001"], "absent_usns": ["003"]},
        # Intra-list resolved duplicate
        {"course_id": c1_id, "date": today, "period": 1, "present_usns": ["001", "3BR25AI001"], "absent_usns": ["003"]},
        # Cross-status conflict
        {"course_id": c1_id, "date": today, "period": 1, "present_usns": ["001"], "absent_usns": ["3BR25AI001"]},
        # Unresolved ambiguous suffix
        {"course_id": c1_id, "date": today, "period": 1, "present_usns": ["02"], "absent_usns": ["003"]},
        # Invalid resolution (student_id not among candidates for "02")
        {
            "course_id": c1_id,
            "date": today,
            "period": 1,
            "present_usns": ["02"],
            "absent_usns": ["003"],
            "resolutions": {"02": student_ids["3BR25AI001"]},
        },
        # Invalid resolution (non-ambiguous/nonexistent token)
        {
            "course_id": c1_id,
            "date": today,
            "period": 1,
            "present_usns": ["001"],
            "absent_usns": ["003"],
            "resolutions": {"001": student_ids["3BR25AI001"]},
        },
    ]

    for payload in bad_payloads:
        r = client.post("/api/attendance/sync", headers=fac, json=payload)
        assert r.status_code == 400, f"Expected 400 for {payload}, got {r.status_code}: {r.text}"

    # Future date rejected
    future = (dt.date.today() + dt.timedelta(days=5)).isoformat()
    r_fut = client.post(
        "/api/attendance/sync",
        headers=fac,
        json={"course_id": c1_id, "date": future, "period": 1, "present_usns": ["001"], "absent_usns": []},
    )
    assert r_fut.status_code in (400, 422)

    with Session(engine) as db:
        assert db.query(Attendance).count() == 0
        assert db.query(AttendanceAuditLog).count() == 0


def test_sync_insert_update_audit_period_records_summary_and_lock_guard(att_env):
    client, engine, headers, c1_id, _, _, student_ids = att_env
    fac = headers["faculty"]
    today = dt.date.today().isoformat()

    # 1. Insert Present (including status_overrides + ambiguous resolution) and Absent for period 2
    r_sync = client.post(
        "/api/attendance/sync",
        headers=fac,
        json={
            "course_id": c1_id,
            "date": today,
            "period": 2,
            "present_usns": ["001", "02", "005"],
            "absent_usns": ["003", "004"],
            "resolutions": {"02": student_ids["3BR25AI002"]},
            "status_overrides": {"3BR25AI005": "Late"},
            "reason_by_usn": {"3BR25AI003": "Medical"},
        },
    )
    assert r_sync.status_code == 200, r_sync.text
    sj = r_sync.json()
    assert sj["course_id"] == c1_id
    assert sj["date"] == today
    assert sj["period"] == 2
    assert sj["present_saved"] == 3
    assert sj["absent_saved"] == 2
    assert sj["inserted"] == 5
    assert sj["updated"] == 0
    assert sj["total_synced"] == 5
    assert {r["usn"]: r["status"] for r in sj["present_records"]} == {
        "3BR25AI001": "Present",
        "3BR25AI002": "Present",
        "3BR25AI005": "Late",
    }
    assert {r["usn"]: r["status"] for r in sj["absent_records"]} == {
        "3BR25AI003": "Absent",
        "3BR25AI004": "Absent",
    }

    # 2. Sync period 3 on the same date with different statuses
    r_p3 = client.post(
        "/api/attendance/sync",
        headers=fac,
        json={
            "course_id": c1_id,
            "date": today,
            "period": 3,
            "present_usns": ["003"],
            "absent_usns": ["001"],
        },
    )
    assert r_p3.status_code == 200, r_p3.text

    # 3. Verify GET /api/attendance/records?period=... isolates periods cleanly
    recs_p2 = client.get(f"/api/attendance/records?course_id={c1_id}&date={today}&period=2", headers=fac)
    assert recs_p2.status_code == 200
    assert {r["usn"]: r["status"] for r in recs_p2.json()} == {
        "3BR25AI001": "Present",
        "3BR25AI002": "Present",
        "3BR25AI003": "Absent",
        "3BR25AI004": "Absent",
        "3BR25AI005": "Late",
    }
    recs_p3 = client.get(f"/api/attendance/records?course_id={c1_id}&date={today}&period=3", headers=fac)
    assert recs_p3.status_code == 200
    assert {r["usn"]: r["status"] for r in recs_p3.json()} == {
        "3BR25AI001": "Absent",
        "3BR25AI003": "Present",
    }

    # 4. Update existing period 2 records via sync -> creates AttendanceAuditLog
    r_upd = client.post(
        "/api/attendance/sync",
        headers=fac,
        json={
            "course_id": c1_id,
            "date": today,
            "period": 2,
            "present_usns": ["001", "003"],
            "absent_usns": ["002"],
        },
    )
    assert r_upd.status_code == 200, r_upd.text
    uj = r_upd.json()
    assert uj["updated"] == 3
    assert uj["inserted"] == 0

    with Session(engine) as db:
        logs = db.query(AttendanceAuditLog).filter(AttendanceAuditLog.course_id == c1_id).all()
        changes = {(l.student_id, l.old_status, l.new_status) for l in logs}
        assert (student_ids["3BR25AI003"], "Absent", "Present") in changes
        assert (student_ids["3BR25AI002"], "Present", "Absent") in changes

    # 5. Verify GET /api/courses/{id}/summary matches DB state
    summary_r = client.get(f"/api/courses/{c1_id}/summary", headers=fac)
    assert summary_r.status_code == 200
    by_usn = {row["usn"]: row for row in summary_r.json()}
    # 3BR25AI001: P2 Present, P3 Absent -> 1/2 = 50%
    assert by_usn["3BR25AI001"]["attended"] == 1
    assert by_usn["3BR25AI001"]["total_classes"] == 2
    assert by_usn["3BR25AI001"]["attendance_pct"] == 50.0
    # 3BR25AI003: P2 updated to Present, P3 Present -> 2/2 = 100%
    assert by_usn["3BR25AI003"]["attended"] == 2
    assert by_usn["3BR25AI003"]["total_classes"] == 2

    # 6. Lock guard on /api/attendance/sync AND /api/attendance (atomic: zero partial writes)
    lock_r = client.post(f"/api/courses/{c1_id}/attendance/lock?date={today}", headers=fac)
    assert lock_r.status_code == 200

    # Attempt to change locked 3BR25AI001 (Present -> Absent) along with unlocked/new 3BR25AI102
    r_locked_sync = client.post(
        "/api/attendance/sync",
        headers=fac,
        json={
            "course_id": c1_id,
            "date": today,
            "period": 2,
            "present_usns": ["3BR25AI102"],
            "absent_usns": ["3BR25AI001"],
        },
    )
    assert r_locked_sync.status_code == 400
    assert "locked" in r_locked_sync.text.lower()

    # Attempt via POST /api/attendance roll-call endpoint with period=2
    r_locked_rc = client.post(
        "/api/attendance",
        headers=fac,
        json={
            "course_id": c1_id,
            "date": today,
            "period": 2,
            "records": [
                {"student_id": student_ids["3BR25AI102"], "status": "Present"},
                {"student_id": student_ids["3BR25AI001"], "status": "Absent"},
            ],
        },
    )
    assert r_locked_rc.status_code == 400

    # Verify atomic rollback: 3BR25AI102 was NOT inserted for period 2, and 3BR25AI001 remains Present
    with Session(engine) as db:
        row_102 = (
            db.query(Attendance)
            .filter(
                Attendance.course_id == c1_id,
                Attendance.student_id == student_ids["3BR25AI102"],
                Attendance.period == 2,
            )
            .first()
        )
        assert row_102 is None
        row_001 = (
            db.query(Attendance)
            .filter(
                Attendance.course_id == c1_id,
                Attendance.student_id == student_ids["3BR25AI001"],
                Attendance.period == 2,
            )
            .first()
        )
        assert row_001 is not None and row_001.status == "Present"
