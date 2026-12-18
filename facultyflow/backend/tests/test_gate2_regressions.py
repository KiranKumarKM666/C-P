"""Regression test for Gate 2 challenger finding: whitespace in {usn} on student photo endpoints."""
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
from app.models import Course, Student, User


def _make_png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), color="navy").save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture()
def gate2_photo_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    storage_dir = tmp_path / "student_credentials"
    monkeypatch.setattr(app_config, "STUDENT_CREDENTIALS_DIR", storage_dir)
    monkeypatch.setattr(app_config, "CREDENTIALS_USN_PREFIX", "3BR25AI")
    monkeypatch.setattr(app_config, "MAX_CREDENTIAL_FILE_BYTES", 5 * 1024 * 1024)

    db_path = tmp_path / "gate2_reg.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)

    def override_get_db():
        with Session(engine, autoflush=False) as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    login_attempts.clear()

    with Session(engine) as db:
        fac = User(name="Dr. B M Vidyavathi", email="vidyavathi@bitm.edu", role="faculty", password_hash="x")
        db.add(fac)
        db.flush()
        c1 = Course(course_name="Data Structures and Applications", course_code="1BAI305", semester=3, faculty_id=fac.user_id)
        db.add(c1)
        db.flush()
        db.add(Student(usn="3BR25AI001", name="Aarav Sharma", email="3br25ai001@student.college.edu", course_id=c1.course_id))
        db.commit()
        headers = {"Authorization": f"Bearer {create_token(fac)}"}

    try:
        with TestClient(app) as client:
            yield client, headers, storage_dir
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


@pytest.mark.parametrize("bad_usn_segment", ["3BR25AI001%20", "%203BR25AI001", "3BR25AI001%09"])
def test_student_photo_rejects_leading_or_trailing_whitespace_in_usn(gate2_photo_env, bad_usn_segment: str):
    """Leading/trailing whitespace in {usn} (e.g. 3BR25AI001%20) must return 400 and write zero files."""
    client, headers, storage_dir = gate2_photo_env
    png_bytes = _make_png_bytes()

    r_post = client.post(
        f"/api/student-credentials/students/{bad_usn_segment}/photo",
        headers=headers,
        files={"file": ("photo.png", png_bytes, "image/png")},
    )
    assert r_post.status_code == 400, f"Expected 400 for {bad_usn_segment}, got {r_post.status_code}: {r_post.text}"

    r_get = client.get(
        f"/api/student-credentials/students/{bad_usn_segment}/photo",
        headers=headers,
    )
    assert r_get.status_code == 400, f"Expected 400 on GET for {bad_usn_segment}, got {r_get.status_code}"

    r_del = client.delete(
        f"/api/student-credentials/students/{bad_usn_segment}/photo",
        headers=headers,
    )
    assert r_del.status_code == 400, f"Expected 400 on DELETE for {bad_usn_segment}, got {r_del.status_code}"

    assert not storage_dir.exists() or not any(storage_dir.rglob("*"))
