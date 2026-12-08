from dataclasses import dataclass

from sqlalchemy import select

from backend.app.core.unit_of_work import SqlAlchemyUnitOfWork
from backend.app.models import ImplementationRecord
from backend.app.services.knowledge_service import (
    KnowledgeNotFoundError,
    KnowledgeService,
)

INTEGRATION_CLEANUP_ACTOR = "integration-test"
DATABASE = "devbridge_integration_test_db"

NOTHING_TO_CLEAN = "nothing_to_clean"
DELETED = "deleted"
NOT_FOUND = "not_found"
STILL_ACTIVE = "still_active"
UNEXPECTED_ACTOR = "unexpected_actor"
FAILED = "failed"


@dataclass(frozen=True)
class CleanupResult:
    """Outcome of cleaning up one test-created record.

    ``message`` is ``None`` when nothing needs attention. Only ``STILL_ACTIVE``
    and ``FAILED`` describe a record that may still be active in the database.
    """

    status: str
    message: str | None = None

    @property
    def may_have_leaked(self) -> bool:
        return self.status in {STILL_ACTIVE, FAILED}


def cleanup_integration_record(
    session_factory,
    record_id: int | None,
) -> CleanupResult:
    """Soft-delete exactly one record created by the current test.

    It never raises, so a cleanup problem cannot replace the original test
    failure. The outcome distinguishes a verified soft delete, a record that
    was not found, a record still active and a cleanup that raised.
    """

    if record_id is None:
        return CleanupResult(NOTHING_TO_CLEAN)

    try:
        with session_factory() as session:
            KnowledgeService(SqlAlchemyUnitOfWork(session)).delete_knowledge(
                record_id,
                deleted_by=INTEGRATION_CLEANUP_ACTOR,
            )
    except KnowledgeNotFoundError:
        return CleanupResult(
            NOT_FOUND,
            f"Integration test record id={record_id} was not found during "
            "cleanup. It did not leak, but something removed or changed it "
            "unexpectedly.",
        )
    except Exception as error:
        return CleanupResult(
            FAILED,
            f"Cleanup of integration test record id={record_id} raised "
            f"{type(error).__name__}; it may still be active in {DATABASE}. "
            "Check it manually.",
        )

    try:
        with session_factory() as session:
            record = session.scalar(
                select(ImplementationRecord).where(
                    ImplementationRecord.id == record_id
                )
            )
            if record is None:
                return CleanupResult(
                    NOT_FOUND,
                    f"Integration test record id={record_id} was not found "
                    "when verifying cleanup. It did not leak, but it is "
                    "missing unexpectedly.",
                )
            if record.is_deleted is not True:
                return CleanupResult(
                    STILL_ACTIVE,
                    f"Integration test record id={record_id} is still active "
                    f"after cleanup and has leaked into {DATABASE}. "
                    "Soft-delete it manually.",
                )
            if record.deleted_by != INTEGRATION_CLEANUP_ACTOR:
                return CleanupResult(
                    UNEXPECTED_ACTOR,
                    f"Integration test record id={record_id} is soft-deleted "
                    "but with an unexpected deleted_by value; it did not leak.",
                )
    except Exception as error:
        return CleanupResult(
            FAILED,
            f"Verifying cleanup of integration test record id={record_id} "
            f"raised {type(error).__name__}; it may still be active in "
            f"{DATABASE}. Check it manually.",
        )

    return CleanupResult(DELETED)
