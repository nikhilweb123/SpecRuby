import re
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.identity.deps import AuthContext, require
from app.modules.quotations import service
from app.modules.quotations.schemas import OutcomeIn, QuotationIn, QuotationOut, TemplateIn, TemplateOut
from app.modules.rfqs.service import get_rfq
from engines.quotation.template import PLACEHOLDERS

router = APIRouter(tags=["quotations"])


# ── Templates ───────────────────────────────────────────────────────────────
@router.get("/quotation-templates", response_model=list[TemplateOut])
def list_templates(ctx: AuthContext = Depends(require("rfq:read")), db: Session = Depends(get_db)):
    return service.list_templates(db, ctx)


@router.get("/quotation-templates/placeholders", response_model=list[str])
def placeholders(_: AuthContext = Depends(require("rfq:read"))):
    return list(PLACEHOLDERS)


@router.post("/quotation-templates", response_model=TemplateOut, status_code=status.HTTP_201_CREATED)
def create_template(
    data: TemplateIn, ctx: AuthContext = Depends(require("templates:write")), db: Session = Depends(get_db)
):
    template = service.save_template(db, ctx, data)
    db.commit()
    return template


@router.put("/quotation-templates/{template_id}", response_model=TemplateOut)
def update_template(
    template_id: uuid.UUID,
    data: TemplateIn,
    ctx: AuthContext = Depends(require("templates:write")),
    db: Session = Depends(get_db),
):
    template = service.save_template(db, ctx, data, template_id)
    db.commit()
    return template


@router.delete("/quotation-templates/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_template(
    template_id: uuid.UUID, ctx: AuthContext = Depends(require("templates:write")), db: Session = Depends(get_db)
):
    service.delete_template(db, ctx, template_id)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ── Quotations ──────────────────────────────────────────────────────────────
@router.get("/quotations", response_model=list[QuotationOut])
def list_quotations(
    ctx: AuthContext = Depends(require("rfq:read")),
    db: Session = Depends(get_db),
    rfq_id: uuid.UUID | None = None,
    customer_id: uuid.UUID | None = None,
    status_filter: str | None = Query(default=None, alias="status", max_length=20),
):
    items = service.list_quotations(db, ctx, rfq_id=rfq_id, customer_id=customer_id, status=status_filter)
    return [service.to_out(db, q) for q in items]


@router.post("/rfqs/{rfq_id}/quotations/preview")
def preview_quotation(
    rfq_id: uuid.UUID,
    data: QuotationIn,
    ctx: AuthContext = Depends(require("quote:write")),
    db: Session = Depends(get_db),
):
    """Server-calculated prices and totals without saving anything."""
    fields = service.build(db, ctx, get_rfq(db, ctx, rfq_id), data)
    return {
        "pricing": fields["pricing"],
        "totals": fields["totals"],
        "valid_until": fields["valid_until"],
        "terms": fields["terms"],
        "template_id": fields["template_id"],
        "template_name": fields["template_snapshot"]["name"],
    }


@router.post("/rfqs/{rfq_id}/quotations", response_model=QuotationOut, status_code=status.HTTP_201_CREATED)
def create_quotation(
    rfq_id: uuid.UUID,
    data: QuotationIn,
    ctx: AuthContext = Depends(require("quote:write")),
    db: Session = Depends(get_db),
):
    quotation = service.create(db, ctx, rfq_id, data)
    db.commit()
    return service.to_out(db, quotation)


@router.get("/quotations/{quotation_id}", response_model=QuotationOut)
def get_quotation(
    quotation_id: uuid.UUID, ctx: AuthContext = Depends(require("rfq:read")), db: Session = Depends(get_db)
):
    return service.to_out(db, service.get_quotation(db, ctx, quotation_id))


@router.put("/quotations/{quotation_id}", response_model=QuotationOut)
def update_quotation(
    quotation_id: uuid.UUID,
    data: QuotationIn,
    ctx: AuthContext = Depends(require("quote:write")),
    db: Session = Depends(get_db),
):
    quotation = service.update_draft(db, ctx, quotation_id, data)
    db.commit()
    return service.to_out(db, quotation)


@router.post("/quotations/{quotation_id}/send", response_model=QuotationOut)
def send_quotation(
    quotation_id: uuid.UUID, ctx: AuthContext = Depends(require("quote:approve")), db: Session = Depends(get_db)
):
    quotation = service.send(db, ctx, quotation_id)
    db.commit()
    return service.to_out(db, quotation)


@router.post("/quotations/{quotation_id}/revise", response_model=QuotationOut, status_code=status.HTTP_201_CREATED)
def revise_quotation(
    quotation_id: uuid.UUID, ctx: AuthContext = Depends(require("quote:write")), db: Session = Depends(get_db)
):
    quotation = service.revise(db, ctx, quotation_id)
    db.commit()
    return service.to_out(db, quotation)


@router.post("/quotations/{quotation_id}/outcome", response_model=QuotationOut)
def quotation_outcome(
    quotation_id: uuid.UUID,
    data: OutcomeIn,
    ctx: AuthContext = Depends(require("quote:write")),
    db: Session = Depends(get_db),
):
    quotation = service.record_outcome(db, ctx, quotation_id, data)
    db.commit()
    return service.to_out(db, quotation)


@router.get("/quotations/{quotation_id}/document")
def download_quotation(
    quotation_id: uuid.UUID,
    ctx: AuthContext = Depends(require("rfq:read")),
    db: Session = Depends(get_db),
    fmt: Literal["pdf", "xlsx"] = Query(default="pdf", alias="format"),
):
    quotation, content = service.document_file(db, ctx, quotation_id, fmt)
    db.commit()  # the download is audited
    suffix = "-DRAFT" if quotation.status == "draft" else ""
    filename = re.sub(r"[^A-Za-z0-9_.-]", "_", f"{quotation.quote_number}-R{quotation.revision}{suffix}.{fmt}")
    return Response(
        content,
        media_type=service.FORMATS[fmt],
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"},
    )
