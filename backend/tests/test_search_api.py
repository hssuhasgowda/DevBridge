from uuid import uuid4

import pytest

from backend.app.api.dependencies import get_search_service
from backend.app.main import app
from backend.app.services.ingestion.errors import EmbeddingFailedError
from backend.app.services.retrieval.errors import (
    RetrievalUnavailableError,
    SearchBusyError,
    SearchTimeoutError,
)
from backend.app.services.retrieval.hybrid_search import (
    SearchHit,
    SearchResponse,
)
from backend.app.services.retrieval.query_processing import QueryProcessor


class StubService:
    def __init__(self, error=None):
        self.error = error
        self.requests = []

    def search(self, request):
        self.requests.append(request)
        if self.error:
            raise self.error
        hit = SearchHit(
            chunk_id=uuid4(),
            document_id=3,
            document_version=2,
            project_id=1,
            document_name="guide.pdf",
            page_start=4,
            page_end=5,
            heading="Retries",
            text="evidence text",
            dense_rank=2,
            sparse_rank=None,
            exact_rank=None,
            fusion_score=0.0164,
            fusion_rank=1,
            reranker_score=3.2,
            retrieval_sources=("dense",),
            matched_identifiers=(),
            identifier_source=None,
        )
        processed = QueryProcessor().process(request.query)
        return SearchResponse(
            query=request.query,
            processed=processed,
            project_id=1,
            queries_used=processed.retrieval_queries,
            hits=(hit,),
            timings_ms={"total": 1.5},
            degraded=("sparse_unavailable",),
            reranked=True,
        )


@pytest.fixture
def stub(client):
    service = StubService()
    app.dependency_overrides[get_search_service] = lambda: service
    return service


def test_search_returns_evidence_with_provenance(client, stub):
    response = client.post(
        "/search",
        json={"query": "  How do retries work  ", "limit": 5, "document_ids": [3]},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["query"] == "How do retries work"
    assert body["query_kind"] == "simple"
    assert body["reranked"] is True
    assert body["degraded"] == ["sparse_unavailable"]
    assert body["timings_ms"] == {"total": 1.5}
    result = body["results"][0]
    assert result["document_name"] == "guide.pdf"
    assert (result["page_start"], result["page_end"]) == (4, 5)
    assert result["retrieval_sources"] == ["dense"]
    assert result["text"] == "evidence text"
    assert "answer" not in body
    request = stub.requests[0]
    assert request.limit == 5 and request.document_ids == (3,)
    assert request.rerank is True


def test_rerank_flag_is_passed_through(client, stub):
    client.post("/search", json={"query": "x y", "rerank": False})
    assert stub.requests[0].rerank is False


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"query": ""},
        {"query": "   "},
        {"query": "a" * 501},
        {"query": "ok", "limit": 0},
        {"query": "ok", "limit": 51},
        {"query": "ok", "project_id": 0},
        {"query": "ok", "document_ids": []},
        {"query": "ok", "document_ids": list(range(1, 52))},
        {"query": "ok", "document_ids": [0]},
        {"query": "ok", "rerank": "maybe"},
        {"query": "ok", "unexpected": 1},
    ],
)
def test_invalid_requests_are_rejected_before_search(client, stub, payload):
    response = client.post("/search", json=payload)
    assert response.status_code == 422
    assert stub.requests == []


def test_query_at_maximum_length_is_accepted(client, stub):
    assert client.post("/search", json={"query": "a" * 500}).status_code == 200


@pytest.mark.parametrize(
    ("error", "status_code", "code"),
    [
        (SearchBusyError(), 429, "search_busy"),
        (SearchTimeoutError(), 504, "search_timeout"),
        (RetrievalUnavailableError(), 503, "retrieval_unavailable"),
        (EmbeddingFailedError(), 503, "embedding_failed"),
    ],
)
def test_errors_map_to_fixed_safe_responses(client, error, status_code, code):
    app.dependency_overrides[get_search_service] = lambda: StubService(error)

    response = client.post("/search", json={"query": "secret-query-text"})

    assert response.status_code == status_code
    detail = response.json()["detail"]
    assert detail["code"] == code
    assert "secret-query-text" not in response.text


def test_unavailable_runtime_returns_503_without_details(client, monkeypatch):
    class Broken:
        def components(self):
            raise RuntimeError("qdrant at http://internal:6333 refused")

    app.dependency_overrides.pop(get_search_service, None)
    monkeypatch.setattr(app.state, "ingestion_runtime", Broken(), raising=False)

    response = client.post("/search", json={"query": "anything"})

    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "retrieval_unavailable"
    assert "internal" not in response.text
