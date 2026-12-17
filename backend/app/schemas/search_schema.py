from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.app.services.retrieval.hybrid_search import (
    SearchHit,
    SearchResponse,
)

MAX_QUERY_CHARS = 500
MAX_DOCUMENT_FILTER = 50


class SearchRequestBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=MAX_QUERY_CHARS
        ),
    ]
    project_id: int | None = Field(default=None, ge=1)
    document_ids: list[Annotated[int, Field(ge=1)]] | None = Field(
        default=None, min_length=1, max_length=MAX_DOCUMENT_FILTER
    )
    limit: int | None = Field(default=None, ge=1, le=50)
    rerank: bool = True


class SearchHitResponse(BaseModel):
    chunk_id: UUID
    document_id: int
    document_version: int
    project_id: int
    document_name: str
    page_start: int
    page_end: int
    heading: str | None
    text: str
    dense_rank: int | None
    sparse_rank: int | None
    exact_rank: int | None
    fusion_score: float
    fusion_rank: int
    reranker_score: float | None
    retrieval_sources: list[str]
    matched_identifiers: list[str]
    identifier_source: str | None

    @classmethod
    def from_hit(cls, hit: SearchHit) -> SearchHitResponse:
        return cls(
            chunk_id=hit.chunk_id,
            document_id=hit.document_id,
            document_version=hit.document_version,
            project_id=hit.project_id,
            document_name=hit.document_name,
            page_start=hit.page_start,
            page_end=hit.page_end,
            heading=hit.heading,
            text=hit.text,
            dense_rank=hit.dense_rank,
            sparse_rank=hit.sparse_rank,
            exact_rank=hit.exact_rank,
            fusion_score=hit.fusion_score,
            fusion_rank=hit.fusion_rank,
            reranker_score=hit.reranker_score,
            retrieval_sources=list(hit.retrieval_sources),
            matched_identifiers=list(hit.matched_identifiers),
            identifier_source=hit.identifier_source,
        )


class SearchResponseBody(BaseModel):
    query: str
    query_kind: str
    project_id: int
    identifiers: list[str]
    queries_used: list[str]
    reranked: bool
    degraded: list[str]
    timings_ms: dict[str, float]
    results: list[SearchHitResponse]

    @classmethod
    def from_response(cls, response: SearchResponse) -> SearchResponseBody:
        return cls(
            query=response.query,
            query_kind=response.processed.kind.value,
            project_id=response.project_id,
            identifiers=list(response.processed.identifiers),
            queries_used=list(response.queries_used),
            reranked=response.reranked,
            degraded=list(response.degraded),
            timings_ms=response.timings_ms,
            results=[SearchHitResponse.from_hit(h) for h in response.hits],
        )
