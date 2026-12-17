import hashlib
import secrets
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import get_current_user, hash_password, require_role
from ..database import get_db
from ..models import (
    AccountInvitation, AuditEvent, Course, CourseOffering, EnrollmentRequest,
    PolicySetting, Student, User,
)

router = APIRouter(tags=["phase1-academic"])
STAFF = ("faculty", "admin")


def write_audit(db: Session, user: User, action: str, entity_type: str, entity_id, old_val=None, new_val=None, reason: str = None):
    db.add(AuditEvent(
        actor_id=user.user_id, actor_role=user.role, action=action,
        entity_type=entity_type, entity_id=str(entity_id),
        old_value=str(old_val) if old_val is not None else None,
        new_value=str(new_val) if new_val is not None else None,
        reason=reason,
    ))


class OfferingIn(BaseModel):
    course_id: int
    department: str = "CSE"
    term: str = "2026-Odd"
    section: str = "A"
    faculty_id: Optional[int] = None
    lab_attendance_rule: str = "single_session"


class EnrollmentReqIn(BaseModel):
    usn: str = Field(min_length=1)
    name: str = Field(min_length=1)
    email: str = Field(min_length=3)


class DecisionIn(BaseModel):
    decision: str  # "approve" | "reject"
    note: Optional[str] = None


class AcceptInviteIn(BaseModel):
    token: str = Field(min_length=8)
    password: str = Field(min_length=6)


class PolicyIn(BaseModel):
    department: str = "CSE"
    version: str = "v1.1"
    source_doc: str = "Department Academic Ordinance"
    effective_date: date
    min_attendance_pct: float = Field(default=75.0, ge=0, le=100)
    cie_cutoff_pct: float = Field(default=40.0, ge=0, le=100)
    late_weight: float = Field(default=1.0, ge=0, le=1)
    on_duty_counts: bool = True
    excused_in_denominator: bool = False
    same_day_lock_hour: int = Field(default=23, ge=0, le=23)


@router.get("/course-offerings")
def list_offerings(db: Session = Depends(get_db), user: User = Depends(require_role(*STAFF))):
    cq = db.query(Course)
    if user.role == "faculty":
        cq = cq.filter(Course.faculty_id == user.user_id)
    created_any = False
    for c in cq.all():
        if not db.query(CourseOffering).filter(CourseOffering.course_id == c.course_id).first():
            db.add(CourseOffering(
                course_id=c.course_id,
                department="CSE",
                term="2026-Odd",
                section="A",
                faculty_id=c.faculty_id,
                policy_version="v1.0",
                lab_attendance_rule="single_session",
            ))
            created_any = True
    if created_any:
        db.commit()

    q = db.query(CourseOffering, Course).join(Course, Course.course_id == CourseOffering.course_id)
    if user.role == "faculty":
        q = q.filter(CourseOffering.faculty_id == user.user_id)
    rows = q.all()
    return [{
        "offering_id": o.offering_id, "course_id": o.course_id,
        "course_code": c.course_code, "course_name": c.course_name,
        "department": o.department, "term": o.term, "section": o.section,
        "faculty_id": o.faculty_id, "policy_version": o.policy_version,
        "lab_attendance_rule": o.lab_attendance_rule,
    } for o, c in rows]


@router.post("/course-offerings", status_code=201)
def create_offering(body: OfferingIn, db: Session = Depends(get_db), user: User = Depends(require_role("admin"))):
    course = db.get(Course, body.course_id)
    if not course:
        raise HTTPException(404, "Course not found")
    fid = body.faculty_id or course.faculty_id
    dup = db.query(CourseOffering).filter(
        CourseOffering.course_id == body.course_id,
        CourseOffering.term == body.term,
        CourseOffering.section == body.section,
    ).first()
    if dup:
        raise HTTPException(409, "Offering already exists for this course, term, and section")
    off = CourseOffering(
        course_id=body.course_id, department=body.department, term=body.term,
        section=body.section, faculty_id=fid, lab_attendance_rule=body.lab_attendance_rule,
    )
    db.add(off)
    db.flush()
    write_audit(db, user, "create_offering", "course_offering", off.offering_id, new_val=f"{course.course_code}-{body.section}")
    db.commit()
    return {"offering_id": off.offering_id, "course_id": off.course_id, "section": off.section, "term": off.term}


@router.post("/course-offerings/{offering_id}/enrollment-requests", status_code=201)
def request_enrollment(offering_id: int, body: EnrollmentReqIn, db: Session = Depends(get_db), user: User = Depends(require_role(*STAFF))):
    off = db.get(CourseOffering, offering_id)
    if not off:
        raise HTTPException(404, "Course offering not found")
    if user.role == "faculty" and off.faculty_id != user.user_id:
        raise HTTPException(403, "Access denied")
    usn = body.usn.strip().upper()
    email = body.email.strip().lower()
    dup = db.query(EnrollmentRequest).filter(
        EnrollmentRequest.offering_id == offering_id,
        EnrollmentRequest.usn == usn,
        EnrollmentRequest.status == "Pending",
    ).first()
    if dup:
        raise HTTPException(409, f"Pending enrollment request already exists for {usn}")
    req = EnrollmentRequest(
        offering_id=offering_id, usn=usn, name=body.name.strip(),
        email=email, requested_by_id=user.user_id,
    )
    db.add(req)
    db.flush()
    existing_user = db.query(User).filter(User.email == email).first()
    write_audit(db, user, "request_enrollment", "enrollment_request", req.request_id, new_val=usn)
    db.commit()
    return {
        "request_id": req.request_id, "status": req.status,
        "account_invitation_needed": existing_user is None,
    }


@router.post("/enrollment-requests/{request_id}/decision")
def decide_enrollment(request_id: int, body: DecisionIn, db: Session = Depends(get_db), user: User = Depends(require_role("admin"))):
    req = db.get(EnrollmentRequest, request_id)
    if not req:
        raise HTTPException(404, "Enrollment request not found")
    if req.status != "Pending":
        raise HTTPException(400, "Enrollment request already processed")
    off = db.get(CourseOffering, req.offering_id)
    if body.decision not in ("approve", "reject"):
        raise HTTPException(400, "Decision must be approve or reject")

    req.reviewed_by_id = user.user_id
    req.review_note = body.note
    req.reviewed_at = datetime.now(timezone.utc)

    activation_token = None
    if body.decision == "approve":
        req.status = "Approved"
        # Enroll into linked course atomically if not already enrolled
        existing_stu = db.query(Student).filter(Student.course_id == off.course_id, Student.usn == req.usn).first()
        if not existing_stu:
            db.add(Student(usn=req.usn, name=req.name, email=req.email, course_id=off.course_id))
        # Skip account creation if user exists; otherwise create single-use invitation
        existing_user = db.query(User).filter(User.email == req.email).first()
        if not existing_user:
            raw_tok = secrets.token_urlsafe(24)
            tok_hash = hashlib.sha256(raw_tok.encode()).hexdigest()
            inv = AccountInvitation(
                email=req.email, name=req.name, role="student", usn=req.usn,
                token_hash=tok_hash, expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
                created_by=user.user_id,
            )
            db.add(inv)
            activation_token = raw_tok
    else:
        req.status = "Rejected"

    write_audit(db, user, f"enrollment_{req.status.lower()}", "enrollment_request", req.request_id, new_val=req.status, reason=body.note)
    db.commit()
    return {
        "request_id": req.request_id, "status": req.status,
        "activation_token": activation_token,
    }


@router.post("/invitations/accept")
def accept_invitation(body: AcceptInviteIn, db: Session = Depends(get_db)):
    tok_hash = hashlib.sha256(body.token.strip().encode()).hexdigest()
    inv = db.query(AccountInvitation).filter(AccountInvitation.token_hash == tok_hash).first()
    if not inv:
        raise HTTPException(404, "Invalid activation token")
    if inv.used_at is not None:
        raise HTTPException(400, "Activation token has already been used")
    exp = inv.expires_at if inv.expires_at.tzinfo else inv.expires_at.replace(tzinfo=timezone.utc)
    if exp < datetime.now(timezone.utc):
        raise HTTPException(400, "Activation token expired")

    user = db.query(User).filter(User.email == inv.email).first()
    if not user:
        user = User(name=inv.name, email=inv.email, role=inv.role, password_hash=hash_password(body.password))
        db.add(user)
        db.flush()
    else:
        user.password_hash = hash_password(body.password)
    inv.used_at = datetime.now(timezone.utc)
    write_audit(db, user, "accept_invitation", "user", user.user_id, new_val=inv.email)
    db.commit()
    return {"activated": True, "email": user.email, "role": user.role}


@router.get("/policies")
def list_policies(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    rows = db.query(PolicySetting).order_by(PolicySetting.effective_date.desc(), PolicySetting.policy_id.desc()).all()
    return [{
        "policy_id": p.policy_id, "department": p.department, "version": p.version,
        "source_doc": p.source_doc, "effective_date": p.effective_date.isoformat(),
        "min_attendance_pct": p.min_attendance_pct, "cie_cutoff_pct": p.cie_cutoff_pct,
        "late_weight": p.late_weight, "on_duty_counts": p.on_duty_counts,
        "excused_in_denominator": p.excused_in_denominator,
        "same_day_lock_hour": p.same_day_lock_hour, "status": p.status,
    } for p in rows]


@router.post("/policies", status_code=201)
def create_policy(body: PolicyIn, db: Session = Depends(get_db), user: User = Depends(require_role("admin"))):
    pol = PolicySetting(
        department=body.department, version=body.version, source_doc=body.source_doc,
        effective_date=body.effective_date, min_attendance_pct=body.min_attendance_pct,
        cie_cutoff_pct=body.cie_cutoff_pct, late_weight=body.late_weight,
        on_duty_counts=body.on_duty_counts, excused_in_denominator=body.excused_in_denominator,
        same_day_lock_hour=body.same_day_lock_hour, status="Effective",
    )
    db.add(pol)
    db.flush()
    write_audit(db, user, "create_policy", "policy_setting", pol.policy_id, new_val=body.version)
    db.commit()
    return {"policy_id": pol.policy_id, "version": pol.version, "status": pol.status}
