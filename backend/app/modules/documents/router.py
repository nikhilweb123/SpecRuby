import uuid
from datetime import datetime
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.documents import service
from app.modules.documents.models import Document
from app.modules.identity.deps import AuthContext, require

router = APIRouter(tags=["documents"])


class DocumentOut(BaseModel):
    id: uuid.UUID
    rfq_id: uuid.UUID
    kind: str
    filename: str
    detected_type: str
    content_type: str
    size_bytes: int
    sha256: str
    revision: int
    uploaded_by_name: str | None
    uploaded_at: datetime


def _out(d: Document, uploader: str | None) -> DocumentOut:
    return DocumentOut(
        id=d.id,
        rfq_id=d.rfq_id,
        kind=d.kind,
        filename=d.original_filename,
        detected_type=d.detected_type,
        content_type=d.content_type,
        size_bytes=d.size_bytes,
        sha256=d.sha256,
        revision=d.revision,
        uploaded_by_name=uploader,
        uploaded_at=d.created_at,
    )


@router.get("/rfqs/{rfq_id}/documents", response_model=list[DocumentOut])
def list_documents(rfq_id: uuid.UUID, ctx: AuthContext = Depends(require("rfq:read")), db: Session = Depends(get_db)):
    return [_out(d, name) for d, name in service.list_documents(db, ctx, rfq_id)]


@router.post("/rfqs/{rfq_id}/documents", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
def upload_document(
    rfq_id: uuid.UUID,
    kind: str = Form(..., max_length=30),
    file: UploadFile = File(...),
    ctx: AuthContext = Depends(require("rfq:write")),
    db: Session = Depends(get_db),
):
    document = service.upload(db, ctx, rfq_id, kind, file.filename, file.file)
    db.commit()
    return _out(document, ctx.user.full_name)


@router.get("/documents/{document_id}", response_model=DocumentOut)
def get_document(
    document_id: uuid.UUID, ctx: AuthContext = Depends(require("rfq:read")), db: Session = Depends(get_db)
):
    return _out(service.get_document(db, ctx, document_id), None)


@router.get("/documents/{document_id}/download")
def download_document(
    document_id: uuid.UUID, ctx: AuthContext = Depends(require("rfq:read")), db: Session = Depends(get_db)
) -> Response:
    document, data = service.read_content(db, ctx, document_id)
    db.commit()  # the download audit entry
    ascii_name = document.original_filename.encode("ascii", "replace").decode().replace('"', "_")
    return Response(
        content=data,
        media_type=document.content_type,
        headers={
            # Always a download, never rendered inline: uploaded content can't run in the app's origin.
            "Content-Disposition": (
                f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(document.original_filename)}"
            ),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    document_id: uuid.UUID, ctx: AuthContext = Depends(require("org:manage")), db: Session = Depends(get_db)
) -> Response:
    service.soft_delete(db, ctx, document_id)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
