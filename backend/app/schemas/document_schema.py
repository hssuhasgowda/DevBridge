from pydantic import BaseModel

from backend.app.services.document_ingestion_service import IngestionOutcome


class DocumentIngestionResponse(BaseModel):
    document_id: int
    version_number: int | None
    status: str
    decision: str | None
    chunk_count: int
    embedded: int
    reused: int
    deleted: int

    @classmethod
    def from_outcome(
        cls, outcome: IngestionOutcome
    ) -> DocumentIngestionResponse:
        return cls(
            document_id=outcome.document_id,
            version_number=outcome.version_number,
            status=outcome.status,
            decision=outcome.decision.value if outcome.decision else None,
            chunk_count=outcome.chunk_count,
            embedded=outcome.embedded,
            reused=outcome.reused,
            deleted=outcome.deleted,
        )
