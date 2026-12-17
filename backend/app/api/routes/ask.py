import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from backend.app.api.dependencies import (
    get_answer_service,
    get_conversation_service,
)
from backend.app.schemas.ask_schema import (
    AskRequestBody,
    AskResponseBody,
    ConversationResponse,
)
from backend.app.services.answering.answer_service import (
    AnswerService,
    AskRequest,
)
from backend.app.services.answering.conversation_service import (
    ConversationService,
)
from backend.app.services.answering.errors import AnswerError
from backend.app.services.ingestion.errors import IngestionError
from backend.app.services.llm.errors import LLMError
from backend.app.services.retrieval.errors import SearchError

router = APIRouter()

STATUS_BY_CODE = {
    "conversation_not_found": status.HTTP_404_NOT_FOUND,
    "project_not_found": status.HTTP_404_NOT_FOUND,
    "conversation_full": status.HTTP_409_CONFLICT,
    "context_too_large": status.HTTP_422_UNPROCESSABLE_CONTENT,
    "search_busy": status.HTTP_429_TOO_MANY_REQUESTS,
    "llm_rate_limited": status.HTTP_429_TOO_MANY_REQUESTS,
    "search_timeout": status.HTTP_504_GATEWAY_TIMEOUT,
    "llm_timeout": status.HTTP_504_GATEWAY_TIMEOUT,
    "llm_invalid_response": status.HTTP_502_BAD_GATEWAY,
    "llm_not_configured": status.HTTP_503_SERVICE_UNAVAILABLE,
    "llm_unavailable": status.HTTP_503_SERVICE_UNAVAILABLE,
    "retrieval_unavailable": status.HTTP_503_SERVICE_UNAVAILABLE,
    "embedding_failed": status.HTTP_503_SERVICE_UNAVAILABLE,
    "vector_store_failed": status.HTTP_503_SERVICE_UNAVAILABLE,
}

Failure = AnswerError | LLMError | SearchError | IngestionError


def _http_error(error: Failure) -> HTTPException:
    return HTTPException(
        status_code=STATUS_BY_CODE.get(
            error.code, status.HTTP_500_INTERNAL_SERVER_ERROR
        ),
        detail={"code": error.code, "message": error.message},
    )


@router.post("/ask", response_model=AskResponseBody)
def ask(
    body: AskRequestBody,
    service: AnswerService = Depends(get_answer_service),
) -> AskResponseBody:
    try:
        result = service.ask(
            AskRequest(
                question=body.question,
                project_id=body.project_id,
                document_ids=(
                    tuple(body.document_ids) if body.document_ids else None
                ),
                conversation_id=body.conversation_id,
                rerank=body.rerank,
                max_output_tokens=body.max_output_tokens,
            )
        )
    except (AnswerError, LLMError, SearchError, IngestionError) as error:
        raise _http_error(error) from error
    return AskResponseBody.from_result(result)


@router.get("/conversations/{conversation_id}", response_model=ConversationResponse)
def get_conversation(
    conversation_id: uuid.UUID,
    project_id: Annotated[int, Query(ge=1)],
    service: ConversationService = Depends(get_conversation_service),
) -> ConversationResponse:
    try:
        return ConversationResponse.from_stored(
            service.get(conversation_id, project_id)
        )
    except AnswerError as error:
        raise _http_error(error) from error


@router.delete(
    "/conversations/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_conversation(
    conversation_id: uuid.UUID,
    project_id: Annotated[int, Query(ge=1)],
    service: ConversationService = Depends(get_conversation_service),
) -> Response:
    try:
        service.delete(conversation_id, project_id)
    except AnswerError as error:
        raise _http_error(error) from error
    return Response(status_code=status.HTTP_204_NO_CONTENT)
