from fastapi import APIRouter, Depends, HTTPException, status

from backend.app.api.dependencies import get_search_service
from backend.app.schemas.search_schema import (
    SearchRequestBody,
    SearchResponseBody,
)
from backend.app.services.ingestion.errors import IngestionError
from backend.app.services.retrieval.errors import SearchError
from backend.app.services.retrieval.hybrid_search import (
    HybridSearchService,
    SearchRequest,
)

router = APIRouter()

STATUS_BY_CODE = {
    "search_busy": status.HTTP_429_TOO_MANY_REQUESTS,
    "search_timeout": status.HTTP_504_GATEWAY_TIMEOUT,
    "retrieval_unavailable": status.HTTP_503_SERVICE_UNAVAILABLE,
    "embedding_failed": status.HTTP_503_SERVICE_UNAVAILABLE,
    "vector_store_failed": status.HTTP_503_SERVICE_UNAVAILABLE,
}


def _http_error(error: SearchError | IngestionError) -> HTTPException:
    return HTTPException(
        status_code=STATUS_BY_CODE.get(
            error.code, status.HTTP_500_INTERNAL_SERVER_ERROR
        ),
        detail={"code": error.code, "message": error.message},
    )


@router.post("/search", response_model=SearchResponseBody)
def search(
    body: SearchRequestBody,
    service: HybridSearchService = Depends(get_search_service),
) -> SearchResponseBody:
    try:
        response = service.search(
            SearchRequest(
                query=body.query,
                project_id=body.project_id,
                document_ids=(
                    tuple(body.document_ids) if body.document_ids else None
                ),
                limit=body.limit,
                rerank=body.rerank,
            )
        )
    except (SearchError, IngestionError) as error:
        raise _http_error(error) from error
    return SearchResponseBody.from_response(response)
