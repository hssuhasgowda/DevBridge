"""Fakes and builders for answer-generation tests."""

from uuid import uuid4

from backend.app.core.llm_config import AnswerConfig, LLMConfig
from backend.app.services.llm.provider import LLMRequest, LLMResult
from backend.app.services.retrieval.hybrid_search import (
    SearchHit,
    SearchRequest,
    SearchResponse,
)
from backend.app.services.retrieval.query_processing import QueryProcessor

MODEL = "claude-haiku-4-5-20251001"


def make_llm_config(**overrides) -> LLMConfig:
    values = {
        "model": MODEL,
        "context_window": 200_000,
        "max_output_tokens": 512,
        "safety_margin": 0.1,
    }
    values.update(overrides)
    return LLMConfig(**values)


def make_answer_config(**overrides) -> AnswerConfig:
    return AnswerConfig(**overrides)


def make_hit(
    n: int,
    text: str | None = None,
    *,
    name: str | None = None,
    reranker_score: float | None = 5.0,
    identifiers: tuple[str, ...] = (),
    project_id: int = 1,
    heading: str | None = None,
) -> SearchHit:
    return SearchHit(
        chunk_id=uuid4(),
        document_id=n,
        document_version=1,
        project_id=project_id,
        document_name=name or f"doc{n}.pdf",
        page_start=n,
        page_end=n,
        heading=heading if heading is not None else f"Heading {n}",
        text=text or f"Evidence text number {n} about retry policy handling.",
        dense_rank=n,
        sparse_rank=None,
        exact_rank=1 if identifiers else None,
        fusion_score=0.02,
        fusion_rank=n,
        reranker_score=reranker_score,
        retrieval_sources=("dense",),
        matched_identifiers=identifiers,
        identifier_source="chunk_text" if identifiers else None,
    )


class FakeSearch:
    """Returns fixed hits and records the requests it received."""

    def __init__(self, hits=(), project_id=1, degraded=(), error=None):
        self.hits = tuple(hits)
        self.project_id = project_id
        self.degraded = tuple(degraded)
        self.error = error
        self.requests: list[SearchRequest] = []

    def search(self, request: SearchRequest) -> SearchResponse:
        self.requests.append(request)
        if self.error:
            raise self.error
        processed = QueryProcessor().process(request.query)
        return SearchResponse(
            query=request.query,
            processed=processed,
            project_id=request.project_id or self.project_id,
            queries_used=processed.retrieval_queries,
            hits=self.hits,
            timings_ms={"total": 1.0},
            degraded=self.degraded,
            reranked=request.rerank,
        )


class FakeLLM:
    """Scripted provider. Each reply is text, an LLMResult or an exception."""

    model_name = MODEL

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests: list[LLMRequest] = []

    def generate(self, request: LLMRequest) -> LLMResult:
        self.requests.append(request)
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, BaseException):
            raise reply
        if isinstance(reply, LLMResult):
            return reply
        return LLMResult(
            text=reply,
            model=MODEL,
            stop_reason="end_turn",
            input_tokens=111,
            output_tokens=22,
        )
