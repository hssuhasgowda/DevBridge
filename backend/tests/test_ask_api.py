import uuid

import pytest

from backend.app.api.dependencies import (
    get_answer_service,
    get_conversation_service,
)
from backend.app.core.unit_of_work import SqlAlchemyUnitOfWork
from backend.app.main import app
from backend.app.services.answering.answer_service import AnswerService
from backend.app.services.answering.conversation_service import (
    ConversationService,
)
from backend.app.services.answering.errors import (
    ConversationFullError,
    ConversationNotFoundError,
    ProjectNotFoundError,
)
from backend.app.services.ingestion.errors import EmbeddingFailedError
from backend.app.services.llm.errors import (
    ContextTooLargeError,
    LLMInvalidResponseError,
    LLMNotConfiguredError,
    LLMRateLimitedError,
    LLMTimeoutError,
)
from backend.app.services.llm.tokens import ApproxTokenCounter
from backend.app.services.retrieval.errors import (
    RetrievalUnavailableError,
    SearchBusyError,
)
from backend.tests.answering_support import (
    FakeLLM,
    FakeSearch,
    make_answer_config,
    make_hit,
    make_llm_config,
)


@pytest.fixture
def real_service(client, db_session, test_project):
    project_id = test_project.id
    db_session.rollback()
    llm = FakeLLM("Backoff is used [S1].")
    search = FakeSearch([make_hit(1, "Retries use exponential backoff.")], project_id)

    def override():
        return AnswerService(
            uow=SqlAlchemyUnitOfWork(db_session),
            search=search,
            provider=lambda: llm,
            counter=ApproxTokenCounter(),
            llm_config=make_llm_config(),
            config=make_answer_config(),
        )

    app.dependency_overrides[get_answer_service] = override
    app.dependency_overrides[get_conversation_service] = lambda: ConversationService(
        SqlAlchemyUnitOfWork(db_session)
    )
    return client, project_id, llm, search


def test_ask_returns_answer_citations_and_metadata(real_service):
    client, project_id, llm, _ = real_service
    response = client.post(
        "/ask", json={"question": "  How do retries work?  ", "project_id": project_id}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "answered" and body["reason"] is None
    assert body["answer"] == "Backoff is used [S1]."
    citation = body["citations"][0]
    assert citation["source_id"] == "S1"
    assert citation["document_name"] == "doc1.pdf"
    assert citation["page_start"] == 1 and citation["heading"] == "Heading 1"
    assert body["related_sources"] == []
    assert body["retrieval"]["evidence_used"] == 1
    assert body["generation"]["model"] == "claude-haiku-4-5-20251001"
    assert body["generation"]["prompt_version"] == "answer-v1"
    assert body["degraded"] == []
    uuid.UUID(body["conversation_id"])
    assert "How do retries work?" in llm.requests[0].user


def test_follow_up_and_conversation_read_and_delete(real_service):
    client, project_id, _, _ = real_service
    first = client.post(
        "/ask", json={"question": "How do retries work?", "project_id": project_id}
    ).json()
    cid = first["conversation_id"]
    second = client.post(
        "/ask", json={"question": "More detail?", "conversation_id": cid}
    )
    assert second.status_code == 200 and second.json()["conversation_id"] == cid

    stored = client.get(f"/conversations/{cid}", params={"project_id": project_id})
    assert stored.status_code == 200
    assert [m["role"] for m in stored.json()["messages"]] == [
        "user", "assistant", "user", "assistant",
    ]  # fmt: skip

    assert (
        client.delete(
            f"/conversations/{cid}", params={"project_id": project_id}
        ).status_code
        == 204
    )
    gone = client.get(f"/conversations/{cid}", params={"project_id": project_id})
    assert gone.status_code == 404
    assert gone.json()["detail"]["code"] == "conversation_not_found"


def test_conversation_of_another_project_is_404(real_service):
    client, project_id, _, _ = real_service
    cid = client.post(
        "/ask", json={"question": "Q one?", "project_id": project_id}
    ).json()["conversation_id"]
    wrong = client.post(
        "/ask",
        json={
            "question": "Q two?",
            "project_id": project_id + 1000,
            "conversation_id": cid,
        },
    )
    assert wrong.status_code == 404
    other = client.get(
        f"/conversations/{cid}", params={"project_id": project_id + 1000}
    )
    assert other.status_code == 404


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"question": ""},
        {"question": "   "},
        {"question": "x" * 2001},
        {"question": "ok", "project_id": 0},
        {"question": "ok", "document_ids": []},
        {"question": "ok", "conversation_id": "not-a-uuid"},
        {"question": "ok", "rerank": "maybe"},
        {"question": "ok", "max_output_tokens": 1},
        {"question": "ok", "unexpected": True},
    ],
)
def test_invalid_requests_rejected(real_service, payload):
    client, _, llm, search = real_service
    assert client.post("/ask", json=payload).status_code == 422
    assert llm.requests == [] and search.requests == []


def test_conversation_endpoints_validate_input(real_service):
    client, _, _, _ = real_service
    cid = uuid.uuid4()
    assert client.get(f"/conversations/{cid}").status_code == 422
    assert (
        client.get(f"/conversations/{cid}", params={"project_id": 0}).status_code == 422
    )
    assert (
        client.get("/conversations/nope", params={"project_id": 1}).status_code == 422
    )


class Stub:
    def __init__(self, error):
        self.error = error

    def ask(self, request):
        raise self.error


@pytest.mark.parametrize(
    ("error", "status_code", "code"),
    [
        (LLMTimeoutError(), 504, "llm_timeout"),
        (LLMRateLimitedError(), 429, "llm_rate_limited"),
        (LLMInvalidResponseError(), 502, "llm_invalid_response"),
        (LLMNotConfiguredError(), 503, "llm_not_configured"),
        (ContextTooLargeError(), 422, "context_too_large"),
        (SearchBusyError(), 429, "search_busy"),
        (RetrievalUnavailableError(), 503, "retrieval_unavailable"),
        (EmbeddingFailedError(), 503, "embedding_failed"),
        (ConversationNotFoundError(), 404, "conversation_not_found"),
        (ConversationFullError(), 409, "conversation_full"),
        (ProjectNotFoundError(), 404, "project_not_found"),
    ],
)
def test_errors_map_to_fixed_safe_responses(client, error, status_code, code):
    app.dependency_overrides[get_answer_service] = lambda: Stub(error)
    response = client.post("/ask", json={"question": "secret question text"})
    assert response.status_code == status_code
    assert response.json()["detail"] == {"code": code, "message": error.message}
    assert "secret question text" not in response.text


def test_missing_api_key_fails_fast_with_503(client, monkeypatch):
    class Runtime:
        def llm_provider(self):
            return None

        def components(self):
            raise AssertionError("models must not load without a provider")

    app.dependency_overrides.pop(get_answer_service, None)
    monkeypatch.setattr(app.state, "ingestion_runtime", Runtime(), raising=False)
    response = client.post("/ask", json={"question": "anything"})
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "llm_not_configured"
