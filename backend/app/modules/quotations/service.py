"""Quotation templates and the quotation lifecycle (all org-scoped).

    draft ──send──▶ sent ──▶ accepted | rejected | expired
      ▲                │
      └──── revise ────┘   sending a newer revision marks the older *sent* one superseded

Only drafts are editable. Sending needs `quote:approve`, an estimate that is still the approved one, and an
approved (or already quoted) RFQ; it freezes the document and stores the PDF and XLSX that were issued.
"""

import hashlib
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.errors import AppError, ConflictError, NotFoundError
from app.core.storage import get_storage
from app.modules.audit.service import record
from app.modules.costing.models import CostEstimate
from app.modules.costing.service import get_estimate
from app.modules.identity.deps import AuthContext
from app.modules.identity.models import Organization, User
from app.modules.quotations import render
from app.modules.quotations.models import Quotation, QuotationSequence, QuotationTemplate
from app.modules.quotations.schemas import OutcomeIn, QuotationIn, QuotationOut, TemplateContent, TemplateIn
from app.modules.rfqs.models import Customer, Rfq
from app.modules.rfqs.service import apply_status, get_customer, get_rfq
from engines.quotation.template import fill
from engines.quotation.totals import ENGINE_VERSION, ChargeIn, OptionIn, calculate_quote_totals

BUILT_IN_NAME = "Standard (built-in)"
FORMATS = {
    "pdf": "application/pdf",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def _missing(*fields: str) -> AppError:
    return AppError(
        f"Missing quotation inputs: {', '.join(fields)}",
        code="MISSING_INPUTS",
        status_code=422,
        details={"missing": list(fields)},
    )


# ── Templates ───────────────────────────────────────────────────────────────
def list_templates(db: Session, ctx: AuthContext) -> list[QuotationTemplate]:
    return list(
        db.scalars(
            select(QuotationTemplate)
            .where(QuotationTemplate.organization_id == ctx.org_id, QuotationTemplate.deleted_at.is_(None))
            .order_by(QuotationTemplate.name, QuotationTemplate.id)
        )
    )


def get_template(db: Session, ctx: AuthContext, template_id: uuid.UUID) -> QuotationTemplate:
    template = db.scalar(
        select(QuotationTemplate).where(
            QuotationTemplate.id == template_id,
            QuotationTemplate.organization_id == ctx.org_id,
            QuotationTemplate.deleted_at.is_(None),
        )
    )
    if template is None:
        raise NotFoundError("Quotation template not found", code="TEMPLATE_NOT_FOUND")
    return template


def _clear_default(db: Session, ctx: AuthContext, customer_id: uuid.UUID | None, keep: uuid.UUID | None) -> None:
    # Row lock on the organisation: two concurrent "make default" requests are serialised.
    db.execute(select(Organization.id).where(Organization.id == ctx.org_id).with_for_update())
    for other in list_templates(db, ctx):
        if other.customer_id == customer_id and other.is_default and other.id != keep:
            other.is_default = False
    db.flush()


def save_template(
    db: Session, ctx: AuthContext, data: TemplateIn, template_id: uuid.UUID | None = None
) -> QuotationTemplate:
    template = get_template(db, ctx, template_id) if template_id else None
    if data.customer_id:
        get_customer(db, ctx, data.customer_id)  # another tenant's customer → 404
    if data.is_default:
        _clear_default(db, ctx, data.customer_id, template_id)
    content = data.content.model_dump()
    before = None
    if template is None:
        template = QuotationTemplate(organization_id=ctx.org_id, created_by=ctx.user.id, version=1)
        db.add(template)
        action = "create"
    else:
        before = {"name": template.name, "version": template.version, "content": template.content}
        template.version += 1
        action = "update"
    template.name, template.customer_id = data.name, data.customer_id
    template.is_default, template.content = data.is_default, content
    db.flush()
    record(
        db,
        ctx,
        action=action,
        entity_type="quotation_template",
        entity_id=template.id,
        entity_label=template.name,
        detail=f"Template v{template.version} saved",
        before=before,
        after={"name": template.name, "version": template.version, "content": content},
    )
    return template


def delete_template(db: Session, ctx: AuthContext, template_id: uuid.UUID) -> None:
    template = get_template(db, ctx, template_id)
    template.deleted_at = datetime.now(UTC)  # soft: quotations keep their own copy and the reference
    template.is_default = False
    record(
        db,
        ctx,
        action="delete",
        entity_type="quotation_template",
        entity_id=template.id,
        entity_label=template.name,
        detail="Template removed",
    )


def resolve_template(
    db: Session, ctx: AuthContext, customer_id: uuid.UUID, template_id: uuid.UUID | None
) -> tuple[uuid.UUID | None, dict]:
    """Explicit choice → the customer's default → the organisation's default → built-in."""
    if template_id:
        template = get_template(db, ctx, template_id)
        if template.customer_id and template.customer_id != customer_id:
            raise AppError("That template belongs to a different customer", code="WRONG_CUSTOMER", status_code=422)
    else:
        defaults = {t.customer_id: t for t in list_templates(db, ctx) if t.is_default}
        template = defaults.get(customer_id) or defaults.get(None)
    if template is None:
        return None, {"name": BUILT_IN_NAME, "version": 0, "content": TemplateContent().model_dump()}
    return template.id, {"name": template.name, "version": template.version, "content": template.content}


# ── Building a draft ────────────────────────────────────────────────────────
def build(db: Session, ctx: AuthContext, rfq: Rfq, data: QuotationIn, previous_template: tuple | None = None) -> dict:
    """Resolve a request into stored fields. Prices come from the approved estimate on the server."""
    estimate = get_estimate(db, ctx, data.estimate_id)
    if estimate.rfq_id != rfq.id:
        raise NotFoundError("Estimate not found on this RFQ", code="ESTIMATE_NOT_FOUND")
    if estimate.status != "approved":
        raise ConflictError("A quotation can only be built from the approved estimate", code="PRECONDITION")

    priced = {r["quantity"]: r["price_per_piece"] for r in estimate.result["results"]}
    quantities = sorted(set(data.quantities or priced))
    unknown = [q for q in quantities if q not in priced]
    overrides = {o.quantity: o for o in data.price_overrides}
    if len(overrides) != len(data.price_overrides):
        raise AppError("Give at most one price override per quantity", code="INVALID_INPUTS", status_code=422)
    unknown += [q for q in overrides if q not in quantities]
    if unknown:
        raise AppError(
            f"The approved estimate has no price for quantity {', '.join(map(str, unknown))}",
            code="INVALID_INPUTS",
            status_code=422,
        )

    # Keep the template copy already on a draft unless the user picks a different template.
    if previous_template and data.template_id == previous_template[0]:
        template_id, template = previous_template
    else:
        customer = get_customer(db, ctx, rfq.customer_id)
        template_id, template = resolve_template(db, ctx, customer.id, data.template_id)

    org = db.get(Organization, ctx.org_id)
    assert org is not None
    settings = org.settings or {}
    missing = []
    tax_pct = data.tax_pct
    if tax_pct is None:
        if settings.get("gst_pct") in (None, ""):
            missing.append("tax_pct")
        else:
            tax_pct = Decimal(str(settings["gst_pct"]))
    valid_until = data.valid_until
    if valid_until is None:
        days = template["content"].get("validity_days") or settings.get("quote_validity_days")
        if days:
            valid_until = date.today() + timedelta(days=int(days))
        else:
            missing.append("valid_until")
    if missing:
        raise _missing(*missing)
    assert tax_pct is not None and valid_until is not None
    if valid_until < date.today():
        raise AppError("Valid-until date is in the past", code="INVALID_INPUTS", status_code=422)
    terms = data.terms
    if terms is None:
        terms = template["content"].get("terms") or settings.get("quote_terms") or ""

    options = []
    for quantity in quantities:
        override = overrides.get(quantity)
        options.append(
            {
                "quantity": quantity,
                "unit_price": format(override.unit_price if override else Decimal(priced[quantity]), "f"),
                "estimate_price": priced[quantity],
                "override_reason": override.reason if override else None,
            }
        )
    charges = [{"description": c.description, "amount": format(c.amount, "f")} for c in data.charges]
    pricing = {
        "options": options,
        "charges": charges,
        "discount_pct": format(data.discount_pct, "f"),
        "freight": format(data.freight, "f"),
        "tax_pct": format(tax_pct, "f"),
    }
    return {
        "estimate_id": estimate.id,
        "estimate_version": estimate.version,
        "template_id": template_id,
        "template_snapshot": template,
        "pricing": pricing,
        "totals": compute_totals(pricing),
        "valid_until": valid_until,
        "terms": terms,
    }


def compute_totals(pricing: dict) -> dict:
    try:
        result = calculate_quote_totals(
            [OptionIn(o["quantity"], o["unit_price"]) for o in pricing["options"]],
            tax_pct=pricing["tax_pct"],
            discount_pct=pricing["discount_pct"],
            freight=pricing["freight"],
            charges=[ChargeIn(c["description"], c["amount"]) for c in pricing["charges"]],
        )
    except ValueError as exc:
        raise AppError(str(exc), code="INVALID_INPUTS", status_code=422) from exc
    return {
        "engine_version": ENGINE_VERSION,
        "options": [
            {k: (v if k == "quantity" else format(v, "f")) for k, v in vars(o).items()} for o in result.options
        ],
        "charges": [{"description": d, "amount": format(a, "f")} for d, a in result.charges],
    }


def headline_total(q: Quotation) -> Decimal:
    """Accepted option if accepted, otherwise the smallest-quantity option (options are never summed)."""
    return q.accepted_total if q.accepted_total is not None else Decimal(q.totals["options"][0]["total"])


# ── Document ────────────────────────────────────────────────────────────────
def build_document(db: Session, q: Quotation, issued_on: date | None = None) -> dict:
    if q.snapshot is not None:
        return q.snapshot
    org = db.get(Organization, q.organization_id)
    rfq = db.get(Rfq, q.rfq_id)
    customer = db.get(Customer, q.customer_id)
    assert org is not None and rfq is not None and customer is not None
    content = q.template_snapshot["content"]
    quote_date = (issued_on or date.today()).isoformat()
    values = {
        "customer_name": customer.name,
        "contact_name": customer.contact_name,
        "customer_city": customer.city,
        "company_name": org.legal_name or org.name,
        "quote_number": q.quote_number,
        "revision": str(q.revision),
        "rfq_number": rfq.rfq_number,
        "part_name": rfq.part_name,
        "part_number": rfq.part_number,
        "part_revision": rfq.part_revision,
        "quote_date": quote_date,
        "valid_until": q.valid_until.isoformat(),
    }
    return {
        "is_draft": q.status == "draft",
        "quote_number": q.quote_number,
        "revision": q.revision,
        "quote_date": quote_date,
        "valid_until": q.valid_until.isoformat(),
        "rfq_number": rfq.rfq_number,
        "company": {k: getattr(org, k) for k in ("name", "legal_name", "gstin", "address", "city")},
        "customer": {k: getattr(customer, k) for k in ("name", "contact_name", "city")},
        "part": {"name": rfq.part_name, "number": rfq.part_number, "revision": rfq.part_revision},
        "heading": fill(content["heading"], values),
        "intro": fill(content["intro"], values),
        "terms": _safe_fill(q.terms, values),
        "footer": fill(content["footer"], values),
        "signature_label": fill(content["signature_label"], values),
        "tax_label": content["tax_label"],
        "accent_color": content["accent_color"],
        "show_rfq_reference": content["show_rfq_reference"],
        "discount_pct": q.pricing["discount_pct"],
        "tax_pct": q.pricing["tax_pct"],
        "totals": q.totals,
    }


def _safe_fill(text: str, values: dict[str, str]) -> str:
    """Terms typed on a quotation may contain braces that are not placeholders: leave such text as written."""
    try:
        return fill(text, values)
    except ValueError:
        return text


# ── Quotations ──────────────────────────────────────────────────────────────
def get_quotation(db: Session, ctx: AuthContext, quotation_id: uuid.UUID, lock: bool = False) -> Quotation:
    query = select(Quotation).where(Quotation.id == quotation_id, Quotation.organization_id == ctx.org_id)
    quotation = db.scalar(query.with_for_update() if lock else query)
    if quotation is None:
        raise NotFoundError("Quotation not found", code="QUOTATION_NOT_FOUND")
    return quotation


def list_quotations(
    db: Session,
    ctx: AuthContext,
    *,
    rfq_id: uuid.UUID | None = None,
    customer_id: uuid.UUID | None = None,
    status: str | None = None,
) -> list[Quotation]:
    query = select(Quotation).where(Quotation.organization_id == ctx.org_id)
    if rfq_id:
        get_rfq(db, ctx, rfq_id)
        query = query.where(Quotation.rfq_id == rfq_id)
    if customer_id:
        query = query.where(Quotation.customer_id == customer_id)
    if status:
        query = query.where(Quotation.status == status)
    return list(db.scalars(query.order_by(Quotation.created_at.desc(), Quotation.revision.desc())))


def _label(q: Quotation) -> str:
    return f"{q.quote_number} R{q.revision}"


def _audit_state(q: Quotation) -> dict:
    return {
        "status": q.status,
        "estimate_version": q.estimate_version,
        "pricing": q.pricing,
        "valid_until": q.valid_until.isoformat(),
        "terms": q.terms,
    }


def _next_number(db: Session, org_id: uuid.UUID) -> str:
    year = date.today().year
    number = db.scalar(
        insert(QuotationSequence)
        .values(organization_id=org_id, year=year, last_number=1)
        .on_conflict_do_update(
            index_elements=["organization_id", "year"],
            set_={"last_number": QuotationSequence.last_number + 1},
        )
        .returning(QuotationSequence.last_number)
    )
    return f"Q-{year}-{number:04d}"


def _open_rfq(db: Session, ctx: AuthContext, rfq_id: uuid.UUID) -> Rfq:
    rfq = get_rfq(db, ctx, rfq_id, lock=True)
    if rfq.status in ("won", "cancelled"):
        raise ConflictError(f"A {rfq.status} RFQ can't be quoted", code="RFQ_CLOSED")
    return rfq


def create(db: Session, ctx: AuthContext, rfq_id: uuid.UUID, data: QuotationIn) -> Quotation:
    rfq = _open_rfq(db, ctx, rfq_id)
    fields = build(db, ctx, rfq, data)
    quotation = Quotation(
        organization_id=ctx.org_id,
        rfq_id=rfq.id,
        customer_id=rfq.customer_id,
        quote_number=_next_number(db, ctx.org_id),
        revision=0,
        status="draft",
        created_by=ctx.user.id,
        **fields,
    )
    db.add(quotation)
    db.flush()
    record(
        db,
        ctx,
        action="create",
        entity_type="quotation",
        entity_id=quotation.id,
        entity_label=_label(quotation),
        detail=f"Draft quotation for {rfq.rfq_number} from estimate v{quotation.estimate_version}",
        after=_audit_state(quotation),
    )
    return quotation


def update_draft(db: Session, ctx: AuthContext, quotation_id: uuid.UUID, data: QuotationIn) -> Quotation:
    quotation = get_quotation(db, ctx, quotation_id, lock=True)
    if quotation.status != "draft":
        raise ConflictError(
            f"A {quotation.status} quotation is locked. Create a new revision to change it.", code="NOT_DRAFT"
        )
    rfq = _open_rfq(db, ctx, quotation.rfq_id)
    before = _audit_state(quotation)
    fields = build(db, ctx, rfq, data, (quotation.template_id, quotation.template_snapshot))
    for name, value in fields.items():
        setattr(quotation, name, value)
    record(
        db,
        ctx,
        action="update",
        entity_type="quotation",
        entity_id=quotation.id,
        entity_label=_label(quotation),
        detail="Draft updated",
        before=before,
        after=_audit_state(quotation),
    )
    return quotation


def send(db: Session, ctx: AuthContext, quotation_id: uuid.UUID) -> Quotation:
    quotation = get_quotation(db, ctx, quotation_id, lock=True)
    if quotation.status != "draft":
        raise ConflictError(f"This quotation is already {quotation.status}", code="NOT_DRAFT")
    rfq = get_rfq(db, ctx, quotation.rfq_id, lock=True)
    if rfq.status not in ("approved", "quoted", "lost"):
        raise ConflictError(
            f"The RFQ must be approved before its quotation is sent (it is {rfq.status})", code="PRECONDITION"
        )
    estimate = db.get(CostEstimate, quotation.estimate_id)
    if estimate is None or estimate.status != "approved":
        raise ConflictError(
            "The estimate behind this draft is no longer the approved one. Update the draft first.", code="STALE"
        )
    if quotation.valid_until < date.today():
        raise ConflictError("The valid-until date has passed. Update the draft first.", code="STALE")

    document = {**build_document(db, quotation), "is_draft": False}
    storage = get_storage()
    for fmt, renderer in (("pdf", render.render_pdf), ("xlsx", render.render_xlsx)):
        content = renderer(document)
        # A new key per attempt: a rolled-back send can never overwrite an issued file.
        key = f"org/{ctx.org_id}/quotation/{quotation.id}/{uuid.uuid4().hex}.{fmt}"
        storage.put(key, content)
        setattr(quotation, f"{fmt}_object_key", key)
        setattr(quotation, f"{fmt}_sha256", hashlib.sha256(content).hexdigest())

    for older in db.scalars(
        select(Quotation)
        .where(
            Quotation.organization_id == ctx.org_id,
            Quotation.quote_number == quotation.quote_number,
            Quotation.status == "sent",
        )
        .with_for_update()
    ):
        older.status = "superseded"
    quotation.snapshot = document
    quotation.status = "sent"
    quotation.sent_at, quotation.sent_by = datetime.now(UTC), ctx.user.id
    db.flush()
    record(
        db,
        ctx,
        action="send",
        entity_type="quotation",
        entity_id=quotation.id,
        entity_label=_label(quotation),
        detail=f"Quotation issued and locked (estimate v{quotation.estimate_version})",
        after={"pdf_sha256": quotation.pdf_sha256, "xlsx_sha256": quotation.xlsx_sha256, **_audit_state(quotation)},
    )
    if rfq.status != "quoted":
        apply_status(db, ctx, rfq, "quoted", f"Quotation {_label(quotation)} sent")
    return quotation


def revise(db: Session, ctx: AuthContext, quotation_id: uuid.UUID) -> Quotation:
    source = get_quotation(db, ctx, quotation_id, lock=True)
    _open_rfq(db, ctx, source.rfq_id)  # also serialises revision numbering for this RFQ's quotes
    revisions = list(
        db.scalars(
            select(Quotation).where(
                Quotation.organization_id == ctx.org_id, Quotation.quote_number == source.quote_number
            )
        )
    )
    if any(r.status == "draft" for r in revisions):
        raise ConflictError("This quotation already has a draft revision", code="DRAFT_EXISTS")
    if any(r.status == "accepted" for r in revisions):
        raise ConflictError("An accepted quotation can't be revised", code="ALREADY_ACCEPTED")
    copy = Quotation(
        organization_id=ctx.org_id,
        rfq_id=source.rfq_id,
        customer_id=source.customer_id,
        quote_number=source.quote_number,
        revision=max(r.revision for r in revisions) + 1,
        status="draft",
        estimate_id=source.estimate_id,
        estimate_version=source.estimate_version,
        template_id=source.template_id,
        template_snapshot=source.template_snapshot,
        pricing=source.pricing,
        totals=source.totals,
        valid_until=max(source.valid_until, date.today()),
        terms=source.terms,
        created_by=ctx.user.id,
    )
    db.add(copy)
    db.flush()
    record(
        db,
        ctx,
        action="revise",
        entity_type="quotation",
        entity_id=copy.id,
        entity_label=_label(copy),
        detail=f"Revision created from R{source.revision}",
        after=_audit_state(copy),
    )
    return copy


def record_outcome(db: Session, ctx: AuthContext, quotation_id: uuid.UUID, data: OutcomeIn) -> Quotation:
    quotation = get_quotation(db, ctx, quotation_id, lock=True)
    if quotation.status != "sent":
        raise ConflictError(f"Only a sent quotation has an outcome (this one is {quotation.status})", code="NOT_SENT")
    rfq = get_rfq(db, ctx, quotation.rfq_id, lock=True)
    expired = quotation.valid_until < date.today()
    if data.outcome == "expired" and not expired:
        raise ConflictError("The quotation is still within its validity period", code="NOT_EXPIRED")
    if data.outcome == "accepted":
        if expired:
            raise ConflictError("The quotation has expired. Send a new revision instead.", code="QUOTE_EXPIRED")
        if rfq.status != "quoted":
            raise ConflictError(f"The RFQ is {rfq.status}, not quoted", code="PRECONDITION")
        options = {o["quantity"]: o["total"] for o in quotation.totals["options"]}
        quantity = data.accepted_quantity or (next(iter(options)) if len(options) == 1 else None)
        if quantity is None:
            raise _missing("accepted_quantity")
        if quantity not in options:
            raise AppError("That quantity was not quoted", code="INVALID_INPUTS", status_code=422)
        quotation.accepted_quantity, quotation.accepted_total = quantity, Decimal(options[quantity])

    quotation.status = data.outcome
    quotation.decided_at, quotation.outcome_note = datetime.now(UTC), data.note
    db.flush()
    detail = f"Marked {data.outcome}"
    if quotation.accepted_quantity:
        detail += f" at {quotation.accepted_quantity} pcs"
    record(
        db,
        ctx,
        action="status",
        entity_type="quotation",
        entity_id=quotation.id,
        entity_label=_label(quotation),
        detail=f"{detail}: {data.note}" if data.note else detail,
        before={"status": "sent"},
        after={"status": data.outcome, "accepted_quantity": quotation.accepted_quantity},
    )
    comment = f"Quotation {_label(quotation)} {data.outcome}"
    if data.outcome == "accepted":
        apply_status(db, ctx, rfq, "won", comment)
    elif data.outcome == "rejected" and rfq.status == "quoted":
        still_open = db.scalar(
            select(Quotation.id).where(
                Quotation.organization_id == ctx.org_id, Quotation.rfq_id == rfq.id, Quotation.status == "sent"
            )
        )
        if still_open is None:
            apply_status(db, ctx, rfq, "lost", comment)
    return quotation


def document_file(db: Session, ctx: AuthContext, quotation_id: uuid.UUID, fmt: str) -> tuple[Quotation, bytes]:
    quotation = get_quotation(db, ctx, quotation_id)
    key = getattr(quotation, f"{fmt}_object_key")
    if key:  # issued: return exactly the stored file
        content = get_storage().get(key)
    else:
        renderer = render.render_pdf if fmt == "pdf" else render.render_xlsx
        content = renderer(build_document(db, quotation))
    record(
        db,
        ctx,
        action="export",
        entity_type="quotation",
        entity_id=quotation.id,
        entity_label=_label(quotation),
        detail=f"Downloaded {fmt.upper()}" + ("" if key else " (draft)"),
    )
    return quotation, content


def to_out(db: Session, quotation: Quotation) -> QuotationOut:
    ids = {i for i in (quotation.created_by, quotation.sent_by) if i}
    names = dict(db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all()) if ids else {}
    estimate = db.get(CostEstimate, quotation.estimate_id)
    rfq = db.get(Rfq, quotation.rfq_id)
    customer = db.get(Customer, quotation.customer_id)
    assert rfq is not None and customer is not None
    return QuotationOut(
        id=quotation.id,
        rfq_id=quotation.rfq_id,
        rfq_number=rfq.rfq_number,
        customer_id=quotation.customer_id,
        customer_name=customer.name,
        quote_number=quotation.quote_number,
        revision=quotation.revision,
        status=quotation.status,
        estimate_id=quotation.estimate_id,
        estimate_version=quotation.estimate_version,
        estimate_is_current=estimate is not None and estimate.status == "approved",
        template_id=quotation.template_id,
        template_name=quotation.template_snapshot["name"],
        pricing=quotation.pricing,
        totals=quotation.totals,
        headline_total=format(headline_total(quotation), "f"),
        valid_until=quotation.valid_until,
        terms=quotation.terms,
        document=build_document(db, quotation),
        sent_at=quotation.sent_at,
        sent_by_name=names.get(quotation.sent_by),
        decided_at=quotation.decided_at,
        accepted_quantity=quotation.accepted_quantity,
        outcome_note=quotation.outcome_note,
        created_by_name=names.get(quotation.created_by),
        created_at=quotation.created_at,
    )
