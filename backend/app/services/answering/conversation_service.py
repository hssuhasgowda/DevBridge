import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from backend.app.core.unit_of_work import SqlAlchemyUnitOfWork
from backend.app.services.answering.errors import ConversationNotFoundError


@dataclass(frozen=True)
class StoredMessage:
    sequence: int
    role: str
    content: str
    details: dict[str, Any] | None
    created_at: datetime


@dataclass(frozen=True)
class StoredConversation:
    id: uuid.UUID
    project_id: int
    summary: str | None
    messages: list[StoredMessage]


class ConversationService:
    """Read and delete stored conversations, always within one project."""

    def __init__(self, uow: SqlAlchemyUnitOfWork) -> None:
        self._uow = uow

    def get(self, conversation_id: uuid.UUID, project_id: int) -> StoredConversation:
        with self._uow.transaction():
            conversation = self._uow.conversations.get_active(
                conversation_id, project_id
            )
            if conversation is None:
                raise ConversationNotFoundError
            rows = self._uow.conversations.messages(conversation.id)
            return StoredConversation(
                id=conversation.id,
                project_id=conversation.project_id,
                summary=conversation.summary,
                messages=[
                    StoredMessage(
                        r.sequence, r.role, r.content, r.details, r.created_at
                    )
                    for r in rows
                ],
            )

    def delete(self, conversation_id: uuid.UUID, project_id: int) -> None:
        """Soft delete: hidden from reads and from later prompts. The rows
        stay in the database."""

        with self._uow.transaction():
            conversation = self._uow.conversations.get_active(
                conversation_id, project_id, lock=True
            )
            if conversation is None:
                raise ConversationNotFoundError
            self._uow.conversations.soft_delete(conversation)
