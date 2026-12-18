"""Role-aware Academic Assistant router: RBAC tools, RAG search, and preview/commit attendance."""
import datetime as dt
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..models import User
from ..services import assistant_service

router = APIRouter(tags=["assistant"])


class AssistantQueryIn(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    course_id: int | None = None
    voice_initiated: bool = False


class AssistantAttendancePreviewIn(BaseModel):
    course_id: int | None = None
    class_code: str | None = None
    section: str | None = None
    date: dt.date | None = None
    period: int = Field(default=1, ge=1, le=10)
    present_ids: list[str] = Field(default_factory=list)
    status_overrides: dict[str, str] = Field(default_factory=dict)


class AssistantAttendanceCommitIn(BaseModel):
    preview_id: str = Field(min_length=6, max_length=64)


def _raise_if_failed(res: dict[str, Any]) -> dict[str, Any]:
    if not res.get("ok", True):
        raise HTTPException(int(res.get("http_status", 400)), res.get("answer", "Assistant request failed"))
    return res


@router.get("/assistant/capabilities")
def assistant_capabilities(
    user: Annotated[User, Depends(get_current_user)],
) -> dict[str, Any]:
    role = (user.role or "").strip().lower()
    allowed_tools = [
        t for t in assistant_service.TOOL_DEFINITIONS
        if role in t.get("allowed_roles", [])
    ]
    return {
        "user_id": user.user_id,
        "role": role,
        "permissions": assistant_service.ROLE_PERMISSION_MATRIX.get(role, {}),
        "tools": allowed_tools,
        "role_permission_matrix": assistant_service.ROLE_PERMISSION_MATRIX,
    }


@router.get("/assistant/rag/search")
def assistant_rag_search(
    q: Annotated[str, Query(min_length=1, max_length=300)],
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
    top_k: Annotated[int, Query(ge=1, le=10)] = 4,
) -> dict[str, Any]:
    return _raise_if_failed(assistant_service.tool_search_website(db, user, q, top_k=top_k))


@router.get("/assistant/user-record")
def assistant_user_record(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
    field_scope: Annotated[str, Query()] = "all",
    course_id: int | None = None,
) -> dict[str, Any]:
    return _raise_if_failed(assistant_service.tool_get_user_record(db, user, field_scope=field_scope, course_id=course_id))


@router.get("/assistant/department-data")
def assistant_department_data(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
    topic: Annotated[str, Query()] = "summary",
    course_id: int | None = None,
) -> dict[str, Any]:
    res = assistant_service.tool_query_department_data(db, user, topic=topic, course_id=course_id)
    if not res.get("ok", True):
        assistant_service._record_audit(db, user, "assistant.refusal", "AssistantRBAC", user.user_id, res["answer"])
        db.commit()
    return _raise_if_failed(res)


@router.get("/assistant/attendance-report")
def assistant_attendance_report(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
    course_id: int | None = None,
    threshold_pct: float | None = None,
) -> dict[str, Any]:
    return _raise_if_failed(
        assistant_service.tool_get_attendance_report(db, user, course_id=course_id, threshold_pct=threshold_pct)
    )


@router.post("/assistant/attendance/preview")
def assistant_preview_attendance(
    body: AssistantAttendancePreviewIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
) -> dict[str, Any]:
    res = assistant_service.tool_preview_attendance(
        db,
        user,
        course_id=body.course_id,
        class_code=body.class_code,
        section=body.section,
        attendance_date=body.date,
        period=body.period,
        present_ids=body.present_ids,
        status_overrides=body.status_overrides,
    )
    return _raise_if_failed(res)


@router.post("/assistant/attendance/commit")
def assistant_commit_attendance(
    body: AssistantAttendanceCommitIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
) -> dict[str, Any]:
    return _raise_if_failed(assistant_service.tool_commit_attendance(db, user, body.preview_id))


@router.post("/assistant/query")
def query_assistant(
    body: AssistantQueryIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
) -> dict[str, Any]:
    """Execute narrow, session-scoped assistant tools; prompt text cannot override identity or role."""
    return assistant_service.handle_assistant_query(
        db=db,
        user=user,
        query=body.query,
        course_id=body.course_id,
        voice_initiated=body.voice_initiated,
    )
