"""Organisation reports. Queries are org-scoped here; all maths is in engines/analytics/reports.py."""

import csv
import io
import uuid
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.analysis.models import AnalysisJob
from app.modules.identity.deps import AuthContext
from app.modules.identity.models import Organization
from app.modules.quotations.models import Quotation
from app.modules.quotations.service import headline_total
from app.modules.rfqs.models import Customer, Rfq
from app.modules.subscriptions.models import CreditEntry, Plan, Subscription
from engines.analytics import reports as engine


def _s(value) -> str | None:
    return None if value is None else format(value, "f")


def _bounds(start: date | None, end: date | None) -> tuple[datetime | None, datetime | None]:
    lower = datetime.combine(start, time.min, UTC) if start else None
    upper = datetime.combine(end + timedelta(days=1), time.min, UTC) if end else None
    return lower, upper


def _in_range(moment: datetime, start: date | None, end: date | None) -> bool:
    lower, upper = _bounds(start, end)
    return (lower is None or moment >= lower) and (upper is None or moment < upper)


def _sent_rows(db: Session, ctx: AuthContext) -> list[tuple[Quotation, Rfq, Customer]]:
    return list(
        db.execute(
            select(Quotation, Rfq, Customer)
            .join(Rfq, Rfq.id == Quotation.rfq_id)
            .join(Customer, Customer.id == Quotation.customer_id)
            .where(Quotation.organization_id == ctx.org_id, Quotation.sent_at.is_not(None))
            .order_by(Quotation.sent_at, Quotation.quote_number, Quotation.revision)
        ).all()
    )


def _records(rows) -> list[engine.SentQuote]:
    return [
        engine.SentQuote(
            quote_number=q.quote_number,
            revision=q.revision,
            rfq_id=str(q.rfq_id),
            customer_id=str(q.customer_id),
            status=q.status,
            sent_at=q.sent_at,
            value=headline_total(q),
        )
        for q, _, _ in rows
    ]


def _latest(rows, start: date | None, end: date | None) -> list[engine.SentQuote]:
    """Latest sent revision of each quote, then filtered by when that revision was sent."""
    return [q for q in engine.latest_sent(_records(rows)) if _in_range(q.sent_at, start, end)]


def _outcome(o: engine.Outcome) -> dict:
    return {k: (_s(v) if isinstance(v, Decimal) else v) for k, v in vars(o).items()}


def win_loss(db: Session, ctx: AuthContext, start: date | None, end: date | None) -> dict:
    rows = _sent_rows(db, ctx)
    quotes = _latest(rows, start, end)
    names = {str(c.id): c.name for _, _, c in rows}
    by_customer = engine.group_outcomes(quotes, lambda q: q.customer_id)
    return {
        "summary": _outcome(engine.outcome(quotes)),
        "rows": sorted(
            ({"customer": names[key], **_outcome(value)} for key, value in by_customer), key=lambda r: r["customer"]
        ),
    }


def quoted_value(db: Session, ctx: AuthContext, start: date | None, end: date | None) -> dict:
    quotes = _latest(_sent_rows(db, ctx), start, end)
    return {
        "summary": _outcome(engine.outcome(quotes)),
        "rows": [
            {"month": month, **_outcome(value)} for month, value in engine.group_outcomes(quotes, engine.month_of)
        ],
    }


def turnaround(db: Session, ctx: AuthContext, start: date | None, end: date | None) -> dict:
    """RFQs whose first quotation was sent in the period."""
    first: dict[uuid.UUID, tuple[datetime, Rfq, Customer]] = {}
    for quotation, rfq, customer in _sent_rows(db, ctx):  # ordered by sent_at: the first one wins
        first.setdefault(rfq.id, (quotation.sent_at, rfq, customer))
    rows = [
        {
            "rfq_number": rfq.rfq_number,
            "customer": customer.name,
            "part_number": rfq.part_number,
            "created_at": rfq.created_at.isoformat(),
            "first_sent_at": sent.isoformat(),
            "days": _s(engine.days_between(rfq.created_at, sent)),
            "on_time": sent.astimezone(UTC).date() <= rfq.due_date,
        }
        for sent, rfq, customer in first.values()
        if _in_range(sent, start, end)
    ]
    days = engine.spread(Decimal(r["days"]) for r in rows)
    on_time = sum(1 for r in rows if r["on_time"])
    return {
        "summary": {
            **{k: (_s(v) if isinstance(v, Decimal) else v) for k, v in vars(days).items()},
            "on_time": on_time,
            "on_time_pct": _s(engine.percentage(on_time, len(rows))),
        },
        "rows": sorted(rows, key=lambda r: r["first_sent_at"]),
    }


def part_history(db: Session, ctx: AuthContext, part_number: str) -> dict:
    """Every quoted price for a part number (exact match, ignoring case), one row per quantity option."""
    wanted = part_number.strip().lower()
    rows = []
    for q, rfq, customer in _sent_rows(db, ctx):
        if rfq.part_number.strip().lower() != wanted:
            continue
        for option in q.totals["options"]:
            rows.append(
                {
                    "sent_at": q.sent_at.isoformat(),
                    "quote_number": q.quote_number,
                    "revision": q.revision,
                    "status": q.status,
                    "customer": customer.name,
                    "rfq_number": rfq.rfq_number,
                    "part_revision": rfq.part_revision,
                    "quantity": option["quantity"],
                    "unit_price": option["unit_price"],
                    "total": option["total"],
                    "accepted": q.accepted_quantity == option["quantity"],
                }
            )
    return {"summary": {"part_number": part_number.strip(), "entries": len(rows)}, "rows": rows}


def part_numbers(db: Session, ctx: AuthContext) -> list[str]:
    return list(
        db.scalars(
            select(Rfq.part_number)
            .join(Quotation, Quotation.rfq_id == Rfq.id)
            .where(Rfq.organization_id == ctx.org_id, Quotation.sent_at.is_not(None))
            .distinct()
            .order_by(Rfq.part_number)
        )
    )


def to_csv(rows: list[dict]) -> str:
    """CSV with spreadsheet-formula protection: text starting with = + - @ is prefixed with a quote."""

    def safe(value):
        if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
            try:
                Decimal(value)  # a plain negative number is not a formula
            except ArithmeticError:
                return "'" + value
        return value

    buffer = io.StringIO()
    if rows:
        writer = csv.DictWriter(buffer, fieldnames=list(rows[0]), lineterminator="\r\n")
        writer.writeheader()
        writer.writerows({k: safe(v) for k, v in row.items()} for row in rows)
    return buffer.getvalue()


def platform_analytics(db: Session) -> dict:
    """Operator figures across all organisations (platform admins only)."""
    since = datetime.now(UTC) - timedelta(days=30)

    def grouped(column, *where) -> dict:
        return dict(db.execute(select(column, func.count()).where(*where).group_by(column)).all())

    by_plan = dict(
        db.execute(
            select(Plan.code, func.count())
            .select_from(Subscription)
            .join(Plan, Plan.id == Subscription.plan_id)
            .group_by(Plan.code)
        ).all()
    )
    used = db.scalar(
        select(func.coalesce(func.sum(CreditEntry.delta), 0)).where(
            CreditEntry.reason.in_(("analysis", "refund")), CreditEntry.created_at >= since
        )
    )
    return {
        "organizations_by_status": grouped(Organization.status),
        "subscriptions_by_plan": by_plan,
        "subscriptions_by_status": grouped(Subscription.status),
        "rfqs_last_30_days": db.scalar(select(func.count()).select_from(Rfq).where(Rfq.created_at >= since)),
        "quotations_sent_last_30_days": db.scalar(
            select(func.count()).select_from(Quotation).where(Quotation.sent_at >= since)
        ),
        "analysis_jobs_last_30_days": grouped(AnalysisJob.status, AnalysisJob.created_at >= since),
        "credits_used_last_30_days": -int(used or 0),
    }
