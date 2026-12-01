"""Management commands.

    python -m app.cli seed-demo [--reset]   create the fictional demo company (refused in production)
    python -m app.cli make-platform-admin EMAIL

Demo ids are fixed so the browser-side demo modules (frontend/src/demo/seed.ts) attach to the same RFQs.
"""

import argparse
import sys
import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app import operator_tools
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import hash_password
from app.core.storage import get_storage
from app.db.session import get_sessionmaker
from app.modules.analysis.models import AnalysisFinding, AnalysisJob, ExtractedTextSpan, PartCharacteristic
from app.modules.audit.models import AuditLog
from app.modules.documents.demo_files import synthetic_dxf, synthetic_pdf, synthetic_scanned_pdf, synthetic_step
from app.modules.documents.models import Document
from app.modules.identity.models import ROLES, Membership, Organization, User
from app.modules.rfqs.models import Customer, Rfq, RfqStatusHistory
from app.modules.subscriptions.models import CreditEntry, Subscription
from app.modules.subscriptions.service import plan_by_code


def _id(prefix: int, n: int) -> uuid.UUID:
    return uuid.UUID(f"{prefix:08d}-0000-4000-8000-{n:012d}")


DEMO_ORG_ID = _id(40000000, 1)
DEMO_PASSWORD = "demo123"  # noqa: S105 (published demo credential, refused in production)
DEMO_USERS = [  # (n, email, name, role)
    (1, "owner@demo.example.com", "Asha Menon", "org_owner"),
    (2, "admin@demo.example.com", "Rahul Iyer", "org_admin"),
    (3, "engineer@demo.example.com", "Priya Nair", "engineer"),
    (4, "estimator@demo.example.com", "Vikram Desai", "estimator"),
    (5, "viewer@demo.example.com", "Neha Joshi", "viewer"),
]
PLATFORM_ADMIN = (6, "platform@demo.example.com", "SpecRuby Support")
CUSTOMERS = [  # (n, name, code, city, premium, contact, email)
    (1, "Kaveri Drivetrain Systems (Demo)", "KDS", "Chennai", True, "R. Subramanian", "purchase@kaveri.example.com"),
    (2, "Sahyadri Hydraulics (Demo)", "SHY", "Pune", False, "M. Kulkarni", "rfq@sahyadri.example.com"),
    (3, "Narmada Agro Equipment (Demo)", "NAE", "Indore", False, "A. Verma", "sourcing@narmada.example.com"),
    (4, "Vindhya Pumps & Valves (Demo)", "VPV", "Coimbatore", True, "K. Raman", "buyers@vindhya.example.com"),
]
# (n, customer, part, number, rev, family, qty, due_in_days, status, created_days_ago, assignee, notes)
RFQS = [
    (
        1,
        1,
        "Coupling flange",
        "FL-2290",
        "C",
        "flange",
        [500],
        -10,
        "quoted",
        19,
        4,
        "Annual volume ~6,000. Zinc plating per customer standard QS-114.",
    ),
    (
        2,
        1,
        "Output drive shaft",
        "DS-4410",
        "B",
        "shaft",
        [1000, 2500],
        4,
        "approved",
        10,
        4,
        "Case carburised journals. Customer asked for PPAP level 3.",
    ),
    (
        3,
        2,
        "Hydraulic manifold block",
        "HM-118",
        "A",
        "housing",
        [200],
        9,
        "in_review",
        3,
        3,
        "Drawing received as a scan. Several callouts are hard to read.",
    ),
    (4, 3, "Pivot bush", "BU-77", "D", "bush", [2000], -14, "won", 17, 4, "Repeat part, previous supplier closed."),
    (5, 4, "Motor mounting bracket", "BR-305", "A", "bracket", [300, 1000], 12, "in_analysis", 1, 3, ""),
    (
        6,
        4,
        "Impeller housing cover",
        "IH-020",
        "B",
        "housing",
        [150],
        20,
        "draft",
        0,
        None,
        "Waiting for drawings from customer.",
    ),
    (
        7,
        3,
        "Gearbox spacer",
        "SP-12",
        "A",
        "other",
        [5000],
        -25,
        "cancelled",
        26,
        None,
        "Customer withdrew the enquiry.",
    ),
]
PATHS = {  # status → path from draft (for history)
    "draft": [],
    "in_analysis": ["in_analysis"],
    "in_review": ["in_analysis", "in_review"],
    "approved": ["in_analysis", "in_review", "costed", "approved"],
    "quoted": ["in_analysis", "in_review", "costed", "approved", "quoted"],
    "won": ["in_analysis", "in_review", "costed", "approved", "quoted", "won"],
    "cancelled": ["cancelled"],
}


# (n, rfq, kind, filename, lines) — text mirrors the demo analysis callouts; files are synthetic
DOCUMENTS = [
    (
        1,
        1,
        "drawing_pdf",
        "FL-2290_RevC.pdf",
        [
            "Coupling flange FL-2290 Rev C",
            "MATL: EN8 (080M40)",
            "OD Ø114 ±0.1",
            "Bore Ø40 H7  Ra 1.6",
            "Thickness 28 ±0.05",
            "4X Ø11 THRU EQ SP ON PCD Ø90",
            "Zn 8-12µm + yellow passivation",
        ],
    ),
    (
        2,
        1,
        "customer_standard",
        "KDS_QS-114_Zinc_Plating.pdf",
        ["Customer standard QS-114: zinc plating", "Zn 8-12µm + yellow passivation"],
    ),
    (
        3,
        2,
        "drawing_pdf",
        "DS-4410_RevB.pdf",
        [
            "Output drive shaft DS-4410 Rev B",
            "20MnCr5 CASE CARB.",
            "Journal Ø35 k6  Ra 0.4",
            "58-62 HRC ECD 0.8-1.2",
            "NOTE 5: FORGED PREFORM WT 4.2 KG",
        ],
    ),
    (4, 2, "step_model", "DS-4410_RevB.step", []),
    (
        5,
        3,
        "drawing_pdf",
        "HM-118_scan.pdf",
        [
            "Hydraulic manifold block HM-118 Rev A",
            "AL 6061-T6",
            "NOTE 3: MATERIAL EN AW-6082",
            "120 x 80 x 60",
            "Ø20 H8",
            "4X M18x1.5",
        ],
    ),
    (6, 3, "customer_standard", "SHY_Port_Standard_HS-07.pdf", ["Customer standard HS-07: hydraulic ports"]),
    (7, 4, "drawing_pdf", "BU-77_RevD.pdf", ["Pivot bush BU-77 Rev D", "CuSn12", "OD Ø45 r6", "ID Ø35 H7"]),
    (8, 5, "drawing_pdf", "BR-305_RevA.pdf", ["Motor mounting bracket BR-305 Rev A"]),
    (9, 5, "dxf", "BR-305_RevA.dxf", []),
]


def _demo_file(kind: str, filename: str, lines: list[str]) -> bytes:
    if kind == "step_model":
        return synthetic_step(filename)
    if kind == "dxf":
        return synthetic_dxf(filename)
    if "_scan" in filename:  # image-only PDF: exercises the OCR path like a real scanner copy
        return synthetic_scanned_pdf(filename, lines)
    return synthetic_pdf(filename, lines)


def _wipe(db: Session) -> None:
    storage = get_storage()
    for key in db.scalars(select(Document.object_key).where(Document.organization_id == DEMO_ORG_ID)):
        storage.delete(key)
    from app.modules.assemblies.models import Assembly, AssemblyEstimate
    from app.modules.costing.models import (
        CostEstimate,
        CuttingTool,
        Gauge,
        Machine,
        MachineRate,
        Material,
        MaterialRate,
        ProcessRate,
        SecondaryProcess,
    )
    from app.modules.engineering.models import FeasibilityReport, ProcessPlan, QualityPlan, VaveProposal
    from app.modules.quotations.models import Quotation, QuotationSequence, QuotationTemplate
    from app.modules.subscriptions.models import PlanChangeRequest

    for key_column in (Quotation.pdf_object_key, Quotation.xlsx_object_key):
        for key in db.scalars(select(key_column).where(Quotation.organization_id == DEMO_ORG_ID)):
            if key:
                storage.delete(key)
    for model in (
        Quotation,
        QuotationTemplate,
        QuotationSequence,
        AssemblyEstimate,
        Assembly,
        PlanChangeRequest,
        VaveProposal,
        FeasibilityReport,
        QualityPlan,
        ProcessPlan,
        CostEstimate,
        Gauge,
        MachineRate,
        MaterialRate,
        ProcessRate,
        Machine,
        Material,
        SecondaryProcess,
        CuttingTool,
        AnalysisFinding,
        PartCharacteristic,
        ExtractedTextSpan,
        AnalysisJob,
    ):
        db.execute(delete(model).where(model.organization_id == DEMO_ORG_ID))
    db.execute(delete(Document).where(Document.organization_id == DEMO_ORG_ID))
    for model in (AuditLog, RfqStatusHistory, Rfq, Customer, CreditEntry, Subscription, Membership):
        db.execute(delete(model).where(model.organization_id == DEMO_ORG_ID))
    db.execute(delete(Organization).where(Organization.id == DEMO_ORG_ID))
    ids = [_id(30000000, n) for n, *_ in DEMO_USERS] + [_id(30000000, PLATFORM_ADMIN[0])]
    # Benchmark datasets are platform-wide: drop the demo one and detach any other made by a demo user.
    from app.modules.benchmarks.models import BenchmarkDataset
    from app.modules.quotations.demo_seed import DATASET_NAME

    db.execute(delete(BenchmarkDataset).where(BenchmarkDataset.name == DATASET_NAME))
    db.execute(update(BenchmarkDataset).where(BenchmarkDataset.created_by.in_(ids)).values(created_by=None))
    db.execute(delete(AuditLog).where(AuditLog.actor_user_id.in_(ids), AuditLog.organization_id.is_(None)))
    db.execute(delete(User).where(User.id.in_(ids)))


def seed_demo(db: Session, reset: bool) -> str:
    if get_settings().is_production:
        raise SystemExit("Refusing to seed demo data in production.")
    if db.get(Organization, DEMO_ORG_ID) is not None:
        if not reset:
            return "Demo organisation already exists (use --reset to recreate it)."
        _wipe(db)
        db.flush()
    now = datetime.now(UTC)
    org = Organization(
        id=DEMO_ORG_ID,
        name="Demo Precision Components (Demo)",
        legal_name="Demo Precision Components Pvt Ltd",
        gstin="27AAACD0000D1Z0",
        address="Plot 00, Demo Industrial Area",
        city="Pune",
        referral_code="DEMO0001",
        rfq_sequence=1007,
        settings={
            "gst_pct": "18",
            "quote_validity_days": 30,
            "default_overhead_pct": "12",
            "default_margin_pct": "15",
            "default_rejection_pct": "2",
            "default_wastage_pct": "2",
            "quote_terms": "Prices ex-works, packing included. Payment 45 days from invoice. "
            "Delivery 4–5 weeks from PO and drawing sign-off. Raw material prices "
            "valid for the quotation period only.",
        },
    )
    db.add(org)
    pw = hash_password(DEMO_PASSWORD)
    for n, email, name, _role in DEMO_USERS:
        db.add(User(id=_id(30000000, n), email=email, full_name=name, password_hash=pw))
    n, email, name = PLATFORM_ADMIN
    db.add(User(id=_id(30000000, n), email=email, full_name=name, password_hash=pw, is_platform_admin=True))
    db.flush()
    for n, _email, _name, role in DEMO_USERS:
        db.add(Membership(organization_id=org.id, user_id=_id(30000000, n), role=role))
    growth = plan_by_code(db, "growth")
    db.add(
        Subscription(
            organization_id=org.id,
            plan_id=growth.id,
            status="active",
            period_start=now - timedelta(days=27),
            period_end=now + timedelta(days=3),
        )
    )
    for days, delta, reason, note in [
        (27, 500, "plan_grant", "Growth plan – monthly credits"),
        (20, 50, "referral", "Referral: Demo Forge Works registered"),
        (7, 200, "purchase", "Credit pack (200)"),
        (18, -10, "analysis", "Drawing analysis – RFQ-1001"),
        (16, -10, "analysis", "Drawing analysis – RFQ-1004"),
        (9, -10, "analysis", "Drawing analysis – RFQ-1002"),
        (2, -10, "analysis", "Drawing analysis – RFQ-1003"),
    ]:
        db.add(
            CreditEntry(
                organization_id=org.id, delta=delta, reason=reason, note=note, created_at=now - timedelta(days=days)
            )
        )
    for n, name, code, city, premium, contact, mail in CUSTOMERS:
        db.add(
            Customer(
                id=_id(10000000, n),
                organization_id=org.id,
                name=name,
                code=code,
                city=city,
                is_premium=premium,
                contact_name=contact,
                contact_email=mail,
            )
        )
    db.flush()
    owner_id = _id(30000000, 1)
    for n, cust, part, number, rev, family, qty, due, status, ago, assignee, notes in RFQS:
        created = now - timedelta(days=ago)
        rfq = Rfq(
            id=_id(20000000, n),
            organization_id=org.id,
            rfq_number=f"RFQ-{1000 + n}",
            customer_id=_id(10000000, cust),
            part_name=part,
            part_number=number,
            part_revision=rev,
            part_family=family,
            quantities=qty,
            due_date=date.today() + timedelta(days=due),
            status=status,
            notes=notes,
            assigned_to=_id(30000000, assignee) if assignee else None,
            created_by=owner_id,
            created_at=created,
            updated_at=created,
        )
        if status in ("quoted", "won"):
            rfq.status = "approved"
        db.add(rfq)
        db.flush()
        previous = None
        for seq, to in enumerate(["draft", *PATHS[rfq.status]]):
            db.add(
                RfqStatusHistory(
                    organization_id=org.id,
                    rfq_id=rfq.id,
                    from_status=previous,
                    to_status=to,
                    changed_by=owner_id,
                    sequence=seq,
                    created_at=created + timedelta(hours=seq),
                )
            )
            previous = to
        db.add(
            AuditLog(
                organization_id=org.id,
                actor_user_id=owner_id,
                actor_name="Asha Menon",
                action="create",
                entity_type="rfq",
                entity_id=rfq.id,
                entity_label=rfq.rfq_number,
                detail=f"Created RFQ for {part} {number} (demo seed)",
                created_at=created,
            )
        )
    _seed_documents(db, org.id, owner_id, now)
    from app.modules.costing.demo_seed import seed_estimates, seed_masters

    seed_masters(db, org.id, owner_id)
    engineer = db.get(User, _id(30000000, 3))
    prices = seed_estimates(db, org.id, engineer, lambda n: _id(20000000, n))
    db.flush()
    analysed = _analyse_demo_drawings(db, org.id, owner_id)
    from app.modules.engineering.demo_seed import seed_engineering, seed_gauges

    seed_gauges(db, org.id)
    engineer = db.get(User, _id(30000000, 3))
    verdicts = seed_engineering(db, org.id, engineer, lambda n: _id(20000000, n))
    from app.modules.quotations.demo_seed import seed_commercial

    issued = seed_commercial(db, org.id, owner_id, lambda n: _id(20000000, n), _id(10000000, 1))
    db.commit()
    checked = ", ".join(f"RFQ-{1000 + n} {v}" for n, v in verdicts.items())
    priced = "; ".join(f"RFQ-{1000 + n} INR {p['price_per_piece']}/pc x {p['quantity']}" for n, p in prices.items())
    return (
        f"Demo organisation created ({analysed} drawings analysed by the real pipeline; approved estimates: "
        f"{priced}; feasibility: {checked}; quotations {', '.join(issued)}). "
        "Sign in as owner@demo.example.com / demo123."
    )


def _analyse_demo_drawings(db: Session, org_id: uuid.UUID, owner_id: uuid.UUID) -> int:
    """Run the real analysis pipeline on the demo drawings (no credits charged; results stay pending review)."""
    from app.modules.analysis.service import ANALYSABLE_KINDS, run_job

    db.flush()
    by_rfq: dict[uuid.UUID, list[uuid.UUID]] = {}
    for doc in db.scalars(
        select(Document).where(Document.organization_id == org_id, Document.kind.in_(ANALYSABLE_KINDS))
    ):
        by_rfq.setdefault(doc.rfq_id, []).append(doc.id)
    jobs = []
    for rfq_id, doc_ids in by_rfq.items():
        job = AnalysisJob(
            organization_id=org_id,
            rfq_id=rfq_id,
            document_ids=doc_ids,
            status="queued",
            credits_charged=0,
            requested_by=owner_id,
            methods=[],
            warnings=[],
        )
        db.add(job)
        jobs.append(job)
    db.commit()
    for job in jobs:
        run_job(db, job.id)
    return sum(len(d) for d in by_rfq.values())


def _seed_documents(db: Session, org_id: uuid.UUID, owner_id: uuid.UUID, now: datetime) -> None:
    import hashlib

    from app.modules.documents.sniff import TYPE_EXTENSIONS, detect_type

    storage = get_storage()
    for n, rfq_n, kind, filename, lines in DOCUMENTS:
        data = _demo_file(kind, filename, lines)
        detected = detect_type(data)
        assert detected is not None
        doc_id, rfq_id = _id(60000000, n), _id(20000000, rfq_n)
        key = f"org/{org_id}/rfq/{rfq_id}/{doc_id}"
        storage.put(key, data)
        created = next(now - timedelta(days=ago) for m, *_, ago, _a, _n in RFQS if m == rfq_n)
        db.add(
            Document(
                id=doc_id,
                organization_id=org_id,
                rfq_id=rfq_id,
                kind=kind,
                original_filename=filename,
                detected_type=detected,
                content_type=TYPE_EXTENSIONS[detected][1],
                size_bytes=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
                object_key=key,
                revision=1,
                uploaded_by=owner_id,
                created_at=created,
                updated_at=created,
            )
        )


def make_platform_admin(db: Session, email: str) -> str:
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        raise SystemExit(f"No user with email {email}")
    user.is_platform_admin = True
    return f"{email} is now a platform admin."


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    seed = sub.add_parser("seed-demo")
    seed.add_argument("--reset", action="store_true")
    admin = sub.add_parser("make-platform-admin")
    admin.add_argument("email")
    member = sub.add_parser("add-member", help="create an account (no email service yet)")
    member.add_argument("owner_email")
    member.add_argument("email")
    member.add_argument("full_name")
    member.add_argument("role", choices=ROLES)
    reset = sub.add_parser("reset-password", help="set a new generated password")
    reset.add_argument("email")
    args = parser.parse_args(argv)
    with get_sessionmaker()() as db:
        try:
            if args.command == "seed-demo":
                message = seed_demo(db, args.reset)
            elif args.command == "make-platform-admin":
                message = make_platform_admin(db, args.email)
            elif args.command == "add-member":
                password = operator_tools.add_member(db, args.owner_email, args.email, args.full_name, args.role)
                message = f"Account created for {args.email}. Password (shown once): {password}"
            else:
                password = operator_tools.reset_password(db, args.email)
                message = f"New password for {args.email} (shown once): {password}"
        except (operator_tools.OperatorError, AppError) as exc:
            raise SystemExit(f"Error: {exc}") from exc
        db.commit()
    print(message)


if __name__ == "__main__":
    main(sys.argv[1:])
