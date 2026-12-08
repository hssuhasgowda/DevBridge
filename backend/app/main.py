import logging

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from backend.app.api.routes.health import router as health_router
from backend.app.api.routes.knowledge import router as knowledge_router
from backend.app.services.exceptions import DefaultProjectNotFoundError

logger = logging.getLogger(__name__)


app = FastAPI(
    title="DevBridge API",
    description="Engineering Knowledge and Task Reuse Assistant",
    version="1.0.0",
)

app.include_router(health_router)
app.include_router(knowledge_router)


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
