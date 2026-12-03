
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.implementation_record import ImplementationRecord
from datetime import datetime, timezone

class KnowledgeRepository:

    def __init__(self, db: Session):
        self.db = db

    def add(self, knowledge_data: dict) -> ImplementationRecord:
        """Create and persist a knowledge record."""

        record = ImplementationRecord(**knowledge_data)

        try:
            self.db.add(record)
            self.db.commit()
            self.db.refresh(record)

            return record

        except Exception:
            self.db.rollback()
            raise

    def get_all(self) -> list[ImplementationRecord]:
        """Retrieve all active knowledge records."""

        statement = (
            select(ImplementationRecord)
            .where(ImplementationRecord.is_deleted.is_(False))
            .order_by(ImplementationRecord.id)
        )

        return list(self.db.scalars(statement).all())

    def get_by_id(
        self,
        knowledge_id: int
    ) -> ImplementationRecord | None:
        """Retrieve one active knowledge record by ID."""

        statement = select(ImplementationRecord).where(
            ImplementationRecord.id == knowledge_id,
            ImplementationRecord.is_deleted.is_(False)
        )

        return self.db.scalar(statement)

    def update(
        self,
        knowledge_id: int,
        knowledge_data: dict
    ) -> ImplementationRecord | None:
        """Update an existing active knowledge record."""

        record = self.get_by_id(knowledge_id)

        if record is None:
            return None

        try:
            for field, value in knowledge_data.items():
                setattr(record, field, value)

            self.db.commit()
            self.db.refresh(record)

            return record

        except Exception:
            self.db.rollback()
            raise


    def soft_delete(
        self,
        knowledge_id: int,
        deleted_by: str
    ) -> bool:
        """Soft-delete an active knowledge record."""

        record = self.get_by_id(knowledge_id)

        if record is None:
            return False

        try:
            record.is_deleted = True
            record.deleted_at = datetime.now(timezone.utc)
            record.deleted_by = deleted_by

            self.db.commit()
            self.db.refresh(record)

            return True

        except Exception:
            self.db.rollback()
            raise