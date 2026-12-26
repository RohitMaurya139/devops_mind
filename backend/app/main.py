"""FastAPI application entrypoint for DevOpsMind."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.auth import router as auth_router
from app.api.v1.health import router as health_router
from app.api.v1.incidents import router as incidents_router
from app.api.v1.integrations import router as integrations_router
from app.api.v1.investigations import router as investigations_router
from app.api.v1.knowledge import router as knowledge_router
from app.api.v1.llm import router as llm_router
from app.api.v1.logs import router as logs_router
from app.api.v1.projects import router as projects_router
from app.core.config import get_settings
from app.core.logging import configure_logging


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = get_settings()
    configure_logging(settings.log_level)

    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Multi-LLM Agentic AI-powered DevOps Incident Investigation and Response Platform."
        ),
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    application.include_router(health_router, prefix=settings.api_prefix)
    application.include_router(auth_router, prefix=settings.api_prefix)
    application.include_router(projects_router, prefix=settings.api_prefix)
    application.include_router(incidents_router, prefix=settings.api_prefix)
    application.include_router(logs_router, prefix=settings.api_prefix)
    application.include_router(llm_router, prefix=settings.api_prefix)
    application.include_router(knowledge_router, prefix=settings.api_prefix)
    application.include_router(integrations_router, prefix=settings.api_prefix)
    application.include_router(investigations_router, prefix=settings.api_prefix)
    return application


app = create_app()
