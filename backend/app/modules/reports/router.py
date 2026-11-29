from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.session import get_db
from app.modules.audit.service import record
from app.modules.identity.deps import AuthContext, require, require_platform_admin
from app.modules.reports import service

router = APIRouter(prefix="/reports", tags=["reports"])
admin_router = APIRouter(prefix="/admin", tags=["platform-admin"])
Format = Literal["json", "csv"]


def _respond(db: Session, ctx: AuthContext, name: str, report: dict, fmt: str):
    if fmt == "json":
        return report
    record(
        db,
        ctx,
        action="export",
        entity_type="report",
        entity_label=name,
        detail=f"Exported {len(report['rows'])} rows as CSV",
    )
    db.commit()
    return Response(
        "﻿" + service.to_csv(report["rows"]),  # BOM so Excel reads UTF-8
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}.csv"', "Cache-Control": "no-store"},
    )


def _period(
    start: date | None = Query(default=None, alias="from"), end: date | None = Query(default=None, alias="to")
) -> tuple[date | None, date | None]:
    if start and end and start > end:
        raise AppError("'from' must not be after 'to'", code="INVALID_INPUTS", status_code=422)
    if any(d and not 2000 <= d.year <= 2200 for d in (start, end)):
        raise AppError("Dates must be between 2000 and 2200", code="INVALID_INPUTS", status_code=422)
    return start, end


def _register(path: str, name: str, function) -> None:
    def endpoint(
        period: tuple = Depends(_period),
        fmt: Format = Query(default="json", alias="format"),
        ctx: AuthContext = Depends(require("rfq:read")),
        db: Session = Depends(get_db),
    ):
        return _respond(db, ctx, name, function(db, ctx, *period), fmt)

    router.add_api_route(path, endpoint, methods=["GET"], name=name)


_register("/win-loss", "win-loss", service.win_loss)
_register("/quoted-value", "quoted-value", service.quoted_value)
_register("/turnaround", "turnaround", service.turnaround)


@router.get("/part-numbers", response_model=list[str])
def part_numbers(ctx: AuthContext = Depends(require("rfq:read")), db: Session = Depends(get_db)):
    return service.part_numbers(db, ctx)


@router.get("/part-history")
def part_history(
    part_number: str = Query(min_length=1, max_length=100),
    fmt: Format = Query(default="json", alias="format"),
    ctx: AuthContext = Depends(require("rfq:read")),
    db: Session = Depends(get_db),
):
    return _respond(db, ctx, "part-history", service.part_history(db, ctx, part_number), fmt)


@admin_router.get("/analytics")
def platform_analytics(_: AuthContext = Depends(require_platform_admin), db: Session = Depends(get_db)):
    return service.platform_analytics(db)
