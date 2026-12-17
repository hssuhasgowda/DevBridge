import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models.conversation import Conversation, ConversationMessage


class ConversationRepository:
    """Database access for conversations. Never commits."""

    def __init__(self, db: Session):
        self.db = db

    def create(self, project_id: int) -> Conversation:
        conversation = Conversation(id=uuid.uuid4(), project_id=project_id)
        self.db.add(conversation)
        self.db.flush()
        return conversation

    def get_active(
        self,
        conversation_id: uuid.UUID,
        project_id: int | None,
        *,
        lock: bool = False,
    ) -> Conversation | None:
        """The conversation if it exists, is not deleted and (when given)
        belongs to the project. A wrong project looks the same as a missing
        conversation."""

        statement = select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.is_deleted.is_(False),
        )
        if project_id is not None:
            statement = statement.where(Conversation.project_id == project_id)
        if lock:
            statement = statement.with_for_update()
        return self.db.scalars(statement).one_or_none()

    def messages(self, conversation_id: uuid.UUID) -> list[ConversationMessage]:
        return list(
            self.db.scalars(
                select(ConversationMessage)
                .where(ConversationMessage.conversation_id == conversation_id)
                .order_by(ConversationMessage.sequence)
            )
        )

    def last_sequence(self, conversation_id: uuid.UUID) -> int:
        return (
            self.db.scalar(
                select(func.max(ConversationMessage.sequence)).where(
                    ConversationMessage.conversation_id == conversation_id
                )
            )
            or 0
        )

    def append(
        self,
        conversation_id: uuid.UUID,
        turns: Sequence[tuple[str, str, dict[str, Any] | None]],
    ) -> list[ConversationMessage]:
        """Add (role, content, details) turns after the current last one."""

        sequence = self.last_sequence(conversation_id)
        rows = []
        for role, content, details in turns:
            sequence += 1
            row = ConversationMessage(
                conversation_id=conversation_id,
                sequence=sequence,
                role=role,
                content=content,
                details=details,
            )
            self.db.add(row)
            rows.append(row)
        self.db.flush()
        return rows

    def set_summary(
        self, conversation: Conversation, summary: str, through: int
    ) -> None:
        conversation.summary = summary
        conversation.summarised_through = through
        self.db.flush()

    def soft_delete(self, conversation: Conversation) -> None:
        conversation.is_deleted = True
        conversation.deleted_at = datetime.now(UTC)
        self.db.flush()
