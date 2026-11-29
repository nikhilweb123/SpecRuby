import uuid

from fastapi import APIRouter, Depends, File, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.assemblies import service, xlsx
from app.modules.assemblies.schemas import (
    AssemblyEstimateOut,
    AssemblyEstimateRequest,
    AssemblyIn,
    AssemblyOut,
    AssemblyUpdate,
    LinkableEstimate,
)
from app.modules.identity.deps import AuthContext, require

router = APIRouter(tags=["assemblies"])
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.get("/assemblies", response_model=list[AssemblyOut])
def list_assemblies(ctx: AuthContext = Depends(require("rfq:read")), db: Session = Depends(get_db)):
    return [service.to_out(db, a) for a in service.list_assemblies(db, ctx)]


@router.get("/assemblies/linkable-estimates", response_model=list[LinkableEstimate])
def linkable(ctx: AuthContext = Depends(require("rfq:read")), db: Session = Depends(get_db)):
    return service.linkable_estimates(db, ctx)


@router.get("/assemblies/import-template")
def import_template(_: AuthContext = Depends(require("rfq:write"))):
    return Response(
        xlsx.template_workbook(),
        media_type=XLSX,
        headers={"Content-Disposition": 'attachment; filename="bom-import-template.xlsx"'},
    )


@router.post("/assemblies", response_model=AssemblyOut, status_code=status.HTTP_201_CREATED)
def create_assembly(data: AssemblyIn, ctx: AuthContext = Depends(require("rfq:write")), db: Session = Depends(get_db)):
    assembly = service.create(db, ctx, data)
    db.commit()
    return service.to_out(db, assembly)


@router.get("/assemblies/{assembly_id}", response_model=AssemblyOut)
def get_assembly(
    assembly_id: uuid.UUID, ctx: AuthContext = Depends(require("rfq:read")), db: Session = Depends(get_db)
):
    return service.to_out(db, service.get_assembly(db, ctx, assembly_id))


@router.put("/assemblies/{assembly_id}", response_model=AssemblyOut)
def update_assembly(
    assembly_id: uuid.UUID,
    data: AssemblyUpdate,
    ctx: AuthContext = Depends(require("rfq:write")),
    db: Session = Depends(get_db),
):
    assembly = service.update(db, ctx, assembly_id, data)
    db.commit()
    return service.to_out(db, assembly)


@router.delete("/assemblies/{assembly_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_assembly(
    assembly_id: uuid.UUID, ctx: AuthContext = Depends(require("rfq:write")), db: Session = Depends(get_db)
):
    service.delete(db, ctx, assembly_id)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/assemblies/{assembly_id}/import", response_model=AssemblyOut)
def import_bom(
    assembly_id: uuid.UUID,
    file: UploadFile = File(...),
    ctx: AuthContext = Depends(require("rfq:write")),
    db: Session = Depends(get_db),
):
    service.get_assembly(db, ctx, assembly_id)  # 404 before reading the upload
    items = xlsx.parse_bom(file.file.read(xlsx.MAX_FILE_BYTES + 1))
    assembly = service.replace_items(db, ctx, assembly_id, items)
    db.commit()
    return service.to_out(db, assembly)


@router.post("/assemblies/{assembly_id}/estimates/preview")
def preview_estimate(
    assembly_id: uuid.UUID,
    data: AssemblyEstimateRequest,
    ctx: AuthContext = Depends(require("rfq:write")),
    db: Session = Depends(get_db),
):
    inputs, result = service.calculate(db, ctx, service.get_assembly(db, ctx, assembly_id), data.build_quantity)
    return {"inputs": inputs, "result": result}


@router.post("/assemblies/{assembly_id}/estimates", response_model=AssemblyEstimateOut, status_code=201)
def save_estimate(
    assembly_id: uuid.UUID,
    data: AssemblyEstimateRequest,
    ctx: AuthContext = Depends(require("rfq:write")),
    db: Session = Depends(get_db),
):
    estimate = service.save_estimate(db, ctx, assembly_id, data)
    db.commit()
    return service.estimate_out(db, estimate)


@router.get("/assemblies/{assembly_id}/estimates", response_model=list[AssemblyEstimateOut])
def list_estimates(
    assembly_id: uuid.UUID, ctx: AuthContext = Depends(require("rfq:read")), db: Session = Depends(get_db)
):
    return [service.estimate_out(db, e) for e in service.list_estimates(db, ctx, assembly_id)]


@router.post("/assembly-estimates/{estimate_id}/approve", response_model=AssemblyEstimateOut)
def approve_estimate(
    estimate_id: uuid.UUID, ctx: AuthContext = Depends(require("engineering:approve")), db: Session = Depends(get_db)
):
    estimate = service.approve(db, ctx, estimate_id)
    db.commit()
    return service.estimate_out(db, estimate)
