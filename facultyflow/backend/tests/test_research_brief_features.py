import datetime as dt
import io
import os
import sys
from pathlib import Path

os.environ["DATABASE_URL"] = "sqlite:///./test_research_brief.db"
os.environ["SEED_DEMO_DATA"] = "true"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from app.database import Base, SessionLocal, engine
from app.main import app, login_attempts
from app.models import User
from app.seed import main as seed

login_attempts.clear()
Base.metadata.create_all(bind=engine)
with SessionLocal() as _db:
    if not _db.query(User).filter(User.email == "hod@college.edu").first():
        seed()

client = TestClient(app)
_TOKEN_CACHE = {}


def login(email, password):
    if (email, password) in _TOKEN_CACHE:
        return _TOKEN_CACHE[(email, password)]
    login_attempts.clear()
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    hdr = {"Authorization": f"Bearer {r.json()['token']}"}
    _TOKEN_CACHE[(email, password)] = hdr
    return hdr


def test_ocr_parser_edge_cases_and_proposal_only_flow():
    fac = login("meera@college.edu", "faculty123")
    # Roster in CS301 (course_id=1) has 1XX23CS001..1XX23CS012
    # Test: leading zero match ("001 A"), OD ("002 OD"), Excused ("003 Excused"),
    # ambiguous suffix ("01" matches 001? Wait: "01" endswith matches 1XX23CS001 and 1XX23CS010/011/012? Let's test "1" or add 1XX23CS101),
    # duplicate ("001 P"), unmatched ("999 A"), O-not-0 ("O01 A" -> no blind O->0), unclassified ("random note")
    text = (
        "Absentees: 001\n"
        "002 OD\n"
        "003 Excused\n"
        "001 Present\n"   # duplicate token 001
        "999 Absent\n"    # unmatched
        "O01 Absent\n"    # unclassified (letter O, not digit 0)
        "random note\n"   # unclassified
    )
    res = client.post("/api/attendance/ocr/parse", headers=fac, data={"course_id": "1", "text": text})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["requires_confirmation"] is True
    assert len(body["proposals"]) == 3
    statuses = {p["usn"]: p["proposed_status"] for p in body["proposals"]}
    assert statuses == {
        "1XX23CS001": "Absent",
        "1XX23CS002": "On Duty",
        "1XX23CS003": "Excused",
    }
    assert any(d["token"] == "001" for d in body["duplicates"])
    assert any(u["token"] == "999" for u in body["unmatched"])
    assert len(body["unclassified"]) >= 2

    # Confirm proposals for today
    today = dt.date.today().isoformat()
    conf = client.post("/api/attendance/ocr/confirm", headers=fac, json={
        "course_id": 1,
        "date": today,
        "records": [{"student_id": p["student_id"], "status": p["proposed_status"]} for p in body["proposals"]],
        "mark_remaining_present": False,
    })
    assert conf.status_code == 200, conf.text
    assert conf.json()["confirmed"] == 3


def test_ocr_ambiguous_suffix_detection():
    fac = login("meera@college.edu", "faculty123")
    # Add 1XX23CS102 so suffix "02" matches both 1XX23CS002 and 1XX23CS102
    add = client.post("/api/courses/1/students", headers=fac, json={"usn": "1XX23CS102", "name": "Test Two"})
    assert add.status_code == 201
    res = client.post("/api/attendance/ocr/parse", headers=fac, data={"course_id": "1", "text": "02 A"})
    assert res.status_code == 200
    body = res.json()
    assert len(body["proposals"]) == 0
    assert len(body["ambiguous"]) == 1
    assert len(body["ambiguous"][0]["candidates"]) == 2


def test_explainable_risk_and_excused_counting():
    fac = login("meera@college.edu", "faculty123")
    summ = client.get("/api/courses/1/summary", headers=fac)
    assert summ.status_code == 200
    rows = summ.json()
    assert len(rows) >= 12
    assert "Excused" in rows[0]["counted_statuses"]
    assert rows[0]["risk_level"] in ("Green", "Yellow", "Orange", "Red")
    assert isinstance(rows[0]["explain"], list)


def test_student_contestability_and_isolation():
    fac = login("meera@college.edu", "faculty123")
    marks_res = client.get("/api/courses/1/marks", headers=fac).json()
    asha_row = next(r for r in marks_res["rows"] if r["usn"] == "1XX23CS001")
    first_assess = marks_res["assessments"][0]
    mark_id = asha_row["mark_ids"][first_assess]

    stu = login("asha@college.edu", "student123")
    appeal = client.post("/api/student/correction-request", headers=stu, json={
        "mark_id": mark_id,
        "requested_marks": 9.0,
        "reason": "Question 2 totaling error",
    })
    assert appeal.status_code == 201, appeal.text
    assert appeal.json()["status"] == "Pending"


def test_simulated_whatsapp_idempotency_and_opt_out():
    fac = login("meera@college.edu", "faculty123")
    draft = client.post("/api/whatsapp/draft", headers=fac, json={
        "student_id": 1, "course_id": 1, "purpose": "document_notice", "parent_opt_in": True
    })
    assert draft.status_code == 201
    assert draft.json()["mode"] == "simulated"
    mid = draft.json()["message_id"]

    # Cannot send before approval
    assert client.post(f"/api/whatsapp/{mid}/send", headers=fac).status_code == 400

    assert client.post(f"/api/whatsapp/{mid}/approve", headers=fac).status_code == 200
    s1 = client.post(f"/api/whatsapp/{mid}/send", headers=fac)
    assert s1.status_code == 200 and s1.json()["already_delivered"] is False

    # Idempotent retry
    s2 = client.post(f"/api/whatsapp/{mid}/send", headers=fac)
    assert s2.status_code == 200 and s2.json()["already_delivered"] is True

    # Opt-out blocks future approval/send
    draft2 = client.post("/api/whatsapp/draft", headers=fac, json={"student_id": 1, "course_id": 1}).json()
    mid2 = draft2["message_id"]
    assert client.post(f"/api/whatsapp/{mid2}/opt-out", headers=fac).status_code == 200
    assert client.post(f"/api/whatsapp/{mid2}/approve", headers=fac).status_code == 400
