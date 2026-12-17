from collections.abc import Collection, Mapping
from typing import Protocol
from uuid import UUID

from backend.app.core.config import settings
from backend.app.core.unit_of_work import SqlAlchemyUnitOfWork


class SearchCatalog(Protocol):
    """The PostgreSQL facts retrieval needs; the vector store has no say."""

    def project_names(self) -> Mapping[str, int]: ...

    def default_project_id(self) -> int | None: ...

    def eligible_chunks(
        self,
        chunk_ids: Collection[UUID],
        project_id: int,
        document_ids: Collection[int] | None,
    ) -> set[UUID]: ...


class DatabaseSearchCatalog:
    """``SearchCatalog`` over the existing repositories (read-only)."""

    def __init__(self, uow: SqlAlchemyUnitOfWork) -> None:
        self._uow = uow

    def project_names(self) -> Mapping[str, int]:
        return self._uow.projects.active_name_ids()

    def default_project_id(self) -> int | None:
        return self._uow.projects.get_active_id_by_name(settings.DEFAULT_PROJECT_NAME)

    def eligible_chunks(
        self,
        chunk_ids: Collection[UUID],
        project_id: int,
        document_ids: Collection[int] | None,
    ) -> set[UUID]:
        return self._uow.documents.eligible_chunk_ids(
            chunk_ids, project_id, document_ids
        )
