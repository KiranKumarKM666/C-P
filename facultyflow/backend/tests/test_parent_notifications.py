import hashlib
import hmac
import json
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.auth import create_token
from app.database import Base, get_db
from app.main import app
from app.models import Assessment, Course, CourseOffering, GuardianLink, MarkRecord, Student, User
from app.services.parent_notifications import ParentDelivery

# North American fictional-use number. This suite calls FacultyFlow only.
PHONE = "+12025550100"
API = "/api/parent-notifications"
WORKER = {"X-FacultyFlow-Worker-Key": "test-worker-key"}


@pytest.fixture()
def system(tmp_path, monkeypatch):
    overrides = {
        "PARENT_WHATSAPP_ENABLED": "true",
        "PARENT_WHATSAPP_NOTIFY_MARKS": "true",
        "PARENT_WHATSAPP_TIMEZONE": "UTC",
        "PARENT_WHATSAPP_WORKER_KEY": WORKER["X-FacultyFlow-Worker-Key"],
        "PARENT_WHATSAPP_APP_SECRET": "test-secret",
        "PARENT_WHATSAPP_PHONE_NUMBER_ID": "test-sender",
        "PARENT_ATTENDANCE_THRESHOLD": "75",
        "PARENT_ATTENDANCE_REMINDER_DAYS": "7",
    }
    for purpose in ("absence", "low_attendance", "marks_report", "performance", "intervention", "progress"):
        overrides[f"PARENT_TEMPLATE_{purpose.upper()}"] = f"test_{purpose}"
    for name, value in overrides.items():
        monkeypatch.setenv(name, value)

    engine = create_engine(f"sqlite:///{tmp_path / 'parent.db'}")
    Base.metadata.create_all(engine)

    def session():
        with Session(engine, autoflush=False) as db:
            yield db

    app.dependency_overrides[get_db] = session
    with Session(engine) as db:
        users = [User(name=role, role=role, email=f"{index}@example.test", password_hash="unused")
                 for index, role in enumerate(("admin", "faculty", "faculty", "student"))]
        db.add_all(users)
        db.flush()
        course = Course(course_name="Calculus", course_code="MA101", semester=1, faculty_id=users[1].user_id)
        db.add(course)
        db.flush()
        student = Student(name="Test Student", usn="TEST1", course_id=course.course_id)
        db.add(student)
        db.commit()
        headers = [{"Authorization": f"Bearer {create_token(user)}"} for user in users]
        identifiers = course.course_id, student.student_id
    try:
        with TestClient(app) as client:
            yield client, engine, headers, identifiers
    finally:
        del app.dependency_overrides[get_db]
        engine.dispose()


def register(client, admin, student, allow_marks=True):
    result = client.put(f"{API}/students/{student}/guardians", headers=admin, json={
        "guardian_name": "Test Guardian", "phone": PHONE, "consent_reference": "intake-test",
        "allow_marks": allow_marks, "quiet_hours_start": 0, "quiet_hours_end": 0,
    })
    assert result.status_code == 200
    return result.json()["link_id"]


def claim(client, kind):
    response = client.post(f"{API}/worker/claim/{kind}", headers=WORKER)
    assert response.status_code == 200, response.text
    return response.json()["jobs"]


def submit_attendance(client, faculty, course, student, status, period=1):
    response = client.post("/api/attendance", headers=faculty, json={
        "course_id": course, "date": (date.today() - timedelta(days=1)).isoformat(),
        "records": [{"student_id": student, "status": status}], "period": period,
    })
    assert response.status_code == 200, response.text


def receipt(client, job, status):
    body = json.dumps({"entry": [{"changes": [{"field": "messages", "value": {
        "metadata": {"phone_number_id": "test-sender"},
        "statuses": [{
            "id": "wamid.test", "recipient_id": PHONE[1:], "status": status,
            "biz_opaque_callback_data": job["claim_token"],
        }],
    }}]}]}).encode()
    signature = "sha256=" + hmac.new(b"test-secret", body, hashlib.sha256).hexdigest()
    assert client.post(f"{API}/meta", content=body).status_code == 401
    assert client.post(f"{API}/meta", content=body, headers={"X-Hub-Signature-256": signature}).status_code == 200


def test_absence_is_period_specific_and_signed_receipts_are_monotonic(system):
    client, _, (admin, faculty, outsider, student_user), (course, student) = system
    register(client, admin, student)
    submit_attendance(client, faculty, course, student, "Absent", 2)
    submit_attendance(client, faculty, course, student, "Absent", 2)
    submit_attendance(client, faculty, course, student, "Absent", 3)
    submit_attendance(client, faculty, course, student, "Present", 3)
    assert client.post(f"{API}/worker/claim/absence").status_code == 401
    job, = claim(client, "absence")
    assert job["message"]["to"] == PHONE[1:]
    assert job["message"]["template"]["components"][0]["parameters"][-1]["text"] == "2"
    assert claim(client, "absence") == []
    receipt(client, job, "delivered")
    receipt(client, job, "sent")
    history_url = f"{API}/courses/{course}/history"
    assert client.get(history_url, headers=outsider).status_code == 403
    assert client.get(history_url, headers=student_user).status_code == 403
    history = client.get(history_url, headers=faculty).json()
    assert {row["status"] for row in history} == {"delivered", "skipped"}
    assert PHONE not in str(history)


def test_marks_requests_use_published_data_and_recheck_consent(system):
    client, engine, (admin, faculty, _, _), (course, student) = system
    guardian = register(client, admin, student, False)
    with Session(engine) as db:
        offering = CourseOffering(course_id=course, faculty_id=2)
        db.add(offering)
        db.flush()
        for title, published in (("Homework", True), ("Private draft", False)):
            assessment = Assessment(offering_id=offering.offering_id, title=title, date=date.today(),
                                    max_marks=20, is_published=published, assessment_type="Assignment")
            db.add(assessment)
            db.flush()
            db.add(MarkRecord(assessment_id=assessment.assessment_id, student_id=student, score=17))
        db.commit()

    url = f"{API}/courses/{course}/marks-report"
    data = {"student_id": student, "action": "marks_report", "request_key": "some-test-key-01"}
    assert client.post(url, headers=faculty, json=data).json()["queued"] == 0
    assert register(client, admin, student) == guardian
    assert client.post(url, headers=faculty, json=data).json()["queued"] == 1
    assert client.post(url, headers=faculty, json=data).json()["duplicate"]
    data["request_key"] = "some-test-key-02"
    assert client.post(url, headers=faculty, json=data).json()["queued"] == 1
    jobs = claim(client, "marks_report")
    assert len(jobs) == 2
    assert "Homework: 17/20" in str(jobs)
    assert "17/20 (85.0%)" in str(jobs)
    assert "Private draft" not in str(jobs)
    data["request_key"] = "some-test-key-03"
    client.post(url, headers=faculty, json=data)
    assert client.post(f"{API}/guardians/{guardian}/revoke", headers=faculty).status_code == 403
    assert client.post(f"{API}/guardians/{guardian}/revoke", headers=admin).status_code == 200
    assert not claim(client, "marks_report")


def test_attendance_reminder_and_bounded_retry(system):
    client, engine, (admin, faculty, _, _), (course, student) = system
    register(client, admin, student)
    submit_attendance(client, faculty, course, student, "Absent")
    scan = f"{API}/worker/scan-attendance"
    assert client.post(scan, headers=WORKER).json()["queued"] == 1
    assert client.post(scan, headers=WORKER).json()["queued"] == 0
    job, = claim(client, "low_attendance")
    assert client.post(f"{API}/worker/outcome", headers=WORKER, json={
        "claim_token": job["claim_token"], "outcome": "rate_limited",
    }).json()["recorded"]
    assert not claim(client, "low_attendance")
    with Session(engine) as db:
        row = db.query(ParentDelivery).filter_by(kind="low_attendance").one()
        row.available_at -= timedelta(minutes=5)
        db.commit()
    retry, = claim(client, "low_attendance")
    assert retry["claim_token"] != job["claim_token"]
    assert client.post(f"{API}/worker/outcome", headers=WORKER, json={
        "claim_token": retry["claim_token"], "outcome": "unknown",
    }).json()["recorded"]
    assert not claim(client, "low_attendance")



def test_optional_performance_intervention_and_custom_progress(system, monkeypatch):
    client, _, (admin, faculty, _, _), (course, student) = system
    register(client, admin, student)
    data = {"course_id": course, "assessment_name": "CIE 1", "max_marks": 20,
            "records": [{"student_id": student, "marks_obtained": 16}]}

    monkeypatch.setenv("PARENT_WHATSAPP_NOTIFY_MARKS", "false")
    assert client.post("/api/marks", headers=faculty, json=data).status_code == 200
    assert claim(client, "performance") == []

    monkeypatch.setenv("PARENT_WHATSAPP_NOTIFY_MARKS", "true")
    data["records"][0]["marks_obtained"] = 18
    for _ in range(2):
        assert client.post("/api/marks", headers=faculty, json=data).status_code == 200
    update, = claim(client, "performance")
    assert update["message"]["template"]["name"] == "test_performance"

    response = client.post("/api/interventions", headers=faculty, json={
        "course_id": course, "student_id": student, "issue": "Test issue", "risk_level": "Yellow",
        "action": "Arrange a meeting", "assigned_to": "Course faculty", "notes": "Private test note",
    })
    assert response.status_code == 201, response.text
    intervention, = claim(client, "intervention")
    assert "Private test note" not in str(intervention)

    result = client.post(f"{API}/courses/{course}/request", headers=faculty, json={
        "student_id": student, "action": "progress", "request_key": "test-progress-1",
    })
    assert result.status_code == 202
    custom, = claim(client, "custom")
    assert "CIE 1: 18/20" in str(custom)
