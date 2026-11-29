import uuid
from typing import Literal

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.benchmarks import service
from app.modules.benchmarks.service import DatasetIn, DatasetOut, RateRow, RatesIn
from app.modules.identity.deps import AuthContext, require, require_platform_admin

router = APIRouter(tags=["benchmarks"])
admin_router = APIRouter(prefix="/admin/benchmark-datasets", tags=["platform-admin"])


@router.get("/benchmarks/datasets", response_model=list[DatasetOut])
def published_datasets(_: AuthContext = Depends(require("rfq:read")), db: Session = Depends(get_db)):
    return [service.dataset_out(db, d) for d in service.list_datasets(db, published_only=True)]


@router.get("/benchmarks/datasets/{dataset_id}/cities", response_model=list[str])
def dataset_cities(dataset_id: uuid.UUID, _: AuthContext = Depends(require("rfq:read")), db: Session = Depends(get_db)):
    service.get_dataset(db, dataset_id, published_only=True)
    return service.cities(db, dataset_id)


@router.get("/benchmarks/datasets/{dataset_id}/rates", response_model=list[RateRow])
def dataset_rates(
    dataset_id: uuid.UUID,
    _: AuthContext = Depends(require("rfq:read")),
    db: Session = Depends(get_db),
    category: Literal["machine", "material", "process"] | None = None,
    city: str | None = Query(default=None, max_length=100),
    q: str | None = Query(default=None, max_length=160),
):
    service.get_dataset(db, dataset_id, published_only=True)
    return service.query_rates(db, dataset_id, category=category, city=city, q=q)


@router.get("/estimates/{estimate_id}/benchmark")
def benchmark_estimate(
    estimate_id: uuid.UUID,
    ctx: AuthContext = Depends(require("rfq:read")),
    db: Session = Depends(get_db),
    city: str = Query(min_length=1, max_length=100),
    route: Literal["oem", "series", "prototype"] = "series",
    dataset_id: uuid.UUID | None = None,
):
    return service.compare_estimate(db, ctx, estimate_id, city=city, route=route, dataset_id=dataset_id)


# ── Platform admin ──────────────────────────────────────────────────────────
@admin_router.get("", response_model=list[DatasetOut])
def all_datasets(_: AuthContext = Depends(require_platform_admin), db: Session = Depends(get_db)):
    return [service.dataset_out(db, d) for d in service.list_datasets(db, published_only=False)]


@admin_router.post("", response_model=DatasetOut, status_code=status.HTTP_201_CREATED)
def create_dataset(data: DatasetIn, ctx: AuthContext = Depends(require_platform_admin), db: Session = Depends(get_db)):
    dataset = service.create_dataset(db, ctx, data)
    db.commit()
    return service.dataset_out(db, dataset)


@admin_router.put("/{dataset_id}/rates", response_model=DatasetOut)
def set_rates(
    dataset_id: uuid.UUID,
    data: RatesIn,
    ctx: AuthContext = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    dataset = service.set_rates(db, ctx, dataset_id, data.rates)
    db.commit()
    return service.dataset_out(db, dataset)


@admin_router.post("/{dataset_id}/import", response_model=DatasetOut)
def import_rates(
    dataset_id: uuid.UUID,
    file: UploadFile = File(...),
    ctx: AuthContext = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    rows = service.parse_csv(file.file.read(service.MAX_CSV_BYTES + 1))
    dataset = service.set_rates(db, ctx, dataset_id, rows)
    db.commit()
    return service.dataset_out(db, dataset)


@admin_router.post("/{dataset_id}/publish", response_model=DatasetOut)
def publish(dataset_id: uuid.UUID, ctx: AuthContext = Depends(require_platform_admin), db: Session = Depends(get_db)):
    dataset = service.change_status(db, ctx, dataset_id, "published")
    db.commit()
    return service.dataset_out(db, dataset)


@admin_router.post("/{dataset_id}/retire", response_model=DatasetOut)
def retire(dataset_id: uuid.UUID, ctx: AuthContext = Depends(require_platform_admin), db: Session = Depends(get_db)):
    dataset = service.change_status(db, ctx, dataset_id, "retired")
    db.commit()
    return service.dataset_out(db, dataset)


@admin_router.delete("/{dataset_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_dataset(
    dataset_id: uuid.UUID, ctx: AuthContext = Depends(require_platform_admin), db: Session = Depends(get_db)
):
    service.delete_draft(db, ctx, dataset_id)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
