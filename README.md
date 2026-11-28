# SpecRuby

Academic prototype for an AI-assisted manufacturing RFQ and cost-estimation system.

## Development stack

- React + Vite frontend
- FastAPI backend
- SQLAlchemy with SQLite for local development
- PostgreSQL configuration for Docker deployment
- Pytest for backend verification

## Quick start

```powershell
cd backend
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000
```

In another terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. The API documentation is at `http://localhost:8000/docs`.

## MVP scope

The first implementation provides RFQ creation, drawing/document metadata, deterministic demonstration
analysis, costing, feasibility, process planning, quotation generation, and assembly costing. Actual
AI drawing interpretation and CAD/engineering intelligence are not claimed as production-ready.
