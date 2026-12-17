import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from backend.app.api.routes.ask import router as ask_router
from backend.app.api.routes.documents import router as documents_router
from backend.app.api.routes.health import router as health_router
from backend.app.api.routes.knowledge import router as knowledge_router
from backend.app.api.routes.search import router as search_router
from backend.app.core.config import settings
from backend.app.services.exceptions import DefaultProjectNotFoundError
from backend.app.services.ingestion.runtime import IngestionRuntime

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    # The runtime owns the embedding model and Qdrant client. It loads them
    # once (on first ingestion, or now when EMBEDDING_PRELOAD=1).
    runtime = IngestionRuntime()
    application.state.ingestion_runtime = runtime
    if settings.EMBEDDING_PRELOAD:
        runtime.components()
    try:
        yield
    finally:
        runtime.close()


app = FastAPI(
    lifespan=lifespan,
    title="DevBridge API",
    description="Engineering Knowledge and Task Reuse Assistant",
    version="1.0.0",
)

app.include_router(health_router)
app.include_router(knowledge_router)
app.include_router(documents_router)
app.include_router(search_router)
app.include_router(ask_router)


@app.exception_handler(DefaultProjectNotFoundError)
async def default_project_not_found_handler(
    _request: Request,
    _error: DefaultProjectNotFoundError,
) -> JSONResponse:
    logger.error(
        "Default project resolution failed. Restore an active project "
        "matching DEFAULT_PROJECT_NAME before creating knowledge."
    )
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "detail": {
                "code": "default_project_not_found",
                "message": "The configured default project is unavailable.",
            }
        },
    )
