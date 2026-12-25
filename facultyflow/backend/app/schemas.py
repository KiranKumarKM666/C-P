import datetime as dt
import os
import re
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from .sanitize import sanitize_text, validate_password_strength

_EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
_USN_RE = re.compile(r"^[A-Z0-9]{2,30}$")


def _clean_email(v: str) -> str:
    cleaned = sanitize_text(v, max_len=120).lower()
    if not _EMAIL_RE.fullmatch(cleaned):
        raise ValueError("Enter a valid email address")
    return cleaned


def _clean_required_text(v: str, *, field_label: str, min_len: int = 1, max_len: int = 240) -> str:
    cleaned = sanitize_text(v, max_len=max_len)
    if len(cleaned) < min_len:
        raise ValueError(f"{field_label} must be at least {min_len} character(s)")
    return cleaned


def campus_today() -> dt.date:
    """Return the current date permitting local campus timezone (default IST) ahead of UTC."""
    tz_name = os.getenv("APP_TIMEZONE", "Asia/Kolkata")
    tz: dt.tzinfo
    try:
        tz = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        tz = dt.timezone(dt.timedelta(hours=5, minutes=30))
    return max(dt.date.today(), dt.datetime.now(tz).date())


class LoginIn(BaseModel):
    email: str
    password: str


class UserCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: str
    password: str = Field(min_length=8, max_length=72)
    role: Literal["faculty", "admin", "hod", "principal", "student"]

    @field_validator("name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        return _clean_required_text(v, field_label="Name", min_len=1, max_len=100)

    @field_validator("email")
    @classmethod
    def valid_email(cls, v: str) -> str:
        return _clean_email(v)

    @model_validator(mode="after")
    def check_password_strength(self) -> "UserCreate":
        validate_password_strength(self.password, self.email)
        return self


class StudentRegisterIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=100)
    usn: str = Field(min_length=2, max_length=30)
    email: str
    password: str = Field(min_length=8, max_length=72)
    course_id: int | None = None

    @field_validator("name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        return _clean_required_text(v, field_label="Name", min_len=2, max_len=100)

    @field_validator("usn")
    @classmethod
    def clean_usn(cls, v: str) -> str:
        cleaned = sanitize_text(v, max_len=30).upper()
        if not _USN_RE.fullmatch(cleaned):
            raise ValueError("Enter a valid alphanumeric USN")
        return cleaned

    @field_validator("email")
    @classmethod
    def valid_email(cls, v: str) -> str:
        return _clean_email(v)

    @model_validator(mode="after")
    def check_password_strength(self) -> "StudentRegisterIn":
        validate_password_strength(self.password, self.email)
        return self


class ProfileUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=100)
    email: str | None = None
    current_password: str | None = None
    new_password: str | None = Field(default=None, max_length=72)
    password: str | None = Field(default=None, max_length=72)

    @field_validator("name")
    @classmethod
    def clean_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _clean_required_text(v, field_label="Name", min_len=1, max_len=100)

    @field_validator("email")
    @classmethod
    def valid_email(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _clean_email(v)

    @model_validator(mode="after")
    def check_passwords(self) -> "ProfileUpdateIn":
        if self.new_password and self.password and self.new_password != self.password:
            raise ValueError("Conflicting new_password and password values")
        eff = self.new_password if (self.new_password is not None and self.new_password != "") else (
            self.password if (self.password is not None and self.password != "") else None
        )
        if eff is not None:
            validate_password_strength(eff, self.email)
        return self


class CourseCreate(BaseModel):
    course_name: str = Field(min_length=1, max_length=150)
    course_code: str = Field(min_length=1, max_length=30)
    semester: int = Field(ge=1, le=12)
    faculty_id: int

    @field_validator("course_name")
    @classmethod
    def clean_course_name(cls, v: str) -> str:
        return _clean_required_text(v, field_label="Course name", min_len=1, max_len=150)

    @field_validator("course_code")
    @classmethod
    def clean_course_code(cls, v: str) -> str:
        return _clean_required_text(v, field_label="Course code", min_len=1, max_len=30).upper()


class StudentCreate(BaseModel):
    usn: str = Field(min_length=1, max_length=30)
    name: str = Field(min_length=1, max_length=100)
    email: str | None = None
    sync_all_subjects: bool = False

    @field_validator("usn")
    @classmethod
    def clean_usn(cls, v: str) -> str:
        cleaned = sanitize_text(v, max_len=30).upper()
        if not _USN_RE.fullmatch(cleaned):
            raise ValueError("Enter a valid alphanumeric USN")
        return cleaned

    @field_validator("name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        return _clean_required_text(v, field_label="Name", min_len=1, max_len=100)

    @field_validator("email")
    @classmethod
    def valid_email(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        return _clean_email(v)


class AttendanceRecord(BaseModel):
    student_id: int
    status: Literal["Present", "Absent", "Late", "On Duty", "Excused"]
    reason: str | None = None

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = sanitize_text(v, max_len=240)
        return cleaned or None


class AttendanceIn(BaseModel):
    course_id: int
    date: dt.date
    period: int = Field(default=1, ge=1, le=10)
    records: list[AttendanceRecord] = Field(min_length=1)

    @field_validator("date")
    @classmethod
    def not_future(cls, v: dt.date) -> dt.date:
        if v > campus_today():
            raise ValueError("Date cannot be in the future")
        return v


class BulkAttendanceItemIn(BaseModel):
    student_id: int
    date: dt.date
    period: int = Field(default=1, ge=1, le=10)
    status: Literal["Present", "Absent", "Late", "On Duty", "Excused"]
    reason: str | None = None

    @field_validator("date")
    @classmethod
    def not_future(cls, v: dt.date) -> dt.date:
        if v > campus_today():
            raise ValueError("Date cannot be in the future")
        return v

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = sanitize_text(v, max_len=240)
        return cleaned or None


class MarkRecord(BaseModel):
    student_id: int
    marks_obtained: float | None = None
    is_absent: bool = False
    # Legacy field alias
    absent: bool | None = None
    # Per-record assessment (React frontend sends these per-row)
    assessment_name: str | None = None
    max_marks: float | None = None

    @field_validator("assessment_name")
    @classmethod
    def clean_assessment_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = sanitize_text(v, max_len=80)
        return cleaned or None

    @property
    def eff_absent(self) -> bool:
        return self.is_absent or bool(self.absent)


class MarksIn(BaseModel):
    course_id: int
    assessment_name: str | None = None  # top-level (old format)
    max_marks: float | None = None      # top-level (old format)
    records: list[MarkRecord] = Field(min_length=1)

    @field_validator("assessment_name")
    @classmethod
    def clean_assessment_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = sanitize_text(v, max_len=80)
        return cleaned or None

    @model_validator(mode="after")
    def check_marks(self) -> "MarksIn":
        for r in self.records:
            eff_max = r.max_marks or self.max_marks or 0
            if eff_max <= 0:
                raise ValueError("max_marks must be > 0")
            if r.eff_absent:
                continue
            if r.marks_obtained is None:
                raise ValueError("Enter marks or tick AB for every student")
            if r.marks_obtained < 0:
                raise ValueError("Marks cannot be negative")
            if r.marks_obtained > eff_max:
                raise ValueError(f"Marks cannot exceed {eff_max:g}")
        return self


class BulkMarkItemIn(BaseModel):
    student_id: int
    assessment: str = Field(min_length=1, max_length=80)
    max_marks: float = Field(gt=0)
    marks_obtained: float | None = None
    is_absent: bool = False

    @field_validator("assessment")
    @classmethod
    def clean_assessment(cls, v: str) -> str:
        return _clean_required_text(v, field_label="Assessment", min_len=1, max_len=80)

    @model_validator(mode="after")
    def check_score(self) -> "BulkMarkItemIn":
        if self.is_absent:
            return self
        if self.marks_obtained is None:
            raise ValueError("Enter marks_obtained or mark is_absent=true")
        if self.marks_obtained < 0 or self.marks_obtained > self.max_marks:
            raise ValueError(f"Marks must be between 0 and {self.max_marks:g}")
        return self


class DraftIn(BaseModel):
    student_id: int
    course_id: int
    # Accept both short codes and free-form strings from the React frontend
    issue_type: str = Field(min_length=1)

    @field_validator("issue_type")
    @classmethod
    def normalise_issue(cls, v: str) -> str:
        v = sanitize_text(v, max_len=60).lower()
        if "attendance" in v:
            return "attendance"
        if "mark" in v or "cie" in v or "low" in v:
            return "marks"
        return v  # pass through; AI handles it


class ApproveIn(BaseModel):
    final_message: str = Field(min_length=1)

    @field_validator("final_message")
    @classmethod
    def clean_msg(cls, v: str) -> str:
        return _clean_required_text(v, field_label="Message", min_len=1, max_len=2000)


class SettingsIn(BaseModel):
    critical_below: float = Field(
        ge=0, le=100,
        validation_alias=AliasChoices("attendance_critical", "critical_below"),
    )
    advisory_upto: float = Field(
        ge=0, le=100,
        validation_alias=AliasChoices("attendance_advisory", "advisory_upto"),
    )
    cie_cutoff: float = Field(
        ge=0, le=100,
        validation_alias=AliasChoices("cie_low", "cie_cutoff"),
    )
    drop_points: float = Field(
        ge=0, le=100,
        validation_alias=AliasChoices("cie_drop", "drop_points"),
    )

    @model_validator(mode="after")
    def order(self) -> "SettingsIn":
        if self.critical_below > self.advisory_upto:
            raise ValueError("Critical threshold cannot be higher than the advisory threshold")
        return self


class UserUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    email: str | None = None
    password: str | None = Field(default=None, min_length=8, max_length=72)
    role: Literal["faculty", "admin", "hod", "principal", "student"] | None = None

    @field_validator("name")
    @classmethod
    def clean_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _clean_required_text(v, field_label="Name", min_len=1, max_len=100)

    @field_validator("email")
    @classmethod
    def valid_email(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _clean_email(v)

    @model_validator(mode="after")
    def check_password(self) -> "UserUpdate":
        if self.password is not None:
            validate_password_strength(self.password, self.email)
        return self


class PasswordResetRequestIn(BaseModel):
    email: str
    reason: str | None = None

    @field_validator("email")
    @classmethod
    def valid_email(cls, v: str) -> str:
        return _clean_email(v)


class PasswordResetResolveIn(BaseModel):
    new_password: str = Field(min_length=6)


class AttendanceEditIn(BaseModel):
    status: Literal["Present", "Absent", "Late", "On Duty", "Excused"]
    reason: str = Field(min_length=2, max_length=240)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, v: str) -> str:
        return _clean_required_text(v, field_label="Reason", min_len=2, max_len=240)


class MarkEditIn(BaseModel):
    marks_obtained: float | None = Field(default=None, ge=0)
    is_absent: bool = False
    reason: str = Field(min_length=2, max_length=240)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, v: str) -> str:
        return _clean_required_text(v, field_label="Reason", min_len=2, max_len=240)


class CorrectionRequestIn(BaseModel):
    requested_marks: float = Field(ge=0)
    reason: str = Field(min_length=2, max_length=240)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, v: str) -> str:
        return _clean_required_text(v, field_label="Reason", min_len=2, max_len=240)


class CorrectionReviewIn(BaseModel):
    action: Literal["approve", "reject"]
    review_note: str | None = None

    @field_validator("review_note")
    @classmethod
    def clean_note(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = sanitize_text(v, max_len=240)
        return cleaned or None


class InterventionIn(BaseModel):
    advisory_id: int | None = None
    student_id: int
    course_id: int
    issue: str = Field(min_length=2, max_length=240)
    risk_level: str = "High"
    action: str = Field(min_length=2, max_length=240)
    assigned_to: str = Field(min_length=2, max_length=100)
    due_date: dt.date | None = None
    follow_up_date: dt.date | None = None
    notes: str | None = None

    @field_validator("issue", "action", "assigned_to")
    @classmethod
    def clean_fields(cls, v: str) -> str:
        return _clean_required_text(v, field_label="Field", min_len=2, max_len=240)

    @field_validator("notes")
    @classmethod
    def clean_notes(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return sanitize_text(v, max_len=1000) or None


class InterventionUpdateIn(BaseModel):
    status: Literal["Pending", "In Progress", "Completed"] | None = None
    outcome: Literal["Pending", "Attendance improved", "No improvement", "Escalated"] | None = None
    follow_up_date: dt.date | None = None
    notes: str | None = None

    @field_validator("notes")
    @classmethod
    def clean_notes(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return sanitize_text(v, max_len=1000) or None


class CredentialCountsOut(BaseModel):
    aadhaar: int = 0
    photos: int = 0
    documents: int = 0
    total: int = 0


class CredentialItemOut(BaseModel):
    credential_id: int
    usn: str
    student_id: int | None = None
    category: Literal["aadhaar", "photos", "documents"]
    original_filename: str
    stored_filename: str
    file_path: str
    file_type: str
    mime_type: str
    file_ext: str
    file_size: int
    sha256: str
    label: str | None = None
    uploaded_at: str
    uploaded_by_id: int | None = None
    uploaded_by_name: str
    uploaded_by_role: str
    updated_at: str
    updated_by_name: str | None = None
    download_url: str
    view_url: str


class CredentialFolderSummaryOut(BaseModel):
    usn: str
    roll_number: str
    student_name: str | None = None
    student_id: int | None = None
    counts: CredentialCountsOut
    last_uploaded_at: str | None = None
    photo_credential_id: int | None = None
    photo_url: str | None = None
    photo_updated_at: str | None = None


class CredentialFolderListOut(BaseModel):
    prefix: str
    range_start: str
    range_end: str
    total_folders: int
    folders: list[CredentialFolderSummaryOut]


class CredentialStoragePathsOut(BaseModel):
    aadhaar: str
    photos: str
    documents: str


class CredentialSectionsOut(BaseModel):
    aadhaar: list[CredentialItemOut]
    photos: list[CredentialItemOut]
    documents: list[CredentialItemOut]


class CredentialFolderDetailOut(BaseModel):
    usn: str
    roll_number: str
    student_name: str | None = None
    student_id: int | None = None
    storage_paths: CredentialStoragePathsOut
    counts: CredentialCountsOut
    sections: CredentialSectionsOut
    photo_credential_id: int | None = None
    photo_url: str | None = None
    photo_updated_at: str | None = None


class CredentialDeleteOut(BaseModel):
    deleted: bool
    credential_id: int
    usn: str
    category: str


class CredentialRegistryRecordOut(CredentialItemOut):
    roll_number: str
    student_name: str | None = None


class CredentialRegistryOut(BaseModel):
    total_records: int
    total_bytes: int
    unique_students: int
    counts: CredentialCountsOut
    records: list[CredentialRegistryRecordOut]


class StudentCredentialStudentOut(BaseModel):
    student_id: int
    usn: str
    name: str
    email: str | None = None
    courses: list[str]
    has_photo: bool
    photo_credential_id: int | None = None
    photo_url: str | None = None
    photo_filename: str | None = None
    photo_file_size: int | None = None
    photo_updated_at: str | None = None


class StudentCredentialStudentsListOut(BaseModel):
    total_students: int
    with_photo: int
    missing_photo: int
    sort_by: Literal["usn", "name"]
    sort_dir: Literal["asc", "desc"]
    students: list[StudentCredentialStudentOut]


class StudentPhotoDeleteOut(BaseModel):
    deleted: bool
    usn: str
    deleted_count: int


# ─── Attendance Scan / Verify / Sync Schemas ─────────────────────────────────

class AttendanceScanMatchedItem(BaseModel):
    student_id: int
    usn: str
    name: str
    token: str
    status: str
    source_location: str
    reason: str | None = None


class AttendanceScanUnmatchedItem(BaseModel):
    token: str
    proposed_status: str
    source_location: str
    error: str


class AttendanceScanDuplicateItem(BaseModel):
    token: str
    proposed_status: str
    source_location: str
    error: str
    student_id: int | None = None
    usn: str | None = None


class AttendanceScanConflictItem(BaseModel):
    token: str
    statuses: list[str]
    source_location: str
    error: str
    student_id: int | None = None
    usn: str | None = None


class AttendanceScanCandidate(BaseModel):
    student_id: int
    usn: str
    name: str


class AttendanceScanAmbiguousItem(BaseModel):
    token: str
    proposed_status: str
    source_location: str
    candidates: list[AttendanceScanCandidate]


class AttendanceScanSummary(BaseModel):
    total_parsed: int
    matched: int
    present_count: int
    absent_count: int
    unmatched: int
    duplicates: int
    conflicts: int
    ambiguous: int
    can_commit: bool


class AttendanceVerifyIn(BaseModel):
    course_id: int
    present_tokens: list[str] = Field(default_factory=list)
    absent_tokens: list[str] = Field(default_factory=list)
    resolutions: dict[str, int] = Field(default_factory=dict)
    status_overrides: dict[str, Literal["Present", "Late", "On Duty", "Excused"]] = Field(default_factory=dict)


class AttendanceVerifyOut(BaseModel):
    course_id: int
    present_tokens: list[str]
    absent_tokens: list[str]
    present_list: list[AttendanceScanMatchedItem]
    absent_list: list[AttendanceScanMatchedItem]
    unmatched: list[AttendanceScanUnmatchedItem]
    duplicates: list[AttendanceScanDuplicateItem]
    conflicts: list[AttendanceScanConflictItem]
    ambiguous: list[AttendanceScanAmbiguousItem]
    summary: AttendanceScanSummary


class AttendanceScanOut(AttendanceVerifyOut):
    source_type: Literal["txt", "csv", "xlsx"]
    extracted_text: str


class AttendanceSyncIn(BaseModel):
    course_id: int
    date: dt.date
    period: int = Field(default=1, ge=1, le=10)
    present_usns: list[str] = Field(default_factory=list)
    absent_usns: list[str] = Field(default_factory=list)
    mark_remaining_present: bool = False
    resolutions: dict[str, int] = Field(default_factory=dict)
    status_overrides: dict[str, Literal["Present", "Late", "On Duty", "Excused"]] = Field(default_factory=dict)
    reason_by_usn: dict[str, str] = Field(default_factory=dict)
    source_note: str | None = "Attendance scan/quick sync"

    @field_validator("date")
    @classmethod
    def not_future(cls, v: dt.date) -> dt.date:
        if v > campus_today():
            raise ValueError("Date cannot be in the future")
        return v


class AttendanceSyncRecordOut(BaseModel):
    attendance_id: int
    student_id: int
    usn: str
    name: str
    period: int
    status: str


class AttendanceSyncOut(BaseModel):
    course_id: int
    date: str
    period: int
    present_saved: int
    absent_saved: int
    inserted: int
    updated: int
    total_synced: int
    present_records: list[AttendanceSyncRecordOut]
    absent_records: list[AttendanceSyncRecordOut]


class AttendanceAllSubjectsIn(BaseModel):
    date: dt.date
    period: int = Field(default=1, ge=1, le=10)
    present_usns: list[str] = Field(default_factory=list)
    absent_usns: list[str] = Field(default_factory=list)
    mark_all_students_absent: bool = False
    mark_remaining_present: bool = False
    use_scheduled_periods: bool = False
    course_ids: list[int] | None = None
    resolutions: dict[str, int] = Field(default_factory=dict)
    status_overrides: dict[str, Literal["Present", "Late", "On Duty", "Excused"]] = Field(default_factory=dict)
    reason: str | None = None

    @field_validator("date")
    @classmethod
    def not_future(cls, v: dt.date) -> dt.date:
        if v > campus_today():
            raise ValueError("Date cannot be in the future")
        return v

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = sanitize_text(v, max_len=240)
        return cleaned or None


class AttendanceAllSubjectsOut(BaseModel):
    date: str
    period: int
    courses_updated: int
    course_codes: list[str]
    records_saved: int
    present_saved: int
    absent_saved: int
    inserted: int
    updated: int
