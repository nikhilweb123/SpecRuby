"""FastAPI application factory."""

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.modules.analysis.router import router as analysis_router
from app.modules.assemblies.router import router as assemblies_router
from app.modules.benchmarks.router import admin_router as benchmarks_admin_router
from app.modules.benchmarks.router import router as benchmarks_router
from app.modules.costing.router import router as costing_router
from app.modules.documents.router import router as documents_router
from app.modules.engineering.router import router as engineering_router
from app.modules.identity.router import auth_router, org_router
from app.modules.quotations.router import router as quotations_router
from app.modules.reports.router import admin_router as reports_admin_router
from app.modules.reports.router import router as reports_router
from app.modules.rfqs.router import router as rfqs_router
from app.modules.subscriptions.router import admin_router
from app.modules.subscriptions.router import router as subscription_router
from app.modules.system.router import router as system_router

API_PREFIX = "/api/v1"


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)

    docs_enabled = not settings.is_production
    app = FastAPI(
        title="SpecRuby API",
        version="0.2.0",
        description="Manufacturing RFQ automation and cost estimation",
        docs_url=f"{API_PREFIX}/docs" if docs_enabled else None,
        redoc_url=None,
        openapi_url=f"{API_PREFIX}/openapi.json" if docs_enabled else None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(RequestContextMiddleware)  # added last = outermost
    register_error_handlers(app)

    api = APIRouter(prefix=API_PREFIX)
    api.include_router(system_router)
    api.include_router(auth_router)
    api.include_router(org_router)
    api.include_router(rfqs_router)
    api.include_router(documents_router)
    api.include_router(analysis_router)
    api.include_router(costing_router)
    api.include_router(engineering_router)
    api.include_router(quotations_router)
    api.include_router(assemblies_router)
    api.include_router(benchmarks_router)
    api.include_router(benchmarks_admin_router)
    api.include_router(reports_router)
    api.include_router(reports_admin_router)
    api.include_router(subscription_router)
    api.include_router(admin_router)
    app.include_router(api)
    return app


app = create_app()
