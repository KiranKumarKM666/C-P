"""Student Credentials API Router (USNs 066-137, Aadhaar / Photos / Documents)."""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..models import User
from ..schemas import (
    CredentialDeleteOut,
    CredentialFolderDetailOut,
    CredentialFolderListOut,
    CredentialItemOut,
    CredentialRegistryOut,
    StudentCredentialStudentsListOut,
    StudentPhotoDeleteOut,
)
from ..services import student_credentials as cred_service

router = APIRouter(prefix="/student-credentials", tags=["student-credentials"])

ALLOWED_CREDENTIAL_ROLES = {"admin", "hod", "faculty"}


def require_credential_staff(user: Annotated[User, Depends(get_current_user)]) -> User:
    if (user.role or "").strip().lower() not in ALLOWED_CREDENTIAL_ROLES:
        raise HTTPException(403, "Access denied")
    return user


@router.get("/records", response_model=CredentialRegistryOut)
def list_credential_records(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(require_credential_staff)],
    search: Annotated[str | None, Query()] = None,
    category: Annotated[str | None, Query()] = None,
    usn: Annotated[str | None, Query()] = None,
):
    return cred_service.list_credential_records(db, search=search, category=category, usn=usn)


@router.get("/folders", response_model=CredentialFolderListOut)
def list_credential_folders(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(require_credential_staff)],
    search: Annotated[str | None, Query()] = None,
    category: Annotated[str | None, Query()] = None,
    has_files: Annotated[bool | None, Query()] = None,
):
    return cred_service.list_folders(db, search=search, category=category, has_files=has_files)


@router.get("/folders/{usn}", response_model=CredentialFolderDetailOut)
def get_credential_folder(
    usn: str,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(require_credential_staff)],
):
    return cred_service.get_folder_detail(db, usn)


@router.post("/folders/{usn}/{category}", status_code=201, response_model=CredentialItemOut)
async def upload_credential_file(
    usn: str,
    category: str,
    file: Annotated[UploadFile, File(...)],
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_credential_staff)],
    label: Annotated[str | None, Form()] = None,
    replace_existing: Annotated[bool, Form()] = False,
):
    return await cred_service.upload_credential(
        db=db,
        user=user,
        raw_usn=usn,
        raw_category=category,
        file=file,
        label=label,
        replace_existing=replace_existing,
    )


@router.get("/files/{credential_id}", response_model=CredentialItemOut)
def get_credential_metadata(
    credential_id: int,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(require_credential_staff)],
):
    return cred_service.get_credential_item(db, credential_id)


@router.get("/files/{credential_id}/download")
def download_credential_file(
    credential_id: int,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(require_credential_staff)],
    inline: Annotated[bool, Query()] = False,
):
    cred, fpath, safe_name = cred_service.get_credential_file_for_response(db, credential_id)
    return FileResponse(
        path=str(fpath),
        media_type=cred.file_type,
        filename=safe_name,
        content_disposition_type="inline" if inline else "attachment",
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.get("/files/{credential_id}/view")
def view_credential_file(
    credential_id: int,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(require_credential_staff)],
    inline: Annotated[bool, Query()] = True,
):
    cred, fpath, safe_name = cred_service.get_credential_file_for_response(db, credential_id)
    return FileResponse(
        path=str(fpath),
        media_type=cred.file_type,
        filename=safe_name,
        content_disposition_type="inline" if inline else "attachment",
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.put("/files/{credential_id}", response_model=CredentialItemOut)
async def replace_credential_file(
    credential_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_credential_staff)],
    file: Annotated[UploadFile | None, File()] = None,
    label: Annotated[str | None, Form()] = None,
):
    return await cred_service.update_credential(
        db=db,
        user=user,
        credential_id=credential_id,
        file=file,
        label=label,
    )


@router.delete("/files/{credential_id}", response_model=CredentialDeleteOut)
def delete_credential_file(
    credential_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_credential_staff)],
):
    return cred_service.delete_credential(db=db, user=user, credential_id=credential_id)


@router.get("/students", response_model=StudentCredentialStudentsListOut)
def list_credential_students(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(require_credential_staff)],
    search: Annotated[str | None, Query()] = None,
    filter: Annotated[
        Literal["all", "with_photo", "missing_photo", "with_files", "missing_aadhaar"],
        Query(),
    ] = "all",
    sort_by: Annotated[Literal["usn", "name"], Query()] = "usn",
    sort_dir: Annotated[Literal["asc", "desc"], Query()] = "asc",
):
    return cred_service.list_students_with_photos(
        db,
        search=search,
        filter_mode=filter,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )


@router.post("/students/{usn}/photo", status_code=201, response_model=CredentialItemOut)
async def upload_student_photo(
    usn: str,
    file: Annotated[UploadFile, File(...)],
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_credential_staff)],
    label: Annotated[str | None, Form()] = None,
):
    return await cred_service.upload_student_photo(
        db=db,
        user=user,
        raw_usn=usn,
        file=file,
        label=label,
    )


@router.get("/students/{usn}/photo")
def get_student_photo(
    usn: str,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(require_credential_staff)],
):
    cred, fpath, safe_name = cred_service.get_student_photo_response(db, usn)
    return FileResponse(
        path=str(fpath),
        media_type=cred.file_type,
        filename=safe_name,
        content_disposition_type="inline",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.delete("/students/{usn}/photo", response_model=StudentPhotoDeleteOut)
def delete_student_photo(
    usn: str,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_credential_staff)],
):
    return cred_service.delete_student_photo(db=db, user=user, raw_usn=usn)
