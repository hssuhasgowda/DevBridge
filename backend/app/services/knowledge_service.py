
from backend.app.core.config import settings
from backend.app.repositories.knowledge_repository import KnowledgeRepository
from backend.app.schemas.knowledge_schema import (
    CreateKnowledgeRequest,
    UpdateKnowledgeRequest,
    KnowledgeResponse,
)


class KnowledgeNotFoundError(Exception):
    pass


class KnowledgeService:

    def __init__(self, repository: KnowledgeRepository):
        self.repository = repository

    def create_knowledge(
        self,
        request: CreateKnowledgeRequest
    ) -> KnowledgeResponse:

        knowledge_data = request.model_dump()
        knowledge_data["project_id"] = settings.DEFAULT_PROJECT_ID

        record = self.repository.add(knowledge_data)

        return KnowledgeResponse.model_validate(record)

    def get_all_knowledge(self) -> list[KnowledgeResponse]:

        records = self.repository.get_all()

        return [
            KnowledgeResponse.model_validate(record)
            for record in records
        ]

    def get_knowledge_by_id(
        self,
        knowledge_id: int
    ) -> KnowledgeResponse:

        record = self.repository.get_by_id(knowledge_id)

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

        knowledge_data = request.model_dump()

        record = self.repository.update(
            knowledge_id,
            knowledge_data
        )

        if record is None:
            raise KnowledgeNotFoundError(
                f"Knowledge record with ID {knowledge_id} was not found"
            )

        return KnowledgeResponse.model_validate(record)

    def delete_knowledge(
        self,
        knowledge_id: int,
        deleted_by: str
    ) -> None:
        """Soft-delete an existing knowledge record."""

        deleted = self.repository.soft_delete(
            knowledge_id,
            deleted_by
        )

        if not deleted:
            raise KnowledgeNotFoundError(
                f"Knowledge record with ID {knowledge_id} was not found"
            )
