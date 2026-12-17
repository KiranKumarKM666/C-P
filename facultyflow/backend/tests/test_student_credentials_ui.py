"""Playwright browser E2E tests for Student Credentials UI, workflows, mobile layout, and RBAC."""
import io
import os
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

from app.auth import hash_password
from app.models import Course, Student, User

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _make_png(color: str = "navy") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (16, 16), color=color).save(buf, format="PNG")
    return buf.getvalue()


def _make_pdf() -> bytes:
    return b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"


ADMIN_PW = os.getenv("SEED_ADMIN_PASSWORD", "BitmAdmin@2026")
FACULTY_PW = os.getenv("SEED_FACULTY_PASSWORD", "BitmFaculty@2026")
STUDENT_PW = os.getenv("SEED_STUDENT_PASSWORD", "BitmStudent@2026")
HOD_ROLE_PW = "BitmHod@2026"
PRINCIPAL_PW = "BitmPrin@2026"


def _seed_isolated_db(db_path: Path) -> None:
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

    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    try:
        with Session(engine) as db:
            db.add_all(
                [
                    User(
                        name="Prof. Explicit HOD",
                        email="hod_role@college.edu",
                        role="hod",
                        password_hash=hash_password(HOD_ROLE_PW),
                    ),
                    User(
                        name="Dr. Principal",
                        email="principal@college.edu",
                        role="principal",
                        password_hash=hash_password(PRINCIPAL_PW),
                    ),
                ]
            )
            course = db.query(Course).filter(Course.course_code == "1BAI305").first() or db.query(Course).first()
            if course is not None and not db.query(Student).filter(Student.usn == "3BR25AI066").first():
                db.add(
                    Student(
                        usn="3BR25AI066",
                        name="Kiran Kumar",
                        email="kiran066@student.college.edu",
                        course_id=course.course_id,
                    )
                )
            db.commit()
    finally:
        engine.dispose()


@pytest.fixture(scope="module")
def live_server(tmp_path_factory: pytest.TempPathFactory):
    tmp_path = tmp_path_factory.mktemp("cred_ui_e2e")
    db_path = tmp_path / "ui_test.db"
    storage_dir = tmp_path / "ui_credentials"
    fixtures_dir = tmp_path / "sample_files"
    fixtures_dir.mkdir(parents=True, exist_ok=True)

    _seed_isolated_db(db_path)

    # Write sample upload fixtures inside pytest tmp_path
    (fixtures_dir / "aadhaar_066.pdf").write_bytes(_make_pdf())
    (fixtures_dir / "photo_v1.png").write_bytes(_make_png("blue"))
    (fixtures_dir / "photo_v2.png").write_bytes(_make_png("green"))
    (fixtures_dir / "notes.txt").write_text("Semester 3 marks memo", encoding="utf-8")
    (fixtures_dir / "blocked.exe").write_bytes(b"MZ\x90\x00blocked")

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
    deadline = time.monotonic() + 20.0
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
        yield base_url, storage_dir, fixtures_dir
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


def test_authorized_hod_full_credentials_workflow(live_server):
    base_url, storage_dir, fixtures_dir = live_server

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = _new_context(browser, {"width": 1280, "height": 840})
        page = context.new_page()

        try:
            _login_via_ui(page, base_url, "hod@college.edu", ADMIN_PW)
            page.wait_for_url("**/dashboard", timeout=10000)

            nav_link = page.get_by_role("link", name="Student Credentials")
            expect(nav_link).to_be_visible(timeout=10000)
            nav_link.click()
            page.wait_for_url("**/credentials", timeout=10000)

            # Verify 72 folders covering 066-137 render
            expect(page.locator('[data-testid="folders-grid"]')).to_be_visible(timeout=10000)
            folder_cards = page.locator('[data-testid^="folder-card-"]')
            expect(folder_cards).to_have_count(72, timeout=10000)
            expect(page.locator('[data-testid="folder-card-3BR25AI066"]')).to_be_visible()
            expect(page.locator('[data-testid="folder-card-3BR25AI137"]')).to_be_visible()

            # Search filters to 066 and opens folder workspace
            page.locator('[data-testid="credentials-search"]').fill("066")
            expect(folder_cards).to_have_count(1, timeout=5000)
            page.locator('[data-testid="folder-card-3BR25AI066"]').click()

            expect(page.locator('[data-testid="folder-workspace"]')).to_be_visible(timeout=10000)
            expect(page.locator('[data-testid="active-folder-usn"]')).to_have_text("3BR25AI066")
            expect(page.locator('[data-testid="section-aadhaar"]')).to_be_visible()
            expect(page.locator('[data-testid="section-photos"]')).to_be_visible()
            expect(page.locator('[data-testid="section-documents"]')).to_be_visible()

            # Upload Aadhaar PDF
            page.locator('[data-testid="label-input-aadhaar"]').fill("Aadhaar Front")
            page.locator('[data-testid="file-input-aadhaar"]').set_input_files(
                str(fixtures_dir / "aadhaar_066.pdf")
            )
            page.locator('[data-testid="upload-btn-aadhaar"]').click()
            expect(page.locator('[role="status"]')).to_be_visible(timeout=10000)
            aadhaar_sec = page.locator('[data-testid="section-aadhaar"]')
            expect(aadhaar_sec.locator('[data-testid^="credential-item-"]').first).to_be_visible(timeout=10000)
            expect(aadhaar_sec).to_contain_text("aadhaar_066.pdf")

            # Upload Photo PNG
            page.locator('[data-testid="file-input-photos"]').set_input_files(
                str(fixtures_dir / "photo_v1.png")
            )
            page.locator('[data-testid="upload-btn-photos"]').click()
            photos_sec = page.locator('[data-testid="section-photos"]')
            expect(photos_sec.locator('[data-testid^="credential-item-"]').first).to_be_visible(timeout=10000)
            expect(photos_sec).to_contain_text("photo_v1.png")

            # Upload Document TXT
            page.locator('[data-testid="file-input-documents"]').set_input_files(
                str(fixtures_dir / "notes.txt")
            )
            page.locator('[data-testid="upload-btn-documents"]').click()
            docs_sec = page.locator('[data-testid="section-documents"]')
            expect(docs_sec.locator('[data-testid^="credential-item-"]').first).to_be_visible(timeout=10000)
            expect(docs_sec).to_contain_text("notes.txt")

            # View Photo -> opens inline preview modal -> close
            photos_sec.locator('[data-testid^="view-btn-"]').first.click()
            modal = page.locator('[data-testid="preview-modal"]')
            expect(modal).to_be_visible(timeout=10000)
            expect(modal.locator("img")).to_be_visible()
            page.locator('[data-testid="close-preview-btn"]').click()
            expect(modal).to_be_hidden(timeout=5000)

            # Replace Photo -> updates metadata in UI
            photos_sec.locator('[data-testid^="replace-input-"]').first.set_input_files(
                str(fixtures_dir / "photo_v2.png")
            )
            expect(photos_sec).to_contain_text("photo_v2.png", timeout=10000)

            # Delete Document -> removes file from UI
            docs_sec.locator('[data-testid^="delete-btn-"]').first.click()
            expect(docs_sec).not_to_contain_text("notes.txt", timeout=10000)

            # Invalid / blocked .exe upload displays clear error feedback (role="alert")
            page.locator('[data-testid="file-input-documents"]').set_input_files(
                str(fixtures_dir / "blocked.exe")
            )
            page.locator('[data-testid="upload-btn-documents"]').click()
            err_alert = page.locator('[data-testid="error-documents"]')
            expect(err_alert).to_be_visible(timeout=5000)
            assert "blocked" in err_alert.inner_text().lower()

            # Verify stored files landed strictly inside isolated storage_dir/3BR25AI066/
            assert any((storage_dir / "3BR25AI066" / "aadhaar").iterdir())
            assert any((storage_dir / "3BR25AI066" / "photos").iterdir())
        finally:
            context.close()
            browser.close()


def test_authorized_faculty_mobile_viewport(live_server):
    base_url, _, fixtures_dir = live_server

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = _new_context(browser, {"width": 375, "height": 812})
        page_fac = context.new_page()
        try:
            _login_via_ui(page_fac, base_url, "vidyavathi@bitm.edu", FACULTY_PW)
            page_fac.wait_for_url("**/dashboard", timeout=10000)

            nav_link = page_fac.get_by_role("link", name="Student Credentials")
            expect(nav_link).to_be_visible(timeout=10000)
            nav_link.click()
            page_fac.wait_for_url("**/credentials", timeout=10000)
            expect(page_fac.locator('[data-testid="folders-grid"]')).to_be_visible(timeout=10000)
            expect(page_fac.locator('[data-testid^="folder-card-"]')).to_have_count(72, timeout=10000)

            # Verify no horizontal overflow at 375px on folder grid
            overflow_grid = page_fac.evaluate(
                "() => document.documentElement.scrollWidth - window.innerWidth"
            )
            assert overflow_grid <= 2, f"Grid overflowed 375px viewport by {overflow_grid}px"
            expect(page_fac.locator('[data-testid="credentials-search"]')).to_be_visible()

            # Open folder 3BR25AI137 at 375px and verify upload + responsive layout
            page_fac.locator('[data-testid="folder-card-3BR25AI137"]').click()
            expect(page_fac.locator('[data-testid="folder-workspace"]')).to_be_visible(timeout=10000)
            overflow_ws = page_fac.evaluate(
                "() => document.documentElement.scrollWidth - window.innerWidth"
            )
            assert overflow_ws <= 2, f"Workspace overflowed 375px viewport by {overflow_ws}px"
            expect(page_fac.locator('[data-testid="back-to-folders"]')).to_be_visible()
            expect(page_fac.locator('[data-testid="upload-btn-aadhaar"]')).to_be_visible()

            page_fac.locator('[data-testid="file-input-documents"]').set_input_files(
                str(fixtures_dir / "notes.txt")
            )
            page_fac.locator('[data-testid="upload-btn-documents"]').click()
            expect(
                page_fac.locator('[data-testid="section-documents"] [data-testid^="credential-item-"]').first
            ).to_be_visible(timeout=10000)
        finally:
            context.close()
            browser.close()


def test_authorized_explicit_hod_role(live_server):
    base_url, _, _ = live_server

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = _new_context(browser, {"width": 1280, "height": 800})
        page_hod = context.new_page()
        try:
            _login_via_ui(page_hod, base_url, "hod_role@college.edu", HOD_ROLE_PW)
            page_hod.wait_for_url("**/dashboard", timeout=10000)
            hod_nav = page_hod.get_by_role("link", name="Student Credentials")
            expect(hod_nav).to_be_visible(timeout=10000)
            hod_nav.click()
            expect(page_hod.locator('[data-testid="folders-grid"]')).to_be_visible(timeout=10000)
            expect(page_hod.locator('[data-testid^="folder-card-"]')).to_have_count(72, timeout=10000)
        finally:
            context.close()
            browser.close()


def test_unauthorized_student_hides_nav_and_redirects(live_server):
    base_url, _, _ = live_server

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = _new_context(browser, {"width": 1280, "height": 800})
        page_stu = context.new_page()
        stu_cred_requests = []
        page_stu.on(
            "request",
            lambda req: stu_cred_requests.append(req.url) if "/api/student-credentials" in req.url else None,
        )
        try:
            _login_via_ui(page_stu, base_url, "3br25ai001@student.college.edu", STUDENT_PW)
            page_stu.wait_for_url("**/student", timeout=10000)
            expect(page_stu.get_by_role("link", name="My Portal")).to_be_visible(timeout=10000)
            expect(page_stu.get_by_role("link", name="Student Credentials")).to_have_count(0)

            page_stu.goto(f"{base_url}/credentials", wait_until="domcontentloaded")
            page_stu.wait_for_url("**/student", timeout=10000)
            expect(page_stu.locator('[data-testid="folders-grid"]')).to_have_count(0)
            assert stu_cred_requests == []
        finally:
            context.close()
            browser.close()


def test_unauthorized_principal_hides_nav_and_denies_access(live_server):
    base_url, _, _ = live_server

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = _new_context(browser, {"width": 1280, "height": 800})
        page_pri = context.new_page()
        pri_cred_requests = []
        page_pri.on(
            "request",
            lambda req: pri_cred_requests.append(req.url) if "/api/student-credentials" in req.url else None,
        )
        try:
            _login_via_ui(page_pri, base_url, "principal@college.edu", PRINCIPAL_PW)
            page_pri.wait_for_url("**/admin", timeout=10000)
            expect(page_pri.get_by_role("link", name="Student Credentials")).to_have_count(0)

            page_pri.goto(f"{base_url}/dashboard", wait_until="domcontentloaded")
            expect(page_pri.locator('[role="alert"]')).to_be_visible(timeout=10000)

            page_pri.goto(f"{base_url}/credentials", wait_until="domcontentloaded")
            alert = page_pri.locator('[role="alert"]')
            expect(alert).to_be_visible(timeout=10000)
            assert "restricted section" in alert.inner_text().lower()
            expect(page_pri.locator('[data-testid="folders-grid"]')).to_have_count(0)
            assert pri_cred_requests == []
        finally:
            context.close()
            browser.close()


def test_document_registry_ui_and_rbac(live_server):
    base_url, _, fixtures_dir = live_server

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = _new_context(browser, {"width": 1280, "height": 840})
        page = context.new_page()

        try:
            _login_via_ui(page, base_url, "hod@college.edu", ADMIN_PW)
            page.wait_for_url("**/dashboard", timeout=10000)

            # Upload a file in folder 066 first
            page.get_by_role("link", name="Student Credentials").click()
            page.wait_for_url("**/credentials", timeout=10000)
            page.locator('[data-testid="folder-card-3BR25AI066"]').click()
            expect(page.locator('[data-testid="folder-workspace"]')).to_be_visible(timeout=10000)
            page.locator('[data-testid="label-input-aadhaar"]').fill("Registry Test Aadhaar")
            page.locator('[data-testid="file-input-aadhaar"]').set_input_files(
                str(fixtures_dir / "aadhaar_066.pdf")
            )
            page.locator('[data-testid="upload-btn-aadhaar"]').click()
            expect(page.locator('[data-testid="section-aadhaar"]')).to_contain_text("aadhaar_066.pdf", timeout=10000)

            # Navigate to Document Registry tab
            reg_link = page.get_by_role("link", name="Document Registry")
            expect(reg_link).to_be_visible(timeout=10000)
            reg_link.click()
            page.wait_for_url("**/document-registry", timeout=10000)

            expect(page.locator('[data-testid="document-registry-page"]')).to_be_visible(timeout=10000)
            table = page.locator('[data-testid="registry-table"]')
            expect(table).to_be_visible(timeout=10000)
            expect(table).to_contain_text("3BR25AI066")
            expect(table).to_contain_text("aadhaar_066.pdf")
            expect(table).to_contain_text("Registry Test Aadhaar")

            # Filter by Photos -> hides Aadhaar row
            page.locator('[data-testid="registry-filter-photos"]').click()
            expect(table).not_to_contain_text("Registry Test Aadhaar", timeout=5000)

            # Back to All -> row reappears
            page.locator('[data-testid="registry-filter-all"]').click()
            expect(table).to_contain_text("Registry Test Aadhaar", timeout=5000)
        finally:
            context.close()
            browser.close()


def test_quick_present_absent_entry_in_attendance(live_server):
    base_url, _, _ = live_server

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = _new_context(browser, {"width": 1280, "height": 900})
        page = context.new_page()

        try:
            _login_via_ui(page, base_url, "hod@college.edu", ADMIN_PW)
            page.wait_for_url("**/dashboard", timeout=10000)

            page.locator('select[aria-label="Active Course"]').select_option(label="1BAI305 — Data Structures and Applications")
            page.get_by_role("link", name="Attendance", exact=True).click()
            page.wait_for_url("**/attendance", timeout=10000)

            card = page.locator('[data-testid="quick-present-absent-card"]')
            expect(card).to_be_visible(timeout=10000)

            # Test error detection for unknown & conflicting USNs
            page.locator('[data-testid="quick-present-input"]').fill("001, 999")
            page.locator('[data-testid="quick-absent-input"]').fill("3BR25AI001")
            page.locator('[data-testid="quick-check-btn"]').click()

            summary = page.locator('[data-testid="quick-check-summary"]')
            expect(summary).to_be_visible(timeout=5000)
            expect(summary).to_contain_text("999")
            expect(summary).to_contain_text("3BR25AI001")

            # Test valid last-3-digit + full-USN entry and upload
            page.locator('[data-testid="quick-present-input"]').fill("001")
            page.locator('[data-testid="quick-absent-input"]').fill("3BR25AI002")
            page.locator('[data-testid="quick-check-btn"]').click()
            expect(summary).to_contain_text("All USNs verified cleanly", timeout=5000)

            page.locator('[data-testid="quick-upload-btn"]').click()
            expect(page.locator('[role="status"]')).to_contain_text("Uploaded 1 Present and 1 Absent", timeout=10000)
        finally:
            context.close()
            browser.close()


