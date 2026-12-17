import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.app.core.config import settings
from backend.app.services.answering.answer_service import AskResult, Citation
from backend.app.services.answering.conversation_service import (
    StoredConversation,
)


class AskRequestBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            min_length=1,
            max_length=settings.ASK_MAX_QUESTION_CHARS,
        ),
    ]
    project_id: int | None = Field(default=None, ge=1)
    document_ids: list[Annotated[int, Field(ge=1)]] | None = Field(
        default=None, min_length=1, max_length=50
    )
    conversation_id: uuid.UUID | None = None
    rerank: bool = True
    max_output_tokens: int | None = Field(default=None, ge=16, le=8192)


class CitationResponse(BaseModel):
    source_id: str
    document_id: int
    document_version: int
    chunk_id: uuid.UUID
    project_id: int
    document_name: str
    page_start: int
    page_end: int
    heading: str | None
    excerpt: str
    retrieval_sources: list[str]
    matched_identifiers: list[str]
    fusion_rank: int
    reranker_score: float | None

    @classmethod
    def from_citation(cls, c: Citation) -> CitationResponse:
        return cls(
            source_id=c.source_id,
            document_id=c.document_id,
            document_version=c.document_version,
            chunk_id=c.chunk_id,
            project_id=c.project_id,
            document_name=c.document_name,
            page_start=c.page_start,
            page_end=c.page_end,
            heading=c.heading,
            excerpt=c.excerpt,
            retrieval_sources=list(c.retrieval_sources),
            matched_identifiers=list(c.matched_identifiers),
            fusion_rank=c.fusion_rank,
            reranker_score=c.reranker_score,
        )


class AskResponseBody(BaseModel):
    conversation_id: uuid.UUID
    project_id: int
    status: str
    reason: str | None
    answer: str
    citations: list[CitationResponse]
    related_sources: list[CitationResponse]
    retrieval: dict[str, Any]
    generation: dict[str, Any]
    degraded: list[str]

    @classmethod
    def from_result(cls, r: AskResult) -> AskResponseBody:
        return cls(
            conversation_id=r.conversation_id,
            project_id=r.project_id,
            status=r.status,
            reason=r.reason,
            answer=r.answer,
            citations=[CitationResponse.from_citation(c) for c in r.citations],
            related_sources=[
                CitationResponse.from_citation(c) for c in r.related_sources
            ],
            retrieval=r.retrieval,
            generation=r.generation,
            degraded=r.degraded,
        )


class MessageResponse(BaseModel):
    sequence: int
    role: str
    content: str
    details: dict[str, Any] | None
    created_at: datetime


class ConversationResponse(BaseModel):
    conversation_id: uuid.UUID
    project_id: int
    summary: str | None
    messages: list[MessageResponse]

    @classmethod
    def from_stored(cls, c: StoredConversation) -> ConversationResponse:
        return cls(
            conversation_id=c.id,
            project_id=c.project_id,
            summary=c.summary,
            messages=[
                MessageResponse(
                    sequence=m.sequence,
                    role=m.role,
                    content=m.content,
                    details=m.details,
                    created_at=m.created_at,
                )
                for m in c.messages
            ],
        )
