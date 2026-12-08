from fastapi import APIRouter, Depends, HTTPException, status

from backend.app.api.dependencies import get_knowledge_service
from backend.app.core.actors import SYSTEM_ACTOR_ID
from backend.app.schemas.knowledge_schema import (
    CreateKnowledgeRequest,
    KnowledgeResponse,
    UpdateKnowledgeRequest,
)
from backend.app.services.knowledge_service import (
    KnowledgeNotFoundError,
    KnowledgeService,
)

router = APIRouter()


@router.post(
    "/knowledge",
    response_model=KnowledgeResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_knowledge(
    request: CreateKnowledgeRequest,
    service: KnowledgeService = Depends(get_knowledge_service),
) -> KnowledgeResponse:
    return service.create_knowledge(request)


@router.get(
    "/knowledge",
    response_model=list[KnowledgeResponse],
)
def get_all_knowledge(
    service: KnowledgeService = Depends(get_knowledge_service),
) -> list[KnowledgeResponse]:
    return service.get_all_knowledge()


@router.get(
    "/knowledge/{knowledge_id}",
    response_model=KnowledgeResponse,
)
def get_knowledge_by_id(
    knowledge_id: int,
    service: KnowledgeService = Depends(get_knowledge_service),
) -> KnowledgeResponse:
    try:
        return service.get_knowledge_by_id(knowledge_id)
    except KnowledgeNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error


@router.put(
    "/knowledge/{knowledge_id}",
    response_model=KnowledgeResponse,
)
def update_knowledge(
    knowledge_id: int,
    request: UpdateKnowledgeRequest,
    service: KnowledgeService = Depends(get_knowledge_service),
) -> KnowledgeResponse:
    try:
        return service.update_knowledge(knowledge_id, request)
    except KnowledgeNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error


@router.delete(
    "/knowledge/{knowledge_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_knowledge(
    knowledge_id: int,
    service: KnowledgeService = Depends(get_knowledge_service),
) -> None:
    try:
        service.delete_knowledge(
            knowledge_id,
            deleted_by=SYSTEM_ACTOR_ID,
        )
    except KnowledgeNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
