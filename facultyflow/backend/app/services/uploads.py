"""CSV/Excel ingestion with per-row validation (never fails silently)."""
import datetime as dt
import io

import pandas as pd
from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..auth import hash_password
from ..models import Attendance, Course, Mark, Student, User

STATUS_MAP = {
    "present": "Present", "p": "Present",
    "absent": "Absent", "a": "Absent",
    "late": "Late", "l": "Late",
    "on duty": "On Duty", "od": "On Duty", "on_duty": "On Duty",
    "excused": "Excused", "e": "Excused",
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
    except Exception:
        raise HTTPException(400, "Could not read the file. Check that it is a valid CSV or Excel file.")
    df.columns = [str(c).strip().lower() for c in df.columns]
    df = df.dropna(how="all")
    if len(df) > MAX_UPLOAD_ROWS:
        raise HTTPException(413, f"File exceeds the {MAX_UPLOAD_ROWS}-row upload limit")
    return df


def require_columns(df: pd.DataFrame, needed):
    missing = [c for c in needed if c not in df.columns]
    if missing:
        raise HTTPException(400, f"Missing column(s): {', '.join(missing)}. "
                                 f"Expected: {', '.join(needed)}")


def clean(v) -> str:
    return "" if pd.isna(v) else str(v).strip()


def import_students(db: Session, course: Course, df: pd.DataFrame):
    require_columns(df, ["usn", "name"])
    existing = {u.upper() for (u,) in db.query(Student.usn).filter(
        Student.course_id == course.course_id
    ).all()}
    seen, errors, created = set(), [], 0
    for idx, row in df.iterrows():
        n = idx + 2  # spreadsheet row number (header is row 1)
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
            if not db.query(User).filter(User.email == stu_email).first():
                db.add(User(name=name, email=stu_email, password_hash=hash_password("student123"), role="student"))
            created += 1
    db.commit()
    return {"imported": created, "updated": 0, "errors": errors}


def import_attendance(db: Session, course: Course, df: pd.DataFrame):
    require_columns(df, ["usn", "date", "status"])
    by_usn = {s.usn.upper(): s for s in course.students}
    existing = {(a.student_id, a.date): a for a in
                db.query(Attendance).filter(Attendance.course_id == course.course_id)}
    seen, errors, inserted, updated = set(), [], 0, 0
    dates_seen = set()
    today = dt.date.today()
    for idx, row in df.iterrows():
        n = idx + 2
        usn = clean(row.get("usn")).upper()
        status = STATUS_MAP.get(clean(row.get("status")).lower())
        reason = clean(row.get("reason")) or None
        d = pd.to_datetime(clean(row.get("date")), dayfirst=True, errors="coerce")
        if usn not in by_usn:
            errors.append({"row": n, "error": f"USN '{usn}' is not in this course"})
        elif pd.isna(d):
            errors.append({"row": n, "error": "Invalid date"})
        elif d.date() > today:
            errors.append({"row": n, "error": "Date cannot be in the future"})
        elif status is None:
            errors.append({"row": n, "error": "Status must be Present or Absent"})
        elif (usn, d.date()) in seen:
            errors.append({"row": n, "error": f"Duplicate entry for {usn} on {d.date()}"})
        else:
            seen.add((usn, d.date()))
            dates_seen.add(d.date().isoformat())
            sid = by_usn[usn].student_id
            rec = existing.get((sid, d.date()))
            if rec:
                rec.status = status
                rec.reason = reason if status == "Absent" else None
                updated += 1
            else:
                db.add(Attendance(student_id=sid, course_id=course.course_id,
                                  date=d.date(), status=status,
                                  reason=reason if status == "Absent" else None))
                inserted += 1
    db.commit()
    return {"imported": inserted, "updated": updated, "errors": errors, "dates": sorted(dates_seen)}


def preview_attendance(db: Session, course: Course, df: pd.DataFrame):
    if "roll_no" in df.columns and "usn" not in df.columns:
        df = df.rename(columns={"roll_no": "usn"})
    require_columns(df, ["usn", "date", "status"])
    by_usn = {s.usn.upper(): s for s in course.students}
    seen, errors, valid_records = set(), [], []
    duplicate_count = 0
    today = dt.date.today()
    for idx, row in df.iterrows():
        n = idx + 2
        usn = clean(row.get("usn")).upper()
        status = STATUS_MAP.get(clean(row.get("status")).lower())
        reason = clean(row.get("reason")) or None
        raw_period = clean(row.get("period")) or "1"
        try:
            period = int(raw_period)
            if period < 1 or period > 10:
                raise ValueError
        except ValueError:
            errors.append({"row": n, "usn": usn, "error": f"Invalid period '{raw_period}' (1-10)"})
            continue
        d = pd.to_datetime(clean(row.get("date")), dayfirst=True, errors="coerce")
        if usn not in by_usn:
            errors.append({"row": n, "usn": usn, "error": f"Roll/USN '{usn}' is not in this course"})
        elif pd.isna(d):
            errors.append({"row": n, "usn": usn, "error": "Invalid date"})
        elif d.date() > today:
            errors.append({"row": n, "usn": usn, "error": "Date cannot be in the future"})
        elif status is None:
            errors.append({"row": n, "usn": usn, "error": "Status must be Present, Absent, Late, On Duty, or Excused"})
        elif (usn, d.date(), period) in seen:
            duplicate_count += 1
            errors.append({"row": n, "usn": usn, "error": f"Duplicate entry for {usn} on {d.date()} period {period}"})
        else:
            seen.add((usn, d.date(), period))
            valid_records.append({
                "student_id": by_usn[usn].student_id,
                "usn": usn,
                "name": by_usn[usn].name,
                "date": d.date().isoformat(),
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


def preview_marks(db: Session, course: Course, df: pd.DataFrame):
    if "roll_no" in df.columns and "usn" not in df.columns:
        df = df.rename(columns={"roll_no": "usn"})
    if "assessment_type" in df.columns and "assessment" not in df.columns:
        df = df.rename(columns={"assessment_type": "assessment"})
    if "marks_obtained" in df.columns and "marks" not in df.columns:
        df = df.rename(columns={"marks_obtained": "marks"})
    require_columns(df, ["usn", "assessment", "max_marks", "marks"])
    by_usn = {s.usn.upper(): s for s in course.students}
    seen, errors, valid_records = set(), [], []
    duplicate_count = 0
    for idx, row in df.iterrows():
        n = idx + 2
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


def errors_to_csv(errors: list[dict]) -> bytes:
    buf = io.StringIO()
    buf.write("row,usn,error\n")
    for e in errors:
        r = e.get("row", "")
        u = str(e.get("usn", "")).replace('"', '""')
        msg = str(e.get("error", "")).replace('"', '""')
        buf.write(f'{r},"{u}","{msg}"\n')
    return buf.getvalue().encode("utf-8")


def import_marks(db: Session, course: Course, df: pd.DataFrame):
    require_columns(df, ["usn", "assessment", "max_marks", "marks"])
    by_usn = {s.usn.upper(): s for s in course.students}
    existing = {(m.student_id, m.assessment_name): m for m in
                db.query(Mark).filter(Mark.course_id == course.course_id)}
    seen, errors, inserted, updated = set(), [], 0, 0
    dates_seen = set()
    for idx, row in df.iterrows():
        n = idx + 2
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
            db.add(Mark(student_id=sid, course_id=course.course_id,
                        assessment_name=assessment, max_marks=max_m,
                        marks_obtained=obtained, is_absent=is_absent))
            inserted += 1

    db.commit()
    return {"imported": inserted, "updated": updated, "errors": errors, "dates": sorted(dates_seen)}


def preview_attendance(db: Session, course: Course, df: pd.DataFrame):
    if "roll_no" in df.columns and "usn" not in df.columns:
        df = df.rename(columns={"roll_no": "usn"})
    require_columns(df, ["usn", "date", "status"])
    by_usn = {s.usn.upper(): s for s in course.students}
    seen, errors, valid_records = set(), [], []
    duplicate_count = 0
    today = dt.date.today()
    for idx, row in df.iterrows():
        n = idx + 2
        usn = clean(row.get("usn")).upper()
        status = STATUS_MAP.get(clean(row.get("status")).lower())
        reason = clean(row.get("reason")) or None
        raw_period = clean(row.get("period")) or "1"
        try:
            period = int(raw_period)
            if period < 1 or period > 10:
                raise ValueError
        except ValueError:
            errors.append({"row": n, "usn": usn, "error": f"Invalid period '{raw_period}' (1-10)"})
            continue
        d = pd.to_datetime(clean(row.get("date")), dayfirst=True, errors="coerce")
        if usn not in by_usn:
            errors.append({"row": n, "usn": usn, "error": f"Roll/USN '{usn}' is not in this course"})
        elif pd.isna(d):
            errors.append({"row": n, "usn": usn, "error": "Invalid date"})
        elif d.date() > today:
            errors.append({"row": n, "usn": usn, "error": "Date cannot be in the future"})
        elif status is None:
            errors.append({"row": n, "usn": usn, "error": "Status must be Present, Absent, Late, On Duty, or Excused"})
        elif (usn, d.date(), period) in seen:
            duplicate_count += 1
            errors.append({"row": n, "usn": usn, "error": f"Duplicate entry for {usn} on {d.date()} period {period}"})
        else:
            seen.add((usn, d.date(), period))
            valid_records.append({
                "student_id": by_usn[usn].student_id,
                "usn": usn,
                "name": by_usn[usn].name,
                "date": d.date().isoformat(),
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


def preview_marks(db: Session, course: Course, df: pd.DataFrame):
    if "roll_no" in df.columns and "usn" not in df.columns:
        df = df.rename(columns={"roll_no": "usn"})
    if "assessment_type" in df.columns and "assessment" not in df.columns:
        df = df.rename(columns={"assessment_type": "assessment"})
    if "marks_obtained" in df.columns and "marks" not in df.columns:
        df = df.rename(columns={"marks_obtained": "marks"})
    require_columns(df, ["usn", "assessment", "max_marks", "marks"])
    by_usn = {s.usn.upper(): s for s in course.students}
    seen, errors, valid_records = set(), [], []
    duplicate_count = 0
    for idx, row in df.iterrows():
        n = idx + 2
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


def errors_to_csv(errors: list[dict]) -> bytes:
    buf = io.StringIO()
    buf.write("row,usn,error\n")
    for e in errors:
        r = e.get("row", "")
        u = str(e.get("usn", "")).replace('"', '""')
        msg = str(e.get("error", "")).replace('"', '""')
        buf.write(f'{r},"{u}","{msg}"\n')
    return buf.getvalue().encode("utf-8")

