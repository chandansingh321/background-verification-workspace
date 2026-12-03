"""Document upload, listing, inspection, authorized download, and deletion routes."""

import uuid

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, status
from fastapi.datastructures import UploadFile
from sqlalchemy.orm import Session

from agent.api.deps import (
    enforce_rate_limit,
    get_client_ip,
    get_current_candidate,
    get_current_user,
)
from agent.core.config import get_settings
from agent.core.enums import UserRole
from agent.database.session import get_db
from agent.models.candidate import Candidate, CandidateDocument
from agent.models.user import User
from agent.schemas.common import MessageResponse
from agent.schemas.document import (
    DocumentCategoriesResponse,
    DocumentResponse,
    DocumentUploadResponse,
)
from agent.services.audit_service import record_audit_log
from agent.services.document_service import (
    delete_candidate_document,
    get_document_for_actor,
    read_document_bytes,
    upload_candidate_document,
)

router = APIRouter(tags=["Documents"])


@router.get("/documents/categories", response_model=DocumentCategoriesResponse)
def get_document_categories() -> DocumentCategoriesResponse:
    """Return configurable document categories, extensions, and upload limits."""
    settings = get_settings()
    return DocumentCategoriesResponse(
        categories=settings.document_categories,
        allowed_extensions=settings.allowed_extensions,
        max_upload_size_bytes=settings.max_upload_size_bytes,
    )


@router.post(
    "/upload-document",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(enforce_rate_limit("document_upload", limit_override=30))],
)
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    category: str = Form(...),
    document_type: str = Form(...),
    current_user: User = Depends(get_current_user),
    candidate: Candidate = Depends(get_current_candidate),
    db: Session = Depends(get_db),
) -> DocumentUploadResponse:
    """Securely validate, encrypt, store, and register a candidate document."""
    document = await upload_candidate_document(
        db,
        actor=current_user,
        candidate=candidate,
        file=file,
        category=category,
        document_type=document_type,
        ip_address=get_client_ip(request),
    )
    return DocumentUploadResponse(
        message="Document uploaded and encrypted successfully",
        document=DocumentResponse.model_validate(document),
    )


@router.get("/documents", response_model=list[DocumentResponse])
def list_documents(
    candidate_id: uuid.UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DocumentResponse]:
    """List non-deleted documents (candidates see only their own; admins can filter)."""
    query = db.query(CandidateDocument).filter(CandidateDocument.deleted_at.is_(None))
    if current_user.role == UserRole.ADMIN.value:
        if candidate_id is not None:
            query = query.filter(CandidateDocument.candidate_id == candidate_id)
    else:
        if current_user.candidate_profile is None:
            return []
        query = query.filter(
            CandidateDocument.candidate_id == current_user.candidate_profile.id
        )

    docs = query.order_by(CandidateDocument.uploaded_at.desc()).all()
    return [DocumentResponse.model_validate(doc) for doc in docs]


@router.get("/documents/{document_id}", response_model=DocumentResponse)
def get_document(
    document_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentResponse:
    """Return metadata for a specific document."""
    document = get_document_for_actor(db, document_id=document_id, actor=current_user)
    return DocumentResponse.model_validate(document)


@router.get("/documents/{document_id}/download")
def download_document(
    document_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Stream decrypted private document only to its owner or an authorized admin."""
    document = get_document_for_actor(db, document_id=document_id, actor=current_user)
    payload = read_document_bytes(document)
    record_audit_log(
        db,
        action="document.downloaded",
        resource_type="candidate_document",
        resource_id=str(document.id),
        actor_user_id=current_user.id,
        candidate_id=document.candidate_id,
        ip_address=get_client_ip(request),
        commit=True,
    )
    return Response(
        content=payload,
        media_type=document.mime_type,
        headers={
            "Content-Disposition": f'attachment; filename="{document.original_filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/documents/{document_id}", response_model=MessageResponse)
def delete_document(
    document_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Delete encrypted object and soft-delete the document record."""
    document = get_document_for_actor(db, document_id=document_id, actor=current_user)
    delete_candidate_document(
        db,
        document=document,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return MessageResponse(message="Document deleted successfully")
