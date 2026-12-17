import logging

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.core.unit_of_work import SqlAlchemyUnitOfWork
from backend.app.services.answering.answer_service import AnswerService
from backend.app.services.answering.conversation_service import (
    ConversationService,
)
from backend.app.services.document_ingestion_service import (
    DocumentIngestionService,
)
from backend.app.services.knowledge_service import KnowledgeService
from backend.app.services.retrieval.catalog import DatabaseSearchCatalog
from backend.app.services.retrieval.hybrid_search import HybridSearchService

logger = logging.getLogger(__name__)


def get_knowledge_service(
    db: Session = Depends(get_db),
) -> KnowledgeService:
    uow = SqlAlchemyUnitOfWork(db)
    return KnowledgeService(uow)


def get_ingestion_service(
    request: Request,
    db: Session = Depends(get_db),
) -> DocumentIngestionService:
    try:
        components = request.app.state.ingestion_runtime.components()
    except Exception as error:
        logger.error(
            "Ingestion components could not be loaded (%s).",
            type(error).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "ingestion_unavailable",
                "message": "Document ingestion is not available.",
            },
        ) from None
    return DocumentIngestionService(
        SqlAlchemyUnitOfWork(db),
        components.embedder,
        components.store,
        prepare=components.prepare,
        gate=components.gate,
    )


def get_search_service(
    request: Request,
    db: Session = Depends(get_db),
) -> HybridSearchService:
    runtime = request.app.state.ingestion_runtime
    try:
        components = runtime.components()
    except Exception as error:
        logger.error(
            "Search components could not be loaded (%s).",
            type(error).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "retrieval_unavailable",
                "message": "Search is temporarily unavailable.",
            },
        ) from None
    return HybridSearchService(
        embedder=components.embedder,
        index=components.store,
        catalog=DatabaseSearchCatalog(SqlAlchemyUnitOfWork(db)),
        reranker=runtime.reranker,
        executor=runtime.search_executor(),
        gate=runtime.search_gate(),
    )


def get_conversation_service(
    db: Session = Depends(get_db),
) -> ConversationService:
    return ConversationService(SqlAlchemyUnitOfWork(db))


def get_answer_service(
    request: Request,
    db: Session = Depends(get_db),
) -> AnswerService:
    runtime = request.app.state.ingestion_runtime
    if runtime.llm_provider() is None:
        # Fail before loading the embedding and reranking models.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "llm_not_configured",
                "message": "Answer generation is not configured.",
            },
        )
    search = get_search_service(request, db)
    uow = SqlAlchemyUnitOfWork(db)
    return AnswerService(
        uow=uow,
        search=search,
        provider=runtime.llm_provider,
        counter=runtime.token_counter(),
        gate=runtime.ask_gate(),
    )
