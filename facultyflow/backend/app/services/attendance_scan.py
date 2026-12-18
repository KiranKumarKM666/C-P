"""Attendance file scanning, parsing, USN verification, and atomic DB sync."""
import csv
import datetime as dt
import io
import re
from collections.abc import Iterable, Mapping, Sequence

from fastapi import HTTPException
from openpyxl import load_workbook  # type: ignore[import-untyped]
from sqlalchemy.orm import Session

from ..models import (
    Attendance,
    AttendanceAuditLog,
    Course,
    CourseOffering,
    Student,
    TimetableSlot,
    User,
)
from ..schemas import (
    AttendanceAllSubjectsIn,
    AttendanceAllSubjectsOut,
    AttendanceScanAmbiguousItem,
    AttendanceScanCandidate,
    AttendanceScanConflictItem,
    AttendanceScanDuplicateItem,
    AttendanceScanMatchedItem,
    AttendanceScanOut,
    AttendanceScanSummary,
    AttendanceScanUnmatchedItem,
    AttendanceSyncIn,
    AttendanceSyncOut,
    AttendanceSyncRecordOut,
    AttendanceVerifyOut,
)

MAX_SCAN_BYTES = 10 * 1024 * 1024  # 10 MB

ALLOWED_SCAN_EXTENSIONS = {".txt", ".csv", ".xlsx"}
PRESENT_BUCKET_STATUSES = {"Present", "Late", "On Duty", "Excused"}

STATUS_ALIASES = {
    "present": "Present",
    "p": "Present",
    "absent": "Absent",
    "absentees": "Absent",
    "a": "Absent",
    "late": "Late",
    "l": "Late",
    "on duty": "On Duty",
    "onduty": "On Duty",
    "on_duty": "On Duty",
    "od": "On Duty",
    "excused": "Excused",
    "e": "Excused",
}

USN_COL_ALIASES = {"usn", "roll_no", "roll", "student_usn"}

HEADING_RE = re.compile(
    r"^(absentees|absent|present|late|on\s*duty|onduty|on_duty|od|excused)"
    r"(?:\s*[:\-,]\s*(.*)|\s+(.*)|)$",
    re.IGNORECASE,
)

INLINE_PAIR_RE = re.compile(
    r"^([A-Za-z0-9_.-]{1,40})[\s,\-:]+(present|absent|absentees|late|on\s*duty|onduty|on_duty|od|excused|p|a|l|e)$",
    re.IGNORECASE,
)

ASCII_DIGITS_RE = re.compile(r"^[0-9]{1,4}$", re.ASCII)


def _norm_status(raw_label: str) -> str | None:
    cleaned = re.sub(r"[\s_]+", " ", (raw_label or "").strip().lower())
    return STATUS_ALIASES.get(cleaned)


def _norm_xlsx_cell(val) -> str:
    if val is None:
        return ""
    if isinstance(val, bool):
        return str(val).strip()
    if isinstance(val, int):
        return str(val)
    if isinstance(val, float):
        if val.is_integer():
            return str(int(val))
        return str(val).strip()
    return str(val).strip()


def _split_tokens(text: str) -> list[str]:
    return [t for t in re.split(r"[,;\s]+", (text or "").strip()) if t]


def _parse_sectioned_lines(
    lines: list[tuple[str, str]],
) -> tuple[list[tuple[str, str, str, str | None]], list[tuple[str, str, str, str | None]]]:
    """Parse sectioned headings (PRESENT/ABSENT/LATE/OD/EXCUSED) and inline per-line entries."""
    present_entries: list[tuple[str, str, str, str | None]] = []
    absent_entries: list[tuple[str, str, str, str | None]] = []
    current_status: str | None = None

    for loc, raw_line in lines:
        line = (raw_line or "").strip()
        if not line:
            continue

        hdr = HEADING_RE.match(line)
        if hdr:
            mapped = _norm_status(hdr.group(1))
            if mapped is not None:
                current_status = mapped
                rest = hdr.group(2) if hdr.group(2) is not None else (hdr.group(3) or "")
                rest = rest.strip()
                if not rest:
                    continue
                for tok in _split_tokens(rest):
                    if mapped == "Absent":
                        absent_entries.append((tok, "Absent", loc, None))
                    else:
                        present_entries.append((tok, mapped, loc, None))
                continue

        # Check inline pairs like "005 P / 006 OD" or "3BR25AI001 Present"
        slash_parts = [p.strip() for p in line.split("/") if p.strip()]
        if slash_parts and all(INLINE_PAIR_RE.match(p) for p in slash_parts):
            for part in slash_parts:
                m = INLINE_PAIR_RE.match(part)
                assert m is not None
                tok = m.group(1).strip()
                st = _norm_status(m.group(2))
                if st == "Absent":
                    absent_entries.append((tok, "Absent", loc, None))
                elif st is not None:
                    present_entries.append((tok, st, loc, None))
            continue

        if current_status is not None:
            for tok in _split_tokens(line):
                if current_status == "Absent":
                    absent_entries.append((tok, "Absent", loc, None))
                else:
                    present_entries.append((tok, current_status, loc, None))

    return present_entries, absent_entries


def _parse_tabular_rows(
    rows: list[tuple[str, list[str]]],
) -> tuple[list[tuple[str, str, str, str | None]], list[tuple[str, str, str, str | None]]]:
    """Parse tabular (standard usn+status or dual-column present+absent) or sectioned rows."""
    if not rows:
        raise HTTPException(400, "Spreadsheet contains no non-empty rows")

    _first_loc, first_cells = rows[0]
    cols = [c.strip().lower() for c in first_cells]
    col_set = set(cols)

    usn_col = next((i for i, c in enumerate(cols) if c in USN_COL_ALIASES), None)
    status_col = cols.index("status") if "status" in cols else None
    reason_col = cols.index("reason") if "reason" in cols else None
    has_dual_cols = "present" in col_set and "absent" in col_set

    # 1. Standard tabular layout (usn/roll_no + status)
    if usn_col is not None and status_col is not None:
        present_entries: list[tuple[str, str, str, str | None]] = []
        absent_entries: list[tuple[str, str, str, str | None]] = []
        for loc, cells in rows[1:]:
            tok = cells[usn_col].strip() if usn_col < len(cells) else ""
            raw_st = cells[status_col].strip() if status_col < len(cells) else ""
            reason = (cells[reason_col].strip() if reason_col is not None and reason_col < len(cells) else "") or None
            if not tok and not raw_st:
                continue
            if not tok:
                raise HTTPException(400, f"Missing USN/Roll value at {loc}")
            st = _norm_status(raw_st)
            if st is None:
                raise HTTPException(400, f"Invalid status '{raw_st}' for '{tok}' at {loc}")
            if st == "Absent":
                absent_entries.append((tok, "Absent", loc, reason))
            else:
                present_entries.append((tok, st, loc, reason))
        if not present_entries and not absent_entries:
            raise HTTPException(400, "Zero attendance records found in spreadsheet")
        return present_entries, absent_entries

    # 2. Dual-column layout (present + absent columns)
    if has_dual_cols:
        p_col = cols.index("present")
        a_col = cols.index("absent")
        present_entries = []
        absent_entries = []
        for loc, cells in rows[1:]:
            p_cell = cells[p_col].strip() if p_col < len(cells) else ""
            a_cell = cells[a_col].strip() if a_col < len(cells) else ""
            for tok in _split_tokens(p_cell):
                present_entries.append((tok, "Present", loc, None))
            for tok in _split_tokens(a_cell):
                absent_entries.append((tok, "Absent", loc, None))
        if not present_entries and not absent_entries:
            raise HTTPException(400, "Zero attendance tokens found in Present/Absent columns")
        return present_entries, absent_entries

    # 3. Missing required tabular columns if partial header exists
    if usn_col is not None or status_col is not None:
        raise HTTPException(
            400,
            "Missing required columns: expected 'usn' (or 'roll_no') and 'status', or 'present' and 'absent'",
        )

    # 4. Fallback: sectioned or inline lines inside CSV/XLSX
    line_inputs = []
    for loc, cells in rows:
        non_empty = [c.strip() for c in cells if c.strip()]
        if non_empty:
            line_inputs.append((loc, " ".join(non_empty)))
    present_entries, absent_entries = _parse_sectioned_lines(line_inputs)
    if not present_entries and not absent_entries:
        raise HTTPException(
            400,
            "Unrecognized attendance format: missing 'usn'/'status' columns or valid PRESENT/ABSENT headers",
        )
    return present_entries, absent_entries


def _parse_csv_text(text: str) -> tuple[list[tuple[str, str, str, str | None]], list[tuple[str, str, str, str | None]]]:
    reader = csv.reader(io.StringIO(text, newline=""))
    non_empty_rows: list[tuple[str, list[str]]] = []
    for row_idx, row in enumerate(reader, 1):
        cleaned = [c.strip() for c in row]
        if any(cleaned):
            non_empty_rows.append((f"Row {row_idx}", cleaned))
    return _parse_tabular_rows(non_empty_rows)


def _parse_xlsx_bytes(raw: bytes) -> tuple[list[tuple[str, str, str, str | None]], list[tuple[str, str, str, str | None]], str]:
    if not raw.startswith(b"PK\x03\x04"):
        raise HTTPException(400, "Invalid .xlsx file: expected a valid Excel OOXML ZIP container")
    wb = None
    try:
        wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        ws = wb.active
        if ws is None:
            raise HTTPException(400, "Excel workbook has no active worksheet")
        non_empty_rows: list[tuple[str, list[str]]] = []
        text_lines: list[str] = []
        for row_idx, raw_row in enumerate(ws.iter_rows(values_only=True), 1):
            cells = [_norm_xlsx_cell(val) for val in raw_row]
            while cells and not cells[-1]:
                cells.pop()
            if any(cells):
                non_empty_rows.append((f"Row {row_idx}", cells))
                text_lines.append(", ".join(c for c in cells if c))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(400, "Could not read .xlsx file: invalid or corrupted Excel workbook") from exc
    finally:
        if wb is not None:
            wb.close()

    present_entries, absent_entries = _parse_tabular_rows(non_empty_rows)
    return present_entries, absent_entries, "\n".join(text_lines)


def _resolve_token_against_roster(tok: str, roster: list[Student], by_usn_upper: dict[str, Student]) -> tuple[str, list[Student]]:
    exact = by_usn_upper.get(tok)
    if exact is not None:
        return "matched", [exact]
    if ASCII_DIGITS_RE.fullmatch(tok):
        candidates = [s for s in roster if (s.usn or "").strip().upper().endswith(tok)]
        if len(candidates) == 1:
            return "matched", candidates
        if len(candidates) > 1:
            return "ambiguous", candidates
    return "unmatched", []


def verify_attendance_entries(
    course_id: int,
    roster: Iterable[Student],
    present_entries: Sequence[tuple[str, str, str, str | None]],
    absent_entries: Sequence[tuple[str, str, str, str | None]],
    resolutions: Mapping[str, int] | None = None,
    status_overrides: Mapping[str, str] | None = None,
    *,
    strict_resolutions: bool = False,
) -> AttendanceVerifyOut:
    roster_list = sorted(roster, key=lambda s: ((s.usn or "").upper(), s.student_id))
    by_usn_upper = {(s.usn or "").strip().upper(): s for s in roster_list if s.usn}
    by_sid = {s.student_id: s for s in roster_list}

    norm_resolutions: dict[str, int] = {}
    if resolutions:
        for k, v in resolutions.items():
            norm_resolutions[str(k).strip().upper()] = int(v)

    norm_overrides: dict[str, str] = {}
    if status_overrides:
        for k, v_str in status_overrides.items():
            norm_overrides[str(k).strip().upper()] = v_str

    if strict_resolutions and norm_resolutions:
        ambiguous_candidates_map: dict[str, set[int]] = {}
        for raw_tok, _, _, _ in (*present_entries, *absent_entries):
            tok = raw_tok.strip().upper()
            if not tok:
                continue
            kind, matches = _resolve_token_against_roster(tok, roster_list, by_usn_upper)
            if kind == "ambiguous":
                ambiguous_candidates_map[tok] = {m.student_id for m in matches}
        for res_tok, chosen_sid in norm_resolutions.items():
            if res_tok not in ambiguous_candidates_map:
                raise HTTPException(
                    400,
                    f"Resolution token '{res_tok}' is not an ambiguous token in the submitted attendance list",
                )
            if chosen_sid not in ambiguous_candidates_map[res_tok]:
                raise HTTPException(
                    400,
                    f"Student ID {chosen_sid} is not a valid candidate for ambiguous token '{res_tok}'",
                )

    unmatched: list[AttendanceScanUnmatchedItem] = []
    duplicates: list[AttendanceScanDuplicateItem] = []
    ambiguous: list[AttendanceScanAmbiguousItem] = []
    conflicts: list[AttendanceScanConflictItem] = []

    def _process_bucket(
        entries: Sequence[tuple[str, str, str, str | None]],
        bucket_label: str,
    ) -> tuple[list[str], list[AttendanceScanMatchedItem], set[str], dict[int, AttendanceScanMatchedItem]]:
        bucket_tokens: list[str] = []
        matched_items: list[AttendanceScanMatchedItem] = []
        seen_raw: set[str] = set()
        seen_sids: dict[int, AttendanceScanMatchedItem] = {}

        for raw_tok, status, loc, reason in entries:
            tok = raw_tok.strip().upper()
            if not tok:
                continue

            if tok in seen_raw:
                duplicates.append(
                    AttendanceScanDuplicateItem(
                        token=tok,
                        proposed_status=status,
                        source_location=loc,
                        error=f"Duplicate USN token '{tok}' in {bucket_label} list",
                    )
                )
                bucket_tokens.append(tok)
                continue

            seen_raw.add(tok)
            kind, matches = _resolve_token_against_roster(tok, roster_list, by_usn_upper)

            resolved_stu: Student | None = None
            if kind == "matched":
                resolved_stu = matches[0]
            elif kind == "ambiguous":
                chosen_sid = norm_resolutions.get(tok)
                cand_ids = {m.student_id for m in matches}
                if chosen_sid is not None and chosen_sid in cand_ids:
                    resolved_stu = by_sid[chosen_sid]
                else:
                    ambiguous.append(
                        AttendanceScanAmbiguousItem(
                            token=tok,
                            proposed_status=status,
                            source_location=loc,
                            candidates=[
                                AttendanceScanCandidate(
                                    student_id=m.student_id,
                                    usn=m.usn,
                                    name=m.name,
                                )
                                for m in matches
                            ],
                        )
                    )
                    bucket_tokens.append(tok)
                    continue
            else:
                unmatched.append(
                    AttendanceScanUnmatchedItem(
                        token=tok,
                        proposed_status=status,
                        source_location=loc,
                        error=f"USN '{tok}' not found in course roster",
                    )
                )
                bucket_tokens.append(tok)
                continue

            assert resolved_stu is not None
            canonical_usn = resolved_stu.usn.strip().upper()
            if resolved_stu.student_id in seen_sids:
                duplicates.append(
                    AttendanceScanDuplicateItem(
                        token=tok,
                        proposed_status=status,
                        source_location=loc,
                        student_id=resolved_stu.student_id,
                        usn=canonical_usn,
                        error=f"Duplicate student '{canonical_usn}' (token '{tok}') in {bucket_label} list",
                    )
                )
                bucket_tokens.append(tok)
                continue

            eff_status = status
            if bucket_label == "Present":
                override = norm_overrides.get(canonical_usn) or norm_overrides.get(tok)
                if override in PRESENT_BUCKET_STATUSES:
                    eff_status = override

            item = AttendanceScanMatchedItem(
                student_id=resolved_stu.student_id,
                usn=canonical_usn,
                name=resolved_stu.name,
                token=tok,
                status=eff_status,
                source_location=loc,
                reason=reason,
            )
            seen_sids[resolved_stu.student_id] = item
            matched_items.append(item)
            bucket_tokens.append(canonical_usn)

        return bucket_tokens, matched_items, seen_raw, seen_sids

    present_tokens, present_items, present_raw_set, present_sids = _process_bucket(present_entries, "Present")
    absent_tokens, absent_items, absent_raw_set, absent_sids = _process_bucket(absent_entries, "Absent")

    # Cross-status conflicts: same resolved student_id OR same raw token in both Present and Absent buckets
    conflicted_sids = set(present_sids.keys()) & set(absent_sids.keys())
    conflicted_tokens_from_sids: set[str] = set()
    for sid in sorted(conflicted_sids):
        p_item = present_sids[sid]
        a_item = absent_sids[sid]
        conflicted_tokens_from_sids.add(p_item.token)
        conflicted_tokens_from_sids.add(a_item.token)
        conflicted_tokens_from_sids.add(p_item.usn)
        conflicts.append(
            AttendanceScanConflictItem(
                token=p_item.usn,
                statuses=[p_item.status, "Absent"],
                source_location=a_item.source_location,
                student_id=sid,
                usn=p_item.usn,
                error=f"USN '{p_item.usn}' appears in both Present and Absent",
            )
        )

    for raw_tok in sorted((present_raw_set & absent_raw_set) - conflicted_tokens_from_sids):
        conflicts.append(
            AttendanceScanConflictItem(
                token=raw_tok,
                statuses=["Present", "Absent"],
                source_location="Both lists",
                error=f"Token '{raw_tok}' appears in both Present and Absent",
            )
        )

    present_list = [item for item in present_items if item.student_id not in conflicted_sids]
    absent_list = [item for item in absent_items if item.student_id not in conflicted_sids]

    total_parsed = sum(1 for t, _, _, _ in present_entries if t.strip()) + sum(
        1 for t, _, _, _ in absent_entries if t.strip()
    )
    matched_count = len(present_list) + len(absent_list)
    can_commit = (
        matched_count > 0
        and len(unmatched) == 0
        and len(duplicates) == 0
        and len(conflicts) == 0
        and len(ambiguous) == 0
    )

    return AttendanceVerifyOut(
        course_id=course_id,
        present_tokens=present_tokens,
        absent_tokens=absent_tokens,
        present_list=present_list,
        absent_list=absent_list,
        unmatched=unmatched,
        duplicates=duplicates,
        conflicts=conflicts,
        ambiguous=ambiguous,
        summary=AttendanceScanSummary(
            total_parsed=total_parsed,
            matched=matched_count,
            present_count=len(present_list),
            absent_count=len(absent_list),
            unmatched=len(unmatched),
            duplicates=len(duplicates),
            conflicts=len(conflicts),
            ambiguous=len(ambiguous),
            can_commit=can_commit,
        ),
    )


def scan_attendance_source(
    course_id: int,
    roster: Iterable[Student],
    *,
    raw_bytes: bytes | None = None,
    filename: str = "",
    raw_text: str | None = None,
) -> AttendanceScanOut:
    roster_list = list(roster)
    if not roster_list:
        raise HTTPException(400, "This course has no enrolled students")

    has_file = raw_bytes is not None and bool((filename or "").strip())
    if raw_bytes is not None and not has_file and len(raw_bytes) > 0:
        has_file = True

    if has_file:
        assert raw_bytes is not None
        if len(raw_bytes) > MAX_SCAN_BYTES:
            raise HTTPException(413, "File exceeds the 10 MB upload limit")
        if len(raw_bytes) == 0:
            raise HTTPException(400, "Uploaded attendance file is empty")

        ext = ""
        fname_lower = (filename or "").strip().lower()
        if "." in fname_lower:
            ext = "." + fname_lower.rsplit(".", 1)[-1]
        if ext not in ALLOWED_SCAN_EXTENSIONS:
            raise HTTPException(
                400,
                f"Unsupported file format '{ext or 'unknown'}'. Accepted formats: .txt, .csv, .xlsx",
            )

        if ext == ".xlsx":
            present_entries, absent_entries, extracted_text = _parse_xlsx_bytes(raw_bytes)
            source_type = "xlsx"
        else:
            if raw_bytes.startswith(b"PK\x03\x04") or b"\x00" in raw_bytes:
                raise HTTPException(400, f"Invalid {ext} file: binary content is not allowed")
            try:
                extracted_text = raw_bytes.decode("utf-8-sig")
            except UnicodeDecodeError as exc:
                raise HTTPException(400, f"Invalid {ext} file: must be valid UTF-8 text") from exc
            if not extracted_text.strip():
                raise HTTPException(400, "Uploaded attendance file contains no text")

            if ext == ".csv":
                present_entries, absent_entries = _parse_csv_text(extracted_text)
                source_type = "csv"
            else:
                lines = [(f"Line {idx}", ln) for idx, ln in enumerate(extracted_text.splitlines(), 1)]
                present_entries, absent_entries = _parse_sectioned_lines(lines)
                if not present_entries and not absent_entries:
                    raise HTTPException(
                        400,
                        "Unrecognized attendance text: include PRESENT:/ABSENT: headers or inline status lines",
                    )
                source_type = "txt"
    else:
        if raw_bytes is not None and len(raw_bytes) == 0 and not (raw_text and raw_text.strip()):
            raise HTTPException(400, "Uploaded attendance file is empty")
        text = (raw_text or "").strip()
        if not text:
            raise HTTPException(400, "Provide an attendance file (.txt, .csv, .xlsx) or attendance text")
        if len(text.encode("utf-8")) > MAX_SCAN_BYTES:
            raise HTTPException(413, "Attendance text exceeds the 10 MB limit")
        extracted_text = raw_text or ""
        lines = [(f"Line {idx}", ln) for idx, ln in enumerate(extracted_text.splitlines(), 1)]
        present_entries, absent_entries = _parse_sectioned_lines(lines)
        if not present_entries and not absent_entries:
            raise HTTPException(
                400,
                "Unrecognized attendance text: include PRESENT:/ABSENT: headers or inline status lines",
            )
        source_type = "txt"

    verified = verify_attendance_entries(
        course_id=course_id,
        roster=roster_list,
        present_entries=present_entries,
        absent_entries=absent_entries,
    )
    return AttendanceScanOut(
        source_type=source_type,  # type: ignore[arg-type]
        extracted_text=extracted_text,
        **verified.model_dump(),
    )


def verify_token_lists(
    course_id: int,
    roster: Iterable[Student],
    present_tokens: list[str],
    absent_tokens: list[str],
    resolutions: Mapping[str, int] | None = None,
    status_overrides: Mapping[str, str] | None = None,
) -> AttendanceVerifyOut:
    roster_list = list(roster)
    if not roster_list:
        raise HTTPException(400, "This course has no enrolled students")

    present_entries = [
        (tok, "Present", f"Present #{idx}", None)
        for idx, raw in enumerate(present_tokens, 1)
        for tok in _split_tokens(raw)
    ]
    absent_entries = [
        (tok, "Absent", f"Absent #{idx}", None)
        for idx, raw in enumerate(absent_tokens, 1)
        for tok in _split_tokens(raw)
    ]
    return verify_attendance_entries(
        course_id=course_id,
        roster=roster_list,
        present_entries=present_entries,
        absent_entries=absent_entries,
        resolutions=resolutions,
        status_overrides=status_overrides,
    )


def _apply_attendance_upsert(
    db: Session,
    *,
    course_id: int,
    date: dt.date,
    period: int,
    target_items: list[AttendanceScanMatchedItem],
    norm_reasons: dict[str, str | None],
    audit_reason: str,
    user: User,
) -> tuple[int, int, list[AttendanceSyncRecordOut], list[AttendanceSyncRecordOut]]:
    """Atomically guard locks and upsert attendance + audit logs for one (course, date, period)."""
    if not target_items:
        return 0, 0, [], []
    target_sids = [item.student_id for item in target_items]
    existing_by_sid = {
        rec.student_id: rec
        for rec in db.query(Attendance).filter(
            Attendance.course_id == course_id,
            Attendance.date == date,
            Attendance.period == period,
            Attendance.student_id.in_(target_sids),
        ).all()
    }

    for item in target_items:
        rec = existing_by_sid.get(item.student_id)
        if rec is not None and rec.is_locked and rec.status != item.status:
            raise HTTPException(
                400,
                f"Attendance record for {item.usn} on {date.isoformat()} period {period} is locked",
            )

    inserted = 0
    updated = 0
    present_records: list[AttendanceSyncRecordOut] = []
    absent_records: list[AttendanceSyncRecordOut] = []

    for item in target_items:
        reason = norm_reasons.get(item.usn) or norm_reasons.get(item.token) or item.reason
        rec = existing_by_sid.get(item.student_id)
        if rec is not None:
            old_status = rec.status
            if old_status != item.status:
                rec.status = item.status
                if reason is not None:
                    rec.reason = reason
                db.add(
                    AttendanceAuditLog(
                        attendance_id=rec.attendance_id,
                        student_id=item.student_id,
                        course_id=course_id,
                        old_status=old_status,
                        new_status=item.status,
                        reason=reason or audit_reason,
                        editor_id=user.user_id,
                        editor_name=user.name,
                    )
                )
            elif reason is not None and rec.reason != reason:
                rec.reason = reason
            updated += 1
        else:
            rec = Attendance(
                student_id=item.student_id,
                course_id=course_id,
                date=date,
                period=period,
                status=item.status,
                reason=reason,
            )
            db.add(rec)
            db.flush()
            existing_by_sid[item.student_id] = rec
            inserted += 1

        rec_out = AttendanceSyncRecordOut(
            attendance_id=rec.attendance_id,
            student_id=item.student_id,
            usn=item.usn,
            name=item.name,
            period=period,
            status=rec.status,
        )
        if item.status == "Absent":
            absent_records.append(rec_out)
        else:
            present_records.append(rec_out)

    return inserted, updated, present_records, absent_records


def sync_attendance_records(
    db: Session,
    user: User,
    body: AttendanceSyncIn,
) -> AttendanceSyncOut:
    roster = db.query(Student).filter(Student.course_id == body.course_id).all()
    if not roster:
        raise HTTPException(400, "This course has no enrolled students")

    present_entries = [
        (tok, "Present", f"Present #{idx}", None)
        for idx, raw in enumerate(body.present_usns, 1)
        for tok in _split_tokens(raw)
    ]
    absent_entries = [
        (tok, "Absent", f"Absent #{idx}", None)
        for idx, raw in enumerate(body.absent_usns, 1)
        for tok in _split_tokens(raw)
    ]
    if not present_entries and not absent_entries:
        raise HTTPException(400, "Provide at least one Present or Absent USN to sync")

    verified = verify_attendance_entries(
        course_id=body.course_id,
        roster=roster,
        present_entries=present_entries,
        absent_entries=absent_entries,
        resolutions=body.resolutions,
        status_overrides=body.status_overrides,
        strict_resolutions=True,
    )

    if not verified.summary.can_commit:
        parts: list[str] = []
        if verified.unmatched:
            parts.append("Unknown USN(s): " + ", ".join(u.token for u in verified.unmatched))
        if verified.duplicates:
            parts.append("Duplicate USN(s): " + ", ".join(d.token for d in verified.duplicates))
        if verified.conflicts:
            parts.append("Conflicting Present/Absent USN(s): " + ", ".join(c.token for c in verified.conflicts))
        if verified.ambiguous:
            parts.append("Ambiguous USN(s): " + ", ".join(a.token for a in verified.ambiguous))
        raise HTTPException(400, "; ".join(parts) or "Attendance verification failed")

    norm_reasons = {
        str(k).strip().upper(): (v.strip()[:240] if v and v.strip() else None)
        for k, v in (body.reason_by_usn or {}).items()
    }
    audit_reason = ((body.source_note or "Attendance scan/quick sync").strip() or "Attendance scan/quick sync")[:240]

    target_items = list(verified.present_list + verified.absent_list)
    listed_sids = {item.student_id for item in target_items}
    if body.mark_remaining_present:
        for stu in sorted(roster, key=lambda x: x.usn):
            if stu.student_id not in listed_sids:
                canon_usn = stu.usn.strip().upper()
                eff_st = body.status_overrides.get(canon_usn, "Present")
                target_items.append(
                    AttendanceScanMatchedItem(
                        student_id=stu.student_id,
                        usn=canon_usn,
                        name=stu.name,
                        token=canon_usn,
                        status=eff_st,
                        source_location="Remaining marked Present",
                        reason=None,
                    )
                )

    inserted, updated, present_records, absent_records = _apply_attendance_upsert(
        db,
        course_id=body.course_id,
        date=body.date,
        period=body.period,
        target_items=target_items,
        norm_reasons=norm_reasons,
        audit_reason=audit_reason,
        user=user,
    )

    db.commit()

    return AttendanceSyncOut(
        course_id=body.course_id,
        date=body.date.isoformat(),
        period=body.period,
        present_saved=len(present_records),
        absent_saved=len(absent_records),
        inserted=inserted,
        updated=updated,
        total_synced=len(present_records) + len(absent_records),
        present_records=present_records,
        absent_records=absent_records,
    )


def sync_attendance_all_subjects(
    db: Session,
    user: User,
    body: AttendanceAllSubjectsIn,
) -> AttendanceAllSubjectsOut:
    """Mark attendance (all students Absent, or Present/Absent lists) across all accessible subjects."""
    from ..auth import get_course_for_user

    if body.course_ids:
        target_courses: list[Course] = []
        seen_cids: set[int] = set()
        for cid in body.course_ids:
            if cid in seen_cids:
                continue
            seen_cids.add(cid)
            target_courses.append(get_course_for_user(db, user, cid))
    else:
        q = db.query(Course)
        if user.role == "faculty":
            q = q.filter(Course.faculty_id == user.user_id)
        target_courses = q.order_by(Course.course_code.asc()).all()

    rosters_by_cid: dict[int, list[Student]] = {}
    for c in target_courses:
        stus = db.query(Student).filter(Student.course_id == c.course_id).order_by(Student.usn.asc()).all()
        if stus:
            rosters_by_cid[c.course_id] = stus

    active_courses = [c for c in target_courses if c.course_id in rosters_by_cid]
    if not active_courses:
        raise HTTPException(400, "No enrolled students found in target subjects")

    present_tokens = [tok for raw in body.present_usns for tok in _split_tokens(raw)]
    absent_tokens = [tok for raw in body.absent_usns for tok in _split_tokens(raw)]
    if not body.mark_all_students_absent and not present_tokens and not absent_tokens:
        raise HTTPException(400, "Provide USNs or enable mark_all_students_absent")

    # Map resolution student_id -> canonical USN so ambiguous choices carry across all courses
    res_usn_by_tok: dict[str, str] = {}
    if body.resolutions:
        resolved_stus = {
            s.student_id: s.usn.strip().upper()
            for s in db.query(Student).filter(Student.student_id.in_(list(body.resolutions.values()))).all()
        }
        for tok, sid in body.resolutions.items():
            if sid in resolved_stus:
                res_usn_by_tok[tok.strip().upper()] = resolved_stus[sid]

    periods_by_cid: dict[int, list[int]] = {}
    if body.use_scheduled_periods:
        weekday = body.date.weekday()
        cids = [c.course_id for c in active_courses]
        slots = (
            db.query(CourseOffering.course_id, TimetableSlot.period_start)
            .join(TimetableSlot, TimetableSlot.offering_id == CourseOffering.offering_id)
            .filter(CourseOffering.course_id.in_(cids), TimetableSlot.weekday == weekday)
            .all()
        )
        slot_map: dict[int, set[int]] = {}
        for cid, p_start in slots:
            slot_map.setdefault(cid, set()).add(int(p_start))
        for cid in cids:
            periods_by_cid[cid] = sorted(slot_map[cid]) if slot_map.get(cid) else [body.period]
    else:
        for c in active_courses:
            periods_by_cid[c.course_id] = [body.period]

    audit_reason = (body.reason or "Marked across all subjects").strip()[:240]
    total_inserted = 0
    total_updated = 0
    total_present = 0
    total_absent = 0
    updated_codes: list[str] = []

    for course in active_courses:
        roster = rosters_by_cid[course.course_id]
        target_items: list[AttendanceScanMatchedItem] = []

        if body.mark_all_students_absent:
            for stu in roster:
                canon_usn = stu.usn.strip().upper()
                target_items.append(
                    AttendanceScanMatchedItem(
                        student_id=stu.student_id,
                        usn=canon_usn,
                        name=stu.name,
                        token=canon_usn,
                        status="Absent",
                        source_location="All Subjects Absent",
                        reason=body.reason,
                    )
                )
        else:
            usn_to_sid = {s.usn.strip().upper(): s.student_id for s in roster}
            course_res = {
                tok: usn_to_sid[canon_u]
                for tok, canon_u in res_usn_by_tok.items()
                if canon_u in usn_to_sid
            }
            verified = verify_token_lists(
                course_id=course.course_id,
                roster=roster,
                present_tokens=present_tokens,
                absent_tokens=absent_tokens,
                resolutions=course_res,
                status_overrides=body.status_overrides,
            )
            if not verified.summary.can_commit:
                parts: list[str] = []
                if verified.unmatched:
                    parts.append("Unknown USN(s): " + ", ".join(u.token for u in verified.unmatched))
                if verified.duplicates:
                    parts.append("Duplicate USN(s): " + ", ".join(d.token for d in verified.duplicates))
                if verified.conflicts:
                    parts.append("Conflicting Present/Absent USN(s): " + ", ".join(c.token for c in verified.conflicts))
                if verified.ambiguous:
                    parts.append("Ambiguous USN(s): " + ", ".join(a.token for a in verified.ambiguous))
                raise HTTPException(400, f"{course.course_code}: " + ("; ".join(parts) or "Verification failed"))

            target_items = list(verified.present_list + verified.absent_list)
            listed_sids = {item.student_id for item in target_items}
            if body.mark_remaining_present:
                for stu in roster:
                    if stu.student_id not in listed_sids:
                        canon_usn = stu.usn.strip().upper()
                        target_items.append(
                            AttendanceScanMatchedItem(
                                student_id=stu.student_id,
                                usn=canon_usn,
                                name=stu.name,
                                token=canon_usn,
                                status=body.status_overrides.get(canon_usn, "Present"),
                                source_location="Remaining marked Present",
                                reason=None,
                            )
                        )

        if not target_items:
            continue

        updated_codes.append(course.course_code)
        for p in periods_by_cid[course.course_id]:
            ins, upd, p_recs, a_recs = _apply_attendance_upsert(
                db,
                course_id=course.course_id,
                date=body.date,
                period=p,
                target_items=target_items,
                norm_reasons={},
                audit_reason=audit_reason,
                user=user,
            )
            total_inserted += ins
            total_updated += upd
            total_present += len(p_recs)
            total_absent += len(a_recs)

    db.commit()
    return AttendanceAllSubjectsOut(
        date=body.date.isoformat(),
        period=body.period,
        courses_updated=len(updated_codes),
        course_codes=updated_codes,
        records_saved=total_present + total_absent,
        present_saved=total_present,
        absent_saved=total_absent,
        inserted=total_inserted,
        updated=total_updated,
    )
