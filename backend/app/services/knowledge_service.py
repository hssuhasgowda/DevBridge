
from backend.app.core.config import settings
from backend.app.core.unit_of_work import SqlAlchemyUnitOfWork
from backend.app.schemas.knowledge_schema import (
    CreateKnowledgeRequest,
    KnowledgeResponse,
    UpdateKnowledgeRequest,
)
from backend.app.services.exceptions import DefaultProjectNotFoundError


class KnowledgeNotFoundError(Exception):
    pass


class KnowledgeService:

    def __init__(self, uow: SqlAlchemyUnitOfWork):
        self.uow = uow

    def create_knowledge(
        self,
        request: CreateKnowledgeRequest
    ) -> KnowledgeResponse:

        with self.uow.transaction():
            project_id = self.uow.projects.get_active_id_by_name(
                settings.DEFAULT_PROJECT_NAME
            )
            if project_id is None:
                raise DefaultProjectNotFoundError

            knowledge_data = request.model_dump()
            knowledge_data["project_id"] = project_id
            record = self.uow.knowledge.add(knowledge_data)
            response = KnowledgeResponse.model_validate(record)

        return response

    def get_all_knowledge(self) -> list[KnowledgeResponse]:

        records = self.uow.knowledge.get_all()

        return [
            KnowledgeResponse.model_validate(record)
            for record in records
        ]

    def get_knowledge_by_id(
        self,
        knowledge_id: int
    ) -> KnowledgeResponse:

        record = self.uow.knowledge.get_by_id(knowledge_id)

        if record is None:
            raise KnowledgeNotFoundError(
                f"Knowledge record with ID {knowledge_id} was not found"
            )

        return KnowledgeResponse.model_validate(record)

    def update_knowledge(
        self,
        knowledge_id: int,
        request: UpdateKnowledgeRequest
    ) -> KnowledgeResponse:
        """Update an existing knowledge record."""

        with self.uow.transaction():
            record = self.uow.knowledge.update(
                knowledge_id,
                request.model_dump(),
            )

            if record is None:
                raise KnowledgeNotFoundError(
                    f"Knowledge record with ID {knowledge_id} was not found"
                )

            response = KnowledgeResponse.model_validate(record)

        return response

    def delete_knowledge(
        self,
        knowledge_id: int,
        deleted_by: str
    ) -> None:
        """Soft-delete an existing knowledge record."""

        with self.uow.transaction():
            deleted = self.uow.knowledge.soft_delete(
                knowledge_id,
                deleted_by,
            )

            if not deleted:
                raise KnowledgeNotFoundError(
                    f"Knowledge record with ID {knowledge_id} was not found"
                )
