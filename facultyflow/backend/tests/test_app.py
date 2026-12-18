import os
import tempfile

os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/test.db"
os.environ["SEED_DEMO_DATA"] = "true"
os.environ.setdefault("SEED_ADMIN_PASSWORD", "BitmAdmin@2026")
os.environ.setdefault("SEED_FACULTY_PASSWORD", "BitmFaculty@2026")
os.environ.setdefault("SEED_STUDENT_PASSWORD", "BitmStudent@2026")

from fastapi.testclient import TestClient

from app import seed
from app.config import SETTINGS
from app.main import app
from app.services.analytics import attendance_pct, classify

ADMIN_PW = os.environ["SEED_ADMIN_PASSWORD"]
FACULTY_PW = os.environ["SEED_FACULTY_PASSWORD"]
STUDENT_PW = os.environ["SEED_STUDENT_PASSWORD"]

seed.main()
client = TestClient(app)


def login(email, pw):
    r = client.post("/api/auth/login", json={"email": email, "password": pw})
    assert r.status_code == 200
    return {"Authorization": "Bearer " + r.json()["token"]}


def test_classify_edges():
    assert classify(74.99) == "Critical"
    assert classify(75) == "Advisory"
    assert classify(85) == "Advisory"
    assert classify(85.01) == "Safe"
    assert classify(attendance_pct(0, 0)) == "No Data"
    assert attendance_pct(42, 50) == 84.0


def test_bad_login():
    assert client.post("/api/auth/login", json={"email": "x@y.z", "password": "no"}).status_code == 401


def test_settings_match_admin_frontend_contract():
    admin = login("hod@college.edu", ADMIN_PW)
    original = SETTINGS.copy()
    frontend_settings = {
        "attendance_critical": 72,
        "attendance_advisory": 84,
        "cie_low": 38,
        "cie_drop": 18,
    }
    try:
        response = client.put("/api/settings", headers=admin, json=frontend_settings)
        assert response.status_code == 200
        assert response.json() == frontend_settings
        assert client.get("/api/settings", headers=admin).json() == frontend_settings
        assert SETTINGS == {
            "critical_below": 72,
            "advisory_upto": 84,
            "cie_cutoff": 38,
            "drop_points": 18,
        }

        legacy = {
            "critical_below": 75,
            "advisory_upto": 85,
            "cie_cutoff": 40,
            "drop_points": 20,
        }
        assert client.put("/api/settings", headers=admin, json=legacy).status_code == 200
        assert SETTINGS == legacy
    finally:
        SETTINGS.update(original)
        client.put("/api/settings", headers=admin, json=original)


def test_spa_dashboard_refresh_and_api_separation():
    dashboard_page = client.get("/dashboard", headers={"Accept": "text/html"})
    assert dashboard_page.status_code == 200
    assert "text/html" in dashboard_page.headers["content-type"]
    assert b"FacultyFlow" in dashboard_page.content

    unauthenticated_api = client.get("/api/dashboard")
    assert unauthenticated_api.status_code == 401
    assert unauthenticated_api.json() == {"detail": "Not logged in"}


def test_access_control():
    vidyavathi = login("vidyavathi@bitm.edu", FACULTY_PW)
    likitha = login("likitha@bitm.edu", FACULTY_PW)
    courses = client.get("/api/courses", headers=vidyavathi).json()
    cid = courses[0]["course_id"]
    assert client.get(f"/api/courses/{cid}/students", headers=vidyavathi).status_code == 200
    assert client.get(f"/api/courses/{cid}/students", headers=likitha).status_code == 403
    assert client.get("/api/courses").status_code == 401
    stu = login("3br25ai001@student.college.edu", STUDENT_PW)
    assert client.get("/api/courses", headers=stu).status_code == 403
    assert client.post("/api/users", headers=vidyavathi, json={}).status_code == 403


def test_marks_validation():
    h = login("vidyavathi@bitm.edu", FACULTY_PW)
    cid = client.get("/api/courses", headers=h).json()[0]["course_id"]
    sid = client.get(f"/api/courses/{cid}/students", headers=h).json()[0]["student_id"]
    base = {"course_id": cid, "assessment_name": "T", "max_marks": 25}
    for bad in (-5, 26):
        r = client.post("/api/marks", headers=h, json={**base, "records": [{"student_id": sid, "marks_obtained": bad}]})
        assert r.status_code == 422
    r = client.post("/api/marks", headers=h, json={**base, "records": [{"student_id": sid, "marks_obtained": "abc"}]})
    assert r.status_code == 422
    r = client.post("/api/marks", headers=h, json={**base, "records": [{"student_id": sid, "absent": True}]})
    assert r.status_code == 200


def test_attendance_validation_and_future_date():
    h = login("vidyavathi@bitm.edu", FACULTY_PW)
    cid = client.get("/api/courses", headers=h).json()[0]["course_id"]
    sid = client.get(f"/api/courses/{cid}/students", headers=h).json()[0]["student_id"]
    r = client.post("/api/attendance", headers=h, json={"course_id": cid, "date": "2999-01-01",
                    "records": [{"student_id": sid, "status": "Present"}]})
    assert r.status_code == 422
    r = client.post("/api/attendance", headers=h, json={"course_id": cid, "date": "2026-01-05",
                    "records": [{"student_id": sid, "status": "Maybe"}]})
    assert r.status_code == 422


def test_same_usn_can_be_enrolled_in_different_courses():
    hod = login("hod@college.edu", ADMIN_PW)
    users = client.get("/api/users", headers=hod).json()
    likitha = next(u for u in users if u["email"] == "likitha@bitm.edu")
    course = client.post("/api/courses", headers=hod, json={
        "course_name": "Cross Course Test",
        "course_code": "CCT999",
        "semester": 3,
        "faculty_id": likitha["user_id"],
    })
    assert course.status_code == 201
    cid = course.json()["course_id"]

    # The seed roster already contains this USN in its original course (1BAI305).
    r = client.post(f"/api/courses/{cid}/students", headers=hod, json={
        "usn": "3BR25AI001",
        "name": "Aarav Sharma",
        "email": "3br25ai001@student.college.edu",
    })
    assert r.status_code == 201
    body = r.json()
    assert body["activation_mode"] == "generated_temp_password"
    assert "default_password" not in body


def test_deficits_upload_ai_reports():
    h = login("vidyavathi@bitm.edu", FACULTY_PW)
    cid = client.get("/api/courses", headers=h).json()[0]["course_id"]
    d = client.get(f"/api/courses/{cid}/deficits", headers=h).json()
    assert d and all(x["reasons"] for x in d)
    assert d[0]["priority"] in ("High", "Medium")

    csv = b"usn,date,status\n3BR25AI001,2026-01-05,Present\nNOPE,2026-01-05,Present\n3BR25AI001,2026-01-05,Absent\n"
    r = client.post(f"/api/attendance/upload?course_id={cid}", headers=h, files={"file": ("a.csv", csv)})
    assert r.status_code == 200 and r.json()["imported"] == 1 and len(r.json()["errors"]) == 2
    r = client.post(f"/api/attendance/upload?course_id={cid}", headers=h, files={"file": ("a.txt", b"x")})
    assert r.status_code == 400

    sid = d[0]["student_id"]
    r = client.post("/api/advisories/draft", headers=h, json={"student_id": sid, "course_id": cid, "issue_type": "attendance"})
    assert r.status_code == 201
    aid = r.json()["advisory_id"]
    assert client.get(f"/api/courses/{cid}/advisories", headers=h).json() == []  # not approved yet
    assert client.post(f"/api/advisories/{aid}/approve", headers=h, json={"final_message": "Edited note"}).status_code == 200
    assert len(client.get(f"/api/courses/{cid}/advisories", headers=h).json()) == 1

    for kind in ("attendance", "cie", "deficit"):
        for fmt in ("pdf", "xlsx"):
            r = client.get(f"/api/reports/{kind}?course_id={cid}&format={fmt}", headers=h)
            assert r.status_code == 200 and len(r.content) > 500
