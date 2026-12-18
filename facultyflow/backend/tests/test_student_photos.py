"""Black-box API, DB, storage, validation, and RBAC tests for Student Photos and Student Directory."""
import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import config as app_config
from app.auth import create_token
from app.database import Base, get_db
from app.main import app, login_attempts
from app.models import (
    AuditEvent,
    Course,
    Student,
    StudentCredential,
    StudentCredentialFolder,
    User,
)

API = "/api/student-credentials"


def _make_image_bytes(fmt: str, color: str = "navy") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (12, 12), color=color).save(buf, format=fmt)
    return buf.getvalue()


def _make_pdf_bytes() -> bytes:
    return b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"


@pytest.fixture()
def photo_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    storage_dir = tmp_path / "student_credentials"
    monkeypatch.setattr(app_config, "STUDENT_CREDENTIALS_DIR", storage_dir)
    monkeypatch.setattr(app_config, "CREDENTIALS_USN_PREFIX", "3BR25AI")
    monkeypatch.setattr(app_config, "MAX_CREDENTIAL_FILE_BYTES", 5 * 1024 * 1024)

    db_path = tmp_path / "student_photos_test.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)

    def override_get_db():
        with Session(engine, autoflush=False) as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    login_attempts.clear()

    with Session(engine) as db:
        admin = User(name="Dr. HOD", email="hod@college.edu", role="admin", password_hash="x")
        hod = User(name="Prof. Explicit HOD", email="explicit_hod@college.edu", role="hod", password_hash="x")
        faculty = User(name="Dr. B M Vidyavathi", email="vidyavathi@bitm.edu", role="faculty", password_hash="x")
        student_user = User(name="Aarav Sharma", email="3br25ai001@student.college.edu", role="student", password_hash="x")
        principal = User(name="Dr. Principal", email="principal@college.edu", role="principal", password_hash="x")
        db.add_all([admin, hod, faculty, student_user, principal])
        db.flush()

        c1 = Course(course_name="Data Structures and Applications", course_code="1BAI305", semester=3, faculty_id=faculty.user_id)
        c2 = Course(course_name="Object Oriented Programming with Java", course_code="1BAI303", semester=3, faculty_id=faculty.user_id)
        db.add_all([c1, c2])
        db.flush()

        # 3BR25AI001 enrolled in TWO courses -> must be deduplicated cleanly
        s1_c1 = Student(usn="3BR25AI001", name="Aarav Sharma", email="3br25ai001@student.college.edu", course_id=c1.course_id)
        s1_c2 = Student(usn="3BR25AI001", name="Aarav Sharma", email="3br25ai001@student.college.edu", course_id=c2.course_id)
        s2 = Student(usn="3BR25AI002", name="Bhavana Rao", email="3br25ai002@student.college.edu", course_id=c1.course_id)
        s3 = Student(usn="3BR25AI066", name="Kiran Kumar", email="kiran066@student.college.edu", course_id=c1.course_id)
        s4 = Student(usn="3BR25EC010", name="Zara Ali", email="zara@student.college.edu", course_id=c2.course_id)
        db.add_all([s1_c1, s1_c2, s2, s3, s4])
        db.flush()

        # Seed an orphaned folder & credential row (student_id=None, USN not in students table)
        orphan_folder = StudentCredentialFolder(
            usn="3BR25AI099",
            roll_number="099",
            display_name="Removed Student",
            student_id=None,
        )
        db.add(orphan_folder)
        db.flush()
        db.add(
            StudentCredential(
                folder_id=orphan_folder.folder_id,
                usn="3BR25AI099",
                student_id=None,
                category="photos",
                original_filename="orphan.png",
                stored_filename="orphan_stored.png",
                file_path="3BR25AI099/photos/orphan_stored.png",
                file_type="image/png",
                file_ext=".png",
                file_size=128,
                sha256="0" * 64,
                uploaded_by_id=admin.user_id,
                uploaded_by_name=admin.name,
                uploaded_by_role=admin.role,
            )
        )
        db.commit()

        headers = {
            "admin": {"Authorization": f"Bearer {create_token(admin)}"},
            "hod": {"Authorization": f"Bearer {create_token(hod)}"},
            "faculty": {"Authorization": f"Bearer {create_token(faculty)}"},
            "student": {"Authorization": f"Bearer {create_token(student_user)}"},
            "principal": {"Authorization": f"Bearer {create_token(principal)}"},
        }

    try:
        with TestClient(app) as client:
            yield client, engine, headers, storage_dir
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def test_list_students_dedup_no_orphans_sorting_search_and_filters(photo_env):
    client, _, headers, _ = photo_env
    fac = headers["faculty"]

    # 1. Default listing: 4 unique enrolled students, zero orphans, sorted by usn asc
    r = client.get(f"{API}/students", headers=fac)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["total_students"] == 4
    assert data["with_photo"] == 0
    assert data["missing_photo"] == 4
    assert data["sort_by"] == "usn"
    assert data["sort_dir"] == "asc"
    usns = [s["usn"] for s in data["students"]]
    assert usns == ["3BR25AI001", "3BR25AI002", "3BR25AI066", "3BR25EC010"]
    assert "3BR25AI099" not in usns

    # Multi-course enrollment aggregated onto single deduplicated student entry
    aarav = data["students"][0]
    assert set(aarav["courses"]) == {"1BAI305", "1BAI303"}
    assert aarav["has_photo"] is False
    assert aarav["photo_url"] is None

    # 2. Sorting by usn desc, name asc, name desc
    r_usn_desc = client.get(f"{API}/students?sort_by=usn&sort_dir=desc", headers=fac)
    assert r_usn_desc.status_code == 200
    assert [s["usn"] for s in r_usn_desc.json()["students"]] == [
        "3BR25EC010",
        "3BR25AI066",
        "3BR25AI002",
        "3BR25AI001",
    ]

    r_name_asc = client.get(f"{API}/students?sort_by=name&sort_dir=asc", headers=fac)
    assert r_name_asc.status_code == 200
    assert [s["name"] for s in r_name_asc.json()["students"]] == [
        "Aarav Sharma",
        "Bhavana Rao",
        "Kiran Kumar",
        "Zara Ali",
    ]

    r_name_desc = client.get(f"{API}/students?sort_by=name&sort_dir=desc", headers=fac)
    assert r_name_desc.status_code == 200
    assert [s["name"] for s in r_name_desc.json()["students"]] == [
        "Zara Ali",
        "Kiran Kumar",
        "Bhavana Rao",
        "Aarav Sharma",
    ]

    # 3. Upload a photo for 3BR25AI001 and an Aadhaar PDF for 3BR25AI066
    up_photo = client.post(
        f"{API}/students/3BR25AI001/photo",
        headers=fac,
        files={"file": ("aarav.png", _make_image_bytes("PNG", "teal"), "image/png")},
    )
    assert up_photo.status_code == 201, up_photo.text

    up_aadhaar = client.post(
        f"{API}/folders/066/aadhaar",
        headers=fac,
        files={"file": ("kiran_aadhaar.pdf", _make_pdf_bytes(), "application/pdf")},
    )
    assert up_aadhaar.status_code == 201, up_aadhaar.text

    # 4. Filters: all, with_photo, missing_photo, with_files, missing_aadhaar
    f_with_photo = client.get(f"{API}/students?filter=with_photo", headers=fac).json()
    assert [s["usn"] for s in f_with_photo["students"]] == ["3BR25AI001"]

    f_missing_photo = client.get(f"{API}/students?filter=missing_photo", headers=fac).json()
    assert [s["usn"] for s in f_missing_photo["students"]] == [
        "3BR25AI002",
        "3BR25AI066",
        "3BR25EC010",
    ]

    f_with_files = client.get(f"{API}/students?filter=with_files", headers=fac).json()
    assert [s["usn"] for s in f_with_files["students"]] == ["3BR25AI001", "3BR25AI066"]

    f_missing_aadhaar = client.get(f"{API}/students?filter=missing_aadhaar", headers=fac).json()
    assert [s["usn"] for s in f_missing_aadhaar["students"]] == [
        "3BR25AI001",
        "3BR25AI002",
        "3BR25EC010",
    ]

    # 5. Search by USN, name, email, and course code
    assert [s["usn"] for s in client.get(f"{API}/students?search=kiran", headers=fac).json()["students"]] == [
        "3BR25AI066"
    ]
    assert [s["usn"] for s in client.get(f"{API}/students?search=1BAI303", headers=fac).json()["students"]] == [
        "3BR25AI001",
        "3BR25EC010",
    ]
    assert [s["usn"] for s in client.get(f"{API}/students?search=3br25ai002@student.college.edu", headers=fac).json()["students"]] == [
        "3BR25AI002"
    ]


def test_upload_get_replace_delete_student_photo_png_jpg_webp(photo_env):
    client, engine, headers, storage_dir = photo_env
    fac = headers["faculty"]
    hod = headers["hod"]

    # 1. Upload PNG for non-066-137 enrolled USN 3BR25AI001
    png_bytes = _make_image_bytes("PNG", "navy")
    up1 = client.post(
        f"{API}/students/3BR25AI001/photo",
        headers=fac,
        files={"file": ("aarav_v1.png", png_bytes, "image/png")},
    )
    assert up1.status_code == 201, up1.text
    item1 = up1.json()
    assert item1["usn"] == "3BR25AI001"
    assert item1["category"] == "photos"
    path1 = storage_dir / item1["file_path"]
    assert path1.is_file()

    # Reload via GET /students/{usn}/photo
    get1 = client.get(f"{API}/students/3BR25AI001/photo", headers=fac)
    assert get1.status_code == 200
    assert get1.headers["content-type"].startswith("image/png")
    assert get1.headers["x-content-type-options"] == "nosniff"
    assert get1.headers["cache-control"] == "no-store"
    assert get1.content == png_bytes

    # Directory listing reflects has_photo=True and photo_url
    list1 = client.get(f"{API}/students?search=3BR25AI001", headers=fac).json()
    stu1 = list1["students"][0]
    assert stu1["has_photo"] is True
    assert stu1["photo_url"] == "/api/student-credentials/students/3BR25AI001/photo"
    assert stu1["photo_credential_id"] == item1["credential_id"]

    # 2. Replace with JPG -> cleans up prior DB row & disk file
    jpg_bytes = _make_image_bytes("JPEG", "crimson")
    up2 = client.post(
        f"{API}/students/3BR25AI001/photo",
        headers=hod,
        files={"file": ("aarav_v2.jpg", jpg_bytes, "image/jpeg")},
    )
    assert up2.status_code == 201, up2.text
    item2 = up2.json()
    path2 = storage_dir / item2["file_path"]
    assert path2.is_file()
    assert not path1.exists(), "Replaced photo file must be deleted from disk"

    with Session(engine) as db:
        rows = (
            db.query(StudentCredential)
            .filter(StudentCredential.usn == "3BR25AI001", StudentCredential.category == "photos")
            .all()
        )
        assert len(rows) == 1
        assert rows[0].credential_id == item2["credential_id"]

    get2 = client.get(f"{API}/students/3BR25AI001/photo", headers=fac)
    assert get2.status_code == 200
    assert get2.headers["content-type"].startswith("image/jpeg")
    assert get2.content == jpg_bytes

    # 3. Upload WEBP for 3BR25AI066 after a prior /folders/066/photos upload -> cleans up all prior photo rows/files
    prior = client.post(
        f"{API}/folders/066/photos",
        headers=fac,
        files={"file": ("old_066.png", _make_image_bytes("PNG", "gray"), "image/png")},
    )
    assert prior.status_code == 201
    prior_path = storage_dir / prior.json()["file_path"]
    assert prior_path.is_file()

    webp_bytes = _make_image_bytes("WEBP", "green")
    up_webp = client.post(
        f"{API}/students/3BR25AI066/photo",
        headers=fac,
        files={"file": ("kiran.webp", webp_bytes, "image/webp")},
    )
    assert up_webp.status_code == 201, up_webp.text
    assert not prior_path.exists()
    get_webp = client.get(f"{API}/students/3BR25AI066/photo", headers=fac)
    assert get_webp.status_code == 200
    assert get_webp.headers["content-type"].startswith("image/webp")
    assert get_webp.content == webp_bytes

    with Session(engine) as db:
        rows_066 = (
            db.query(StudentCredential)
            .filter(StudentCredential.usn == "3BR25AI066", StudentCredential.category == "photos")
            .all()
        )
        assert len(rows_066) == 1

    # 4. DELETE removes all photo rows and disk files so has_photo becomes False
    del_r = client.delete(f"{API}/students/3BR25AI001/photo", headers=fac)
    assert del_r.status_code == 200, del_r.text
    assert not path2.exists()
    assert client.get(f"{API}/students/3BR25AI001/photo", headers=fac).status_code == 404
    assert client.delete(f"{API}/students/3BR25AI001/photo", headers=fac).status_code == 404

    after_del = client.get(f"{API}/students?search=3BR25AI001", headers=fac).json()["students"][0]
    assert after_del["has_photo"] is False
    assert after_del["photo_url"] is None

    with Session(engine) as db:
        actions = [
            ev.action
            for ev in db.query(AuditEvent).filter(AuditEvent.entity_type == "StudentCredential").all()
        ]
        assert "credential.upload" in actions
        assert "credential.delete" in actions


def test_student_photo_validation_413_400_404_and_rbac_401_403(photo_env, monkeypatch: pytest.MonkeyPatch):
    client, _, headers, storage_dir = photo_env
    fac = headers["faculty"]

    # 1. Oversized (> 5 MB) -> 413
    over_5mb = _make_image_bytes("PNG") + (b"\x00" * (5 * 1024 * 1024 + 64))
    assert (
        client.post(
            f"{API}/students/3BR25AI001/photo",
            headers=fac,
            files={"file": ("huge.png", over_5mb, "image/png")},
        ).status_code
        == 413
    )

    monkeypatch.setattr(app_config, "MAX_CREDENTIAL_FILE_BYTES", 256)
    assert (
        client.post(
            f"{API}/students/3BR25AI001/photo",
            headers=fac,
            files={"file": ("over256.png", _make_image_bytes("PNG") + b"A" * 300, "image/png")},
        ).status_code
        == 413
    )
    monkeypatch.setattr(app_config, "MAX_CREDENTIAL_FILE_BYTES", 5 * 1024 * 1024)

    # 2. Spoofed / invalid / non-image / empty files -> 400
    invalid_files = [
        ("fake.png", b"<html>not-a-png</html>", "image/png"),
        ("fake.jpg", _make_image_bytes("PNG"), "image/jpeg"),
        ("bad.webp", b"RIFF1234WEBPcorrupt", "image/webp"),
        ("script.svg", b"<svg xmlns='http://www.w3.org/2000/svg'></svg>", "image/svg+xml"),
        ("doc.pdf", _make_pdf_bytes(), "application/pdf"),
        ("empty.png", b"", "image/png"),
        ("../evil.png", _make_image_bytes("PNG"), "image/png"),
    ]
    for fname, payload, mime in invalid_files:
        r = client.post(
            f"{API}/students/3BR25AI001/photo",
            headers=fac,
            files={"file": (fname, payload, mime)},
        )
        assert r.status_code == 400, f"Expected 400 for {fname}, got {r.status_code}: {r.text}"

    # 3. Missing student USN -> 404
    assert (
        client.post(
            f"{API}/students/999ZZ99999/photo",
            headers=fac,
            files={"file": ("ok.png", _make_image_bytes("PNG"), "image/png")},
        ).status_code
        == 404
    )
    assert client.get(f"{API}/students/999ZZ99999/photo", headers=fac).status_code == 404
    assert client.delete(f"{API}/students/999ZZ99999/photo", headers=fac).status_code == 404

    # 4. Invalid USN traversal -> 400
    assert (
        client.post(
            f"{API}/students/%2e%2e/photo",
            headers=fac,
            files={"file": ("ok.png", _make_image_bytes("PNG"), "image/png")},
        ).status_code
        == 400
    )

    # 5. RBAC: 401 unauthenticated / invalid JWT, 403 student & principal
    valid_png = ("ok.png", _make_image_bytes("PNG"), "image/png")
    for hdr in (None, {"Authorization": "Bearer invalid.jwt.token"}):
        assert client.get(f"{API}/students", headers=hdr).status_code == 401
        assert client.post(f"{API}/students/3BR25AI001/photo", headers=hdr, files={"file": valid_png}).status_code == 401
        assert client.get(f"{API}/students/3BR25AI001/photo", headers=hdr).status_code == 401
        assert client.delete(f"{API}/students/3BR25AI001/photo", headers=hdr).status_code == 401

    for role_key in ("student", "principal"):
        hdr = headers[role_key]
        assert client.get(f"{API}/students", headers=hdr).status_code == 403
        assert client.post(f"{API}/students/3BR25AI001/photo", headers=hdr, files={"file": valid_png}).status_code == 403
        assert client.get(f"{API}/students/3BR25AI001/photo", headers=hdr).status_code == 403
        assert client.delete(f"{API}/students/3BR25AI001/photo", headers=hdr).status_code == 403

    assert not storage_dir.exists() or not any(storage_dir.rglob("*"))
