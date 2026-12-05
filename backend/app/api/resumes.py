from typing import Any, Dict, List
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status

from app.api.dependencies import get_current_user, require_csrf
from app.config import Settings, get_settings
from app.database.resume_repository import (
    delete_resume_record,
    get_resume_detail_for_user,
    list_resumes_for_user,
    save_resume_record,
)
from app.schemas.auth import MessageResponse
from app.schemas.resume import ResumeDetail, ResumeSummary
from app.services.resume_extractor import (
    ResumeExtractionError,
    delete_private_resume_file,
    store_private_resume_file,
    validate_and_extract_resume,
)

router = APIRouter(prefix="/resumes", tags=["Resumes"])


@router.post(
    "/upload",
    response_model=ResumeDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and Extract Resume",
)
async def upload_resume(
    file: UploadFile = File(...),
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
    settings: Settings = Depends(get_settings),
) -> ResumeDetail:
    """Validate a PDF or DOCX resume, extract text, store privately, and persist metadata."""
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    content = await file.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File size exceeds the {settings.MAX_UPLOAD_SIZE_MB} MB limit.",
        )

    try:
        file_type, safe_name, extracted_text = validate_and_extract_resume(
            filename=file.filename or "resume",
            content_bytes=content,
            max_size_bytes=max_bytes,
        )
        stored_name = store_private_resume_file(
            upload_dir=settings.resolved_upload_dir,
            file_type=file_type,
            content_bytes=content,
        )
    except ResumeExtractionError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    record = save_resume_record(
        user_id=int(current_user["id"]),
        original_filename=safe_name,
        stored_filename=stored_name,
        file_type=file_type,
        file_size_bytes=len(content),
        extracted_text=extracted_text,
    )
    return ResumeDetail(
        id=record["id"],
        original_filename=record["original_filename"],
        file_type=record["file_type"],
        file_size_bytes=record["file_size_bytes"],
        extracted_text=record["extracted_text"],
        is_active=bool(record["is_active"]),
        uploaded_at=record["uploaded_at"],
    )


@router.get("", response_model=List[ResumeSummary], summary="List User Resumes")
def list_resumes(current_user: Dict[str, Any] = Depends(get_current_user)) -> List[ResumeSummary]:
    """List all uploaded resumes belonging to the authenticated student."""
    rows = list_resumes_for_user(int(current_user["id"]))
    return [
        ResumeSummary(
            id=r["id"],
            original_filename=r["original_filename"],
            file_type=r["file_type"],
            file_size_bytes=r["file_size_bytes"],
            text_length=int(r["text_length"] or 0),
            is_active=bool(r["is_active"]),
            uploaded_at=r["uploaded_at"],
        )
        for r in rows
    ]


@router.get("/{resume_id}", response_model=ResumeDetail, summary="Get Resume Details")
def get_resume(
    resume_id: int,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> ResumeDetail:
    """Return resume metadata and extracted text if owned by the current student."""
    row = get_resume_detail_for_user(resume_id=resume_id, user_id=int(current_user["id"]))
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Resume not found.",
        )
    return ResumeDetail(
        id=row["id"],
        original_filename=row["original_filename"],
        file_type=row["file_type"],
        file_size_bytes=row["file_size_bytes"],
        extracted_text=row["extracted_text"],
        is_active=bool(row["is_active"]),
        uploaded_at=row["uploaded_at"],
    )


@router.delete("/{resume_id}", response_model=MessageResponse, summary="Delete Resume")
def delete_resume(
    resume_id: int,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
    settings: Settings = Depends(get_settings),
) -> MessageResponse:
    """Delete a resume record and its private stored file."""
    stored_name = delete_resume_record(
        resume_id=resume_id, user_id=int(current_user["id"])
    )
    if stored_name is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Resume not found.",
        )
    delete_private_resume_file(settings.resolved_upload_dir, stored_name)
    return MessageResponse(message="Resume deleted successfully.")
