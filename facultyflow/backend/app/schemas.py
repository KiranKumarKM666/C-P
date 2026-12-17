import datetime as dt
import os
from typing import List, Literal, Optional
from zoneinfo import ZoneInfo

from pydantic import AliasChoices, BaseModel, Field, field_validator, model_validator


def campus_today() -> dt.date:
    """Return the current date permitting local campus timezone (default IST) ahead of UTC."""
    tz_name = os.getenv("APP_TIMEZONE", "Asia/Kolkata")
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = dt.timezone(dt.timedelta(hours=5, minutes=30))
    return max(dt.date.today(), dt.datetime.now(tz).date())


class LoginIn(BaseModel):
    email: str
    password: str


class UserCreate(BaseModel):
    name: str = Field(min_length=1)
    email: str
    password: str = Field(min_length=6)
    role: Literal["faculty", "admin", "hod", "principal", "student"]

    @field_validator("email")
    @classmethod
    def valid_email(cls, v):
        v = v.strip().lower()
        if "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("Enter a valid email address")
        return v


class CourseCreate(BaseModel):
    course_name: str = Field(min_length=1)
    course_code: str = Field(min_length=1)
    semester: int = Field(ge=1, le=12)
    faculty_id: int


class StudentCreate(BaseModel):
    usn: str = Field(min_length=1)
    name: str = Field(min_length=1)
    email: Optional[str] = None


class AttendanceRecord(BaseModel):
    student_id: int
    status: Literal["Present", "Absent", "Late", "On Duty", "Excused"]
    reason: Optional[str] = None


class AttendanceIn(BaseModel):
    course_id: int
    date: dt.date
    period: int = Field(default=1, ge=1, le=10)
    records: List[AttendanceRecord] = Field(min_length=1)

    @field_validator("date")
    @classmethod
    def not_future(cls, v):
        if v > campus_today():
            raise ValueError("Date cannot be in the future")
        return v


class MarkRecord(BaseModel):
    student_id: int
    marks_obtained: Optional[float] = None
    is_absent: bool = False
    # Legacy field alias
    absent: Optional[bool] = None
    # Per-record assessment (React frontend sends these per-row)
    assessment_name: Optional[str] = None
    max_marks: Optional[float] = None

    @property
    def eff_absent(self) -> bool:
        return self.is_absent or bool(self.absent)


class MarksIn(BaseModel):
    course_id: int
    assessment_name: Optional[str] = None  # top-level (old format)
    max_marks: Optional[float] = None      # top-level (old format)
    records: List[MarkRecord] = Field(min_length=1)

    @model_validator(mode="after")
    def check_marks(self):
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


class DraftIn(BaseModel):
    student_id: int
    course_id: int
    # Accept both short codes and free-form strings from the React frontend
    issue_type: str = Field(min_length=1)

    @field_validator("issue_type")
    @classmethod
    def normalise_issue(cls, v: str) -> str:
        v = v.strip().lower()
        if "attendance" in v:
            return "attendance"
        if "mark" in v or "cie" in v or "low" in v:
            return "marks"
        return v  # pass through; AI handles it


class ApproveIn(BaseModel):
    final_message: str = Field(min_length=1)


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
    def order(self):
        if self.critical_below > self.advisory_upto:
            raise ValueError("Critical threshold cannot be higher than the advisory threshold")
        return self


class UserUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1)
    email: Optional[str] = None
    password: Optional[str] = Field(default=None, min_length=6)
    role: Optional[Literal["faculty", "admin", "hod", "principal", "student"]] = None


class PasswordResetRequestIn(BaseModel):
    email: str
    reason: Optional[str] = None


class PasswordResetResolveIn(BaseModel):
    new_password: str = Field(min_length=6)


class AttendanceEditIn(BaseModel):
    status: Literal["Present", "Absent", "Late", "On Duty", "Excused"]
    reason: str = Field(min_length=2)


class MarkEditIn(BaseModel):
    marks_obtained: Optional[float] = Field(default=None, ge=0)
    is_absent: bool = False
    reason: str = Field(min_length=2)


class CorrectionRequestIn(BaseModel):
    requested_marks: float = Field(ge=0)
    reason: str = Field(min_length=2)


class CorrectionReviewIn(BaseModel):
    action: Literal["approve", "reject"]
    review_note: Optional[str] = None


class InterventionIn(BaseModel):
    advisory_id: Optional[int] = None
    student_id: int
    course_id: int
    issue: str = Field(min_length=2)
    risk_level: str = "High"
    action: str = Field(min_length=2)
    assigned_to: str = Field(min_length=2)
    due_date: Optional[dt.date] = None
    follow_up_date: Optional[dt.date] = None
    notes: Optional[str] = None


class InterventionUpdateIn(BaseModel):
    status: Optional[Literal["Pending", "In Progress", "Completed"]] = None
    outcome: Optional[Literal["Pending", "Attendance improved", "No improvement", "Escalated"]] = None
    follow_up_date: Optional[dt.date] = None
    notes: Optional[str] = None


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
    source_note: Optional[str] = "Attendance scan/quick sync"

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

