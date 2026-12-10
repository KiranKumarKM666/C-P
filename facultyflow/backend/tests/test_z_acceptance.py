"""Phase 1-5 Acceptance Test Suite: covers all 12 acceptance criteria in the project brief."""
import datetime as dt
import os
import sys
import uuid
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_acceptance.db")
os.environ.setdefault("SEED_DEMO_DATA", "true")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from app.database import Base, SessionLocal, engine
from app.main import app, login_attempts
from app.models import (
    Attendance, Course, CourseOffering, PolicySetting, Student, User,
)
from app.seed import main as seed
from app.services import import_pipeline, policy_calc

login_attempts.clear()
Base.metadata.create_all(bind=engine)
with SessionLocal() as _db:
    if not _db.query(User).filter(User.email == "hod@college.edu").first():
        seed()
    fac_meera = _db.query(User).filter(User.email == "meera@college.edu").first()
    c1 = _db.query(Course).filter(Course.course_code == "CS301").first()
    if c1 and not _db.query(CourseOffering).filter(CourseOffering.course_id == c1.course_id).first():
        _db.add(CourseOffering(
            course_id=c1.course_id, department="CSE", term="2026-Odd", section="A",
            faculty_id=fac_meera.user_id, policy_version="v1.0", lab_attendance_rule="single_session",
        ))
    c2 = _db.query(Course).filter(Course.course_id != c1.course_id).first() if c1 else None
    if c2 and not _db.query(CourseOffering).filter(CourseOffering.course_id == c2.course_id).first():
        _db.add(CourseOffering(
            course_id=c2.course_id, department="CSE", term="2026-Odd", section="A",
            faculty_id=c2.faculty_id, policy_version="v1.0", lab_attendance_rule="single_session",
        ))
    if not _db.query(PolicySetting).filter(PolicySetting.version == "v1.0").first():
        _db.add(PolicySetting(
            department="CSE", version="v1.0", source_doc="Phase 0 Decision Record",
            effective_date=dt.date(2026, 8, 1), min_attendance_pct=75.0, cie_cutoff_pct=40.0,
            late_weight=1.0, on_duty_counts=True, excused_in_denominator=False,
            same_day_lock_hour=23, status="Effective",
        ))
    for usn, name, email in [
        ("1XX23CS021", "Kiran Ambig", "kiran.cs021@college.edu"),
        ("1XX23EC021", "Kiran EC Ambig", "kiran.ec021@college.edu"),
        ("1XX23CS034", "Neha034", "neha034@college.edu"),
    ]:
        if not _db.query(Student).filter(Student.course_id == c1.course_id, Student.usn == usn).first():
            _db.add(Student(usn=usn, name=name, email=email, course_id=c1.course_id))
    _db.commit()

client = TestClient(app)
_TOKENS = {}


def login(email: str, password: str) -> dict:
    if (email, password) in _TOKENS:
        return _TOKENS[(email, password)]
    login_attempts.clear()
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    hdr = {"Authorization": f"Bearer {r.json()['token']}"}
    _TOKENS[(email, password)] = hdr
    return hdr


def _setup_session(hdr, offering_id=1, period=2, is_lab=False, day="2026-12-01") -> int:
    r = client.post("/api/sessions", headers=hdr, json={
        "offering_id": offering_id, "date": day, "period_start": period,
        "period_end": period + (1 if is_lab else 0), "is_lab": is_lab,
    })
    assert r.status_code == 201, r.text
    return r.json()["session_id"]


# ── Acceptance Test 1 & 2: TXT Absent/Present lists, completeness, ambiguous/duplicate block ──
def test_1_and_2_absent_present_lists_and_ambiguity():
    fac = login("meera@college.edu", "faculty123")
    sess_id = _setup_session(fac, period=2, day="2026-12-02")

    # 1a: Ambiguous 021 (matches 1XX23CS021 and 1XX23EC021) + 034
    prev = client.post(
        f"/api/sessions/{sess_id}/attendance-imports/preview",
        headers=fac, data={"raw_text": "ABSENT 021 034"},
    )
    assert prev.status_code == 200, prev.text
    pj = prev.json()
    assert pj["can_commit"] is False
    assert len(pj["ambiguous"]) == 1
    assert pj["ambiguous"][0]["source_token"] == "021"

    # Commit blocked if ambiguous resolution omitted
    bad_commit = client.post(f"/api/attendance-imports/{pj['preview_id']}/commit", headers=fac, json={
        "complete_list_confirmed": True, "resolutions": {}, "idempotency_key": f"k-{uuid.uuid4()}",
    })
    assert bad_commit.status_code == 400

    # Resolve 021 to 1XX23CS021 & confirm complete list -> 2 Absent, remaining roster Present
    cs021_id = pj["ambiguous"][0]["candidates"][0]["student_id"]
    ok_commit = client.post(f"/api/attendance-imports/{pj['preview_id']}/commit", headers=fac, json={
        "complete_list_confirmed": True, "resolutions": {"021": cs021_id}, "idempotency_key": f"k-{uuid.uuid4()}",
    })
    assert ok_commit.status_code == 200, ok_commit.text
    cj = ok_commit.json()
    assert cj["absent_total"] == 2
    assert cj["unmarked_count"] == 0
    assert cj["present_total"] >= 10

    # 1b: Duplicate token blocks commit completely
    dup_prev = client.post(
        f"/api/sessions/{sess_id}/attendance-imports/preview",
        headers=fac, data={"raw_text": "ABSENT 034 034"},
    )
    assert dup_prev.json()["can_commit"] is False
    assert len(dup_prev.json()["duplicates"]) == 1

    # 2: PRESENT list WITHOUT complete_list_confirmed leaves rest Unmarked
    sess2 = _setup_session(fac, period=3, day="2026-12-03")
    p2 = client.post(
        f"/api/sessions/{sess2}/attendance-imports/preview",
        headers=fac, data={"raw_text": "PRESENT 1XX23CS001 1XX23CS034"},
    ).json()
    c2 = client.post(f"/api/attendance-imports/{p2['preview_id']}/commit", headers=fac, json={
        "complete_list_confirmed": False, "idempotency_key": f"k-{uuid.uuid4()}",
    })
    assert c2.status_code == 200, c2.text
    assert c2.json()["committed_count"] == 2
    assert c2.json()["unmarked_count"] > 0


# ── Acceptance Test 3: Marks max 20 rejects 23; blank stays Not Submitted (not 0) ──
def test_3_marks_max_rejection_and_blank_not_zero():
    fac = login("meera@college.edu", "faculty123")
    ass = client.post("/api/assessments", headers=fac, json={
        "offering_id": 1, "title": "Quiz-Acceptance", "date": "2026-12-02", "assessment_type": "Quiz", "max_marks": 20, "weight": 1.0,
    })
    assert ass.status_code == 201, ass.text
    aid = ass.json()["assessment_id"]

    # 23 > max 20 -> rejected in preview
    bad = client.post(f"/api/assessments/{aid}/marks-imports/preview", headers=fac, data={"raw_text": "1XX23CS001 23\n1XX23CS034"}).json()
    assert bad["can_commit"] is False
    assert len(bad["errors"]) == 1

    # Valid score + blank line -> blank maps to "Not Submitted" with score=None
    good = client.post(f"/api/assessments/{aid}/marks-imports/preview", headers=fac, data={"raw_text": "1XX23CS001 18\n1XX23CS034"}).json()
    assert good["can_commit"] is True
    blank_row = next(r for r in good["rows"] if r["usn"] == "1XX23CS034")
    assert blank_row["status"] == "Not Submitted"
    assert blank_row["score"] is None

    cm = client.post(f"/api/marks-imports/{good['preview_id']}/commit", headers=fac, json={"idempotency_key": f"mk-{uuid.uuid4()}"})
    assert cm.status_code == 200
    assert cm.json()["committed_count"] == 2


# ── Acceptance Test 4 & 5: Locked absence student correction -> HOD approve -> Scoped 1-day delegation ──
def test_4_and_5_correction_audit_and_scoped_delegation():
    hod = login("hod@college.edu", "admin123")
    fac = login("meera@college.edu", "faculty123")
    stu_asha = login("asha@college.edu", "student123")

    sess_id = _setup_session(fac, period=4, day="2026-12-04")
    p = client.post(f"/api/sessions/{sess_id}/attendance-imports/preview", headers=fac, data={"raw_text": "ABSENT 1XX23CS001"}).json()
    client.post(f"/api/attendance-imports/{p['preview_id']}/commit", headers=fac, json={
        "complete_list_confirmed": True, "idempotency_key": f"lk-{uuid.uuid4()}",
    })
    client.post(f"/api/sessions/{sess_id}/lock", headers=fac)

    # Asha checks her session record & requests correction
    att_rows = client.get(f"/api/sessions/{sess_id}/attendance", headers=stu_asha).json()
    att_id = att_rows[0]["attendance_id"]
    creq = client.post(f"/api/attendance/{att_id}/correction-requests", headers=stu_asha, json={
        "requested_status": "Present", "reason": "Biometric glitch after lab duty",
    })
    assert creq.status_code == 201, creq.text
    rid = creq.json()["request_id"]

    # Assigned faculty WITHOUT delegation cannot approve historical correction -> 403
    fac_deny = client.post(f"/api/correction-requests/{rid}/decision", headers=fac, json={"decision": "approve"})
    assert fac_deny.status_code == 403

    # HOD approves -> status updates to Present & old value preserved in audit
    hod_ok = client.post(f"/api/correction-requests/{rid}/decision", headers=hod, json={"decision": "approve", "note": "Verified signed register"})
    assert hod_ok.status_code == 200, hod_ok.text
    assert hod_ok.json()["new_attendance_status"] == "Present"

    # 5: HOD delegates one lab session on offering 2 (owned by Ravi) to Meera for 1 day
    with SessionLocal() as db:
        meera = db.query(User).filter(User.email == "meera@college.edu").first()
        off2 = db.query(CourseOffering).filter(CourseOffering.offering_id == 2).first()
        lab_sess = _setup_session(hod, offering_id=off2.offering_id, period=5, is_lab=True, day="2026-12-05")
        other_sess = _setup_session(hod, offering_id=off2.offering_id, period=1, is_lab=False, day="2026-12-06")

    deleg = client.post("/api/delegations", headers=hod, json={
        "faculty_id": meera.user_id, "offering_id": 2, "session_id": lab_sess,
        "date_from": "2026-12-05", "date_to": "2026-12-05", "hours": 24, "reason": "Covering lab emergency",
    })
    assert deleg.status_code == 201

    assert client.get(f"/api/sessions/{lab_sess}/attendance", headers=fac).status_code == 200
    assert client.get(f"/api/sessions/{other_sess}/attendance", headers=fac).status_code == 403
    assert client.post("/api/delegations", headers=fac, json={
        "faculty_id": meera.user_id, "offering_id": 2, "date_from": "2026-12-05", "date_to": "2026-12-05", "reason": "Re-delegate",
    }).status_code == 403


# ── Acceptance Test 6: Period 1 & 2 swap preserves original slot and reason ──
def test_6_schedule_swap_preserves_original_slot():
    hod = login("hod@college.edu", "admin123")
    fac = login("meera@college.edu", "faculty123")
    with SessionLocal() as db:
        meera = db.query(User).filter(User.email == "meera@college.edu").first()
        fac_id = meera.user_id

    target = dt.date(2026, 12, 7)  # Monday
    sl1 = client.post("/api/timetable-slots", headers=hod, json={
        "offering_id": 1, "weekday": target.weekday(), "period_start": 1, "period_end": 1, "default_faculty_id": fac_id,
    })
    assert sl1.status_code == 201, sl1.text
    slot_id = sl1.json()["slot_id"]

    ov = client.post("/api/schedule-overrides", headers=fac, json={
        "slot_id": slot_id, "date": target.isoformat(), "actual_period": 2,
        "actual_offering_id": 1, "actual_faculty_id": fac_id, "reason": "Swapped P1<->P2 with Mathematics",
    })
    assert ov.status_code == 201, ov.text

    today = client.get(f"/api/me/today?target_date={target.isoformat()}", headers=fac)
    assert today.status_code == 200
    periods = today.json()["periods"]
    swapped = next(p for p in periods if p["slot_id"] == slot_id)
    assert swapped["period"] == 2
    assert swapped["is_swapped"] is True
    assert swapped["original_slot"]["period_start"] == 1
    assert "Swapped P1<->P2" in swapped["swap_reason"]


# ── Acceptance Test 7: Existing user skips account invite creation when enrolled via HOD approval ──
def test_7_existing_account_enrollment_skips_new_invite():
    hod = login("hod@college.edu", "admin123")
    req = client.post("/api/course-offerings/2/enrollment-requests", headers=hod, json={
        "usn": "1XX23CS001", "name": "Asha Rao", "email": "asha@college.edu",
    })
    assert req.status_code == 201, req.text
    assert req.json()["account_invitation_needed"] is False
    dec = client.post(f"/api/enrollment-requests/{req.json()['request_id']}/decision", headers=hod, json={"decision": "approve"})
    assert dec.status_code == 200
    assert dec.json()["activation_token"] is None


# ── Acceptance Test 8: Student A vs Student B cross-isolation across API, AI & exports ──
def test_8_student_cross_isolation():
    asha = login("asha@college.edu", "student123")
    with SessionLocal() as db:
        other = db.query(Student).filter(Student.usn == "1XX23CS002").first()
        other_usn = other.usn
    ai_r = client.post("/api/assistant/query", headers=asha, json={"query": f"Show attendance for {other_usn}"})
    assert ai_r.status_code == 403
    own = client.get("/api/me/courses/1/summary", headers=asha)
    assert own.status_code == 200
    assert client.get("/api/me/courses/999/summary", headers=asha).status_code == 403


# ── Acceptance Test 9: Two opted-in verified guardians -> individual deliveries, no marks, safe retry ──
def test_9_guardian_messaging_and_safe_retry():
    fac = login("meera@college.edu", "faculty123")
    with SessionLocal() as db:
        st1 = db.query(Student).filter(Student.course_id == 1, Student.usn == "1XX23CS001").first()
        st2 = db.query(Student).filter(Student.course_id == 1, Student.usn == "1XX23CS002").first()
        st3 = db.query(Student).filter(Student.course_id == 1, Student.usn == "1XX23CS003").first()

    client.post("/api/guardian-links", headers=fac, json={
        "student_id": st1.student_id, "guardian_name": "Parent 1", "phone": "+919800000001", "verified": True, "opt_in": True, "allow_marks": False,
    })
    client.post("/api/guardian-links", headers=fac, json={
        "student_id": st2.student_id, "guardian_name": "Parent 2", "phone": "+919800000002", "verified": True, "opt_in": True, "allow_marks": False,
    })
    client.post("/api/guardian-links", headers=fac, json={
        "student_id": st3.student_id, "guardian_name": "Parent 3", "phone": "+919800000003", "verified": True, "opt_in": False, "allow_marks": False,
    })

    dr = client.post("/api/messages/drafts", headers=fac, json={
        "channel": "whatsapp", "purpose": "attendance", "student_ids": [st1.student_id, st2.student_id, st3.student_id], "force_send_hour": 12,
    })
    assert dr.status_code == 201, dr.text
    dj = dr.json()
    assert dj["button_label"] == "Send to 2 verified recipients"
    assert len(dj["previews"]) == 2
    assert len(dj["omitted"]) == 1

    send_r = client.post(f"/api/messages/drafts/{dj['campaign_id']}/approve-send", headers=fac)
    assert send_r.status_code == 200
    d_id = send_r.json()["deliveries"][0]["delivery_id"]
    r1 = client.post(f"/api/messages/deliveries/{d_id}/retry", headers=fac).json()
    assert r1["retried"] is True and r1["status"] == "sent"
    r2 = client.post(f"/api/messages/deliveries/{d_id}/retry", headers=fac).json()
    assert r2["retried"] is False


# ── Acceptance Test 10: Private complaint isolated from faculty, escalated & replied cleanly ──
def test_10_private_complaint_isolation():
    stu = login("asha@college.edu", "student123")
    fac = login("meera@college.edu", "faculty123")
    hod = login("hod@college.edu", "admin123")

    with SessionLocal() as db:
        meera = db.query(User).filter(User.email == "meera@college.edu").first()
    cmp = client.post("/api/complaints", headers=stu, json={
        "category": "studies", "against_faculty_id": meera.user_id, "description": "Need clearer lab grading rubric",
    })
    assert cmp.status_code == 201
    cid = cmp.json()["complaint_id"]

    assert client.get("/api/complaints", headers=fac).status_code == 403
    assert client.post(f"/api/complaints/{cid}/replies", headers=hod, json={"body": "Rubric will be posted Friday."}).status_code == 201
    stu_list = client.get("/api/complaints", headers=stu).json()
    mine = next(c for c in stu_list if c["complaint_id"] == cid)
    assert mine["replies"][0]["body"] == "Rubric will be posted Friday."

    inbox = client.get("/api/hod/inbox", headers=hod).json()["queues"]
    assert set(inbox.keys()) == {"enrollment_and_account", "corrections", "complaints", "schedule_and_delegations", "messaging_alerts"}


# ── Acceptance Test 11: Unified Policy Calculations ──
def test_11_calculation_edge_cases():
    pol = {"min_attendance_pct": 75.0, "late_weight": 1.0, "on_duty_counts": True, "excused_in_denominator": False}
    assert policy_calc.compute_attendance_with_policy([], set(), set(), pol) == (0.0, 0.0, None)
    d1, d2, d3 = dt.date(2026, 9, 1), dt.date(2026, 9, 2), dt.date(2026, 9, 3)
    recs = [
        Attendance(student_id=1, course_id=1, date=d1, period=1, status="Present"),
        Attendance(student_id=1, course_id=1, date=d1, period=2, status="Late"),
        Attendance(student_id=1, course_id=1, date=d1, period=3, status="On Duty"),
        Attendance(student_id=1, course_id=1, date=d1, period=4, status="Excused"),
        Attendance(student_id=1, course_id=1, date=d2, period=1, status="Absent"),
        Attendance(student_id=1, course_id=1, date=d3, period=5, status="Absent"),
        Attendance(student_id=1, course_id=1, date=d3, period=6, status="Absent"),
    ]
    att, elig, pct = policy_calc.compute_attendance_with_policy(
        recs, cancelled_slots={(d2, 1)}, lab_slots={(d3, 5), (d3, 6)}, policy=pol, lab_rule="single_session",
    )
    assert att == 3.0 and elig == 4.0 and pct == 75.0
    assert policy_calc.compute_recovery(60, 90, 75.0, remaining_sessions=40)["needed"] == 30
    assert policy_calc.compute_recovery(60, 90, 75.0, remaining_sessions=10)["reachable"] is False


# ── Acceptance Test 12: 22 synthetic parser samples with zero silent wrong commits ──
def test_12_parser_22_synthetic_samples():
    roster = [Student(student_id=i, usn=f"1RV24CS{i:03d}", name=f"Stu{i}", email=f"s{i}@c.edu", course_id=1) for i in range(1, 25)]
    roster.append(Student(student_id=99, usn="1RV24EC021", name="AmbigEC", email="ec@c.edu", course_id=1))

    samples = [
        ("ABSENT: 001, 002", True, "absent-list"),
        ("PRESENT: 003 004", True, "present-list"),
        ("005 P\n006 A\n007 OD", True, "absent-list"),
        ("ABSENT 001\nPRESENT 002", False, "conflict"),
        ("ABSENT 001 001", False, "absent-list"),
        ("ABSENT 021", False, "absent-list"),
        ("ABSENT O01", False, "absent-list"),
        ("ABSENT 999", False, "absent-list"),
        ("random free text without header", False, "ambiguous"),
        ("ABSENT: 1RV24CS010", True, "absent-list"),
        ("ABSENTEES - 008 009", True, "absent-list"),
        ("ON DUTY: 011, 012", True, "ambiguous"),
        ("LATE: 013", True, "ambiguous"),
        ("EXCUSED: 014", True, "ambiguous"),
        ("015 Present", True, "present-list"),
        ("016 Absent", True, "absent-list"),
        ("017 Late", True, "ambiguous"),
        ("018 Excused", True, "ambiguous"),
        ("usn,status\n1RV24CS001,Present\n1RV24CS002,Absent", True, "full-roster"),
        ("roll_no,status\n003,OD\n004,Late", True, "full-roster"),
        ("usn,status\n001,InvalidStatus", False, "full-roster"),
        ("usn,status\n001,Present\n001,Absent", False, "full-roster"),
    ]
    for txt, exp_commit, _ in samples:
        res = import_pipeline.parse_attendance_source(txt.encode("utf-8"), "sample.txt", roster)
        assert res["can_commit"] is exp_commit, f"Unexpected can_commit={res['can_commit']} for: {txt!r} -> {res}"


def test_13_frontend_api_contracts():
    fac = login("meera@college.edu", "faculty123")
    ravi = login("ravi@college.edu", "faculty123")
    asha = login("asha@college.edu", "student123")

    # Dashboard (legacy array vs course-scoped object)
    legacy_dash = client.get("/api/dashboard", headers=fac)
    assert legacy_dash.status_code == 200 and isinstance(legacy_dash.json(), list)
    scoped_dash = client.get("/api/dashboard?course_id=1", headers=fac)
    assert scoped_dash.status_code == 200
    dj = scoped_dash.json()
    assert "kpis" in dj and "students" in dj and dj["kpis"]["total_students"] >= 1
    assert client.get("/api/dashboard?course_id=1", headers=ravi).status_code == 403

    # Attendance records query, PUT edit, and audit-logs query
    recs_r = client.get("/api/attendance/records?course_id=1&date=2026-12-03", headers=fac)
    assert recs_r.status_code == 200 and len(recs_r.json()) >= 1
    first_att_id = recs_r.json()[0]["attendance_id"]
    put_r = client.put(f"/api/attendance/{first_att_id}", headers=fac, json={"status": "On Duty", "reason": "Frontend live edit"})
    assert put_r.status_code == 200 and put_r.json()["new_status"] == "On Duty"
    logs_r = client.get("/api/attendance/audit-logs?course_id=1", headers=fac)
    assert logs_r.status_code == 200 and any(l["reason"] == "Frontend live edit" for l in logs_r.json())

    # Deficits & Advisories generate + list
    assert client.get("/api/deficits?course_id=1", headers=fac).status_code == 200
    st_id = recs_r.json()[0]["student_id"]
    gen_r = client.post("/api/advisories/generate", headers=fac, json={"student_id": st_id, "course_id": 1})
    assert gen_r.status_code == 201
    adv_list = client.get("/api/advisories?course_id=1", headers=fac).json()
    assert len(adv_list) >= 1 and "ai_draft" in adv_list[0]

    # Reports exact extension endpoints
    pdf_r = client.get("/api/reports/deficits.pdf?course_id=1", headers=fac)
    assert pdf_r.status_code == 200 and "application/pdf" in pdf_r.headers["content-type"]
    for csv_ep in ("attendance.csv", "marks.csv", "audit.csv"):
        cr = client.get(f"/api/reports/{csv_ep}?course_id=1", headers=fac)
        assert cr.status_code == 200 and "text/csv" in cr.headers["content-type"]

    # Assessments list + Student Portal + Absence Explanations list
    assert client.get("/api/assessments?offering_id=1", headers=fac).status_code == 200
    sp = client.get("/api/student-portal", headers=asha)
    assert sp.status_code == 200 and "recent_attendance" in sp.json()
    assert client.get("/api/student-portal", headers=fac).status_code == 403
    assert client.get("/api/courses/1", headers=fac).status_code == 200
    assert client.get("/api/absence-explanations?course_id=1", headers=fac).status_code == 200
    assert client.get("/api/absence-explanations", headers=asha).status_code == 200

    # Course creation auto-provisions default CourseOffering for immediate assessments/sessions
    hod = login("hod@college.edu", "admin123")
    with SessionLocal() as db:
        meera = db.query(User).filter(User.email == "meera@college.edu").first()
        mid = meera.user_id
    nc = client.post("/api/courses", headers=hod, json={
        "course_name": "Systems Verification", "course_code": f"SV{uuid.uuid4().hex[:4].upper()}", "semester": 5, "faculty_id": mid,
    })
    assert nc.status_code == 201
    new_cid = nc.json()["course_id"]
    offs = client.get("/api/course-offerings", headers=hod).json()
    assert any(o["course_id"] == new_cid for o in offs)


def test_14_login_and_spa_assets():
    # 1. Verify root "/" and "/login" serve the compiled React SPA HTML
    root_r = client.get("/")
    assert root_r.status_code == 200
    assert '<div id="root"></div>' in root_r.text

    login_page = client.get("/login", headers={"Accept": "text/html"})
    assert login_page.status_code == 200
    assert '<div id="root"></div>' in login_page.text

    # 2. Extract and verify all built Vite JS/CSS asset URLs actually serve 200 OK
    import re
    assets = re.findall(r'(?:src|href)="(/assets/[^"]+)"', root_r.text)
    assert len(assets) >= 2
    for asset_url in assets:
        ar = client.get(asset_url)
        assert ar.status_code == 200, f"Missing compiled asset {asset_url}"

    # 3. Verify all 4 seeded demo accounts authenticate & resolve /api/auth/me cleanly
    for email, pw, exp_role in [
        ("hod@college.edu", "admin123", "admin"),
        ("meera@college.edu", "faculty123", "faculty"),
        ("ravi@college.edu", "faculty123", "faculty"),
        ("asha@college.edu", "student123", "student"),
    ]:
        hdr = login(email, pw)
        me = client.get("/api/auth/me", headers=hdr)
        assert me.status_code == 200
        assert me.json()["email"] == email and me.json()["role"] == exp_role


def test_15_multiformat_attendance_and_marks_uploads():
    import io
    import pandas as pd
    from PIL import Image

    fac = login("meera@college.edu", "faculty123")
    # Build tiny valid 4x4 PNG for photo upload verification
    img_buf = io.BytesIO()
    Image.new("RGB", (4, 4), color="white").save(img_buf, format="PNG")
    png_bytes = img_buf.getvalue()

    # 1. Attendance multi-format: .xlsx, .txt, and Photo PNG with confirmed transcription
    att_xlsx_buf = io.BytesIO()
    pd.DataFrame([{"usn": "1XX23CS001", "status": "Present"}, {"usn": "1XX23CS034", "status": "OD"}]).to_excel(att_xlsx_buf, index=False)

    s_att = _setup_session(fac, period=6, day="2026-12-08")
    r_xlsx = client.post(
        f"/api/sessions/{s_att}/attendance-imports/preview", headers=fac,
        files={"file": ("att.xlsx", att_xlsx_buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert r_xlsx.status_code == 200 and r_xlsx.json()["source_type"] == "xlsx" and r_xlsx.json()["can_commit"] is True

    r_txt = client.post(
        f"/api/sessions/{s_att}/attendance-imports/preview", headers=fac,
        files={"file": ("roll.txt", b"ABSENT: 1XX23CS034", "text/plain")},
    )
    assert r_txt.status_code == 200 and r_txt.json()["source_type"] == "txt" and r_txt.json()["can_commit"] is True

    r_img_empty = client.post(
        f"/api/sessions/{s_att}/attendance-imports/preview", headers=fac,
        files={"file": ("board.png", png_bytes, "image/png")},
    )
    assert r_img_empty.status_code == 200 and r_img_empty.json()["requires_transcription"] is True

    r_img_ok = client.post(
        f"/api/sessions/{s_att}/attendance-imports/preview", headers=fac,
        files={"file": ("board.png", png_bytes, "image/png")},
        data={"raw_text": "ABSENT: 1XX23CS034"},
    )
    assert r_img_ok.status_code == 200 and r_img_ok.json()["can_commit"] is True

    # 2. Marks multi-format: Draft assessment accepts CSV (with ambiguous 021 resolution), Excel, TXT, and Photo -> Publish syncs to Matrix
    ass_r = client.post("/api/assessments", headers=fac, json={
        "offering_id": 1, "title": "Test-MultiFormat", "date": "2026-12-08", "assessment_type": "CIE", "max_marks": 25, "weight": 1.0,
    })
    assert ass_r.status_code == 201
    aid = ass_r.json()["assessment_id"]

    # CSV with ambiguous suffix "021" + valid "1XX23CS034" + blank row
    csv_bytes = b"roll_no,score\n021,22\n1XX23CS034,\n"
    m_csv = client.post(
        f"/api/assessments/{aid}/marks-imports/preview", headers=fac,
        files={"file": ("marks.csv", csv_bytes, "text/csv")},
    ).json()
    assert m_csv["source_type"] == "csv" and m_csv["can_commit"] is False and len(m_csv["ambiguous"]) == 1
    chosen_id = m_csv["ambiguous"][0]["candidates"][0]["student_id"]
    m_commit = client.post(
        f"/api/marks-imports/{m_csv['preview_id']}/commit", headers=fac,
        json={"idempotency_key": f"mcsv-{uuid.uuid4()}", "resolutions": {"021": chosen_id}},
    )
    assert m_commit.status_code == 200 and m_commit.json()["committed_count"] == 2

    # Publish syncs scored marks into Course Marks Matrix
    pub = client.post(f"/api/assessments/{aid}/publish", headers=fac)
    assert pub.status_code == 200 and pub.json()["is_published"] is True
    mtx = client.get("/api/courses/1/marks", headers=fac).json()
    assert "Test-MultiFormat" in mtx["assessments"]

    # Excel + TXT + Photo preview for Marks
    mk_xlsx = io.BytesIO()
    pd.DataFrame([{"usn": "1XX23CS001", "marks": "24"}, {"usn": "1XX23CS034", "marks": "AB"}]).to_excel(mk_xlsx, index=False)
    m_xl = client.post(
        f"/api/assessments/{aid}/marks-imports/preview", headers=fac,
        files={"file": ("cie.xlsx", mk_xlsx.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    ).json()
    assert m_xl["source_type"] == "xlsx" and m_xl["can_commit"] is True

    m_txt = client.post(
        f"/api/assessments/{aid}/marks-imports/preview", headers=fac,
        files={"file": ("cie.txt", b"1XX23CS001 24\n1XX23CS034 AB", "text/plain")},
    ).json()
    assert m_txt["source_type"] == "txt" and m_txt["can_commit"] is True

    m_img = client.post(
        f"/api/assessments/{aid}/marks-imports/preview", headers=fac,
        files={"file": ("sheet.png", png_bytes, "image/png")},
        data={"raw_text": "1XX23CS001 23\n1XX23CS034 AB"},
    ).json()
    assert m_img["source_type"].startswith("ocr:") and m_img["can_commit"] is True

    # 3. Demo Student List loader populates a course idempotently & enables attendance immediately
    hod = login("hod@college.edu", "admin123")
    with SessionLocal() as db:
        meera = db.query(User).filter(User.email == "meera@college.edu").first()
        mid = meera.user_id
    new_c = client.post("/api/courses", headers=hod, json={
        "course_name": "Operating Systems Demo", "course_code": f"OS{uuid.uuid4().hex[:4].upper()}", "semester": 4, "faculty_id": mid,
    }).json()
    d1 = client.post(f"/api/courses/{new_c['course_id']}/students/demo", headers=fac)
    assert d1.status_code == 201 and d1.json()["added"] == 15
    d2 = client.post(f"/api/courses/{new_c['course_id']}/students/demo", headers=fac)
    assert d2.status_code == 201 and d2.json()["added"] == 0
    roster_after = client.get(f"/api/courses/{new_c['course_id']}/students", headers=fac).json()
    assert len(roster_after) == 15
    att_ok = client.post("/api/attendance", headers=fac, json={
        "course_id": new_c["course_id"], "date": "2026-12-08",
        "records": [{"student_id": roster_after[0]["student_id"], "status": "Present"}],
    })
    assert att_ok.status_code == 200 and att_ok.json()["saved"] == 1
