"""Teacher WhatsApp attendance: signed webhook -> queue -> n8n worker API -> existing import commit.

Uses fictional +1 202 555 01xx numbers and synthetic USNs. No network calls are made.
"""
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.auth import create_token
from app.database import Base, get_db
from app.main import app
from app.models import Attendance, AuditEvent, Course, CourseOffering, Student, User
from app.services import ai
from app.services.teacher_whatsapp import TeacherConfirmation, TeacherEvent

API = "/api/teacher-whatsapp"
META = "/api/parent-notifications/meta"
WORKER = {"X-FacultyFlow-Worker-Key": "teacher-worker-key"}
SECRET = "test-app-secret"
TEACHER_A, TEACHER_B, STRANGER = "+12025550101", "+12025550102", "+12025550199"
TODAY = datetime.now(UTC).date()


@pytest.fixture()
def env(tmp_path, monkeypatch):
    for name, value in {
        "TEACHER_WHATSAPP_ENABLED": "true", "TEACHER_WHATSAPP_WORKER_KEY": WORKER["X-FacultyFlow-Worker-Key"],
        "PARENT_WHATSAPP_ENABLED": "false", "PARENT_WHATSAPP_APP_SECRET": SECRET,
        "PARENT_WHATSAPP_VERIFY_TOKEN": "verify-me", "PARENT_WHATSAPP_PHONE_NUMBER_ID": "test-sender",
        "PARENT_WHATSAPP_TIMEZONE": "UTC",
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("TEACHER_WHATSAPP_REQUIRE_CONFIRMATION", raising=False)
    monkeypatch.delenv("TEACHER_WHATSAPP_AI_FALLBACK", raising=False)
    engine = create_engine(f"sqlite:///{tmp_path / 'teacher.db'}")
    Base.metadata.create_all(engine)

    def session():
        with Session(engine, autoflush=False) as db:
            yield db

    app.dependency_overrides[get_db] = session
    with Session(engine) as db:
        admin, fac_a, fac_b = (User(name=n, role=r, email=f"{n}@example.test", password_hash="unused")
                               for n, r in (("hod", "admin"), ("meera", "faculty"), ("ravi", "faculty")))
        db.add_all([admin, fac_a, fac_b])
        db.flush()
        dsa = Course(course_name="Data Structures", course_code="CS301", semester=3, faculty_id=fac_a.user_id)
        dbms = Course(course_name="Database Systems", course_code="CS302", semester=3, faculty_id=fac_b.user_id)
        db.add_all([dsa, dbms])
        db.flush()
        db.add_all([CourseOffering(course_id=dsa.course_id, section="A", faculty_id=fac_a.user_id),
                    CourseOffering(course_id=dbms.course_id, section="A", faculty_id=fac_b.user_id)])
        # 015 is deliberately ambiguous (two intakes in one class); 020 belongs to another class.
        for usn in ("3BR25AI006", "3BR25AI008", "3BR25AI012", "3BR24AI015", "3BR25AI015"):
            db.add(Student(usn=usn, name=f"Student {usn}", course_id=dsa.course_id))
        db.add(Student(usn="3BR25AI020", name="Other Class", course_id=dbms.course_id))
        db.commit()
        tokens = {u.name: {"Authorization": f"Bearer {create_token(u)}"} for u in (admin, fac_a, fac_b)}
        ids = {u.name: u.user_id for u in (admin, fac_a, fac_b)}
    try:
        with TestClient(app) as client:
            client.put(f"{API}/teachers/{ids['meera']}", headers=tokens["hod"], json={"phone": TEACHER_A}).raise_for_status()
            client.put(f"{API}/teachers/{ids['ravi']}", headers=tokens["hod"], json={"phone": TEACHER_B}).raise_for_status()
            yield client, engine, tokens, ids
    finally:
        del app.dependency_overrides[get_db]
        engine.dispose()


def signed(client, body: bytes, secret=SECRET):
    sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return client.post(META, content=body, headers={"X-Hub-Signature-256": sig, "Content-Type": "application/json"})


def meta_payload(messages=(), statuses=()):
    return json.dumps({"entry": [{"changes": [{"field": "messages", "value": {
        "metadata": {"phone_number_id": "test-sender"}, "messages": list(messages), "statuses": list(statuses)}}]}]}).encode()


counter = iter(range(10**6))


def send(client, text=None, sender=TEACHER_A, wamid=None, kind="text"):
    message = {"id": wamid or f"wamid.{next(counter)}", "from": sender[1:], "type": kind}
    if text is not None:
        message["text"] = {"body": text}
    assert signed(client, meta_payload([message])).status_code == 200
    return message["id"]


def claim(client):
    response = client.post(f"{API}/worker/claim", headers=WORKER)
    assert response.status_code == 200, response.text
    return response.json()["jobs"]


def act(client, job):
    response = client.post(f"{API}/worker/events/{job['event_id']}/{job['route']}", headers=WORKER,
                           json={"claim_token": job["claim_token"]})
    assert response.status_code == 200, response.text
    return response.json()


def done(client, job, provider_id=None):
    return client.post(f"{API}/worker/events/{job['event_id']}/outcome", headers=WORKER, json={
        "claim_token": job["claim_token"], "outcome": "accepted", "provider_id": provider_id or f"wamid.out.{job['event_id']}",
    }).json()


def roundtrip(client, text=None, **kw):
    """What the n8n router does for one inbound message: claim -> route -> reply -> outcome."""
    send(client, text, **kw)
    jobs = claim(client)
    assert len(jobs) == 1
    result = act(client, jobs[0])
    done(client, jobs[0])
    return jobs[0], result["reply"]


def message(section="A", day=None, subject="CS301", period="2", present="006, 012", absent="008"):
    lines = ["ATTENDANCE", f"Section: {section}", f"Date: {(day or TODAY):%d-%m-%Y}", f"Subject: {subject}",
             f"Period: {period}", f"PRESENT: {present}", f"ABSENT: {absent}"]
    return "\n".join(line for line in lines if not line.endswith(": None"))


def ai_reply(**block):
    """A provider answer in the documented JSON schema (one section)."""
    base = dict(intent="submit_attendance", section="A", date=None, subject="CS301", session=None, present=[],
                absent=[], uncertain=[], unclassified=[], requires_clarification=False, clarification_reason=None)
    return json.dumps({"sections": [{**base, **block}]})


def attendance(engine):
    with Session(engine) as db:
        return sorted((a.student_id, a.status) for a in db.query(Attendance))


# ── Webhook / security ──────────────────────────────────────────────────────────

def test_meta_verification_challenge(env):
    client = env[0]
    ok = client.get(META, params={"hub.mode": "subscribe", "hub.verify_token": "verify-me", "hub.challenge": "1234"})
    assert ok.status_code == 200 and ok.text == "1234"
    bad = client.get(META, params={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "1234"})
    assert bad.status_code == 403


def test_signature_body_and_size_checks(env):
    client, engine = env[0], env[1]
    body = meta_payload([{"id": "wamid.sig", "from": TEACHER_A[1:], "type": "text", "text": {"body": "hi"}}])
    assert signed(client, body, secret="wrong").status_code == 401
    assert client.post(META, content=body).status_code == 401
    assert signed(client, b"{not json").status_code == 400
    assert signed(client, b"[1, 2]").status_code == 400
    assert signed(client, b"{" + b" " * 1_000_001 + b"}").status_code == 413
    with Session(engine) as db:
        assert db.query(TeacherEvent).count() == 0
    assert signed(client, body).status_code == 200


def test_duplicate_meta_delivery_is_stored_once(env):
    client, engine = env[0], env[1]
    send(client, message(), wamid="wamid.same")
    send(client, message(), wamid="wamid.same")
    with Session(engine) as db:
        assert db.query(TeacherEvent).count() == 1
    assert len(claim(client)) == 1


def test_worker_endpoints_require_key_and_feature_flag(env, monkeypatch):
    client = env[0]
    assert client.post(f"{API}/worker/claim").status_code == 401
    assert client.post(f"{API}/worker/claim", headers={"X-FacultyFlow-Worker-Key": "nope"}).status_code == 401
    monkeypatch.setenv("TEACHER_WHATSAPP_ENABLED", "false")
    assert client.post(f"{API}/worker/claim", headers=WORKER).status_code == 503


def test_claim_carries_no_message_text_and_action_must_match(env):
    client = env[0]
    send(client, message())
    job = claim(client)[0]
    assert set(job) == {"event_id", "claim_token", "route", "to"} and job["route"] == "preview"
    wrong = client.post(f"{API}/worker/events/{job['event_id']}/confirm", headers=WORKER, json={"claim_token": job["claim_token"]})
    assert wrong.status_code == 409
    other = client.post(f"{API}/worker/events/{job['event_id']}/preview", headers=WORKER, json={"claim_token": "x" * 36})
    assert other.status_code == 409


# ── Teacher authorization ───────────────────────────────────────────────────────

def test_teacher_message_wakes_n8n_without_content(env, monkeypatch):
    client = env[0]
    calls = []
    monkeypatch.setenv("TEACHER_WHATSAPP_N8N_WAKE_URL", "https://n8n.test/webhook/wake")
    monkeypatch.setattr("app.services.teacher_whatsapp.httpx.post", lambda url, **kw: calls.append((url, kw)))
    send(client, message(), sender=STRANGER)  # unknown senders are not queued, so no wake-up
    assert calls == []
    send(client, message())
    assert calls == [("https://n8n.test/webhook/wake", {"timeout": 5})]  # URL only, no message data


def test_unknown_sender_is_ignored_without_storing_text(env):
    client, engine = env[0], env[1]
    send(client, message(), sender=STRANGER)
    assert claim(client) == []
    with Session(engine) as db:
        row = db.query(TeacherEvent).one()
        assert row.status == "ignored" and row.text is None and row.contact_id is None


def test_inactive_teacher_is_ignored(env):
    client, _, tokens, ids = env
    client.post(f"{API}/teachers/{ids['meera']}/deactivate", headers=tokens["hod"]).raise_for_status()
    send(client, message())
    assert claim(client) == []


def test_contact_admin_endpoints_are_admin_only_and_validated(env):
    client, _, tokens, ids = env
    assert client.get(f"{API}/teachers", headers=tokens["meera"]).status_code == 403
    assert client.put(f"{API}/teachers/{ids['ravi']}", headers=tokens["hod"], json={"phone": "98765 43210"}).status_code == 422
    assert client.put(f"{API}/teachers/{ids['ravi']}", headers=tokens["hod"], json={"phone": TEACHER_A}).status_code == 409
    assert {c["phone"] for c in client.get(f"{API}/teachers", headers=tokens["hod"]).json()} == {TEACHER_A, TEACHER_B}


def test_teacher_cannot_use_another_teachers_section(env):
    client, engine = env[0], env[1]
    _, reply = roundtrip(client, message(), sender=TEACHER_B)
    assert "not assigned to CS301 section A" in reply
    assert attendance(engine) == []


def test_teacher_without_subject_assignment(env):
    _, reply = roundtrip(env[0], message(subject="PHY101"))
    assert "not assigned to PHY101" in reply


# ── Parsing and validation ──────────────────────────────────────────────────────

def test_valid_message_previews_without_writing(env):
    client, engine = env[0], env[1]
    job, reply = roundtrip(client, message())
    assert "ATTENDANCE SUMMARY" in reply and "Section: A  Subject: CS301" in reply
    assert "Present: 2" in reply and "Absent: 1" in reply and "Not listed (left unmarked): 2" in reply
    assert "Student 3BR25AI006" not in reply  # no student names over WhatsApp
    assert attendance(engine) == []
    with Session(engine) as db:
        row = db.get(TeacherEvent, job["event_id"])
        assert row.status == "replied" and row.text is None and row.reply is None


def test_case_and_whitespace_variations(env):
    text = "  attendance \n section :  a\n DATE- {d}\nsubject: data structures\nperiod:2\npresent :006 ,012\n 008\n".format(
        d=f"{TODAY:%d/%m/%Y}")
    _, reply = roundtrip(env[0], text)
    assert "Present: 3" in reply  # continuation line 008 belongs to PRESENT
    _, reply = roundtrip(env[0], message(section="3a"))  # semester + section form
    assert "ATTENDANCE SUMMARY" in reply


def test_missing_and_invalid_fields(env):
    _, reply = roundtrip(env[0], "ATTENDANCE\nPRESENT: 006")
    assert "Section is missing" in reply  # date, subject and period have safe defaults shown back to the teacher
    _, reply = roundtrip(env[0], message().replace(f"{TODAY:%d-%m-%Y}", "31-02-2026"))
    assert "'31-02-2026' is not a valid date" in reply
    _, reply = roundtrip(env[0], message(period="9"))
    assert "Period must be a number from 1 to 8" in reply
    _, reply = roundtrip(env[0], message(day=TODAY + timedelta(days=1)))
    assert "Date is in the future" in reply


def test_suffix_rules(env):
    client, engine = env[0], env[1]
    _, reply = roundtrip(client, message(present="6, 099, 015, 020, 006, 006", absent="012, 006"))
    assert "Unrecognised student numbers: 6" in reply  # typed numbers need 3 digits, never padded
    assert "099 is not a student of this class" in reply
    assert "015 matches 2 students; send the full USN" in reply
    assert "020 is not a student of this class" in reply  # a real student, but of another class
    assert "006 is listed as both Present and Absent" in reply
    assert attendance(engine) == []
    _, reply = roundtrip(client, message(present="3BR25AI015", absent="None"))  # full USN disambiguates
    assert "Present: 1" in reply


def test_unsupported_media_gets_help(env):
    job, reply = roundtrip(env[0], None, kind="audio")  # voice notes are deliberately not supported
    assert job["route"] == "help" and reply.startswith("Only text messages and photos are supported")


def test_natural_language_needs_clarification(env, monkeypatch):
    client = env[0]
    _, reply = roundtrip(client, "hi, 6 and 12 were present today in DSA")
    assert reply.startswith("To record attendance")  # no AI configured: help, never a guess

    monkeypatch.setenv("TEACHER_WHATSAPP_AI_FALLBACK", "true")
    monkeypatch.setattr(ai.config, "AI_PROVIDER", "ollama")
    monkeypatch.setattr(ai, "_call_provider", lambda prompt, image=None: ai_reply(
        present=["006"], requires_clarification=True, clarification_reason="Which period?"))
    _, reply = roundtrip(client, "6 present in DSA")
    assert "Which period?" in reply and attendance(env[1]) == []

    monkeypatch.setattr(ai, "_call_provider", lambda prompt, image=None: ai_reply(present=["006", "012"]))
    monkeypatch.setenv("TEACHER_WHATSAPP_REQUIRE_CONFIRMATION", "false")
    _, reply = roundtrip(client, "006 and 012 present in DSA period 2 today")
    assert "Read with AI assistance" in reply and "Reply YES" in reply  # AI always needs confirmation
    assert attendance(env[1]) == []

    monkeypatch.setattr(ai, "_call_provider", lambda prompt, image=None: '{"sections": [{"intent": "x", "rogue": 1}]}')
    _, reply = roundtrip(client, "6 present in DSA")
    assert reply.startswith("To record attendance")  # schema violation is rejected


def test_past_date_needs_hod(env):
    _, reply = roundtrip(env[0], message(day=TODAY - timedelta(days=1)))
    assert "Past dates need HOD approval" in reply


# ── Confirmation and persistence ────────────────────────────────────────────────

def test_confirm_commits_through_existing_import_with_audit(env):
    client, engine = env[0], env[1]
    _, reply = roundtrip(client, message())
    _, receipt = roundtrip(client, " yes! ")
    assert receipt.startswith("Attendance recorded") and "Present: 2" in receipt and "Absent: 1" in receipt
    with Session(engine) as db:
        rows = {db.get(Student, a.student_id).usn: (a.status, a.period, a.date) for a in db.query(Attendance)}
        assert rows == {"3BR25AI006": ("Present", 2, TODAY), "3BR25AI012": ("Present", 2, TODAY),
                        "3BR25AI008": ("Absent", 2, TODAY)}
        actions = [e.action for e in db.query(AuditEvent).order_by(AuditEvent.event_id)]
        assert "attendance_import.commit" in actions and "attendance.whatsapp_commit" in actions
        assert db.query(TeacherConfirmation).one().status == "confirmed"


def test_confirmation_from_different_sender_is_rejected(env):
    client, engine = env[0], env[1]
    _, reply = roundtrip(client, message())
    _, other = roundtrip(client, "YES", sender=TEACHER_B)
    assert other.startswith("There is no attendance waiting")
    assert attendance(engine) == []


def test_expired_confirmation(env):
    client, engine = env[0], env[1]
    _, reply = roundtrip(client, message())
    with Session(engine) as db:
        db.query(TeacherConfirmation).update({"expires_at": datetime.now(UTC) - timedelta(minutes=1)})
        db.commit()
    _, result = roundtrip(client, "YES")
    assert "expired" in result and attendance(engine) == []


def test_reused_code_and_duplicate_confirm_delivery_write_once(env):
    client, engine = env[0], env[1]
    _, reply = roundtrip(client, message())
    send(client, "Yes", wamid="wamid.confirm")
    send(client, "Yes", wamid="wamid.confirm")  # Meta redelivery
    jobs = claim(client)
    assert len(jobs) == 1
    act(client, jobs[0])
    done(client, jobs[0])
    first = attendance(engine)
    _, again = roundtrip(client, "Yes")
    assert again.startswith("There is no attendance waiting") and attendance(engine) == first and len(first) == 3


def test_retry_after_transient_failure_does_not_act_twice(env):
    client, engine = env[0], env[1]
    _, reply = roundtrip(client, message())
    send(client, "YES")
    job = claim(client)[0]
    first = act(client, job)["reply"]
    assert act(client, job)["reply"] == first  # n8n retried the same call
    with Session(engine) as db:  # n8n crashed before sending: lease expires and the event is reclaimed
        db.query(TeacherEvent).filter_by(event_id=job["event_id"]).update({"available_at": datetime.now(UTC) - timedelta(seconds=1)})
        db.commit()
    retry = claim(client)[0]
    assert retry["event_id"] == job["event_id"] and act(client, retry)["reply"] == first
    assert done(client, job) == {"recorded": False}  # stale claim token
    assert done(client, retry) == {"recorded": True}
    assert len(attendance(engine)) == 3


def test_cancel_discards(env):
    client, engine = env[0], env[1]
    _, reply = roundtrip(client, message())
    _, cancelled = roundtrip(client, "no")
    assert cancelled.startswith("Discarded")
    _, late = roundtrip(client, "yes")
    assert late.startswith("There is no attendance waiting") and attendance(engine) == []


def test_new_preview_replaces_older_pending_one(env):
    client, engine = env[0], env[1]
    roundtrip(client, message(present="006", absent="008, 012"))
    roundtrip(client, message())
    _, receipt = roundtrip(client, "YES")
    assert "Present: 2" in receipt and len(attendance(engine)) == 3
    with Session(engine) as db:
        assert sorted(c.status for c in db.query(TeacherConfirmation)) == ["cancelled", "confirmed"]


def test_confirmation_can_be_disabled_by_policy(env, monkeypatch):
    monkeypatch.setenv("TEACHER_WHATSAPP_REQUIRE_CONFIRMATION", "false")
    _, reply = roundtrip(env[0], message())
    assert reply.startswith("Attendance recorded") and len(attendance(env[1])) == 3


def test_reply_delivery_status_is_tracked_from_signed_receipts(env):
    client, engine = env[0], env[1]
    job, _ = roundtrip(client, message())
    receipt = {"id": f"wamid.out.{job['event_id']}", "status": "delivered", "recipient_id": TEACHER_A[1:]}
    assert signed(client, meta_payload(statuses=[receipt])).status_code == 200
    forged = {"id": f"wamid.out.{job['event_id']}", "status": "read", "recipient_id": TEACHER_B[1:]}
    assert signed(client, meta_payload(statuses=[forged])).status_code == 200
    with Session(engine) as db:
        assert db.get(TeacherEvent, job["event_id"]).reply_status == "delivered"


def test_rate_limited_send_requeues_with_stored_reply(env):
    client = env[0]
    send(client, message())
    job = claim(client)[0]
    reply = act(client, job)["reply"]
    client.post(f"{API}/worker/events/{job['event_id']}/outcome", headers=WORKER, json={
        "claim_token": job["claim_token"], "outcome": "rate_limited", "retry_after_seconds": 0}).raise_for_status()
    with Session(env[1]) as db:
        row = db.get(TeacherEvent, job["event_id"])
        assert row.status == "queued" and row.reply == reply
        row.available_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    retry = claim(client)[0]
    assert act(client, retry)["reply"] == reply
    with Session(env[1]) as db:
        assert db.query(TeacherConfirmation).count() == 1  # the preview was not created twice


# ── Flexible typing, corrections, multi-section, photos (feature: intelligent WhatsApp input) ──

from datetime import date as Date  # noqa: E402

from app import config  # noqa: E402
from app.models import AttendanceAuditLog, AttendanceImport  # noqa: E402
from app.services.attendance_parser import parse_text  # noqa: E402
from app.services.teacher_whatsapp import TeacherMedia  # noqa: E402

DAY = Date(2026, 12, 18)
SCENARIOS = [  # (message, present, absent, extra checks)
    ("ATTENDANCE\nSection: B\nDate: 18/12/2026\n\nPRESENT: 066, 067, 068, 069\nABSENT: 070, 071, 072",
     ["066", "067", "068", "069"], ["070", "071", "072"], {}),
    ("B\nP: 066, 067, 068\nA: 070, 071", ["066", "067", "068"], ["070", "071"], {}),
    ("B section\nPresent: 066, 067, 068, 069", ["066", "067", "068", "069"], [], {"complete": None}),
    ("B section\nAbsent: 072, 074, 078, 079", [], ["072", "074", "078", "079"], {"complete": None}),
    ("Today B section attendance.\n\nPresent students are 066, 067, 068, 069.\n\nAbsent students are 070, 071, 072.",
     ["066", "067", "068", "069"], ["070", "071", "072"], {}),
    ("B section today\n066 067 068 069 present\n070 071 072 absent", ["066", "067", "068", "069"], ["070", "071", "072"], {}),
    ("B, 18/12/2026\n\nPresent - 066,067,068,069,075,078\n\nAbsent - 070,071,072",
     ["066", "067", "068", "069", "075", "078"], ["070", "071", "072"], {}),
    ("B\nPresent 066 067 068 069\nAbsent 070 071 072", ["066", "067", "068", "069"], ["070", "071", "072"], {}),
    ("B\nPresent: 066;067\n068\nAbsent: 070-071-072", ["066", "067", "068"], ["070", "071", "072"], {}),
    ("Section B\n\nPresent:\n3BR25AI066\n3BR25AI067\n\nAbsent:\n3BR25AI070", ["3BR25AI066", "3BR25AI067"], ["3BR25AI070"], {}),
    ("B section\n\nPresent: 066, 3BR25AI067, 068\n\nAbsent: 3BR25AI070, 071", ["066", "3BR25AI067", "068"], ["3BR25AI070", "071"], {}),
    ("B section attendance today.\nPresent: 066, 067, 068\nAbsent: 070, 071\n070 mattu 071 absent idare.",
     ["066", "067", "068"], ["070", "071"], {}),
    ("B section indu\n066 067 hajar\n070 gairu hajar", ["066", "067"], ["070"], {}),
    ("B section yesterday\nP: 066", ["066"], [], {"date": Date(2026, 12, 17)}),
    ("B section 2026-12-17\nP: 066", ["066"], [], {"date": Date(2026, 12, 17)}),
    ("B section 18 Dec\nP: 066", ["066"], [], {"date": DAY}),
    ("B section 18th December\nP: 066", ["066"], [], {"date": DAY}),
    ("B section\nSubject: DBMS\nDate: 18-12-2026\nP: 066, 067\nA: 070", ["066", "067"], ["070"], {"subject": "DBMS"}),
    ("B section\nFN attendance\nP: 066\nA: 070", ["066"], ["070"], {"session": "FN"}),
    ("B section afternoon\nP: 066", ["066"], [], {"session": "AN"}),
    ("B section\nAbsent: 070, 071, 072.\nAll remaining enrolled students are present.", [], ["070", "071", "072"], {"complete": "Present"}),
    ("B section\nPresent: 066, 067, 068.\nAll remaining enrolled students are absent.", ["066", "067", "068"], [], {"complete": "Absent"}),
    ("Correction:\nB section\n18/12/2026\nChange 070 from ABSENT to PRESENT.", ["070"], [],
     {"intent": "correct_attendance", "expect": {"070": "Absent"}}),
    ("B section\nAdd 075 as PRESENT.", ["075"], [], {"intent": "add_student"}),
    ("REPLACE ATTENDANCE\nB section\nDate: 18/12/2026\nPresent: 066, 067\nAbsent: 070", ["066", "067"], ["070"],
     {"intent": "replace_attendance"}),
]


@pytest.mark.parametrize("text,present,absent,extra", SCENARIOS)
def test_typing_scenarios(text, present, absent, extra):
    (block,) = parse_text(text, DAY)
    assert (block.section, block.present, block.absent, block.errors) == ("B", present, absent, [])
    for name, value in {"date": DAY, **extra}.items():
        assert getattr(block, name) == value, name


@pytest.mark.parametrize("text,error", [
    ("B section\nPresent 066 to 070", "looks like a range"),
    ("B section\nPresent: 066-070", "looks like a range"),
    ("B section 12/11\nP: 066", "full date with the year"),
    ("B section\n066 067 present 070 absent", "separate lines"),
    ("B section\nPresent: 66, 0x7", "Unrecognised student numbers: 66, 0x7"),
    ("Present: 066", "Section is missing"),
    ("B section\nAttendance done", "No student numbers found"),
])
def test_unclear_messages_ask_for_clarification(text, error):
    blocks = parse_text(text, DAY)
    assert any(error in e for b in blocks for e in b.errors)


def test_other_intents_parse():
    (late,) = parse_text("B section\nStudent 070 came late.", DAY)
    (remove,) = parse_text("B section\nRemove 078 from today's attendance.", DAY)
    (cancel,) = parse_text("Cancel attendance for B section on 18/12/2026.", DAY)
    (query,) = parse_text("B section attendance today?", DAY)
    a, b = parse_text("A section:\nP: 001, 002\nA: 003\n\nB section:\nP: 066, 067\nA: 070", DAY)
    assert late.late == ["070"] and remove.remove == ["078"] and remove.intent == "remove_student"
    assert cancel.intent == "cancel_attendance" and not cancel.errors and query.intent == "query_attendance"
    assert (a.section, a.present, a.absent, b.section, b.present, b.absent) == (
        "A", ["001", "002"], ["003"], "B", ["066", "067"], ["070"])
    assert parse_text("hello, how are you?", DAY) is None


def marks(engine):
    with Session(engine) as db:
        return {db.get(Student, a.student_id).usn: (a.status, a.period) for a in db.query(Attendance)}


def full(suffix):
    return f"3BR25AI{suffix}"


def test_short_format_needs_yes_then_saves_with_buttons(env):
    client, engine = env[0], env[1]
    send(client, "A\nP: 006, 012\nA: 008")
    job = claim(client)[0]
    result = act(client, job)
    assert result["buttons"] is True and result["result"] == "preview"
    assert "PRESENT:\n006, 012" in result["reply"] and "ABSENT:\n008" in result["reply"]
    assert marks(engine) == {}  # nothing is written before YES
    done(client, job)
    _, receipt = roundtrip(client, "yes")
    assert receipt.startswith("Attendance recorded")
    assert marks(engine) == {full("006"): ("Present", 1), full("012"): ("Present", 1), full("008"): ("Absent", 1)}
    with Session(engine) as db:
        imp = db.query(AttendanceImport).one()
        assert imp.source_type == "whatsapp" and imp.parser_version == "whatsapp-v2" and imp.committed_at


def test_present_only_leaves_the_rest_unmarked(env):
    client, engine = env[0], env[1]
    _, reply = roundtrip(client, "A section\nPresent: 006")
    assert "Not listed (left unmarked): 4" in reply
    roundtrip(client, "CONFIRM")
    assert marks(engine) == {full("006"): ("Present", 1)}


def test_all_remaining_present_marks_the_whole_roster(env):
    client, engine = env[0], env[1]
    _, reply = roundtrip(client, "A section\nAbsent: 008\nAll remaining enrolled students are present.")
    assert "All other 4 students will be marked Present." in reply
    roundtrip(client, "YES")
    statuses = marks(engine)
    assert len(statuses) == 5 and statuses.pop(full("008"))[0] == "Absent"
    assert {s for s, _ in statuses.values()} == {"Present"}


def test_kannada_english_and_afternoon_session(env):
    client, engine = env[0], env[1]
    _, reply = roundtrip(client, "A section indu AN\n006 012 hajar\n008 gairu hajar")
    assert "AN (period 5)" in reply
    roundtrip(client, "YES")
    assert marks(engine) == {full("006"): ("Present", 5), full("012"): ("Present", 5), full("008"): ("Absent", 5)}


def test_multiple_sections_are_previewed_and_confirmed_together(env):
    client, engine = env[0], env[1]
    with Session(engine) as db:
        dsa = db.query(Course).filter_by(course_code="CS301").one()
        db.add(CourseOffering(course_id=dsa.course_id, section="B", faculty_id=dsa.faculty_id))
        db.commit()
    _, reply = roundtrip(client, "A section:\nP: 006\n\nB section:\nP: 012\nA: 008")
    assert reply.count("ATTENDANCE SUMMARY") == 2
    _, receipt = roundtrip(client, "YES")
    assert receipt.count("Attendance recorded") == 2 and len(marks(engine)) == 3


def test_corrections_add_late_and_remove(env):
    client, engine = env[0], env[1]
    roundtrip(client, "A\nP: 006, 012\nA: 008")
    roundtrip(client, "YES")
    _, reply = roundtrip(client, "Correction:\nA section\nChange 006 from ABSENT to PRESENT.")
    assert "006 is recorded as Present, not Absent" in reply
    _, reply = roundtrip(client, "Correction:\nA section\nChange 008 from ABSENT to PRESENT.")
    assert reply.startswith("CORRECTION") and "Changes to already recorded students: 1" in reply
    roundtrip(client, "YES")
    _, reply = roundtrip(client, "A section\nAdd 3BR25AI015 as PRESENT")
    assert reply.startswith("ADD STUDENT")
    roundtrip(client, "YES")
    roundtrip(client, "A section\nStudent 012 came late")
    roundtrip(client, "YES")
    _, reply = roundtrip(client, "A section\nRemove 008 from today's attendance")
    assert "008 already has correction history" in reply  # history is never destroyed
    _, reply = roundtrip(client, "A section\nRemove 006 from today's attendance")
    assert "REMOVE:\n006 (was Present)" in reply
    _, receipt = roundtrip(client, "YES")
    assert "Removed: 1" in receipt
    assert marks(engine) == {full("008"): ("Present", 1), full("015"): ("Present", 1), full("012"): ("Late", 1)}
    with Session(engine) as db:
        assert db.query(AttendanceAuditLog).count() == 2  # 008 Absent->Present, 012 Present->Late
        assert db.query(AuditEvent).filter_by(action="attendance.whatsapp_remove").count() == 1


def test_replace_and_cancel_attendance(env):
    client, engine = env[0], env[1]
    roundtrip(client, "A\nP: 006, 012\nA: 008")
    roundtrip(client, "YES")
    _, reply = roundtrip(client, "REPLACE ATTENDANCE\nA section\nPresent: 006, 008")
    assert reply.startswith("REPLACE ATTENDANCE") and "REMOVE:\n012 (was Present)" in reply
    roundtrip(client, "YES")
    assert marks(engine) == {full("006"): ("Present", 1), full("008"): ("Present", 1)}
    _, reply = roundtrip(client, "Cancel attendance for A section today")
    assert "008 already has correction history" in reply  # 008 was changed by the replace
    with Session(engine) as db:
        db.query(AttendanceAuditLog).delete()
        db.commit()
    _, reply = roundtrip(client, "Cancel attendance for A section today")
    assert reply.startswith("CANCEL ATTENDANCE")
    _, reply = roundtrip(client, "NO")
    assert reply.startswith("Discarded") and len(marks(engine)) == 2
    roundtrip(client, "Cancel attendance for A section today")
    roundtrip(client, "YES")
    assert marks(engine) == {}


def test_duplicate_submission_and_query(env):
    client, engine = env[0], env[1]
    roundtrip(client, "A\nP: 006, 012\nA: 008")
    roundtrip(client, "YES")
    _, reply = roundtrip(client, "A section\nPresent: 006, 012\nAbsent: 008")
    assert reply.startswith("This attendance is already recorded exactly like this")
    _, reply = roundtrip(client, "A section attendance today?")
    assert "Absent: 1, Present: 2" in reply and "Not marked: 2" in reply
    with Session(engine) as db:
        assert db.query(TeacherConfirmation).filter_by(status="pending").count() == 0


def test_permissions_subjects_dates_and_invalid_numbers(env):
    client, engine = env[0], env[1]
    _, reply = roundtrip(client, "A section\nSubject: CS301\nP: 006", sender=TEACHER_B)
    assert "You are not assigned to CS301 section A" in reply
    _, reply = roundtrip(client, "B section\nP: 006")
    assert "You are not assigned to section B" in reply
    _, reply = roundtrip(client, "A section yesterday\nP: 006")
    assert "Past dates need HOD approval" in reply
    _, reply = roundtrip(client, "A section\nPresent: 015, 099, 006-008")
    assert "015 matches 2 students" in reply and "099 is not a student" in reply and "looks like a range" in reply
    with Session(engine) as db:
        meera = db.query(User).filter_by(name="meera").one()
        other = Course(course_name="Algorithms", course_code="CS303", semester=3, faculty_id=meera.user_id)
        db.add(other)
        db.flush()
        db.add(CourseOffering(course_id=other.course_id, section="A", faculty_id=meera.user_id))
        db.commit()
    _, reply = roundtrip(client, "A section\nP: 006")
    assert "more than one of your subjects (CS301, CS303)" in reply
    _, reply = roundtrip(client, "A section\nSubject: Data Structures\nP: 006")
    assert reply.startswith("ATTENDANCE SUMMARY")
    assert marks(engine) == {}


def test_tapped_buttons_confirm_or_cancel(env):
    client, engine = env[0], env[1]
    roundtrip(client, "A\nP: 006")
    button = {"type": "button_reply", "button_reply": {"id": "YES", "title": "Yes"}}
    send(client, None, kind="interactive")  # an empty interactive message falls back to help
    act(client, claim(client)[0])
    message = {"id": "wamid.button", "from": TEACHER_A[1:], "type": "interactive", "interactive": button}
    assert signed(client, meta_payload([message])).status_code == 200
    job = claim(client)[0]
    assert job["route"] == "confirm" and act(client, job)["reply"].startswith("Attendance recorded")
    assert marks(engine) == {full("006"): ("Present", 1)}


JPEG = b"\xff\xd8\xff\xe0" + bytes(range(256)) * 4  # synthetic bytes; only the signature matters


def send_photo(client, caption=""):
    message = {"id": f"wamid.{next(counter)}", "from": TEACHER_A[1:], "type": "image",
               "image": {"id": "media-123", "mime_type": "image/jpeg", "caption": caption}}
    assert signed(client, meta_payload([message])).status_code == 200
    (job,) = claim(client)
    assert job["route"] == "image" and job["media_id"] == "media-123"
    return job


def upload(client, job, data=JPEG):
    response = client.post(f"{API}/worker/events/{job['event_id']}/image/upload", params={"claim_token": job["claim_token"]},
                           content=data, headers={**WORKER, "Content-Type": "image/jpeg"})
    assert response.status_code == 200, response.text
    return response.json()


def test_photo_is_read_from_the_untouched_original_and_needs_yes(env, monkeypatch):
    client, engine = env[0], env[1]
    seen = {}

    def vision(prompt, image=None):
        seen["image"] = image
        return ai_reply(present=["06", "12"], absent=["008"])  # handwritten 2-digit numbers

    monkeypatch.setattr(config, "AI_PROVIDER", "gemini")
    monkeypatch.setattr(ai, "_call_provider", vision)
    job = send_photo(client, caption="A section")
    reply = upload(client, job)["reply"]
    assert reply.startswith("ATTENDANCE SUMMARY") and "Read from your photo" in reply and "PRESENT:\n006, 012" in reply
    assert upload(client, job)["reply"] == reply  # a retried upload is not read twice
    import base64
    assert seen["image"] == (base64.b64encode(JPEG).decode(), "image/jpeg")  # the exact original bytes
    done(client, job)
    roundtrip(client, "YES")
    assert marks(engine) == {full("006"): ("Present", 1), full("012"): ("Present", 1), full("008"): ("Absent", 1)}
    with Session(engine) as db:
        media = db.query(TeacherMedia).one()
        assert media.data == JPEG and media.sha256 == hashlib.sha256(JPEG).hexdigest()
        image_ref = json.loads(db.query(AttendanceImport).one().payload_json)["whatsapp"]["original_image"]
        assert image_ref == {"media_id": media.media_id, "sha256": media.sha256, "event_id": job["event_id"]}


def test_unclear_photo_numbers_go_back_to_the_teacher(env, monkeypatch):
    client, engine = env[0], env[1]
    monkeypatch.setattr(config, "AI_PROVIDER", "gemini")
    monkeypatch.setattr(ai, "_call_provider", lambda prompt, image=None: ai_reply(present=["006"], uncertain=["1?"]))
    reply = upload(client, send_photo(client))["reply"]
    assert "These numbers were not clear: 1?" in reply and "Nothing was saved" in reply
    with Session(engine) as db:
        assert db.query(TeacherConfirmation).count() == 0
    assert marks(engine) == {}


def test_photo_without_vision_key_or_not_an_image(env):
    client, engine = env[0], env[1]
    assert upload(client, send_photo(client))["reply"].startswith("Reading photos is not switched on")
    assert upload(client, send_photo(client), data=b"not an image")["reply"].startswith("Please send the attendance sheet")
    with Session(engine) as db:
        assert [m.data for m in db.query(TeacherMedia)] == [JPEG]  # the original is kept even when unread
