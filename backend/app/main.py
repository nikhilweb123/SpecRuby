import os
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import Base, engine, get_db
from app.models import CostEstimate, Document, RFQ
from app.schemas import (
    AssemblyCostRequest,
    AssemblyCostResponse,
    CostRequest,
    CostResponse,
    DocumentResponse,
    DrawingAnalysisResponse,
    FeasibilityRequest,
    FeasibilityResponse,
    ProcessPlanResponse,
    RFQCreate,
    RFQResponse,
)

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="SpecRuby API",
    description="Core RFQ analysis and manufacturing cost-estimation prototype",
    version="0.1.0",
)

allowed_origins = os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in allowed_origins],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "SpecRuby"}


@app.post("/api/rfqs", response_model=RFQResponse, status_code=201)
def create_rfq(payload: RFQCreate, db: Session = Depends(get_db)):
    rfq = RFQ(**payload.model_dump())
    db.add(rfq)
    db.commit()
    db.refresh(rfq)
    return rfq


@app.get("/api/rfqs", response_model=list[RFQResponse])
def list_rfqs(db: Session = Depends(get_db)):
    return db.scalars(select(RFQ).order_by(RFQ.created_at.desc())).all()


@app.get("/api/rfqs/{rfq_id}", response_model=RFQResponse)
def get_rfq(rfq_id: int, db: Session = Depends(get_db)):
    rfq = db.get(RFQ, rfq_id)
    if not rfq:
        raise HTTPException(status_code=404, detail="RFQ not found")
    return rfq


@app.post("/api/rfqs/{rfq_id}/documents", response_model=DocumentResponse)
async def upload_document(
    rfq_id: int,
    document_type: str = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    if not db.get(RFQ, rfq_id):
        raise HTTPException(status_code=404, detail="RFQ not found")

    allowed_types = {
        "application/pdf",
        "image/png",
        "image/jpeg",
        "application/vnd.ms-excel",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/octet-stream",
    }
    if file.content_type not in allowed_types:
        raise HTTPException(status_code=415, detail="Unsupported document format")

    content = await file.read()
    document = Document(
        rfq_id=rfq_id,
        filename=Path(file.filename or "unnamed").name,
        document_type=document_type,
        content_type=file.content_type,
        size_bytes=len(content),
    )
    db.add(document)
    db.commit()
    db.refresh(document)
    return document


@app.get("/api/rfqs/{rfq_id}/documents", response_model=list[DocumentResponse])
def list_documents(rfq_id: int, db: Session = Depends(get_db)):
    if not db.get(RFQ, rfq_id):
        raise HTTPException(status_code=404, detail="RFQ not found")
    return db.scalars(select(Document).where(Document.rfq_id == rfq_id)).all()


@app.post("/api/rfqs/{rfq_id}/analysis", response_model=DrawingAnalysisResponse)
def analyze_drawing(rfq_id: int, db: Session = Depends(get_db)):
    rfq = db.get(RFQ, rfq_id)
    if not rfq:
        raise HTTPException(status_code=404, detail="RFQ not found")
    return DrawingAnalysisResponse(
        rfq_id=rfq_id,
        status="demonstration-analysis",
        detected_items=[
            "Drawing/document upload received",
            f"Part name: {rfq.part_name}",
            f"Declared material: {rfq.material or 'not provided'}",
        ],
        missing_or_unclear=[
            "Dimensions not yet verified",
            "Tolerances and surface finishes require engineering review",
            "Manufacturing drawing gaps must be confirmed by a qualified engineer",
        ],
        suggested_clarifications=[
            "Upload a readable PDF or CAD drawing",
            "Confirm material grade and heat treatment",
            "Confirm critical dimensions and tolerances",
        ],
        disclaimer="This rule-based prototype does not perform verified AI/CAD interpretation.",
    )


@app.post("/api/rfqs/{rfq_id}/cost", response_model=CostResponse)
def calculate_cost(rfq_id: int, payload: CostRequest, db: Session = Depends(get_db)):
    if not db.get(RFQ, rfq_id):
        raise HTTPException(status_code=404, detail="RFQ not found")

    material_cost = payload.material_rate * payload.weight_kg
    machine_cost = payload.machine_rate * payload.machine_hours
    setup_cost = payload.machine_rate * payload.setup_hours
    before_overhead = material_cost + machine_cost + setup_cost + payload.secondary_cost
    overhead_cost = before_overhead * payload.overhead_percent / 100
    before_profit = before_overhead + overhead_cost
    profit_cost = before_profit * payload.profit_percent / 100
    total_cost = before_profit + profit_cost

    estimate = CostEstimate(
        rfq_id=rfq_id,
        material_cost=round(material_cost, 2),
        machine_cost=round(machine_cost, 2),
        setup_cost=round(setup_cost, 2),
        secondary_cost=round(payload.secondary_cost, 2),
        overhead_cost=round(overhead_cost, 2),
        profit_cost=round(profit_cost, 2),
        total_cost=round(total_cost, 2),
    )
    db.add(estimate)
    db.commit()
    db.refresh(estimate)
    return estimate


@app.post("/api/rfqs/{rfq_id}/feasibility", response_model=FeasibilityResponse)
def assess_feasibility(rfq_id: int, payload: FeasibilityRequest, db: Session = Depends(get_db)):
    if not db.get(RFQ, rfq_id):
        raise HTTPException(status_code=404, detail="RFQ not found")
    available = {machine.lower() for machine in payload.available_machines}
    matched = []
    unsupported = []
    for operation in payload.required_operations:
        operation_lower = operation.lower()
        if any(machine in operation_lower or operation_lower in machine for machine in available):
            matched.append(operation)
        else:
            unsupported.append(operation)
    return FeasibilityResponse(
        rfq_id=rfq_id,
        feasible=not unsupported,
        matched_operations=matched,
        unsupported_operations=unsupported,
        recommendations=[
            "Add a qualified backup machine or outsource unsupported operations"
            if unsupported
            else "Proceed with engineering verification",
        ],
    )


@app.get("/api/rfqs/{rfq_id}/process-plan", response_model=ProcessPlanResponse)
def process_plan(rfq_id: int, db: Session = Depends(get_db)):
    rfq = db.get(RFQ, rfq_id)
    if not rfq:
        raise HTTPException(status_code=404, detail="RFQ not found")
    return ProcessPlanResponse(
        rfq_id=rfq_id,
        operations=["Incoming material inspection", "Material setup", "Machining", "Deburring", "Final inspection"],
        cutting_tools=["Tool list to be confirmed after drawing review"],
        gauges=["Gauge list to be confirmed from critical dimensions"],
        quality_checks=["Dimensional inspection", "Surface-finish inspection", "Material traceability"],
        missing_resources=["Verified drawing", "Material grade", "Production tolerances"],
    )


@app.post("/api/assemblies/cost", response_model=AssemblyCostResponse)
def assembly_cost(payload: AssemblyCostRequest):
    breakdown = []
    total = 0.0
    warnings = []
    for part in payload.parts:
        cost = part.known_cost
        if cost is None:
            cost = 0.0
            warnings.append(f"Cost not provided for {part.part_name}; set to zero")
        line_total = cost * part.quantity
        total += line_total
        breakdown.append({
            "part_name": part.part_name,
            "quantity": part.quantity,
            "known_cost": cost,
            "line_total": round(line_total, 2),
        })
    return AssemblyCostResponse(
        assembly_cost=round(total, 2),
        part_breakdown=breakdown,
        warnings=warnings,
    )
