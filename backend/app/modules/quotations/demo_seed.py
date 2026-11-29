"""Demo quotations, templates, one assembly and a benchmark dataset, created through the real services.
Everything here is fictional demo data."""

import uuid
from collections.abc import Callable
from datetime import date

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.modules.assemblies import service as assemblies
from app.modules.assemblies.schemas import AssemblyEstimateRequest, AssemblyIn
from app.modules.benchmarks import service as benchmarks
from app.modules.benchmarks.models import BenchmarkDataset
from app.modules.costing.models import CostEstimate, Machine, Material, SecondaryProcess
from app.modules.costing.service import current_rate
from app.modules.identity.deps import AuthContext
from app.modules.identity.models import User
from app.modules.quotations import service as quotations
from app.modules.quotations.schemas import OutcomeIn, QuotationIn, TemplateContent, TemplateIn

DATASET_NAME = "SpecRuby demo benchmarks (synthetic)"


def _context(db: Session, org_id: uuid.UUID, user_id: uuid.UUID, role: str) -> AuthContext:
    user = db.get(User, user_id)
    assert user is not None
    return AuthContext(user=user, organization_id=org_id, role=role, ip=None, request_id="seed-demo")


def seed_commercial(
    db: Session,
    org_id: uuid.UUID,
    owner_id: uuid.UUID,
    rfq_id: Callable[[int], uuid.UUID],
    premium_customer_id: uuid.UUID,
) -> list[str]:
    """RFQ 1 gets an issued quotation; RFQ 4 an accepted one. Both RFQs must be `approved` beforehand."""
    ctx = _context(db, org_id, owner_id, "org_owner")
    quotations.save_template(
        db,
        ctx,
        TemplateIn(
            name="Company standard (demo)",
            is_default=True,
            content=TemplateContent(intro="Thank you for your enquiry. We are pleased to quote as follows."),
        ),
    )
    quotations.save_template(
        db,
        ctx,
        TemplateIn(
            name="Key account format (demo)",
            customer_id=premium_customer_id,
            is_default=True,
            content=TemplateContent(
                heading="TECHNO-COMMERCIAL OFFER",
                intro="Dear {{contact_name}}, our offer for {{part_number}} Rev {{part_revision}} is below.",
                signature_label="For {{company_name}}",
                accent_color="#7a1f2b",
            ),
        ),
    )
    issued = []
    for number, accept in ((1, False), (4, True)):
        estimate = db.scalar(
            select(CostEstimate).where(CostEstimate.rfq_id == rfq_id(number), CostEstimate.status == "approved")
        )
        assert estimate is not None
        quote = quotations.create(db, ctx, rfq_id(number), QuotationIn(estimate_id=estimate.id))
        quotations.send(db, ctx, quote.id)
        if accept:
            quantity = quote.totals["options"][0]["quantity"]
            quotations.record_outcome(
                db, ctx, quote.id, OutcomeIn(outcome="accepted", accepted_quantity=quantity, note="Demo PO")
            )
        issued.append(quote.quote_number)

    linked = db.scalar(select(CostEstimate).where(CostEstimate.rfq_id == rfq_id(1), CostEstimate.status == "approved"))
    assert linked is not None
    assembly = assemblies.create(
        db,
        ctx,
        AssemblyIn(
            assembly_number="ASM-DEMO-01",
            name="Coupling assembly (demo)",
            items=[
                {
                    "key": "1",
                    "part_name": "Coupling flange",
                    "part_number": "FL-2290",
                    "quantity": 2,
                    "cost_source": "estimate",
                    "estimate_id": linked.id,
                    "estimate_quantity": linked.quantities[0],
                },
                {"key": "2", "part_name": "Fastener kit", "quantity": 1},
                {
                    "key": "3",
                    "parent_key": "2",
                    "part_name": "Hex bolt M10",
                    "quantity": 4,
                    "known_unit_cost": "9.50",
                    "cost_note": "demo supplier price",
                },
                {
                    "key": "4",
                    "parent_key": "2",
                    "part_name": "Spring washer M10",
                    "quantity": 4,
                    "known_unit_cost": "1.20",
                    "cost_note": "demo supplier price",
                },
            ],
            operations=[{"description": "Assemble and torque", "minutes": "12", "rate_per_hour": "300"}],
            other_costs=[{"description": "Packing", "amount": "35"}],
        ),
    )
    assemblies.save_estimate(db, ctx, assembly.id, AssemblyEstimateRequest(build_quantity=100))
    _seed_benchmarks(db, ctx, org_id)
    return issued


def _seed_benchmarks(db: Session, ctx: AuthContext, org_id: uuid.UUID) -> None:
    """Ranges invented around the demo masters' own rates: for showing the feature, not market data."""
    db.execute(delete(BenchmarkDataset).where(BenchmarkDataset.name == DATASET_NAME))
    dataset = benchmarks.create_dataset(
        db,
        ctx,
        benchmarks.DatasetIn(
            name=DATASET_NAME,
            source="Synthetic demo figures derived from the demo masters. Not market data.",
            collected_on=date.today(),
            is_demo=True,
        ),
    )
    rows: dict[tuple, benchmarks.RateRow] = {}

    def add(category: str, item: str, unit: str, base, route: str = "") -> None:
        for city, factor in (("Pune", 100), ("Chennai", 95)):
            typical = (base * factor / 100).quantize(base)
            rows[(category, city, item.casefold(), route, unit)] = benchmarks.RateRow(
                category=category,
                city=city,
                item=item,
                route=route,
                unit=unit,
                low=(typical * 85 / 100).quantize(base),
                typical=typical,
                high=(typical * 115 / 100).quantize(base),
            )

    for model, kind in ((Machine, "machine"), (Material, "material"), (SecondaryProcess, "process")):
        for master in db.scalars(select(model).where(model.organization_id == org_id)):
            rate = current_rate(db, org_id, kind, master.id)
            if rate is None:
                continue
            if kind == "machine":
                add("machine", master.machine_type, "per_hour", rate.hourly_rate, "series")
            elif kind == "material":
                add("material", master.grade, "per_kg", rate.rate_per_kg)
            else:
                add("process", master.name, master.rate_basis, rate.rate)
    benchmarks.set_rates(db, ctx, dataset.id, list(rows.values()))
    benchmarks.change_status(db, ctx, dataset.id, "published")
