from unittest.mock import Mock

from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_knowledge_service
from backend.app.core import database
from backend.app.core.unit_of_work import SqlAlchemyUnitOfWork


def test_get_db_closes_request_session(monkeypatch):
    session = Mock(spec=Session)
    monkeypatch.setattr(database, "SessionLocal", Mock(return_value=session))

    dependency = database.get_db()
    assert next(dependency) is session
    dependency.close()

    session.close.assert_called_once()


def test_knowledge_service_dependency_shares_request_session():
    session = Mock(spec=Session)

    service = get_knowledge_service(session)

    assert service.uow.session is session
    assert service.uow.knowledge.db is session
    assert service.uow.projects.db is session
    assert isinstance(service.uow, SqlAlchemyUnitOfWork)
