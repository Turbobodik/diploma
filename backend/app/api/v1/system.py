from pathlib import Path

from fastapi import APIRouter, Response

from app.core.config import settings
from app.core.metrics import render_prometheus_metrics
from app.models.schemas import ErrorOut, HealthOut

router = APIRouter(tags=["system"])


@router.get(
    "/health",
    response_model=HealthOut,
    summary="Service health and active ML configuration",
    openapi_extra={"security": []},
    responses={
        400: {"model": ErrorOut, "description": "Malformed request"},
        500: {"model": ErrorOut, "description": "Internal service error"},
    },
)
def health() -> HealthOut:
    if settings.groq_api_key:
        active_backend = f"{settings.ml_backend}+groq"
        active_nli = f"groq:{settings.groq_model}"
    elif settings.llm_api_key:
        active_backend = f"{settings.ml_backend}+llm"
        active_nli = f"llm:{settings.llm_model}"
    elif settings.gemini_api_key:
        active_backend = f"{settings.ml_backend}+gemini"
        active_nli = f"gemini:{settings.gemini_model}"
    elif settings.local_llm_model_path:
        active_backend = f"{settings.ml_backend}+local-llm"
        active_nli = f"local-llm:{Path(settings.local_llm_model_path).stem}"
    else:
        active_backend = settings.ml_backend
        active_nli = settings.nli_model
    return HealthOut(
        status="ok",
        version="1.0.0",
        ml_backend=active_backend,
        embedding_model=settings.embedding_model,
        nli_model=active_nli,
    )


@router.get(
    "/metrics",
    summary="Prometheus instrumentation metrics",
    openapi_extra={"security": []},
    responses={
        200: {
            "description": "Prometheus text exposition format metrics",
            "content": {"text/plain": {"example": "# HELP factmap_http_requests_total Total HTTP requests\n"}},
        },
        400: {"model": ErrorOut, "description": "Malformed request"},
    },
)
def metrics() -> Response:
    payload, content_type = render_prometheus_metrics()
    return Response(content=payload, media_type=content_type)
