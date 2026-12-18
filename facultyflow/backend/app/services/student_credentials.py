"""Storage, security validation, and CRUD service for Student Credentials."""
import hashlib
import io
import re
import threading
import urllib.parse
import uuid
import zipfile
import zlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, cast

from fastapi import HTTPException, UploadFile
from PIL import Image, UnidentifiedImageError
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from .. import config as app_config
from ..models import (
    AuditEvent,
    Course,
    Student,
    StudentCredential,
    StudentCredentialFolder,
    User,
)
from ..schemas import (
    CredentialCountsOut,
    CredentialDeleteOut,
    CredentialFolderDetailOut,
    CredentialFolderListOut,
    CredentialFolderSummaryOut,
    CredentialItemOut,
    CredentialRegistryOut,
    CredentialRegistryRecordOut,
    CredentialSectionsOut,
    CredentialStoragePathsOut,
    StudentCredentialStudentOut,
    StudentCredentialStudentsListOut,
    StudentPhotoDeleteOut,
)

ROLL_START = 66
ROLL_END = 137
RANGE_START_STR = f"{ROLL_START:03d}"
RANGE_END_STR = f"{ROLL_END:03d}"

BARE_ROLL_RE = re.compile(r"^(06[6-9]|0[7-9][0-9]|1[0-2][0-9]|13[0-7])$", re.ASCII)
PREFIXED_USN_RE = re.compile(r"^([0-9][A-Z0-9]{2,11})(06[6-9]|0[7-9][0-9]|1[0-2][0-9]|13[0-7])$", re.ASCII)
STUDENT_USN_RE = re.compile(r"^[A-Z0-9]{2,30}$", re.ASCII)

_FOLDER_LOCK_STRIPES = [threading.Lock() for _ in range(64)]
_CRED_LOCK_STRIPES = [threading.Lock() for _ in range(64)]


def _folder_lock(usn: str) -> threading.Lock:
    return _FOLDER_LOCK_STRIPES[zlib.crc32(usn.encode("utf-8")) % len(_FOLDER_LOCK_STRIPES)]


def _credential_lock(credential_id: int) -> threading.Lock:
    return _CRED_LOCK_STRIPES[credential_id % len(_CRED_LOCK_STRIPES)]

VALID_CATEGORIES = ("aadhaar", "photos", "documents")
CHUNK_SIZE = 65536

IMAGE_EXT_TO_MIME = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}
PDF_EXT_TO_MIME = {
    ".pdf": "application/pdf",
}
DOC_EXTRA_EXT_TO_MIME = {
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".ppt": "application/vnd.ms-powerpoint",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".txt": "text/plain",
    ".csv": "text/csv",
}
EXT_TO_MIME = {
    **IMAGE_EXT_TO_MIME,
    **PDF_EXT_TO_MIME,
    **DOC_EXTRA_EXT_TO_MIME,
}
CATEGORY_ALLOWED_EXTS = {
    "photos": set(IMAGE_EXT_TO_MIME),
    "aadhaar": set(IMAGE_EXT_TO_MIME) | set(PDF_EXT_TO_MIME),
    "documents": set(IMAGE_EXT_TO_MIME) | set(PDF_EXT_TO_MIME) | set(DOC_EXTRA_EXT_TO_MIME),
}

BLOCKED_EXTENSIONS = {
    ".exe", ".dll", ".bat", ".cmd", ".sh", ".bash", ".ps1", ".msi", ".vbs", ".vbe",
    ".js", ".jse", ".mjs", ".cjs", ".jar", ".py", ".pyc", ".php", ".phtml", ".rb",
    ".pl", ".cgi", ".scr", ".com", ".hta", ".html", ".htm", ".svg", ".lnk", ".reg",
    ".sys", ".drv", ".apk", ".dmg", ".iso", ".bin", ".elf", ".so", ".dylib",
}
BLOCKED_MIME_TYPES = {
    "application/x-msdownload",
    "application/x-dosexec",
    "application/x-executable",
    "application/x-sh",
    "text/html",
    "image/svg+xml",
    "application/javascript",
    "text/javascript",
}

OOXML_DIR_MAP = {
    ".docx": "word/",
    ".xlsx": "xl/",
    ".pptx": "ppt/",
}
OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def get_usn_prefix() -> str:
    return (app_config.CREDENTIALS_USN_PREFIX or "3BR25AI").strip().upper() or "3BR25AI"


def get_credentials_base_dir() -> Path:
    return Path(app_config.STUDENT_CREDENTIALS_DIR)


def get_max_file_bytes() -> int:
    return max(1, int(app_config.MAX_CREDENTIAL_FILE_BYTES))


def _iso_dt(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC).isoformat()
    return value.isoformat()


def normalize_usn(raw_usn: str) -> tuple[str, str]:
    """Validate and normalize a student USN (bare 066-137 or prefixed USN ending in 066-137)."""
    if raw_usn is None:
        raise HTTPException(400, "USN is required")

    for candidate in (raw_usn, urllib.parse.unquote(raw_usn)):
        if any(ch in candidate for ch in (".", "/", "\\", "\x00")) or any(ord(ch) < 32 for ch in candidate):
            raise HTTPException(400, "Invalid USN: prohibited characters are not allowed")
        if any(ch.isspace() for ch in candidate):
            raise HTTPException(400, "Invalid USN: must not be empty or contain whitespace")

    cleaned = raw_usn.upper()
    if not cleaned:
        raise HTTPException(400, "Invalid USN: must not be empty or contain whitespace")

    if BARE_ROLL_RE.fullmatch(cleaned):
        prefix = get_usn_prefix()
        canonical = f"{prefix}{cleaned}"
        if not PREFIXED_USN_RE.fullmatch(canonical):
            raise HTTPException(400, f"Invalid configured USN prefix for '{canonical}'")
        return canonical, cleaned

    match = PREFIXED_USN_RE.fullmatch(cleaned)
    if match:
        return cleaned, match.group(2)

    raise HTTPException(
        400,
        "Invalid USN: expected roll 066-137 or a valid prefixed USN ending in 066-137",
    )


def normalize_student_usn(raw_usn: str) -> str:
    """Validate and normalize an enrolled student USN (or bare 066-137 roll) for photo operations."""
    if raw_usn is None:
        raise HTTPException(400, "USN is required")

    for candidate in (raw_usn, urllib.parse.unquote(raw_usn)):
        if any(ch in candidate for ch in (".", "/", "\\", "\x00")) or any(ord(ch) < 32 for ch in candidate):
            raise HTTPException(400, "Invalid USN: prohibited characters are not allowed")
        if any(ch.isspace() for ch in candidate):
            raise HTTPException(400, "Invalid USN: must not be empty or contain whitespace")

    cleaned = raw_usn.upper()
    if not cleaned:
        raise HTTPException(400, "Invalid USN: must not be empty or contain whitespace")

    if not STUDENT_USN_RE.fullmatch(cleaned):
        raise HTTPException(400, "Invalid USN: expected ASCII alphanumeric characters (2-30 characters)")

    if BARE_ROLL_RE.fullmatch(cleaned):
        prefix = get_usn_prefix()
        canonical = f"{prefix}{cleaned}"
        if not PREFIXED_USN_RE.fullmatch(canonical):
            raise HTTPException(400, f"Invalid configured USN prefix for '{canonical}'")
        return canonical

    return cleaned


def _safe_cred_file_exists(cred: StudentCredential) -> bool:
    try:
        return resolve_existing_file_path(cred).is_file()
    except HTTPException:
        return False


def validate_category(category: str) -> str:
    cat = (category or "").strip().lower()
    if cat not in VALID_CATEGORIES:
        raise HTTPException(400, "Invalid category. Must be one of: aadhaar, photos, documents")
    return cat


def _validate_upload_metadata(file: UploadFile, category: str) -> tuple[str, str, str]:
    raw_name = file.filename or ""
    if not raw_name or not raw_name.strip():
        raise HTTPException(400, "Filename is required")

    decoded_name = urllib.parse.unquote(raw_name)
    for candidate in (raw_name, decoded_name):
        if (
            ".." in candidate
            or "/" in candidate
            or "\\" in candidate
            or "\x00" in candidate
            or any(ord(ch) < 32 for ch in candidate)
        ):
            raise HTTPException(400, "Invalid filename: path traversal characters are not allowed")

    ext = Path(raw_name).suffix.lower()
    if not ext:
        raise HTTPException(400, "File must have an extension")

    if ext in BLOCKED_EXTENSIONS:
        raise HTTPException(400, f"File type '{ext}' is blocked for security reasons")

    client_mime = (file.content_type or "").split(";")[0].strip().lower()
    if client_mime in BLOCKED_MIME_TYPES:
        raise HTTPException(400, f"MIME type '{client_mime}' is blocked for security reasons")

    allowed = CATEGORY_ALLOWED_EXTS[category]
    if ext not in allowed:
        raise HTTPException(
            400,
            f"Extension '{ext}' is not allowed for '{category}'. Allowed: {', '.join(sorted(allowed))}",
        )

    return raw_name, ext, EXT_TO_MIME[ext]


async def _read_bounded_upload(file: UploadFile) -> bytes:
    max_bytes = get_max_file_bytes()
    chunks: list[bytes] = []
    total_bytes = 0
    while True:
        chunk = await file.read(CHUNK_SIZE)
        if not chunk:
            break
        total_bytes += len(chunk)
        if total_bytes > max_bytes:
            if max_bytes % (1024 * 1024) == 0:
                limit_label = f"{max_bytes // (1024 * 1024)} MB"
            else:
                limit_label = f"{max_bytes} bytes"
            raise HTTPException(413, f"File exceeds the {limit_label} limit")
        chunks.append(chunk)

    raw = b"".join(chunks)
    if not raw:
        raise HTTPException(400, "File is empty")
    return raw


def _verify_image_bytes(raw: bytes, expected_format: str) -> None:
    try:
        with Image.open(io.BytesIO(raw)) as img:
            img.verify()
            if (img.format or "").upper() != expected_format:
                raise HTTPException(400, f"File content does not match expected {expected_format} image format")
    except HTTPException:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise HTTPException(400, f"Invalid or corrupted {expected_format} image file") from exc


def verify_file_content(raw: bytes, ext: str) -> None:
    """Strictly verify magic bytes and container structure for the declared extension."""
    if ext in (".jpg", ".jpeg"):
        if not raw.startswith(b"\xff\xd8\xff"):
            raise HTTPException(400, "File content does not match JPEG magic bytes")
        _verify_image_bytes(raw, "JPEG")
        return

    if ext == ".png":
        if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
            raise HTTPException(400, "File content does not match PNG magic bytes")
        _verify_image_bytes(raw, "PNG")
        return

    if ext == ".webp":
        if len(raw) < 12 or raw[:4] != b"RIFF" or raw[8:12] != b"WEBP":
            raise HTTPException(400, "File content does not match WEBP magic bytes")
        _verify_image_bytes(raw, "WEBP")
        return

    if ext == ".pdf":
        if not raw.lstrip(b"\xef\xbb\xbf").startswith(b"%PDF-"):
            raise HTTPException(400, "File content does not match PDF signature")
        return

    if ext in OOXML_DIR_MAP:
        if not raw.startswith(b"PK\x03\x04"):
            raise HTTPException(400, f"File content does not match {ext} Office ZIP archive")
        expected_dir = OOXML_DIR_MAP[ext]
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                names = set(zf.namelist())
        except (zipfile.BadZipFile, OSError) as exc:
            raise HTTPException(400, f"Corrupted or invalid {ext} archive") from exc
        if "[Content_Types].xml" not in names or not any(n.startswith(expected_dir) for n in names):
            raise HTTPException(400, f"ZIP archive does not contain valid {ext} structure")
        return

    if ext in (".doc", ".xls", ".ppt"):
        if not raw.startswith(OLE2_MAGIC):
            raise HTTPException(400, f"File content does not match legacy Office {ext} signature")
        return

    if ext in (".txt", ".csv"):
        if b"\x00" in raw:
            raise HTTPException(400, "Text/CSV files must not contain NUL bytes")
        stripped_bytes = raw.lstrip(b"\xef\xbb\xbf \t\r\n")
        if stripped_bytes.startswith((b"MZ", b"#!", b"\x7fELF")):
            raise HTTPException(400, "Executable content is not allowed in text/CSV files")
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise HTTPException(400, "Text/CSV file must be valid UTF-8") from exc
        lower_start = text.lstrip("\ufeff \t\r\n").lower()
        if lower_start.startswith(("<!doctype", "<html", "<script", "<svg", "<?php")):
            raise HTTPException(400, "HTML/script markup is not allowed in text/CSV files")
        return

    raise HTTPException(400, f"Unsupported file extension '{ext}'")


def build_stored_filename(original_filename: str, ext: str) -> str:
    stem = Path(original_filename).stem
    safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem)
    safe_stem = re.sub(r"_+", "_", safe_stem).strip("._-")[:60] or "file"
    return f"{uuid.uuid4().hex}_{safe_stem}{ext}"


def _canonical_path(path: Path) -> Path:
    resolved = path.resolve()
    raw_str = str(resolved)
    if raw_str.startswith("\\\\?\\UNC\\"):
        return Path("\\\\" + raw_str[8:])
    if raw_str.startswith("\\\\?\\"):
        return Path(raw_str[4:])
    return resolved


def resolve_safe_target(
    usn: str,
    category: str,
    stored_filename: str,
    *,
    create_dir: bool = False,
) -> tuple[Path, Path, Path]:
    for part in (usn, category, stored_filename):
        if not part or ".." in part or "/" in part or "\\" in part or "\x00" in part:
            raise HTTPException(400, "Invalid storage path: containment check failed")

    base_resolved = _canonical_path(get_credentials_base_dir())
    section_candidate = _canonical_path(base_resolved / usn / category)
    try:
        section_candidate.relative_to(base_resolved)
    except ValueError as exc:
        raise HTTPException(400, "Invalid storage path: containment check failed") from exc

    if create_dir:
        section_candidate.mkdir(parents=True, exist_ok=True)

    section_resolved = _canonical_path(section_candidate)
    target_resolved = _canonical_path(section_resolved / stored_filename)
    try:
        section_resolved.relative_to(base_resolved)
        target_resolved.relative_to(section_resolved)
    except ValueError as exc:
        raise HTTPException(400, "Invalid storage path: containment check failed") from exc
    return base_resolved, section_resolved, target_resolved


def resolve_existing_file_path(cred: StudentCredential) -> Path:
    base_resolved, section_resolved, target_resolved = resolve_safe_target(
        cred.usn, cred.category, cred.stored_filename
    )
    rel_resolved = _canonical_path(base_resolved / cred.file_path)
    try:
        rel_resolved.relative_to(section_resolved)
        rel_resolved.relative_to(base_resolved)
    except ValueError as exc:
        raise HTTPException(400, "Invalid stored credential path") from exc
    if rel_resolved != target_resolved:
        raise HTTPException(400, "Stored credential path mismatch")
    return target_resolved


def sanitize_header_filename(name: str) -> str:
    cleaned = "".join(
        ch for ch in (name or "")
        if ord(ch) >= 32 and ch not in ('"', "/", "\\", "\r", "\n", "\x00")
    ).strip()
    return cleaned or "credential_file"


def _load_student_map(db: Session) -> dict[str, Student]:
    rows = db.query(Student).order_by(Student.student_id.asc()).all()
    mapping: dict[str, Student] = {}
    for st in rows:
        key = (st.usn or "").strip().upper()
        if key and key not in mapping:
            mapping[key] = st
    return mapping


def _find_student_by_usn(db: Session, usn: str) -> Student | None:
    return (
        db.query(Student)
        .filter(func.upper(Student.usn) == usn)
        .order_by(Student.student_id.asc())
        .first()
    )


def _serialize_credential(cred: StudentCredential, dynamic_student_id: int | None) -> CredentialItemOut:
    cid = cred.credential_id
    return CredentialItemOut(
        credential_id=cid,
        usn=cred.usn,
        student_id=dynamic_student_id,
        category=cast(Literal["aadhaar", "photos", "documents"], cred.category),
        original_filename=cred.original_filename,
        stored_filename=cred.stored_filename,
        file_path=cred.file_path,
        file_type=cred.file_type,
        mime_type=cred.file_type,
        file_ext=cred.file_ext,
        file_size=cred.file_size,
        sha256=cred.sha256,
        label=cred.label,
        uploaded_at=_iso_dt(cred.uploaded_at) or "",
        uploaded_by_id=cred.uploaded_by_id,
        uploaded_by_name=cred.uploaded_by_name,
        uploaded_by_role=cred.uploaded_by_role,
        updated_at=_iso_dt(cred.updated_at) or "",
        updated_by_name=cred.updated_by_name,
        download_url=f"/api/student-credentials/files/{cid}/download",
        view_url=f"/api/student-credentials/files/{cid}/view",
    )


def _write_credential_audit(
    db: Session,
    user: User,
    action: str,
    credential_id: int,
    old_value: str | None,
    new_value: str | None,
    reason: str | None = None,
) -> None:
    db.add(
        AuditEvent(
            actor_id=user.user_id,
            actor_role=user.role,
            action=action,
            entity_type="StudentCredential",
            entity_id=str(credential_id),
            old_value=old_value,
            new_value=new_value,
            reason=reason[:240] if reason else None,
        )
    )


def _get_or_create_folder(
    db: Session,
    usn: str,
    roll_number: str,
    student: Student | None,
) -> StudentCredentialFolder:
    now = datetime.now(UTC)
    folder = db.query(StudentCredentialFolder).filter(StudentCredentialFolder.usn == usn).first()
    if folder is None:
        try:
            with db.begin_nested():
                folder = StudentCredentialFolder(
                    usn=usn,
                    roll_number=roll_number,
                    display_name=student.name if student else None,
                    student_id=student.student_id if student else None,
                    created_at=now,
                    updated_at=now,
                )
                db.add(folder)
                db.flush()
        except IntegrityError:
            folder = db.query(StudentCredentialFolder).filter(StudentCredentialFolder.usn == usn).first()
            if folder is None:
                raise
    folder.updated_at = now
    folder.student_id = student.student_id if student else None
    if student:
        folder.display_name = student.name
    return folder


def list_folders(
    db: Session,
    search: str | None = None,
    category: str | None = None,
    has_files: bool | None = None,
) -> CredentialFolderListOut:
    cat_filter = validate_category(category) if category is not None else None
    prefix = get_usn_prefix()

    usn_roll_map: dict[str, str] = {}
    for roll_num in range(ROLL_START, ROLL_END + 1):
        roll_str = f"{roll_num:03d}"
        usn_roll_map[f"{prefix}{roll_str}"] = roll_str

    for folder_row in db.query(StudentCredentialFolder).all():
        raw_u = (folder_row.usn or "").strip().upper()
        match = PREFIXED_USN_RE.fullmatch(raw_u)
        if match and raw_u not in usn_roll_map:
            usn_roll_map[raw_u] = match.group(2)

    creds = (
        db.query(StudentCredential)
        .order_by(StudentCredential.uploaded_at.desc(), StudentCredential.credential_id.desc())
        .all()
    )
    counts_by_usn: dict[str, dict[str, int]] = {}
    last_uploaded_by_usn: dict[str, datetime] = {}
    latest_photo_by_usn: dict[str, StudentCredential] = {}

    for cred in creds:
        raw_u = (cred.usn or "").strip().upper()
        match = PREFIXED_USN_RE.fullmatch(raw_u)
        if match and raw_u not in usn_roll_map:
            usn_roll_map[raw_u] = match.group(2)
        bucket = counts_by_usn.setdefault(raw_u, {"aadhaar": 0, "photos": 0, "documents": 0})
        if cred.category in bucket:
            bucket[cred.category] += 1
        if cred.category == "photos" and raw_u not in latest_photo_by_usn and _safe_cred_file_exists(cred):
            latest_photo_by_usn[raw_u] = cred
        if cred.uploaded_at is not None:
            cand_dt = cred.uploaded_at if cred.uploaded_at.tzinfo else cred.uploaded_at.replace(tzinfo=UTC)
            prev_dt = last_uploaded_by_usn.get(raw_u)
            if prev_dt is None or cand_dt > prev_dt:
                last_uploaded_by_usn[raw_u] = cand_dt

    student_map = _load_student_map(db)
    search_q = search.strip().lower() if search and search.strip() else None

    sorted_usns = sorted(
        usn_roll_map.items(),
        key=lambda item: (int(item[1]), 0 if item[0].startswith(prefix) else 1, item[0]),
    )

    folders_out: list[CredentialFolderSummaryOut] = []
    for usn, roll_number in sorted_usns:
        st = student_map.get(usn)
        student_id = st.student_id if st else None
        student_name = st.name if st else None

        bucket = counts_by_usn.get(usn, {"aadhaar": 0, "photos": 0, "documents": 0})
        total = bucket["aadhaar"] + bucket["photos"] + bucket["documents"]
        counts = CredentialCountsOut(
            aadhaar=bucket["aadhaar"],
            photos=bucket["photos"],
            documents=bucket["documents"],
            total=total,
        )

        if cat_filter is not None and getattr(counts, cat_filter) <= 0:
            continue
        if has_files is True and counts.total <= 0:
            continue
        if has_files is False and counts.total > 0:
            continue
        if search_q is not None:
            name_match = student_name is not None and search_q in student_name.lower()
            if search_q not in usn.lower() and search_q not in roll_number.lower() and not name_match:
                continue

        photo_cred = latest_photo_by_usn.get(usn)
        folders_out.append(
            CredentialFolderSummaryOut(
                usn=usn,
                roll_number=roll_number,
                student_name=student_name,
                student_id=student_id,
                counts=counts,
                last_uploaded_at=_iso_dt(last_uploaded_by_usn.get(usn)),
                photo_credential_id=photo_cred.credential_id if photo_cred else None,
                photo_url=f"/api/student-credentials/students/{usn}/photo" if photo_cred else None,
                photo_updated_at=_iso_dt(photo_cred.updated_at or photo_cred.uploaded_at) if photo_cred else None,
            )
        )

    return CredentialFolderListOut(
        prefix=prefix,
        range_start=RANGE_START_STR,
        range_end=RANGE_END_STR,
        total_folders=len(folders_out),
        folders=folders_out,
    )


def list_credential_records(
    db: Session,
    search: str | None = None,
    category: str | None = None,
    usn: str | None = None,
) -> CredentialRegistryOut:
    """Return a searchable registry of all stored student credential metadata."""
    cat_filter = validate_category(category) if category is not None and category.strip() else None
    usn_filter = normalize_usn(usn)[0] if usn is not None and usn.strip() else None
    search_q = search.strip().lower() if search and search.strip() else None

    query = db.query(StudentCredential).order_by(
        StudentCredential.uploaded_at.desc(),
        StudentCredential.credential_id.desc(),
    )
    if cat_filter is not None:
        query = query.filter(StudentCredential.category == cat_filter)
    if usn_filter is not None:
        query = query.filter(StudentCredential.usn == usn_filter)

    creds = query.all()
    student_map = _load_student_map(db)

    records_out: list[CredentialRegistryRecordOut] = []
    bucket = {"aadhaar": 0, "photos": 0, "documents": 0}
    total_bytes = 0
    seen_usns: set[str] = set()

    for cred in creds:
        raw_u = (cred.usn or "").strip().upper()
        match = PREFIXED_USN_RE.fullmatch(raw_u)
        roll_number = match.group(2) if match else raw_u[-3:]
        st = student_map.get(raw_u)
        student_id = st.student_id if st else cred.student_id
        student_name = st.name if st else None

        if search_q is not None:
            haystack = " ".join(
                part.lower()
                for part in (
                    raw_u,
                    roll_number,
                    student_name or "",
                    cred.original_filename or "",
                    cred.label or "",
                    cred.file_type or "",
                    cred.file_path or "",
                    cred.uploaded_by_name or "",
                )
                if part
            )
            if search_q not in haystack:
                continue

        base_item = _serialize_credential(cred, student_id)
        records_out.append(
            CredentialRegistryRecordOut(
                **base_item.model_dump(),
                roll_number=roll_number,
                student_name=student_name,
            )
        )
        if cred.category in bucket:
            bucket[cred.category] += 1
        total_bytes += int(cred.file_size or 0)
        seen_usns.add(raw_u)

    return CredentialRegistryOut(
        total_records=len(records_out),
        total_bytes=total_bytes,
        unique_students=len(seen_usns),
        counts=CredentialCountsOut(
            aadhaar=bucket["aadhaar"],
            photos=bucket["photos"],
            documents=bucket["documents"],
            total=len(records_out),
        ),
        records=records_out,
    )


def get_folder_detail(db: Session, raw_usn: str) -> CredentialFolderDetailOut:
    usn, roll_number = normalize_usn(raw_usn)
    st = _find_student_by_usn(db, usn)
    student_id = st.student_id if st else None
    student_name = st.name if st else None

    rows = (
        db.query(StudentCredential)
        .filter(StudentCredential.usn == usn)
        .order_by(StudentCredential.uploaded_at.desc(), StudentCredential.credential_id.desc())
        .all()
    )

    grouped: dict[str, list[CredentialItemOut]] = {
        "aadhaar": [],
        "photos": [],
        "documents": [],
    }
    latest_photo: StudentCredential | None = None
    for row in rows:
        if row.category in grouped:
            grouped[row.category].append(_serialize_credential(row, student_id))
            if row.category == "photos" and latest_photo is None and _safe_cred_file_exists(row):
                latest_photo = row

    counts = CredentialCountsOut(
        aadhaar=len(grouped["aadhaar"]),
        photos=len(grouped["photos"]),
        documents=len(grouped["documents"]),
        total=len(grouped["aadhaar"]) + len(grouped["photos"]) + len(grouped["documents"]),
    )

    return CredentialFolderDetailOut(
        usn=usn,
        roll_number=roll_number,
        student_name=student_name,
        student_id=student_id,
        storage_paths=CredentialStoragePathsOut(
            aadhaar=f"{usn}/aadhaar/",
            photos=f"{usn}/photos/",
            documents=f"{usn}/documents/",
        ),
        counts=counts,
        sections=CredentialSectionsOut(**grouped),
        photo_credential_id=latest_photo.credential_id if latest_photo else None,
        photo_url=f"/api/student-credentials/students/{usn}/photo" if latest_photo else None,
        photo_updated_at=_iso_dt(latest_photo.updated_at or latest_photo.uploaded_at) if latest_photo else None,
    )


async def upload_credential(
    db: Session,
    user: User,
    raw_usn: str,
    raw_category: str,
    file: UploadFile,
    label: str | None = None,
    replace_existing: bool = False,
) -> CredentialItemOut:
    usn, roll_number = normalize_usn(raw_usn)
    category = validate_category(raw_category)
    original_filename, ext, canonical_mime = _validate_upload_metadata(file, category)
    raw = await _read_bounded_upload(file)
    verify_file_content(raw, ext)

    clean_label = label.strip()[:160] if label and label.strip() else None
    sha256_hex = hashlib.sha256(raw).hexdigest()
    file_size = len(raw)

    if replace_existing:
        existing = (
            db.query(StudentCredential)
            .filter(StudentCredential.usn == usn, StudentCredential.category == category)
            .order_by(StudentCredential.credential_id.desc())
            .first()
        )
        if existing is not None:
            with _credential_lock(existing.credential_id):
                fresh_existing = (
                    db.query(StudentCredential)
                    .execution_options(populate_existing=True)
                    .filter(StudentCredential.credential_id == existing.credential_id)
                    .first()
                )
                if fresh_existing is not None:
                    return _replace_credential_with_bytes(
                        db=db,
                        user=user,
                        cred=fresh_existing,
                        original_filename=original_filename,
                        ext=ext,
                        canonical_mime=canonical_mime,
                        raw=raw,
                        sha256_hex=sha256_hex,
                        label=clean_label if label is not None else fresh_existing.label,
                    )

    stored_filename = build_stored_filename(original_filename, ext)
    _, _, target_path = resolve_safe_target(usn, category, stored_filename, create_dir=True)
    target_path.write_bytes(raw)

    rel_path = f"{usn}/{category}/{stored_filename}"
    now = datetime.now(UTC)

    with _folder_lock(usn):
        student = _find_student_by_usn(db, usn)
        dyn_student_id = student.student_id if student else None
        try:
            folder = _get_or_create_folder(db, usn, roll_number, student)
            cred = StudentCredential(
                folder_id=folder.folder_id,
                usn=usn,
                student_id=dyn_student_id,
                category=category,
                original_filename=original_filename[:255],
                stored_filename=stored_filename,
                file_path=rel_path,
                file_type=canonical_mime,
                file_ext=ext,
                file_size=file_size,
                sha256=sha256_hex,
                label=clean_label,
                uploaded_by_id=user.user_id,
                uploaded_by_name=user.name,
                uploaded_by_role=user.role,
                uploaded_at=now,
                updated_at=now,
                updated_by_id=user.user_id,
                updated_by_name=user.name,
            )
            db.add(cred)
            db.flush()
            _write_credential_audit(
                db,
                user,
                "credential.upload",
                cred.credential_id,
                None,
                rel_path,
                reason=clean_label,
            )
            db.commit()
            db.refresh(cred)
        except Exception:
            db.rollback()
            target_path.unlink(missing_ok=True)
            raise

    return _serialize_credential(cred, dyn_student_id)


def _replace_credential_with_bytes(
    db: Session,
    user: User,
    cred: StudentCredential,
    original_filename: str,
    ext: str,
    canonical_mime: str,
    raw: bytes,
    sha256_hex: str,
    label: str | None,
) -> CredentialItemOut:
    old_target_path = resolve_existing_file_path(cred)
    old_file_path = cred.file_path

    new_stored_filename = build_stored_filename(original_filename, ext)
    _, _, new_target_path = resolve_safe_target(
        cred.usn, cred.category, new_stored_filename, create_dir=True
    )
    new_target_path.write_bytes(raw)

    new_rel_path = f"{cred.usn}/{cred.category}/{new_stored_filename}"
    now = datetime.now(UTC)
    student = _find_student_by_usn(db, cred.usn)
    dyn_student_id = student.student_id if student else None

    try:
        cred.student_id = dyn_student_id
        cred.original_filename = original_filename[:255]
        cred.stored_filename = new_stored_filename
        cred.file_path = new_rel_path
        cred.file_type = canonical_mime
        cred.file_ext = ext
        cred.file_size = len(raw)
        cred.sha256 = sha256_hex
        cred.label = label
        cred.updated_at = now
        cred.updated_by_id = user.user_id
        cred.updated_by_name = user.name
        if cred.folder is not None:
            cred.folder.updated_at = now
            cred.folder.student_id = dyn_student_id
            if student:
                cred.folder.display_name = student.name

        _write_credential_audit(
            db,
            user,
            "credential.replace",
            cred.credential_id,
            old_file_path,
            new_rel_path,
            reason=label,
        )
        db.commit()
        db.refresh(cred)
    except StaleDataError as exc:
        db.rollback()
        new_target_path.unlink(missing_ok=True)
        raise HTTPException(404, "Credential file not found") from exc
    except Exception:
        db.rollback()
        new_target_path.unlink(missing_ok=True)
        raise

    if old_target_path != new_target_path:
        old_target_path.unlink(missing_ok=True)

    return _serialize_credential(cred, dyn_student_id)


def get_credential_record(db: Session, credential_id: int) -> StudentCredential:
    cred = db.get(StudentCredential, credential_id)
    if cred is None:
        raise HTTPException(404, "Credential file not found")
    return cred


def get_credential_item(db: Session, credential_id: int) -> CredentialItemOut:
    cred = get_credential_record(db, credential_id)
    student = _find_student_by_usn(db, cred.usn)
    return _serialize_credential(cred, student.student_id if student else None)


def get_credential_file_for_response(db: Session, credential_id: int) -> tuple[StudentCredential, Path, str]:
    cred = get_credential_record(db, credential_id)
    target_path = resolve_existing_file_path(cred)
    if not target_path.is_file():
        raise HTTPException(404, "Credential file is missing from storage")
    safe_name = sanitize_header_filename(cred.original_filename)
    return cred, target_path, safe_name


async def update_credential(
    db: Session,
    user: User,
    credential_id: int,
    file: UploadFile | None = None,
    label: str | None = None,
) -> CredentialItemOut:
    cred = get_credential_record(db, credential_id)
    if file is None and label is None:
        raise HTTPException(400, "Provide a replacement file or label to update")

    prepared_file: tuple[str, str, str, bytes, str] | None = None
    if file is not None:
        original_filename, ext, canonical_mime = _validate_upload_metadata(file, cred.category)
        raw = await _read_bounded_upload(file)
        verify_file_content(raw, ext)
        sha256_hex = hashlib.sha256(raw).hexdigest()
        prepared_file = (original_filename, ext, canonical_mime, raw, sha256_hex)

    with _credential_lock(credential_id):
        fresh_cred = (
            db.query(StudentCredential)
            .execution_options(populate_existing=True)
            .filter(StudentCredential.credential_id == credential_id)
            .first()
        )
        if fresh_cred is None:
            raise HTTPException(404, "Credential file not found")

        clean_label = (label.strip()[:160] or None) if label is not None else fresh_cred.label

        if prepared_file is not None:
            original_filename, ext, canonical_mime, raw, sha256_hex = prepared_file
            return _replace_credential_with_bytes(
                db=db,
                user=user,
                cred=fresh_cred,
                original_filename=original_filename,
                ext=ext,
                canonical_mime=canonical_mime,
                raw=raw,
                sha256_hex=sha256_hex,
                label=clean_label,
            )

        old_label = fresh_cred.label
        now = datetime.now(UTC)
        student = _find_student_by_usn(db, fresh_cred.usn)
        dyn_student_id = student.student_id if student else None

        fresh_cred.label = clean_label
        fresh_cred.updated_at = now
        fresh_cred.updated_by_id = user.user_id
        fresh_cred.updated_by_name = user.name
        _write_credential_audit(
            db,
            user,
            "credential.replace",
            fresh_cred.credential_id,
            old_label,
            clean_label,
            reason="label_update",
        )
        try:
            db.commit()
            db.refresh(fresh_cred)
        except StaleDataError as exc:
            db.rollback()
            raise HTTPException(404, "Credential file not found") from exc
        return _serialize_credential(fresh_cred, dyn_student_id)


def delete_credential(db: Session, user: User, credential_id: int) -> CredentialDeleteOut:
    with _credential_lock(credential_id):
        cred = (
            db.query(StudentCredential)
            .execution_options(populate_existing=True)
            .filter(StudentCredential.credential_id == credential_id)
            .first()
        )
        if cred is None:
            raise HTTPException(404, "Credential file not found")
        target_path = resolve_existing_file_path(cred)
        usn = cred.usn
        category = cred.category
        old_file_path = cred.file_path

        db.delete(cred)
        _write_credential_audit(
            db,
            user,
            "credential.delete",
            credential_id,
            old_file_path,
            None,
        )
        try:
            db.commit()
        except StaleDataError as exc:
            db.rollback()
            raise HTTPException(404, "Credential file not found") from exc
        target_path.unlink(missing_ok=True)

        return CredentialDeleteOut(
            deleted=True,
            credential_id=credential_id,
            usn=usn,
            category=category,
        )


VALID_STUDENT_FILTERS = {"all", "with_photo", "missing_photo", "with_files", "missing_aadhaar"}
VALID_SORT_BY = {"usn", "name"}
VALID_SORT_DIR = {"asc", "desc"}


def list_students_with_photos(
    db: Session,
    search: str | None = None,
    filter_mode: str = "all",
    sort_by: str = "usn",
    sort_dir: str = "asc",
) -> StudentCredentialStudentsListOut:
    clean_filter = (filter_mode or "all").strip().lower()
    if clean_filter not in VALID_STUDENT_FILTERS:
        raise HTTPException(
            400,
            f"Invalid filter '{filter_mode}'. Must be one of: {', '.join(sorted(VALID_STUDENT_FILTERS))}",
        )
    clean_sort_by = (sort_by or "usn").strip().lower()
    if clean_sort_by not in VALID_SORT_BY:
        raise HTTPException(400, "Invalid sort_by. Must be 'usn' or 'name'")
    clean_sort_dir = (sort_dir or "asc").strip().lower()
    if clean_sort_dir not in VALID_SORT_DIR:
        raise HTTPException(400, "Invalid sort_dir. Must be 'asc' or 'desc'")

    student_rows = (
        db.query(Student, Course.course_code)
        .join(Course, Course.course_id == Student.course_id)
        .order_by(Student.student_id.asc())
        .all()
    )

    dedup: dict[str, dict] = {}
    for st, course_code in student_rows:
        canonical_usn = (st.usn or "").strip().upper()
        if not canonical_usn:
            continue
        entry = dedup.get(canonical_usn)
        if entry is None:
            dedup[canonical_usn] = {
                "student_id": st.student_id,
                "usn": canonical_usn,
                "name": (st.name or "").strip(),
                "email": st.email.strip() if st.email and st.email.strip() else None,
                "courses": [course_code] if course_code else [],
            }
        else:
            if course_code and course_code not in entry["courses"]:
                entry["courses"].append(course_code)
            if not entry["email"] and st.email and st.email.strip():
                entry["email"] = st.email.strip()

    counts_by_usn: dict[str, dict[str, int]] = {}
    photo_by_usn: dict[str, StudentCredential] = {}
    if dedup:
        enrolled_usns = set(dedup.keys())
        cred_rows = (
            db.query(StudentCredential)
            .filter(func.upper(StudentCredential.usn).in_(enrolled_usns))
            .order_by(StudentCredential.uploaded_at.desc(), StudentCredential.credential_id.desc())
            .all()
        )
        for cred in cred_rows:
            raw_u = (cred.usn or "").strip().upper()
            if raw_u not in enrolled_usns:
                continue
            bucket = counts_by_usn.setdefault(raw_u, {"aadhaar": 0, "photos": 0, "documents": 0, "total": 0})
            if cred.category in bucket:
                bucket[cred.category] += 1
                bucket["total"] += 1
            if cred.category == "photos" and raw_u not in photo_by_usn and _safe_cred_file_exists(cred):
                photo_by_usn[raw_u] = cred

    search_q = search.strip().lower() if search and search.strip() else None
    out_items: list[StudentCredentialStudentOut] = []

    for usn, info in dedup.items():
        photo_cred = photo_by_usn.get(usn)
        has_photo = photo_cred is not None
        bucket = counts_by_usn.get(usn, {"aadhaar": 0, "photos": 0, "documents": 0, "total": 0})

        if clean_filter == "with_photo" and not has_photo:
            continue
        if clean_filter == "missing_photo" and has_photo:
            continue
        if clean_filter == "with_files" and bucket["total"] <= 0:
            continue
        if clean_filter == "missing_aadhaar" and bucket["aadhaar"] > 0:
            continue

        if search_q is not None:
            haystack = " ".join(
                part.lower()
                for part in (
                    usn,
                    info["name"],
                    info["email"] or "",
                    " ".join(info["courses"]),
                )
                if part
            )
            if search_q not in haystack:
                continue

        out_items.append(
            StudentCredentialStudentOut(
                student_id=info["student_id"],
                usn=usn,
                name=info["name"],
                email=info["email"],
                courses=info["courses"],
                has_photo=has_photo,
                photo_credential_id=photo_cred.credential_id if photo_cred else None,
                photo_url=f"/api/student-credentials/students/{usn}/photo" if photo_cred else None,
                photo_filename=photo_cred.original_filename if photo_cred else None,
                photo_file_size=photo_cred.file_size if photo_cred else None,
                photo_updated_at=_iso_dt(photo_cred.updated_at or photo_cred.uploaded_at) if photo_cred else None,
            )
        )

    if clean_sort_by == "name":
        out_items.sort(key=lambda s: (s.name.lower(), s.usn), reverse=(clean_sort_dir == "desc"))
    else:
        out_items.sort(key=lambda s: (s.usn, s.name.lower()), reverse=(clean_sort_dir == "desc"))

    with_photo_count = sum(1 for s in out_items if s.has_photo)
    missing_photo_count = len(out_items) - with_photo_count

    return StudentCredentialStudentsListOut(
        total_students=len(out_items),
        with_photo=with_photo_count,
        missing_photo=missing_photo_count,
        sort_by=clean_sort_by,  # type: ignore[arg-type]
        sort_dir=clean_sort_dir,  # type: ignore[arg-type]
        students=out_items,
    )


async def upload_student_photo(
    db: Session,
    user: User,
    raw_usn: str,
    file: UploadFile,
    label: str | None = None,
) -> CredentialItemOut:
    canonical_usn = normalize_student_usn(raw_usn)
    student = _find_student_by_usn(db, canonical_usn)
    prefixed_match = PREFIXED_USN_RE.fullmatch(canonical_usn)
    if student is None and prefixed_match is None:
        raise HTTPException(404, f"Student with USN '{canonical_usn}' not found")

    original_filename, ext, canonical_mime = _validate_upload_metadata(file, "photos")
    raw = await _read_bounded_upload(file)
    verify_file_content(raw, ext)

    clean_label = label.strip()[:160] if label and label.strip() else None
    sha256_hex = hashlib.sha256(raw).hexdigest()
    file_size = len(raw)
    roll_number = (prefixed_match.group(2) if prefixed_match else canonical_usn[-3:])[:10]

    stored_filename = build_stored_filename(original_filename, ext)
    _, _, target_path = resolve_safe_target(canonical_usn, "photos", stored_filename, create_dir=True)
    target_path.write_bytes(raw)

    rel_path = f"{canonical_usn}/photos/{stored_filename}"
    now = datetime.now(UTC)

    old_paths_to_unlink: list[Path] = []
    with _folder_lock(canonical_usn):
        student = _find_student_by_usn(db, canonical_usn)
        dyn_student_id = student.student_id if student else None
        try:
            folder = _get_or_create_folder(db, canonical_usn, roll_number, student)
            prior_photos = (
                db.query(StudentCredential)
                .filter(
                    StudentCredential.usn == canonical_usn,
                    StudentCredential.category == "photos",
                )
                .order_by(StudentCredential.credential_id.asc())
                .all()
            )
            old_rel_paths: list[str] = []
            for old_cred in prior_photos:
                old_rel_paths.append(old_cred.file_path)
                try:
                    old_paths_to_unlink.append(resolve_existing_file_path(old_cred))
                except HTTPException:
                    pass
                db.delete(old_cred)

            cred = StudentCredential(
                folder_id=folder.folder_id,
                usn=canonical_usn,
                student_id=dyn_student_id,
                category="photos",
                original_filename=original_filename[:255],
                stored_filename=stored_filename,
                file_path=rel_path,
                file_type=canonical_mime,
                file_ext=ext,
                file_size=file_size,
                sha256=sha256_hex,
                label=clean_label,
                uploaded_by_id=user.user_id,
                uploaded_by_name=user.name,
                uploaded_by_role=user.role,
                uploaded_at=now,
                updated_at=now,
                updated_by_id=user.user_id,
                updated_by_name=user.name,
            )
            db.add(cred)
            db.flush()
            _write_credential_audit(
                db,
                user,
                "credential.replace" if old_rel_paths else "credential.upload",
                cred.credential_id,
                ", ".join(old_rel_paths) if old_rel_paths else None,
                rel_path,
                reason=clean_label,
            )
            db.commit()
            db.refresh(cred)
        except Exception:
            db.rollback()
            target_path.unlink(missing_ok=True)
            raise

    for old_path in old_paths_to_unlink:
        if old_path != target_path:
            old_path.unlink(missing_ok=True)

    return _serialize_credential(cred, dyn_student_id)


def get_student_photo_response(db: Session, raw_usn: str) -> tuple[StudentCredential, Path, str]:
    canonical_usn = normalize_student_usn(raw_usn)
    rows = (
        db.query(StudentCredential)
        .filter(
            StudentCredential.usn == canonical_usn,
            StudentCredential.category == "photos",
        )
        .order_by(StudentCredential.uploaded_at.desc(), StudentCredential.credential_id.desc())
        .all()
    )
    for cred in rows:
        if _safe_cred_file_exists(cred):
            target_path = resolve_existing_file_path(cred)
            safe_name = sanitize_header_filename(cred.original_filename)
            return cred, target_path, safe_name
    raise HTTPException(404, f"Photo not found for USN '{canonical_usn}'")


def delete_student_photo(db: Session, user: User, raw_usn: str) -> StudentPhotoDeleteOut:
    canonical_usn = normalize_student_usn(raw_usn)
    old_paths_to_unlink: list[Path] = []
    with _folder_lock(canonical_usn):
        rows = (
            db.query(StudentCredential)
            .execution_options(populate_existing=True)
            .filter(
                StudentCredential.usn == canonical_usn,
                StudentCredential.category == "photos",
            )
            .all()
        )
        if not rows:
            raise HTTPException(404, f"Photo not found for USN '{canonical_usn}'")

        for cred in rows:
            try:
                old_paths_to_unlink.append(resolve_existing_file_path(cred))
            except HTTPException:
                pass
            _write_credential_audit(
                db,
                user,
                "credential.delete",
                cred.credential_id,
                cred.file_path,
                None,
            )
            db.delete(cred)

        try:
            db.commit()
        except StaleDataError as exc:
            db.rollback()
            raise HTTPException(404, f"Photo not found for USN '{canonical_usn}'") from exc

    for old_path in old_paths_to_unlink:
        old_path.unlink(missing_ok=True)

    return StudentPhotoDeleteOut(
        deleted=True,
        usn=canonical_usn,
        deleted_count=len(rows),
    )
