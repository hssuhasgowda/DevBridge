
from fastapi import Depends, FastAPI, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.repositories.knowledge_repository import KnowledgeRepository
from backend.app.schemas.knowledge_schema import (
    CreateKnowledgeRequest,
    UpdateKnowledgeRequest,
    KnowledgeResponse,
)
from backend.app.services.knowledge_service import (
    KnowledgeService,
    KnowledgeNotFoundError,
)


app = FastAPI(
    title="DevBridge API",
    description="Engineering Knowledge and Task Reuse Assistant",
    version="1.0.0",
)


def get_knowledge_service(
    db: Session = Depends(get_db)
) -> KnowledgeService:

    repository = KnowledgeRepository(db)

    return KnowledgeService(repository)


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "application": "DevBridge"
    }


@app.post(
    "/knowledge",
    response_model=KnowledgeResponse,
    status_code=status.HTTP_201_CREATED
)
def create_knowledge(
    request: CreateKnowledgeRequest,
    service: KnowledgeService = Depends(get_knowledge_service)
):
    return service.create_knowledge(request)


@app.get(
    "/knowledge",
    response_model=list[KnowledgeResponse]
)
def get_all_knowledge(
    service: KnowledgeService = Depends(get_knowledge_service)
):
    return service.get_all_knowledge()


@app.get(
    "/knowledge/{knowledge_id}",
    response_model=KnowledgeResponse
)
def get_knowledge_by_id(
    knowledge_id: int,
    service: KnowledgeService = Depends(get_knowledge_service)
):
    try:
        return service.get_knowledge_by_id(knowledge_id)

    except KnowledgeNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error)
        ) from error


@app.put(
    "/knowledge/{knowledge_id}",
    response_model=KnowledgeResponse
)
def update_knowledge(
    knowledge_id: int,
    request: UpdateKnowledgeRequest,
    service: KnowledgeService = Depends(get_knowledge_service)
):
    try:
        return service.update_knowledge(knowledge_id, request)

    except KnowledgeNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error)
        ) from error


@app.delete(
    "/knowledge/{knowledge_id}",
    status_code=status.HTTP_204_NO_CONTENT
)
def delete_knowledge(
    knowledge_id: int,
    service: KnowledgeService = Depends(get_knowledge_service)
):
    try:
        service.delete_knowledge(
            knowledge_id,
            deleted_by="developer@example.com"
        )

    except KnowledgeNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error)
        ) from error
