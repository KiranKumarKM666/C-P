"""CSV/Excel ingestion with per-row validation (never fails silently)."""
import csv
import datetime as dt
import io
import secrets
import zipfile
from typing import Any

import pandas as pd  # type: ignore[import-untyped]
from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..auth import hash_password
from ..models import Attendance, AttendanceAuditLog, Course, Mark, Student, User
from ..sanitize import sanitize_csv_cell, sanitize_text
from ..schemas import campus_today


def _parse_attendance_date(raw_val: str) -> dt.date | None:
    """Parse ISO YYYY-MM-DD unambiguously first; otherwise parse DMY spreadsheets safely."""
    txt = (raw_val or "").strip()
    if not txt:
        return None
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d-%m-%Y", "%d/%m/%Y", "%d-%b-%Y", "%d %b %Y"):
        try:
            return dt.datetime.strptime(txt, fmt).date()
        except ValueError:
            continue
    d = pd.to_datetime(txt, dayfirst=True, errors="coerce")
    return None if pd.isna(d) else d.date()

STATUS_MAP = {
    "present": "Present",
    "p": "Present",
    "absent": "Absent",
    "a": "Absent",
    "late": "Late",
    "l": "Late",
    "on duty": "On Duty",
    "od": "On Duty",
    "on_duty": "On Duty",
    "excused": "Excused",
    "e": "Excused",
}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_UPLOAD_ROWS = 5000


def read_table(raw: bytes, filename: str) -> pd.DataFrame:
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "File exceeds the 10 MB upload limit")
    name = (filename or "").lower()
    try:
        if name.endswith(".csv"):
            df = pd.read_csv(io.BytesIO(raw), dtype=str)
        elif name.endswith(".xlsx"):
            df = pd.read_excel(io.BytesIO(raw), dtype=str)
        else:
            raise HTTPException(400, "Only .csv and .xlsx files are accepted")
    except HTTPException:
        raise
    except (
        ValueError,
        OSError,
        UnicodeError,
        KeyError,
        TypeError,
        EOFError,
        zipfile.BadZipFile,
        pd.errors.EmptyDataError,
        pd.errors.ParserError,
    ):
        raise HTTPException(400, "Could not read the file. Check that it is a valid CSV or Excel file.") from None
    df.columns = [str(c).strip().lower() for c in df.columns]
    df = df.dropna(how="all")
    if len(df) > MAX_UPLOAD_ROWS:
        raise HTTPException(413, f"File exceeds the {MAX_UPLOAD_ROWS}-row upload limit")
    return df


def require_columns(df: pd.DataFrame, needed: list[str]) -> None:
    missing = [c for c in needed if c not in df.columns]
    if missing:
        raise HTTPException(
            400,
            f"Missing column(s): {', '.join(missing)}. Expected: {', '.join(needed)}",
        )


def clean(v: Any) -> str:
    return "" if pd.isna(v) else sanitize_text(str(v))


def import_students(db: Session, course: Course, df: pd.DataFrame) -> dict[str, Any]:
    require_columns(df, ["usn", "name"])
    existing = {
        u.upper()
        for (u,) in db.query(Student.usn).filter(Student.course_id == course.course_id).all()
    }
    seen: set[str] = set()
    errors: list[dict[str, Any]] = []
    created = 0
    for idx, row in df.iterrows():
        n = int(idx) + 2
        usn, name = clean(row.get("usn")).upper(), clean(row.get("name"))
        email = clean(row.get("email")) or None
        if not usn or not name:
            errors.append({"row": n, "error": "USN and name are required"})
        elif usn in seen:
            errors.append({"row": n, "error": f"Duplicate USN {usn} in file"})
        elif usn in existing:
            errors.append({"row": n, "error": f"USN {usn} already exists"})
        else:
            seen.add(usn)
            stu_email = (email or f"{usn.lower()}@student.college.edu").strip().lower()
            db.add(Student(usn=usn, name=name, email=stu_email, course_id=course.course_id))
            if not db.query(User).filter(func.lower(User.email) == stu_email).first():
                temp_pw = secrets.token_urlsafe(12)
                db.add(User(
                    name=name,
                    email=stu_email,
                    password_hash=hash_password(temp_pw),
                    role="student",
                    is_active=True,
                    token_version=1,
                ))
            created += 1
    db.commit()
    return {
        "imported": created,
        "updated": 0,
        "errors": errors,
        "activation_mode": "generated_temp_password",
        "generated_password_set": True,
    }


def import_attendance(
    db: Session,
    course: Course,
    df: pd.DataFrame,
    default_period: int = 1,
    editor: User | None = None,
) -> dict[str, Any]:
    if "roll_no" in df.columns and "usn" not in df.columns:
        df = df.rename(columns={"roll_no": "usn"})
    require_columns(df, ["usn", "date", "status"])
    by_usn = {s.usn.upper(): s for s in course.students}
    existing = {
        (a.student_id, a.date, a.period): a
        for a in db.query(Attendance).filter(Attendance.course_id == course.course_id)
    }
    seen: set[tuple[str, dt.date, int]] = set()
    errors: list[dict[str, Any]] = []
    inserted, updated = 0, 0
    dates_seen: set[str] = set()
    today = campus_today()
    for idx, row in df.iterrows():
        n = int(idx) + 2
        usn = clean(row.get("usn")).upper()
        status = STATUS_MAP.get(clean(row.get("status")).lower())
        reason = clean(row.get("reason")) or None
        raw_period = clean(row.get("period")) or str(default_period)
        try:
            period = int(raw_period)
            if period < 1 or period > 10:
                raise ValueError
        except ValueError:
            errors.append({"row": n, "error": f"Invalid period '{raw_period}' (1-10)"})
            continue
        parsed_date = _parse_attendance_date(clean(row.get("date")))
        if usn not in by_usn:
            errors.append({"row": n, "error": f"USN '{usn}' is not in this course"})
        elif parsed_date is None:
            errors.append({"row": n, "error": "Invalid date"})
        elif parsed_date > today:
            errors.append({"row": n, "error": "Date cannot be in the future"})
        elif status is None:
            errors.append({"row": n, "error": "Status must be Present, Absent, Late, On Duty, or Excused"})
        elif (usn, parsed_date, period) in seen:
            errors.append({"row": n, "error": f"Duplicate entry for {usn} on {parsed_date} period {period}"})
        else:
            seen.add((usn, parsed_date, period))
            dates_seen.add(parsed_date.isoformat())
            sid = by_usn[usn].student_id
            rec = existing.get((sid, parsed_date, period))
            if rec:
                if rec.is_locked:
                    errors.append({"row": n, "error": f"{usn} on {parsed_date} P{period} is locked"})
                    continue
                old_status = rec.status
                rec.status = status
                rec.reason = reason
                if editor and old_status != status:
                    db.add(AttendanceAuditLog(
                        attendance_id=rec.attendance_id,
                        student_id=sid,
                        course_id=course.course_id,
                        old_status=old_status,
                        new_status=status,
                        reason=reason or "CSV/XLSX attendance upload",
                        editor_id=editor.user_id,
                        editor_name=editor.name,
                    ))
                updated += 1
            else:
                rec = Attendance(
                    student_id=sid,
                    course_id=course.course_id,
                    date=parsed_date,
                    period=period,
                    status=status,
                    reason=reason,
                )
                db.add(rec)
                existing[(sid, parsed_date, period)] = rec
                inserted += 1
    db.commit()
    return {"imported": inserted, "updated": updated, "errors": errors, "dates": sorted(dates_seen)}


def preview_attendance(db: Session, course: Course, df: pd.DataFrame, default_period: int = 1) -> dict[str, Any]:
    if "roll_no" in df.columns and "usn" not in df.columns:
        df = df.rename(columns={"roll_no": "usn"})
    require_columns(df, ["usn", "date", "status"])
    by_usn = {s.usn.upper(): s for s in course.students}
    seen: set[tuple[str, dt.date, int]] = set()
    errors: list[dict[str, Any]] = []
    valid_records: list[dict[str, Any]] = []
    duplicate_count = 0
    today = campus_today()
    for idx, row in df.iterrows():
        n = int(idx) + 2
        usn = clean(row.get("usn")).upper()
        status = STATUS_MAP.get(clean(row.get("status")).lower())
        reason = clean(row.get("reason")) or None
        raw_period = clean(row.get("period")) or str(default_period)
        try:
            period = int(raw_period)
            if period < 1 or period > 10:
                raise ValueError
        except ValueError:
            errors.append({"row": n, "usn": usn, "error": f"Invalid period '{raw_period}' (1-10)"})
            continue
        parsed_date = _parse_attendance_date(clean(row.get("date")))
        if usn not in by_usn:
            errors.append({"row": n, "usn": usn, "error": f"Roll/USN '{usn}' is not in this course"})
        elif parsed_date is None:
            errors.append({"row": n, "usn": usn, "error": "Invalid date"})
        elif parsed_date > today:
            errors.append({"row": n, "usn": usn, "error": "Date cannot be in the future"})
        elif status is None:
            errors.append({"row": n, "usn": usn, "error": "Status must be Present, Absent, Late, On Duty, or Excused"})
        elif (usn, parsed_date, period) in seen:
            duplicate_count += 1
            errors.append({"row": n, "usn": usn, "error": f"Duplicate entry for {usn} on {parsed_date} period {period}"})
        else:
            seen.add((usn, parsed_date, period))
            valid_records.append({
                "student_id": by_usn[usn].student_id,
                "usn": usn,
                "name": by_usn[usn].name,
                "date": parsed_date.isoformat(),
                "period": period,
                "status": status,
                "reason": reason,
            })
    return {
        "total_rows": len(df),
        "valid_rows": len(valid_records),
        "rejected_rows": len(errors),
        "duplicate_rows": duplicate_count,
        "sample": valid_records[:10],
        "valid_records": valid_records,
        "errors": errors,
    }


def preview_marks(db: Session, course: Course, df: pd.DataFrame) -> dict[str, Any]:
    if "roll_no" in df.columns and "usn" not in df.columns:
        df = df.rename(columns={"roll_no": "usn"})
    if "assessment_type" in df.columns and "assessment" not in df.columns:
        df = df.rename(columns={"assessment_type": "assessment"})
    if "marks_obtained" in df.columns and "marks" not in df.columns:
        df = df.rename(columns={"marks_obtained": "marks"})
    require_columns(df, ["usn", "assessment", "max_marks", "marks"])
    by_usn = {s.usn.upper(): s for s in course.students}
    seen: set[tuple[str, str]] = set()
    errors: list[dict[str, Any]] = []
    valid_records: list[dict[str, Any]] = []
    duplicate_count = 0
    for idx, row in df.iterrows():
        n = int(idx) + 2
        usn = clean(row.get("usn")).upper()
        assessment = clean(row.get("assessment"))
        raw_max = clean(row.get("max_marks"))
        raw_marks = clean(row.get("marks"))
        if usn not in by_usn:
            errors.append({"row": n, "usn": usn, "error": f"Roll/USN '{usn}' is not in this course"})
            continue
        if not assessment:
            errors.append({"row": n, "usn": usn, "error": "Assessment type/name is required"})
            continue
        try:
            max_m = float(raw_max)
            if max_m <= 0:
                raise ValueError
        except (ValueError, TypeError):
            errors.append({"row": n, "usn": usn, "error": f"Invalid max_marks '{raw_max}' (must be > 0)"})
            continue
        is_absent = False
        obtained = None
        if raw_marks.upper() in ("AB", "ABSENT", "A"):
            is_absent = True
        else:
            try:
                obtained = float(raw_marks)
                if obtained < 0 or obtained > max_m:
                    errors.append({"row": n, "usn": usn, "error": f"Marks {obtained} must be between 0 and {max_m}"})
                    continue
            except (ValueError, TypeError):
                errors.append({"row": n, "usn": usn, "error": f"Invalid marks '{raw_marks}' (must be numeric or AB)"})
                continue
        if (usn, assessment) in seen:
            duplicate_count += 1
            errors.append({"row": n, "usn": usn, "error": f"Duplicate entry for {usn} in {assessment}"})
            continue
        seen.add((usn, assessment))
        valid_records.append({
            "student_id": by_usn[usn].student_id,
            "usn": usn,
            "name": by_usn[usn].name,
            "assessment": assessment,
            "max_marks": max_m,
            "marks_obtained": obtained,
            "is_absent": is_absent,
        })
    return {
        "total_rows": len(df),
        "valid_rows": len(valid_records),
        "rejected_rows": len(errors),
        "duplicate_rows": duplicate_count,
        "sample": valid_records[:10],
        "valid_records": valid_records,
        "errors": errors,
    }


def errors_to_csv(errors: list[dict[str, Any]]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["row", "usn", "error"])
    for e in errors:
        writer.writerow([
            sanitize_csv_cell(e.get("row", "")),
            sanitize_csv_cell(e.get("usn", "")),
            sanitize_csv_cell(e.get("error", "")),
        ])
    return buf.getvalue().encode("utf-8")


def import_marks(db: Session, course: Course, df: pd.DataFrame) -> dict[str, Any]:
    require_columns(df, ["usn", "assessment", "max_marks", "marks"])
    by_usn = {s.usn.upper(): s for s in course.students}
    existing = {
        (m.student_id, m.assessment_name): m
        for m in db.query(Mark).filter(Mark.course_id == course.course_id)
    }
    seen: set[tuple[str, str]] = set()
    errors: list[dict[str, Any]] = []
    inserted, updated = 0, 0
    dates_seen: set[str] = set()
    for idx, row in df.iterrows():
        n = int(idx) + 2
        usn = clean(row.get("usn")).upper()
        assessment = clean(row.get("assessment"))
        raw_max = clean(row.get("max_marks"))
        raw_marks = clean(row.get("marks"))

        if usn not in by_usn:
            errors.append({"row": n, "error": f"USN '{usn}' is not in this course"})
            continue
        if not assessment:
            errors.append({"row": n, "error": "Assessment name is required"})
            continue

        try:
            max_m = float(raw_max)
            if max_m <= 0:
                raise ValueError
        except (ValueError, TypeError):
            errors.append({"row": n, "error": f"Invalid max_marks '{raw_max}' (must be > 0)"})
            continue

        is_absent = False
        obtained = None
        if raw_marks.upper() in ("AB", "ABSENT", "A"):
            is_absent = True
        else:
            try:
                obtained = float(raw_marks)
                if obtained < 0 or obtained > max_m:
                    errors.append({"row": n, "error": f"Marks {obtained} must be between 0 and {max_m}"})
                    continue
            except (ValueError, TypeError):
                errors.append({"row": n, "error": f"Invalid marks value '{raw_marks}' (must be a number or AB)"})
                continue

        if (usn, assessment) in seen:
            errors.append({"row": n, "error": f"Duplicate entry for {usn} in {assessment}"})
            continue

        seen.add((usn, assessment))
        sid = by_usn[usn].student_id
        rec = existing.get((sid, assessment))
        if rec:
            rec.max_marks = max_m
            rec.marks_obtained = obtained
            rec.is_absent = is_absent
            updated += 1
        else:
            db.add(Mark(
                student_id=sid,
                course_id=course.course_id,
                assessment_name=assessment,
                max_marks=max_m,
                marks_obtained=obtained,
                is_absent=is_absent,
            ))
            inserted += 1

    db.commit()
    return {"imported": inserted, "updated": updated, "errors": errors, "dates": sorted(dates_seen)}
