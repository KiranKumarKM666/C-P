"""End-to-end Playwright browser tests against a live Uvicorn server with isolated DB & storage."""
import datetime as dt
import io
import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from PIL import Image
from playwright.sync_api import expect, sync_playwright
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models import Attendance, Course, Student, StudentCredential
from app.seed import ANCHOR_COURSE_CODE

BACKEND_DIR = Path(__file__).resolve().parents[1]
ADMIN_PW = os.getenv("SEED_ADMIN_PASSWORD", "BitmAdmin@2026")
FACULTY_PW = os.getenv("SEED_FACULTY_PASSWORD", "BitmFaculty@2026")
STUDENT_PW = os.getenv("SEED_STUDENT_PASSWORD", "BitmStudent@2026")


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _make_png(color: str = "navy") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (24, 24), color=color).save(buf, format="PNG")
    return buf.getvalue()


def _seed_isolated_db(db_path: Path) -> int:
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{db_path}"
    env["SEED_DEMO_DATA"] = "true"
    env["SEED_ADMIN_PASSWORD"] = ADMIN_PW
    env["SEED_FACULTY_PASSWORD"] = FACULTY_PW
    env["SEED_STUDENT_PASSWORD"] = STUDENT_PW
    subprocess.run(
        [sys.executable, "-m", "app.seed"],
        cwd=str(BACKEND_DIR),
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )

    # Also enroll 3BR25AI001 into 1BAI303 so multi-course deduplication is exercised E2E
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    try:
        with Session(engine) as db:
            anchor = db.query(Course).filter(Course.course_code == ANCHOR_COURSE_CODE).first()
            assert anchor is not None
            c2 = db.query(Course).filter(Course.course_code == "1BAI303").first()
            if c2 and not db.query(Student).filter(Student.course_id == c2.course_id, Student.usn == "3BR25AI001").first():
                db.add(
                    Student(
                        usn="3BR25AI001",
                        name="Aarav Sharma",
                        email="3br25ai001@student.college.edu",
                        course_id=c2.course_id,
                    )
                )
            db.commit()
            return anchor.course_id
    finally:
        engine.dispose()


@pytest.fixture(scope="module")
def e2e_server(tmp_path_factory: pytest.TempPathFactory):
    tmp_path = tmp_path_factory.mktemp("e2e_att_photos")
    db_path = tmp_path / "e2e_test.db"
    storage_dir = tmp_path / "e2e_credentials"
    fixtures_dir = tmp_path / "e2e_fixtures"
    fixtures_dir.mkdir(parents=True, exist_ok=True)

    anchor_cid = _seed_isolated_db(db_path)

    # Attendance fixtures
    (fixtures_dir / "bad_unknown.txt").write_text(
        "PRESENT:\n3BR25AI001, 002\nABSENT:\n003, 999\n",
        encoding="utf-8",
    )
    (fixtures_dir / "bad_duplicate.txt").write_text(
        "PRESENT:\n001, 001\nABSENT:\n003\n",
        encoding="utf-8",
    )
    (fixtures_dir / "valid_rollcall.txt").write_text(
        "PRESENT:\n3BR25AI001, 002\nABSENT:\n003, 004\n",
        encoding="utf-8",
    )
    (fixtures_dir / "valid_rollcall.csv").write_text(
        "PRESENT,3BR25AI005,006\nABSENT,007,008\n",
        encoding="utf-8",
    )

    # Student photo fixtures
    (fixtures_dir / "photo_aarav.png").write_bytes(_make_png("teal"))
    (fixtures_dir / "invalid_fake.png").write_bytes(b"<html><body>not-a-real-png</body></html>")

    port = _free_port()
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{db_path}"
    env["STUDENT_CREDENTIALS_DIR"] = str(storage_dir)
    env["SEED_DEMO_DATA"] = "false"

    log_path = tmp_path / "uvicorn.log"
    log_file = log_path.open("wb")
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--timeout-keep-alive",
            "1",
            "--log-level",
            "warning",
        ],
        cwd=str(BACKEND_DIR),
        env=env,
        stdout=log_file,
        stderr=subprocess.STDOUT,
    )

    base_url = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 60.0
    healthy = False
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            log_file.close()
            raise RuntimeError(f"Uvicorn exited early:\n{log_path.read_text(encoding='utf-8', errors='replace')}")
        try:
            with urllib.request.urlopen(f"{base_url}/health", timeout=1.0) as resp:
                if resp.status == 200:
                    healthy = True
                    break
        except (urllib.error.URLError, OSError):
            time.sleep(0.25)

    if not healthy:
        proc.terminate()
        log_file.close()
        raise RuntimeError(f"Live Uvicorn server did not become healthy:\n{log_path.read_text(encoding='utf-8', errors='replace')}")

    try:
        yield base_url, db_path, storage_dir, fixtures_dir, anchor_cid
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        log_file.close()


def _new_context(browser, viewport: dict[str, int]):
    context = browser.new_context(viewport=viewport)
    context.route("https://images.unsplash.com/**", lambda route: route.abort())
    return context


def _login_via_ui(page, base_url: str, email: str, password: str) -> None:
    page.goto(f"{base_url}/login", wait_until="domcontentloaded")
    email_input = page.locator('input[type="email"]')
    expect(email_input).to_be_visible(timeout=10000)
    email_input.fill(email)
    page.locator('input[type="password"]').fill(password)
    page.locator('button[type="submit"]').click()


def test_e2e_attendance_file_scan_verify_sync_and_reload_persistence(e2e_server):
    base_url, db_path, _, fixtures_dir, anchor_cid = e2e_server
    today = dt.date.today()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = _new_context(browser, {"width": 1280, "height": 900})
        page = context.new_page()

        try:
            _login_via_ui(page, base_url, "vidyavathi@bitm.edu", FACULTY_PW)
            page.wait_for_url("**/dashboard", timeout=10000)

            page.get_by_role("link", name="Attendance", exact=True).click()
            page.wait_for_url("**/attendance", timeout=10000)

            expect(page.locator('[data-testid="quick-present-absent-card"]')).to_be_visible(timeout=10000)
            file_input = page.locator('[data-testid="attendance-file-input"]')
            expect(file_input).to_be_attached(timeout=10000)

            # 1. Upload .txt with Present + Absent + unknown USN 999 -> auto-populates, shows summary, blocks save
            file_input.set_input_files(str(fixtures_dir / "bad_unknown.txt"))

            present_input = page.locator('[data-testid="quick-present-input"]')
            absent_input = page.locator('[data-testid="quick-absent-input"]')
            expect(present_input).to_have_value(
                re.compile(r"3BR25AI001.*3BR25AI002", re.DOTALL),
                timeout=10000,
            )
            expect(absent_input).to_have_value(
                re.compile(r"3BR25AI003.*999", re.DOTALL),
                timeout=10000,
            )

            summary = page.locator('[data-testid="quick-check-summary"]')
            expect(summary).to_be_visible(timeout=10000)
            expect(summary).to_contain_text("999")
            expect(page.locator('[data-testid="scan-present-list"]')).to_contain_text("3BR25AI001")
            expect(page.locator('[data-testid="scan-absent-list"]')).to_contain_text("3BR25AI003")

            # Attempt to upload while unknown USN is flagged -> blocked with error feedback & zero DB writes
            page.locator('[data-testid="quick-upload-btn"]').click()
            expect(page.locator('[role="alert"]').first).to_be_visible(timeout=5000)

            engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
            try:
                with Session(engine) as db:
                    assert db.query(Attendance).filter(Attendance.course_id == anchor_cid, Attendance.date == today).count() == 0
            finally:
                engine.dispose()

            # 2. Upload .txt with duplicate USN -> summary flags duplicate & blocks save
            file_input.set_input_files(str(fixtures_dir / "bad_duplicate.txt"))
            expect(summary).to_contain_text("001", timeout=10000)
            expect(summary.locator('[role="alert"]').first).to_be_visible(timeout=5000)
            page.locator('[data-testid="quick-upload-btn"]').click()

            engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
            try:
                with Session(engine) as db:
                    assert db.query(Attendance).filter(Attendance.course_id == anchor_cid, Attendance.date == today).count() == 0
            finally:
                engine.dispose()

            # 3. Upload valid .txt with Present & Absent sections -> auto-populates without manual typing
            file_input.set_input_files(str(fixtures_dir / "valid_rollcall.txt"))

            scan_present = page.locator('[data-testid="scan-present-list"]')
            scan_absent = page.locator('[data-testid="scan-absent-list"]')
            expect(scan_present).to_be_visible(timeout=10000)
            expect(scan_absent).to_be_visible(timeout=10000)
            expect(scan_present).to_contain_text("3BR25AI001")
            expect(scan_present).to_contain_text("3BR25AI002")
            expect(scan_absent).to_contain_text("3BR25AI003")
            expect(scan_absent).to_contain_text("3BR25AI004")

            expect(present_input).to_have_value(
                re.compile(r"3BR25AI001.*3BR25AI002", re.DOTALL),
                timeout=5000,
            )
            expect(absent_input).to_have_value(
                re.compile(r"3BR25AI003.*3BR25AI004", re.DOTALL),
                timeout=5000,
            )
            expect(summary).to_contain_text("Present: 2", timeout=5000)
            expect(summary).to_contain_text("Absent: 2", timeout=5000)

            # Click Upload Attendance -> persists both Present and Absent
            page.locator('[data-testid="quick-upload-btn"]').click()
            expect(page.locator('[role="status"]')).to_contain_text("Uploaded 2 Present and 2 Absent", timeout=10000)

            # 4. Reload page and assert both Present and Absent persist in UI (rollDraft + records) and DB
            page.reload(wait_until="domcontentloaded")
            expect(page.locator('select[aria-label="Status for 3BR25AI001"]')).to_have_value("Present", timeout=10000)
            expect(page.locator('select[aria-label="Status for 3BR25AI002"]')).to_have_value("Present", timeout=10000)
            expect(page.locator('select[aria-label="Status for 3BR25AI003"]')).to_have_value("Absent", timeout=10000)
            expect(page.locator('select[aria-label="Status for 3BR25AI004"]')).to_have_value("Absent", timeout=10000)

            committed_section = page.locator(".editorial-card", has_text="Committed (").locator("table")
            expect(committed_section).to_contain_text("3BR25AI001", timeout=10000)
            expect(committed_section).to_contain_text("3BR25AI003", timeout=10000)

            engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
            try:
                with Session(engine) as db:
                    rows = (
                        db.query(Attendance, Student)
                        .join(Student, Student.student_id == Attendance.student_id)
                        .filter(Attendance.course_id == anchor_cid, Attendance.date == today, Attendance.period == 2)
                        .all()
                    )
                    status_map = {s.usn: a.status for a, s in rows}
                    assert status_map == {
                        "3BR25AI001": "Present",
                        "3BR25AI002": "Present",
                        "3BR25AI003": "Absent",
                        "3BR25AI004": "Absent",
                    }
            finally:
                engine.dispose()

            # 5. Also verify sectioned .csv scan & sync works cleanly and persists to DB
            page.locator('[data-testid="attendance-file-input"]').set_input_files(
                str(fixtures_dir / "valid_rollcall.csv")
            )
            expect(page.locator('[data-testid="scan-present-list"]')).to_contain_text("3BR25AI005", timeout=10000)
            expect(page.locator('[data-testid="scan-absent-list"]')).to_contain_text("3BR25AI007", timeout=10000)
            page.locator('[data-testid="quick-upload-btn"]').click()
            expect(page.locator('[role="status"]')).to_contain_text("Uploaded 2 Present and 2 Absent", timeout=10000)
            expect(committed_section).to_contain_text("3BR25AI005", timeout=10000)
            expect(committed_section).to_contain_text("3BR25AI007", timeout=10000)

            engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
            try:
                with Session(engine) as db:
                    rows = (
                        db.query(Attendance, Student)
                        .join(Student, Student.student_id == Attendance.student_id)
                        .filter(Attendance.course_id == anchor_cid, Attendance.date == today, Attendance.period == 2)
                        .all()
                    )
                    status_map = {s.usn: a.status for a, s in rows}
                    assert status_map["3BR25AI005"] == "Present"
                    assert status_map["3BR25AI006"] == "Present"
                    assert status_map["3BR25AI007"] == "Absent"
                    assert status_map["3BR25AI008"] == "Absent"
            finally:
                engine.dispose()
        finally:
            context.close()
            browser.close()


def test_e2e_student_credentials_photos_sorting_errors_reload_and_mobile(e2e_server):
    base_url, db_path, storage_dir, fixtures_dir, _ = e2e_server

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = _new_context(browser, {"width": 1280, "height": 900})
        page = context.new_page()

        try:
            _login_via_ui(page, base_url, "hod@college.edu", ADMIN_PW)
            page.wait_for_url("**/dashboard", timeout=10000)

            page.get_by_role("link", name="Student Credentials").click()
            page.wait_for_url("**/credentials", timeout=10000)

            directory = page.locator('[data-testid="student-credentials-list"]')
            expect(directory).to_be_visible(timeout=10000)

            # 1. Verify deduplicated enrolled student cards (15 unique USNs even though 3BR25AI001 is in 2 courses)
            cards = page.locator('[data-testid^="student-card-"]')
            expect(cards).to_have_count(15, timeout=10000)

            # Verify missing photo displays placeholder
            expect(page.locator('[data-testid="photo-placeholder-3BR25AI001"]')).to_be_visible(timeout=10000)
            expect(page.locator('[data-testid="student-photo-upload-btn-3BR25AI001"]')).to_be_visible()

            # 2. Test sorting by USN (asc/desc) and Name (asc/desc)
            sort_select = page.locator('[data-testid="sort-by-select"]')
            sort_dir_btn = page.locator('[data-testid="sort-dir-btn"]')
            expect(sort_select).to_be_visible()
            expect(sort_dir_btn).to_be_visible()

            first_card_usn_asc = cards.first.get_attribute("data-testid")
            assert first_card_usn_asc == "student-card-3BR25AI001"

            sort_dir_btn.click()
            expect(cards.first).to_have_attribute("data-testid", "student-card-3BR25AI015", timeout=5000)

            sort_dir_btn.click()  # back to asc
            sort_select.select_option("name")
            # "Aarav Sharma" (3BR25AI001) comes first alphabetically
            expect(cards.first).to_have_attribute("data-testid", "student-card-3BR25AI001", timeout=5000)

            sort_select.select_option("usn")
            expect(cards.first).to_have_attribute("data-testid", "student-card-3BR25AI001", timeout=5000)

            # 3. Attempt invalid spoofed image upload -> assert error role="alert" & placeholder preserved
            photo_input = page.locator('[data-testid="student-photo-input-3BR25AI001"]')
            photo_input.set_input_files(str(fixtures_dir / "invalid_fake.png"))
            err_alert = page.locator('[data-testid="student-photo-error-3BR25AI001"]')
            expect(err_alert).to_be_visible(timeout=10000)
            expect(page.locator('[data-testid="photo-placeholder-3BR25AI001"]')).to_be_visible()

            # 4. Upload valid PNG photo keyed by USN -> assert <img> renders & persists on disk + DB
            photo_input.set_input_files(str(fixtures_dir / "photo_aarav.png"))
            photo_img = page.locator('[data-testid="student-photo-3BR25AI001"]')
            expect(photo_img).to_be_visible(timeout=10000)
            page.wait_for_function(
                """() => {
                    const img = document.querySelector('[data-testid="student-photo-3BR25AI001"]');
                    return img && img.complete && img.naturalWidth > 0;
                }""",
                timeout=10000,
            )

            assert any((storage_dir / "3BR25AI001" / "photos").iterdir())
            engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
            try:
                with Session(engine) as db:
                    cred = (
                        db.query(StudentCredential)
                        .filter(StudentCredential.usn == "3BR25AI001", StudentCredential.category == "photos")
                        .first()
                    )
                    assert cred is not None
            finally:
                engine.dispose()

            # 5. Reload page -> assert photo and list state persist from DB/storage
            page.reload(wait_until="domcontentloaded")
            expect(page.locator('[data-testid="student-credentials-list"]')).to_be_visible(timeout=10000)
            expect(page.locator('[data-testid="student-photo-3BR25AI001"]')).to_be_visible(timeout=10000)
            page.wait_for_function(
                """() => {
                    const img = document.querySelector('[data-testid="student-photo-3BR25AI001"]');
                    return img && img.complete && img.naturalWidth > 0;
                }""",
                timeout=10000,
            )
            expect(page.locator('[data-testid="photo-placeholder-3BR25AI002"]')).to_be_visible(timeout=10000)
        finally:
            context.close()

        # 6. Verify mobile 375px viewport has no horizontal overflow
        mobile_ctx = _new_context(browser, {"width": 375, "height": 812})
        mobile_page = mobile_ctx.new_page()
        try:
            _login_via_ui(mobile_page, base_url, "vidyavathi@bitm.edu", FACULTY_PW)
            mobile_page.wait_for_url("**/dashboard", timeout=10000)
            mobile_page.get_by_role("link", name="Student Credentials").click()
            mobile_page.wait_for_url("**/credentials", timeout=10000)

            expect(mobile_page.locator('[data-testid="student-credentials-list"]')).to_be_visible(timeout=10000)
            expect(mobile_page.locator('[data-testid="student-photo-3BR25AI001"]')).to_be_visible(timeout=10000)

            has_no_overflow = mobile_page.evaluate(
                "() => document.documentElement.scrollWidth <= window.innerWidth"
            )
            assert has_no_overflow, (
                "Mobile 375px viewport had horizontal overflow: "
                + str(mobile_page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth"))
            )
        finally:
            mobile_ctx.close()
            browser.close()
