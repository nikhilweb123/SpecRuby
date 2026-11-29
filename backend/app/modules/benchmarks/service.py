"""Benchmark datasets and estimate-vs-benchmark comparison.

Matching is exact (ignoring case and surrounding spaces) on city, item name, route and unit. Nothing is
fuzzy-matched or converted: a line with no exact benchmark is reported as "no benchmark".
"""

import csv
import io
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, ConflictError, NotFoundError
from app.modules.audit.service import record
from app.modules.benchmarks.models import BenchmarkDataset, BenchmarkRate
from app.modules.costing.models import Machine, Material, SecondaryProcess
from app.modules.costing.service import get_estimate
from app.modules.identity.deps import AuthContext
from engines.benchmarks.compare import compare_rate

MAX_ROWS = 20_000
MAX_CSV_BYTES = 2 * 1024 * 1024
CSV_COLUMNS = ("category", "city", "item", "route", "unit", "low", "typical", "high")
UNITS = {"machine": ("per_hour",), "material": ("per_kg",), "process": ("per_piece", "per_kg", "per_batch")}


class DatasetIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    source: str = Field(min_length=3, max_length=300)
    collected_on: date
    is_demo: bool = False


class RateRow(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, from_attributes=True)

    category: Literal["machine", "material", "process"]
    city: str = Field(min_length=1, max_length=100)
    item: str = Field(min_length=1, max_length=160)
    route: Literal["", "oem", "series", "prototype"] = ""
    unit: Literal["per_hour", "per_kg", "per_piece", "per_batch"]
    low: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    typical: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    high: Decimal = Field(ge=0, max_digits=14, decimal_places=2)

    @model_validator(mode="after")
    def consistent(self) -> "RateRow":
        if not self.low <= self.typical <= self.high:
            raise ValueError("needs low ≤ typical ≤ high")
        if self.unit not in UNITS[self.category]:
            raise ValueError(f"unit for {self.category} must be {' or '.join(UNITS[self.category])}")
        if (self.category == "machine") != bool(self.route):
            raise ValueError("route is required for machine rows and must be empty for others")
        return self


class RatesIn(BaseModel):
    rates: list[RateRow] = Field(min_length=1, max_length=MAX_ROWS)


class DatasetOut(DatasetIn):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: str
    published_at: datetime | None
    row_count: int = 0


def dataset_out(db: Session, dataset: BenchmarkDataset) -> DatasetOut:
    out = DatasetOut.model_validate(dataset)
    out.row_count = db.scalar(
        select(func.count()).select_from(BenchmarkRate).where(BenchmarkRate.dataset_id == dataset.id)
    )
    return out


def list_datasets(db: Session, *, published_only: bool) -> list[BenchmarkDataset]:
    query = select(BenchmarkDataset)
    if published_only:
        query = query.where(BenchmarkDataset.status == "published")
    # Real data first, then the most recently collected.
    return list(
        db.scalars(
            query.order_by(BenchmarkDataset.is_demo, BenchmarkDataset.collected_on.desc(), BenchmarkDataset.name)
        )
    )


def get_dataset(db: Session, dataset_id: uuid.UUID, *, published_only: bool = False, lock: bool = False):
    query = select(BenchmarkDataset).where(BenchmarkDataset.id == dataset_id)
    dataset = db.scalar(query.with_for_update() if lock else query)
    if dataset is None or (published_only and dataset.status != "published"):
        raise NotFoundError("Benchmark dataset not found", code="DATASET_NOT_FOUND")
    return dataset


def _audit(db: Session, ctx: AuthContext, dataset: BenchmarkDataset, action: str, detail: str) -> None:
    record(
        db,
        ctx,
        action=action,
        entity_type="benchmark_dataset",
        entity_id=dataset.id,
        entity_label=dataset.name,
        detail=detail,
    )


def create_dataset(db: Session, ctx: AuthContext, data: DatasetIn) -> BenchmarkDataset:
    if db.scalar(select(BenchmarkDataset.id).where(BenchmarkDataset.name == data.name)):
        raise ConflictError("A dataset with this name already exists", code="NAME_TAKEN")
    dataset = BenchmarkDataset(**data.model_dump(), status="draft", created_by=ctx.user.id)
    db.add(dataset)
    db.flush()
    _audit(db, ctx, dataset, "create", "Benchmark dataset created")
    return dataset


def _draft(db: Session, dataset_id: uuid.UUID) -> BenchmarkDataset:
    dataset = get_dataset(db, dataset_id, lock=True)
    if dataset.status != "draft":
        raise ConflictError(f"A {dataset.status} dataset can't be changed", code="NOT_DRAFT")
    return dataset


def set_rates(db: Session, ctx: AuthContext, dataset_id: uuid.UUID, rows: list[RateRow]) -> BenchmarkDataset:
    """Replace all rows of a draft dataset."""
    dataset = _draft(db, dataset_id)
    db.execute(delete(BenchmarkRate).where(BenchmarkRate.dataset_id == dataset.id))
    seen: set[tuple] = set()
    for row in rows:
        key = (row.category, row.city.casefold(), row.item.casefold(), row.route, row.unit)
        if key in seen:
            raise AppError(
                f"Duplicate row: {row.category} {row.item} in {row.city}", code="DUPLICATE_ROWS", status_code=422
            )
        seen.add(key)
        db.add(BenchmarkRate(dataset_id=dataset.id, **row.model_dump()))
    try:
        db.flush()
    except IntegrityError as exc:
        raise AppError("Duplicate rows", code="DUPLICATE_ROWS", status_code=422) from exc
    _audit(db, ctx, dataset, "import", f"{len(rows)} benchmark rows loaded")
    return dataset


def parse_csv(content: bytes) -> list[RateRow]:
    def fail(message: str, problems: list[str] | None = None) -> AppError:
        return AppError(message, code="IMPORT_FAILED", status_code=422, details={"problems": problems or [message]})

    if len(content) > MAX_CSV_BYTES:
        raise fail("The file is larger than 2 MB")
    try:
        reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig"), newline=""))
        header = [h.strip().lower() for h in (reader.fieldnames or [])]
        absent = [c for c in CSV_COLUMNS if c not in header]
        if absent:
            raise fail(f"Missing column(s): {', '.join(absent)}")
        reader.fieldnames = header
        rows, problems = [], []
        for number, raw in enumerate(reader, start=2):
            if number > MAX_ROWS + 1:
                raise fail(f"At most {MAX_ROWS} rows")
            try:
                rows.append(RateRow(**{c: (raw.get(c) or "").strip() for c in CSV_COLUMNS}))
            except (ValidationError, InvalidOperation) as exc:
                message = exc.errors()[0]["msg"] if isinstance(exc, ValidationError) else "invalid number"
                problems.append(f"Row {number}: {message}")
    except (UnicodeDecodeError, csv.Error) as exc:
        raise fail("Save the file as UTF-8 CSV") from exc
    if problems:
        raise fail(f"{len(problems)} problem(s) in the file", problems[:100])
    if not rows:
        raise fail("The file has no rows")
    return rows


def change_status(db: Session, ctx: AuthContext, dataset_id: uuid.UUID, to: str) -> BenchmarkDataset:
    dataset = get_dataset(db, dataset_id, lock=True)
    allowed = {"published": "draft", "retired": "published"}
    if dataset.status != allowed[to]:
        raise ConflictError(f"A {dataset.status} dataset can't be {to}", code="INVALID_TRANSITION")
    if to == "published":
        if not db.scalar(select(BenchmarkRate.id).where(BenchmarkRate.dataset_id == dataset.id).limit(1)):
            raise ConflictError("Load benchmark rows before publishing", code="PRECONDITION")
        dataset.published_at = datetime.now(UTC)
    dataset.status = to
    _audit(db, ctx, dataset, "status", f"Dataset {to}")
    return dataset


def delete_draft(db: Session, ctx: AuthContext, dataset_id: uuid.UUID) -> None:
    dataset = _draft(db, dataset_id)
    _audit(db, ctx, dataset, "delete", "Draft dataset deleted")
    db.delete(dataset)


def query_rates(
    db: Session,
    dataset_id: uuid.UUID,
    *,
    category: str | None = None,
    city: str | None = None,
    q: str | None = None,
) -> list[BenchmarkRate]:
    query = select(BenchmarkRate).where(BenchmarkRate.dataset_id == dataset_id)
    if category:
        query = query.where(BenchmarkRate.category == category)
    if city:
        query = query.where(func.lower(BenchmarkRate.city) == city.strip().lower())
    if q and q.strip():
        query = query.where(BenchmarkRate.item.icontains(q.strip(), autoescape=True))
    return list(
        db.scalars(
            query.order_by(BenchmarkRate.category, BenchmarkRate.item, BenchmarkRate.city, BenchmarkRate.route).limit(
                1000
            )
        )
    )


def cities(db: Session, dataset_id: uuid.UUID) -> list[str]:
    return list(
        db.scalars(
            select(BenchmarkRate.city)
            .where(BenchmarkRate.dataset_id == dataset_id)
            .distinct()
            .order_by(BenchmarkRate.city)
        )
    )


def compare_estimate(
    db: Session,
    ctx: AuthContext,
    estimate_id: uuid.UUID,
    *,
    city: str,
    route: str,
    dataset_id: uuid.UUID | None,
) -> dict:
    """Compare the rates an estimate actually used (its snapshot) with one dataset."""
    estimate = get_estimate(db, ctx, estimate_id)
    if dataset_id:
        dataset = get_dataset(db, dataset_id, published_only=True)
    else:
        published = list_datasets(db, published_only=True)
        if not published:
            raise NotFoundError("No benchmark data has been published yet", code="NO_BENCHMARK_DATA")
        dataset = published[0]

    index = {
        (r.category, r.item.strip().casefold(), r.route, r.unit): r
        for r in db.scalars(
            select(BenchmarkRate).where(
                BenchmarkRate.dataset_id == dataset.id, func.lower(BenchmarkRate.city) == city.strip().lower()
            )
        )
    }

    def master_name(model, master_id: str | None, attribute: str) -> str | None:
        # Deleted masters are still looked up: old estimates refer to them.
        if not master_id:
            return None
        return db.scalar(
            select(getattr(model, attribute)).where(
                model.id == uuid.UUID(master_id), model.organization_id == ctx.org_id
            )
        )

    lines = []

    def add(category: str, label: str, item: str | None, line_route: str, unit: str, value: str | None) -> None:
        if value is None:
            return
        row = index.get((category, (item or "").strip().casefold(), line_route, unit)) if item else None
        line = {
            "category": category,
            "label": label,
            "item": item,
            "unit": unit,
            "value": value,
            "position": "no_benchmark",
            "low": None,
            "typical": None,
            "high": None,
            "difference": None,
            "difference_pct": None,
        }
        if row is not None:
            result = compare_rate(Decimal(value), row.low, row.typical, row.high)
            line.update(
                position=result.position,
                low=format(row.low, "f"),
                typical=format(row.typical, "f"),
                high=format(row.high, "f"),
                difference=format(result.difference, "f"),
                difference_pct=None if result.difference_pct is None else format(result.difference_pct, "f"),
            )
        lines.append(line)

    inputs = estimate.inputs
    material = inputs["material"]
    add(
        "material",
        material["description"],
        master_name(Material, material.get("material_id"), "grade"),
        "",
        "per_kg",
        material.get("rate_per_kg"),
    )
    for op in inputs["operations"]:
        add(
            "machine",
            op["description"],
            master_name(Machine, op.get("machine_id"), "machine_type"),
            route,
            "per_hour",
            op.get("machine_rate_per_hour"),
        )
    for process in inputs.get("secondary", []):
        add(
            "process",
            process["description"],
            master_name(SecondaryProcess, process.get("process_id"), "name"),
            "",
            process["basis"],
            process.get("rate"),
        )
    return {
        "dataset": dataset_out(db, dataset).model_dump(mode="json"),
        "city": city.strip(),
        "route": route,
        "estimate_version": estimate.version,
        "lines": lines,
        "matched": sum(1 for x in lines if x["position"] != "no_benchmark"),
    }
