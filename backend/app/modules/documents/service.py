"""RFQ documents: validated upload, encrypted storage, revisions, authorised download, soft delete."""

import hashlib
import logging
import uuid
from datetime import UTC, datetime
from typing import BinaryIO

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, ConflictError, NotFoundError
from app.core.storage import get_storage
from app.modules.audit.service import record
from app.modules.documents.models import Document
from app.modules.documents.sniff import KIND_TYPES, TYPE_EXTENSIONS, detect_type, extension, safe_filename
from app.modules.identity.deps import AuthContext
from app.modules.identity.models import User
from app.modules.rfqs.service import get_rfq

logger = logging.getLogger(__name__)


class UnsupportedFileError(AppError):
    status_code = 415
    code = "UNSUPPORTED_FILE"


class FileTooLargeError(AppError):
    status_code = 413
    code = "FILE_TOO_LARGE"


def _active(ctx: AuthContext):
    return select(Document).where(Document.organization_id == ctx.org_id, Document.deleted_at.is_(None))


def list_documents(db: Session, ctx: AuthContext, rfq_id: uuid.UUID) -> list[tuple[Document, str | None]]:
    get_rfq(db, ctx, rfq_id)
    rows = db.execute(
        select(Document, User.full_name)
        .outerjoin(User, User.id == Document.uploaded_by)
        .where(Document.organization_id == ctx.org_id, Document.rfq_id == rfq_id, Document.deleted_at.is_(None))
        .order_by(Document.created_at, Document.revision)
    ).all()
    return [(d, name) for d, name in rows]


def get_document(db: Session, ctx: AuthContext, document_id: uuid.UUID) -> Document:
    document = db.scalar(_active(ctx).where(Document.id == document_id))
    if document is None:
        raise NotFoundError("Document not found", code="DOCUMENT_NOT_FOUND")
    return document


def upload(
    db: Session, ctx: AuthContext, rfq_id: uuid.UUID, kind: str, filename: str | None, stream: BinaryIO
) -> Document:
    settings = get_settings()
    rfq = get_rfq(db, ctx, rfq_id, lock=True)  # lock serialises concurrent uploads (revision numbers, limits)
    if rfq.status in ("won", "lost", "cancelled"):
        raise ConflictError(f"Documents can't be added to a {rfq.status} RFQ", code="RFQ_CLOSED")
    if kind not in KIND_TYPES:
        raise AppError("Unknown document type", code="INVALID_KIND", status_code=422)

    limit = settings.max_upload_mb * 1024 * 1024
    data = stream.read(limit + 1)
    if len(data) > limit:
        raise FileTooLargeError(f"Files can be at most {settings.max_upload_mb} MB")
    if not data:
        raise UnsupportedFileError("The file is empty")

    name = safe_filename(filename)
    detected = detect_type(data)
    if detected is None:
        raise UnsupportedFileError("This file type isn't supported (or the file is damaged)")
    if detected not in KIND_TYPES[kind]:
        raise UnsupportedFileError(f"A {detected.upper()} file can't be uploaded as {kind.replace('_', ' ')}")
    extensions, content_type = TYPE_EXTENSIONS[detected]
    if extension(name) not in extensions:
        raise UnsupportedFileError(
            f"The file content is {detected.upper()} but its name ends in .{extension(name) or '?'}"
        )

    active = db.scalar(select(func.count()).select_from(_active(ctx).where(Document.rfq_id == rfq.id).subquery())) or 0
    if active >= settings.max_documents_per_rfq:
        raise ConflictError(
            f"An RFQ can hold at most {settings.max_documents_per_rfq} documents", code="DOCUMENT_LIMIT"
        )

    previous = db.scalar(
        _active(ctx)
        .where(Document.rfq_id == rfq.id, func.lower(Document.original_filename) == name.lower())
        .order_by(Document.revision.desc())
        .limit(1)
    )
    document_id = uuid.uuid4()
    object_key = f"org/{ctx.org_id}/rfq/{rfq.id}/{document_id}"
    document = Document(
        id=document_id,
        organization_id=ctx.org_id,
        rfq_id=rfq.id,
        kind=kind,
        original_filename=name,
        detected_type=detected,
        content_type=content_type,
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        object_key=object_key,
        revision=(previous.revision + 1) if previous else 1,
        supersedes_id=previous.id if previous else None,
        uploaded_by=ctx.user.id,
    )
    storage = get_storage()
    storage.put(object_key, data)
    try:
        db.add(document)
        db.flush()
        record(
            db,
            ctx,
            action="upload",
            entity_type="document",
            entity_id=document.id,
            entity_label=rfq.rfq_number,
            detail=f"Uploaded {name} (rev {document.revision}, {len(data)} bytes, sha256 {document.sha256[:12]}…)",
        )
    except Exception:
        storage.delete(object_key)  # don't leave orphaned blobs when the database write fails
        raise
    return document


def read_content(db: Session, ctx: AuthContext, document_id: uuid.UUID) -> tuple[Document, bytes]:
    document = get_document(db, ctx, document_id)
    data = get_storage().get(document.object_key)  # AES-GCM authenticates the bytes
    if hashlib.sha256(data).hexdigest() != document.sha256:
        logger.error("document checksum mismatch", extra={"path": str(document.id)})
        raise AppError("The stored file failed its integrity check", code="INTEGRITY_ERROR", status_code=500)
    record(
        db,
        ctx,
        action="download",
        entity_type="document",
        entity_id=document.id,
        entity_label=document.original_filename,
        detail=f"Downloaded rev {document.revision}",
    )
    return document, data


def soft_delete(db: Session, ctx: AuthContext, document_id: uuid.UUID) -> None:
    """Hidden from the RFQ but kept (with its bytes) for traceability; purging follows the retention policy."""
    document = get_document(db, ctx, document_id)
    document.deleted_at = datetime.now(UTC)
    document.deleted_by = ctx.user.id
    rfq = get_rfq(db, ctx, document.rfq_id)
    record(
        db,
        ctx,
        action="delete",
        entity_type="document",
        entity_id=document.id,
        entity_label=rfq.rfq_number,
        detail=f"Removed {document.original_filename} (rev {document.revision})",
    )
