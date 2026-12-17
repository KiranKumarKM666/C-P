"""Automated backend API, storage, DB, RBAC, and security tests for Student Credentials."""
import concurrent.futures
import io
import threading
import zipfile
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
from app.services import student_credentials as cred_service

API = "/api/student-credentials"


def _make_png_bytes(color: str = "navy") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), color=color).save(buf, format="PNG")
    return buf.getvalue()


def _make_jpeg_bytes(color: str = "teal") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), color=color).save(buf, format="JPEG")
    return buf.getvalue()


def _make_pdf_bytes(text: str = "Aadhaar Verification") -> bytes:
    return (
        b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n"
        + f"% {text}\n%%EOF\n".encode("ascii")
    )


def _make_ooxml_bytes(kind: str) -> bytes:
    """Create a minimal valid OOXML .docx (word/) or .xlsx (xl/) ZIP archive."""
    prefix = "word" if kind == "docx" else "xl"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"></Types>',
        )
        zf.writestr(f"{prefix}/document.xml", "<root>ok</root>")
    return buf.getvalue()


@pytest.fixture()
def cred_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    storage_dir = tmp_path / "student_credentials"
    monkeypatch.setattr(app_config, "STUDENT_CREDENTIALS_DIR", storage_dir)
    monkeypatch.setattr(app_config, "CREDENTIALS_USN_PREFIX", "3BR25AI")
    monkeypatch.setattr(app_config, "MAX_CREDENTIAL_FILE_BYTES", 5 * 1024 * 1024)

    db_path = tmp_path / "credentials_test.db"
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

        course = Course(
            course_name="Data Structures and Applications",
            course_code="1BAI305",
            semester=3,
            faculty_id=faculty.user_id,
        )
        db.add(course)
        db.flush()

        st_066 = Student(
            usn="3BR25AI066",
            name="Kiran Kumar",
            email="kiran066@student.college.edu",
            course_id=course.course_id,
        )
        st_alt = Student(
            usn="3BR25EC066",
            name="Aarav Alt",
            email="aarav.alt@student.college.edu",
            course_id=course.course_id,
        )
        db.add_all([st_066, st_alt])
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
            yield client, engine, headers, storage_dir, tmp_path
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def test_folder_listing_range_066_to_137_and_filters(cred_env):
    client, _, headers, _, _ = cred_env
    fac = headers["faculty"]

    resp = client.get(f"{API}/folders", headers=fac)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["prefix"] == "3BR25AI"
    assert data["range_start"] == "066"
    assert data["range_end"] == "137"
    assert data["total_folders"] == 72
    assert len(data["folders"]) == 72
    assert data["folders"][0]["usn"] == "3BR25AI066"
    assert data["folders"][0]["student_name"] == "Kiran Kumar"
    assert data["folders"][-1]["usn"] == "3BR25AI137"

    # Upload one Aadhaar file to 066 and one photo to 137
    up_aadhaar = client.post(
        f"{API}/folders/066/aadhaar",
        headers=fac,
        files={"file": ("aadhaar_066.pdf", _make_pdf_bytes(), "application/pdf")},
    )
    assert up_aadhaar.status_code == 201, up_aadhaar.text

    up_photo = client.post(
        f"{API}/folders/137/photos",
        headers=fac,
        files={"file": ("photo_137.png", _make_png_bytes(), "image/png")},
    )
    assert up_photo.status_code == 201, up_photo.text

    # Search by roll, USN, and student name
    by_roll = client.get(f"{API}/folders?search=100", headers=fac)
    assert by_roll.status_code == 200
    assert [f["usn"] for f in by_roll.json()["folders"]] == ["3BR25AI100"]

    by_name = client.get(f"{API}/folders?search=Kiran", headers=fac)
    assert by_name.status_code == 200
    assert [f["usn"] for f in by_name.json()["folders"]] == ["3BR25AI066"]

    # Category filter
    cat_aadhaar = client.get(f"{API}/folders?category=aadhaar", headers=fac)
    assert cat_aadhaar.status_code == 200
    assert [f["usn"] for f in cat_aadhaar.json()["folders"]] == ["3BR25AI066"]

    cat_photos = client.get(f"{API}/folders?category=photos", headers=fac)
    assert cat_photos.status_code == 200
    assert [f["usn"] for f in cat_photos.json()["folders"]] == ["3BR25AI137"]

    # Invalid category returns 400
    bad_cat = client.get(f"{API}/folders?category=pan", headers=fac)
    assert bad_cat.status_code == 400

    # has_files filter
    with_files = client.get(f"{API}/folders?has_files=true", headers=fac)
    assert with_files.status_code == 200
    assert with_files.json()["total_folders"] == 2
    assert {f["usn"] for f in with_files.json()["folders"]} == {"3BR25AI066", "3BR25AI137"}

    without_files = client.get(f"{API}/folders?has_files=false", headers=fac)
    assert without_files.status_code == 200
    assert without_files.json()["total_folders"] == 70


def test_crud_usn_formats_storage_layout_db_and_audit(cred_env):
    client, engine, headers, storage_dir, _ = cred_env
    admin = headers["admin"]
    hod = headers["hod"]
    fac = headers["faculty"]

    # 1. Upload bare USNs (066, 100, 137), prefixed USNs (3BR25AI066, 3br25ai137), and alternate prefix (3BR25EC066)
    uploads = [
        ("066", "aadhaar", ("aadhaar_front.pdf", _make_pdf_bytes(), "application/pdf"), "Front PDF", admin, "3BR25AI066"),
        ("100", "photos", ("passport.jpg", _make_jpeg_bytes(), "image/jpeg"), "Passport Photo", hod, "3BR25AI100"),
        ("137", "documents", ("marks_card.txt", b"Semester 1 GPA: 9.1", "text/plain"), "Grade Note", fac, "3BR25AI137"),
        ("3BR25AI066", "documents", ("resume.docx", _make_ooxml_bytes("docx"), "application/vnd.openxmlformats-officedocument.wordprocessingml.document"), "Resume DOCX", fac, "3BR25AI066"),
        ("3br25ai137", "documents", ("sheet.xlsx", _make_ooxml_bytes("xlsx"), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"), "Scores XLSX", admin, "3BR25AI137"),
        ("3BR25EC066", "photos", ("alt_photo.png", _make_png_bytes("green"), "image/png"), "Alt Prefix Photo", fac, "3BR25EC066"),
    ]

    created_items = []
    for raw_usn, category, file_tuple, label, hdr, expected_usn in uploads:
        r = client.post(
            f"{API}/folders/{raw_usn}/{category}",
            headers=hdr,
            files={"file": file_tuple},
            data={"label": label},
        )
        assert r.status_code == 201, r.text
        item = r.json()
        assert item["usn"] == expected_usn
        assert item["category"] == category
        assert item["file_path"].startswith(f"{expected_usn}/{category}/")
        assert item["label"] == label
        assert item["uploaded_at"]
        assert item["uploaded_by_name"]

        disk_file = storage_dir / item["file_path"]
        assert disk_file.is_file(), f"Expected stored file at {disk_file}"
        assert disk_file.parent == storage_dir / expected_usn / category
        created_items.append(item)

    # 2. Verify folder detail, metadata item, view (inline + nosniff), download (attachment)
    folder_066 = client.get(f"{API}/folders/066", headers=fac)
    assert folder_066.status_code == 200
    f066 = folder_066.json()
    assert f066["usn"] == "3BR25AI066"
    assert f066["student_name"] == "Kiran Kumar"
    assert f066["storage_paths"] == {
        "aadhaar": "3BR25AI066/aadhaar/",
        "photos": "3BR25AI066/photos/",
        "documents": "3BR25AI066/documents/",
    }
    assert f066["counts"] == {"aadhaar": 1, "photos": 0, "documents": 1, "total": 2}

    first_id = created_items[0]["credential_id"]
    meta_r = client.get(f"{API}/files/{first_id}", headers=fac)
    assert meta_r.status_code == 200
    assert meta_r.json()["file_type"] == "application/pdf"

    view_r = client.get(f"{API}/files/{first_id}/view", headers=fac)
    assert view_r.status_code == 200
    assert view_r.headers["x-content-type-options"] == "nosniff"
    assert view_r.headers["content-disposition"].startswith("inline")
    assert view_r.content.startswith(b"%PDF-")

    dl_r = client.get(f"{API}/files/{first_id}/download", headers=fac)
    assert dl_r.status_code == 200
    assert dl_r.headers["x-content-type-options"] == "nosniff"
    assert dl_r.headers["content-disposition"].startswith("attachment")
    assert dl_r.content == view_r.content

    # 3. Verify PUT replace removes old disk file and updates metadata
    old_disk_path = storage_dir / created_items[0]["file_path"]
    assert old_disk_path.is_file()
    put_r = client.put(
        f"{API}/files/{first_id}",
        headers=hod,
        files={"file": ("aadhaar_updated.png", _make_png_bytes("red"), "image/png")},
        data={"label": "Updated Aadhaar PNG"},
    )
    assert put_r.status_code == 200, put_r.text
    updated = put_r.json()
    assert updated["original_filename"] == "aadhaar_updated.png"
    assert updated["file_type"] == "image/png"
    assert updated["label"] == "Updated Aadhaar PNG"
    assert updated["updated_by_name"] == "Prof. Explicit HOD"
    assert not old_disk_path.exists(), "Old file should be removed after PUT replace"
    new_disk_path = storage_dir / updated["file_path"]
    assert new_disk_path.is_file()

    # 4. Verify POST with replace_existing=true replaces existing slot file cleanly
    photo_item = created_items[1]
    old_photo_path = storage_dir / photo_item["file_path"]
    assert old_photo_path.is_file()
    rep_post = client.post(
        f"{API}/folders/3BR25AI100/photos",
        headers=fac,
        files={"file": ("new_passport.png", _make_png_bytes("blue"), "image/png")},
        data={"label": "Replaced via POST", "replace_existing": "true"},
    )
    assert rep_post.status_code == 201, rep_post.text
    assert rep_post.json()["credential_id"] == photo_item["credential_id"]
    assert not old_photo_path.exists()
    assert (storage_dir / rep_post.json()["file_path"]).is_file()

    # 5. Verify DELETE removes DB record and disk file
    del_target = created_items[2]
    del_disk_path = storage_dir / del_target["file_path"]
    assert del_disk_path.is_file()
    del_r = client.delete(f"{API}/files/{del_target['credential_id']}", headers=admin)
    assert del_r.status_code == 200
    assert del_r.json() == {
        "deleted": True,
        "credential_id": del_target["credential_id"],
        "usn": "3BR25AI137",
        "category": "documents",
    }
    assert not del_disk_path.exists()
    assert client.get(f"{API}/files/{del_target['credential_id']}", headers=admin).status_code == 404

    # 6. Verify DB StudentCredential & AuditEvent rows
    with Session(engine) as db:
        rows = db.query(StudentCredential).all()
        assert len(rows) == 5
        actions = [
            ev.action
            for ev in db.query(AuditEvent)
            .filter(AuditEvent.entity_type == "StudentCredential")
            .order_by(AuditEvent.event_id.asc())
            .all()
        ]
        assert "credential.upload" in actions
        assert "credential.replace" in actions
        assert "credential.delete" in actions


def test_rbac_enforcement_401_and_403(cred_env):
    client, _, headers, _, _ = cred_env

    # Seed one file as admin so file-level endpoints exist
    up = client.post(
        f"{API}/folders/066/aadhaar",
        headers=headers["admin"],
        files={"file": ("id.pdf", _make_pdf_bytes(), "application/pdf")},
    )
    assert up.status_code == 201
    cid = up.json()["credential_id"]

    # Unauthenticated & invalid token -> 401
    bad_auth_sets = [None, {"Authorization": "Bearer not-a-valid-jwt"}]
    for hdr in bad_auth_sets:
        assert client.get(f"{API}/folders", headers=hdr).status_code == 401
        assert client.get(f"{API}/folders/066", headers=hdr).status_code == 401
        assert (
            client.post(
                f"{API}/folders/066/aadhaar",
                headers=hdr,
                files={"file": ("x.pdf", _make_pdf_bytes(), "application/pdf")},
            ).status_code
            == 401
        )
        assert client.get(f"{API}/files/{cid}", headers=hdr).status_code == 401
        assert client.get(f"{API}/files/{cid}/view", headers=hdr).status_code == 401
        assert client.get(f"{API}/files/{cid}/download", headers=hdr).status_code == 401
        assert client.put(f"{API}/files/{cid}", headers=hdr, data={"label": "x"}).status_code == 401
        assert client.delete(f"{API}/files/{cid}", headers=hdr).status_code == 401

    # Unauthorized roles: student and principal -> 403 on all endpoints
    for role_key in ("student", "principal"):
        hdr = headers[role_key]
        assert client.get(f"{API}/folders", headers=hdr).status_code == 403
        assert client.get(f"{API}/folders/066", headers=hdr).status_code == 403
        assert (
            client.post(
                f"{API}/folders/066/aadhaar",
                headers=hdr,
                files={"file": ("x.pdf", _make_pdf_bytes(), "application/pdf")},
            ).status_code
            == 403
        )
        assert client.get(f"{API}/files/{cid}", headers=hdr).status_code == 403
        assert client.get(f"{API}/files/{cid}/view", headers=hdr).status_code == 403
        assert client.get(f"{API}/files/{cid}/download", headers=hdr).status_code == 403
        assert client.put(f"{API}/files/{cid}", headers=hdr, data={"label": "x"}).status_code == 403
        assert client.delete(f"{API}/files/{cid}", headers=hdr).status_code == 403

    # Authorized roles: admin, hod, faculty -> 200/201
    for role_key in ("admin", "hod", "faculty"):
        hdr = headers[role_key]
        assert client.get(f"{API}/folders", headers=hdr).status_code == 200
        assert client.get(f"{API}/folders/066", headers=hdr).status_code == 200
        assert client.get(f"{API}/files/{cid}", headers=hdr).status_code == 200


def test_security_blocked_types_magic_spoofing_size_usn_and_traversal(cred_env, monkeypatch: pytest.MonkeyPatch):
    client, _, headers, storage_dir, tmp_path = cred_env
    fac = headers["faculty"]

    # 1. Blocked executable/script/HTML/SVG extensions -> 400
    for ext, content, mime in [
        (".exe", b"MZ\x90\x00evil", "application/x-msdownload"),
        (".bat", b"@echo off\n", "text/plain"),
        (".sh", b"#!/bin/sh\necho hi\n", "application/x-sh"),
        (".js", b"alert(1)", "application/javascript"),
        (".html", b"<html><script>alert(1)</script></html>", "text/html"),
        (".svg", b"<svg xmlns='http://www.w3.org/2000/svg'></svg>", "image/svg+xml"),
    ]:
        r = client.post(
            f"{API}/folders/066/documents",
            headers=fac,
            files={"file": (f"payload{ext}", content, mime)},
        )
        assert r.status_code == 400, f"Expected 400 for blocked ext {ext}, got {r.status_code}"

    # 2. Spoofed magic bytes renamed to allowed extensions -> 400
    spoofed_cases = [
        ("aadhaar", "fake.pdf", b"MZ\x90\x00not-a-pdf", "application/pdf"),
        ("photos", "fake.jpg", b"<html><body>not-jpeg</body></html>", "image/jpeg"),
        ("documents", "fake.docx", b"MZ\x90\x00not-a-docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        ("documents", "xss.txt", b"   <script>alert(1)</script>", "text/plain"),
        ("documents", "xss.csv", b"<!doctype html><html></html>", "text/csv"),
    ]
    for cat, fname, payload, mime in spoofed_cases:
        r = client.post(
            f"{API}/folders/066/{cat}",
            headers=fac,
            files={"file": (fname, payload, mime)},
        )
        assert r.status_code == 400, f"Expected 400 for spoofed {fname}, got {r.status_code}"

    # 3. Empty 0-byte file -> 400
    empty_r = client.post(
        f"{API}/folders/066/aadhaar",
        headers=fac,
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )
    assert empty_r.status_code == 400

    # 4. Oversized file -> 413 (both > 5 MB default and monkeypatched limit)
    over_5mb = _make_pdf_bytes() + (b"A" * (5 * 1024 * 1024 + 64))
    over_r = client.post(
        f"{API}/folders/066/aadhaar",
        headers=fac,
        files={"file": ("huge.pdf", over_5mb, "application/pdf")},
    )
    assert over_r.status_code == 413

    monkeypatch.setattr(app_config, "MAX_CREDENTIAL_FILE_BYTES", 1024)
    small_over = _make_pdf_bytes() + (b"B" * 1100)
    over_patched = client.post(
        f"{API}/folders/066/aadhaar",
        headers=fac,
        files={"file": ("over1k.pdf", small_over, "application/pdf")},
    )
    assert over_patched.status_code == 413
    monkeypatch.setattr(app_config, "MAX_CREDENTIAL_FILE_BYTES", 5 * 1024 * 1024)

    # 5. Path traversal & NUL byte inputs -> 400 and ZERO files written anywhere
    valid_pdf = _make_pdf_bytes()
    for bad_name in (
        "../evil.pdf",
        "..\\..\\evil.png",
        "%2e%2e/x.pdf",
        "evil\x00.pdf",
    ):
        cat = "photos" if bad_name.endswith(".png") else "aadhaar"
        payload = _make_png_bytes() if cat == "photos" else valid_pdf
        mime = "image/png" if cat == "photos" else "application/pdf"
        r = client.post(
            f"{API}/folders/066/{cat}",
            headers=fac,
            files={"file": (bad_name, payload, mime)},
        )
        assert r.status_code == 400, f"Expected 400 for traversal filename {bad_name!r}, got {r.status_code}"

    # USN traversal / NUL byte via HTTP and direct validator
    for bad_usn_url in ("%2e%2e", "066%00", "066.."):
        r_get = client.get(f"{API}/folders/{bad_usn_url}", headers=fac)
        assert r_get.status_code == 400
        r_post = client.post(
            f"{API}/folders/{bad_usn_url}/aadhaar",
            headers=fac,
            files={"file": ("ok.pdf", valid_pdf, "application/pdf")},
        )
        assert r_post.status_code == 400

    with pytest.raises(Exception) as exc_info:
        cred_service.normalize_usn("066\x00")
    assert getattr(exc_info.value, "status_code", None) == 400

    # 6. Out-of-range / invalid USNs -> 400
    for bad_usn in ("065", "138", "001", "66", "3BR25AI065", "3BR25AI138"):
        assert client.get(f"{API}/folders/{bad_usn}", headers=fac).status_code == 400
        assert (
            client.post(
                f"{API}/folders/{bad_usn}/aadhaar",
                headers=fac,
                files={"file": ("ok.pdf", valid_pdf, "application/pdf")},
            ).status_code
            == 400
        )

    # 7. Invalid categories -> 400
    for bad_cat in ("pan", "%2e%2eaadhaar"):
        assert (
            client.post(
                f"{API}/folders/066/{bad_cat}",
                headers=fac,
                files={"file": ("ok.pdf", valid_pdf, "application/pdf")},
            ).status_code
            == 400
        )

    # Ensure zero files were written inside storage_dir or stray paths in tmp_path
    assert not storage_dir.exists() or not any(storage_dir.rglob("*"))
    assert not (tmp_path / "evil.pdf").exists()
    assert not (tmp_path / "evil.png").exists()


def test_concurrent_uploads_to_new_usn_folder(cred_env):
    _, engine, headers, storage_dir, _ = cred_env
    fac = headers["faculty"]
    num_threads = 8
    barrier = threading.Barrier(num_threads)

    def worker(idx: int) -> tuple[int, dict]:
        with TestClient(app) as tc:
            barrier.wait(timeout=10)
            resp = tc.post(
                f"{API}/folders/070/documents",
                headers=fac,
                files={"file": (f"concurrent_{idx}.txt", f"note {idx}".encode(), "text/plain")},
                data={"label": f"Doc {idx}"},
            )
            return resp.status_code, resp.json()

    with concurrent.futures.ThreadPoolExecutor(max_workers=num_threads) as pool:
        futures = [pool.submit(worker, i) for i in range(num_threads)]
        results = [f.result(timeout=20) for f in futures]

    assert len(results) == num_threads
    assert all(status == 201 for status, _ in results), results

    with Session(engine) as db:
        folders = db.query(StudentCredentialFolder).filter_by(usn="3BR25AI070").all()
        assert len(folders) == 1
        creds = db.query(StudentCredential).filter_by(usn="3BR25AI070").all()
        assert len(creds) == num_threads

    doc_dir = storage_dir / "3BR25AI070" / "documents"
    assert doc_dir.is_dir()
    disk_files = [p for p in doc_dir.iterdir() if p.is_file()]
    assert len(disk_files) == num_threads


def test_concurrent_put_and_delete_same_credential(cred_env):
    client, engine, headers, storage_dir, _ = cred_env
    fac = headers["faculty"]
    hod = headers["hod"]

    def do_put(barrier: threading.Barrier, cred_id: int, idx: int) -> int:
        with TestClient(app) as tc:
            barrier.wait(timeout=10)
            r = tc.put(
                f"{API}/files/{cred_id}",
                headers=hod,
                files={"file": (f"replaced_{idx}.png", _make_png_bytes("green"), "image/png")},
            )
            return r.status_code

    def do_delete(barrier: threading.Barrier, cred_id: int) -> int:
        with TestClient(app) as tc:
            barrier.wait(timeout=10)
            r = tc.delete(f"{API}/files/{cred_id}", headers=fac)
            return r.status_code

    for round_idx in range(5):
        up = client.post(
            f"{API}/folders/071/photos",
            headers=fac,
            files={"file": (f"round_{round_idx}.png", _make_png_bytes("navy"), "image/png")},
        )
        assert up.status_code == 201, up.text
        cid = up.json()["credential_id"]

        barrier = threading.Barrier(2)
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            f_put = pool.submit(do_put, barrier, cid, round_idx)
            f_del = pool.submit(do_delete, barrier, cid)
            put_status = f_put.result(timeout=20)
            del_status = f_del.result(timeout=20)

        assert put_status in (200, 404), f"Round {round_idx} PUT returned {put_status}"
        assert del_status in (200, 404), f"Round {round_idx} DELETE returned {del_status}"
        assert del_status == 200 or client.delete(f"{API}/files/{cid}", headers=fac).status_code in (200, 404)

        with Session(engine) as db:
            assert db.get(StudentCredential, cid) is None

        photo_dir = storage_dir / "3BR25AI071" / "photos"
        leftover = [p for p in photo_dir.iterdir() if p.is_file()] if photo_dir.exists() else []
        assert leftover == [], f"Orphan files left on disk after round {round_idx}: {leftover}"


def test_utf8_bom_bypass_rejected_for_txt_and_csv(cred_env):
    client, _, headers, storage_dir, _ = cred_env
    fac = headers["faculty"]

    bom_payloads = [
        b"\xef\xbb\xbf<script>alert(1)</script>",
        b"\xef\xbb\xbf  <!doctype html>",
        b"\xef\xbb\xbfMZ\x90\x00evil",
    ]
    for payload in bom_payloads:
        for ext, mime in ((".txt", "text/plain"), (".csv", "text/csv")):
            r = client.post(
                f"{API}/folders/066/documents",
                headers=fac,
                files={"file": (f"bom_bypass{ext}", payload, mime)},
            )
            assert r.status_code == 400, f"Expected 400 for BOM payload {payload!r} ({ext}), got {r.status_code}"

    assert not storage_dir.exists() or not any(storage_dir.rglob("*"))


def test_non_ascii_unicode_digits_in_usn_rejected(cred_env):
    client, _, headers, storage_dir, _ = cred_env
    fac = headers["faculty"]

    unicode_usns = ("07\u0669", "10\u0660", "3BR25AI07\u0669")
    for bad_usn in unicode_usns:
        r_get = client.get(f"{API}/folders/{bad_usn}", headers=fac)
        assert r_get.status_code == 400, f"Expected 400 on GET for {bad_usn!r}, got {r_get.status_code}"
        r_post = client.post(
            f"{API}/folders/{bad_usn}/documents",
            headers=fac,
            files={"file": ("note.txt", b"hello", "text/plain")},
        )
        assert r_post.status_code == 400, f"Expected 400 on POST for {bad_usn!r}, got {r_post.status_code}"

    assert not storage_dir.exists() or not any(storage_dir.rglob("*"))


def test_document_registry_endpoint_filters_and_rbac(cred_env):
    client, _, headers, _, _ = cred_env
    hod = headers["hod"]
    fac = headers["faculty"]
    stu = headers["student"]

    # Unauthenticated and unauthorized roles -> 401 / 403
    assert client.get(f"{API}/records").status_code == 401
    assert client.get(f"{API}/records", headers=stu).status_code == 403

    # Upload two documents across two USNs and categories
    r1 = client.post(
        f"{API}/folders/066/aadhaar",
        headers=hod,
        data={"label": "Aadhaar Front"},
        files={"file": ("aadhaar_066.pdf", _make_pdf_bytes(), "application/pdf")},
    )
    assert r1.status_code == 201

    r2 = client.post(
        f"{API}/folders/100/photos",
        headers=fac,
        data={"label": "ID Photo"},
        files={"file": ("photo_100.png", _make_png_bytes(), "image/png")},
    )
    assert r2.status_code == 201

    # Full registry
    reg = client.get(f"{API}/records", headers=hod)
    assert reg.status_code == 200
    body = reg.json()
    assert body["total_records"] == 2
    assert body["unique_students"] == 2
    assert body["counts"]["aadhaar"] == 1
    assert body["counts"]["photos"] == 1
    assert body["counts"]["documents"] == 0
    assert body["total_bytes"] > 0

    # Category filter
    reg_aadhaar = client.get(f"{API}/records?category=aadhaar", headers=fac)
    assert reg_aadhaar.status_code == 200
    assert reg_aadhaar.json()["total_records"] == 1
    assert reg_aadhaar.json()["records"][0]["usn"] == "3BR25AI066"
    assert reg_aadhaar.json()["records"][0]["label"] == "Aadhaar Front"

    # Search filter
    reg_search = client.get(f"{API}/records?search=photo_100", headers=fac)
    assert reg_search.status_code == 200
    assert reg_search.json()["total_records"] == 1
    assert reg_search.json()["records"][0]["usn"] == "3BR25AI100"


