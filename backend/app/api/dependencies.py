from fastapi import Depends
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.core.unit_of_work import SqlAlchemyUnitOfWork
from backend.app.services.knowledge_service import KnowledgeService


def get_knowledge_service(
    db: Session = Depends(get_db),
) -> KnowledgeService:
    uow = SqlAlchemyUnitOfWork(db)
    return KnowledgeService(uow)
