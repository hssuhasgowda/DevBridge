from collections.abc import Generator
from contextlib import contextmanager

from sqlalchemy.orm import Session

from backend.app.repositories.knowledge_repository import KnowledgeRepository
from backend.app.repositories.project_repository import ProjectRepository


class SqlAlchemyUnitOfWork:
    """Coordinate repositories and one transaction on a caller-owned session."""

    def __init__(self, session: Session):
        self.session = session
        self.knowledge = KnowledgeRepository(session)
        self.projects = ProjectRepository(session)

    @contextmanager
    def transaction(self) -> Generator[None]:
        """Commit on success and roll back exceptions without nesting."""

        if self.session.in_transaction():
            raise RuntimeError(
                "Cannot start a Unit of Work transaction while the session "
                "already has an active transaction."
            )

        with self.session.begin():
            yield
