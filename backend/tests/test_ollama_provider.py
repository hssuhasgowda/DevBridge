import json

import httpx
import pytest

from backend.app.core.llm_config import LLMConfig
from backend.app.core.unit_of_work import SqlAlchemyUnitOfWork
from backend.app.services.answering.answer_service import AnswerService, AskRequest
from backend.app.services.llm.errors import (
    ContextTooLargeError,
    LLMInvalidResponseError,
    LLMNotConfiguredError,
    LLMRateLimitedError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from backend.app.services.llm.ollama_provider import OllamaProvider
from backend.app.services.llm.provider import LLMRequest
from backend.app.services.llm.tokens import ApproxTokenCounter
from backend.tests.answering_support import (
    FakeSearch,
    make_answer_config,
    make_hit,
)

REQUEST = LLMRequest(system="sys", user="hello", max_output_tokens=50, temperature=0.2)
MODEL = "qwen2.5:3b"
NUM_CTX = 4096


def chat_body(content="Answer [S1]", **overrides):
    body = {
        "model": MODEL,
        "message": {"role": "assistant", "content": content},
        "done": True,
        "done_reason": "stop",
        "prompt_eval_count": 40,
        "eval_count": 7,
    }
    body.update(overrides)
    return body


def make_provider(handler, **overrides):
    seen: list[httpx.Request] = []

    def recording(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    values = {
        "base_url": "http://ollama.test:11434/",
        "model": MODEL,
        "num_ctx": NUM_CTX,
        "timeout_seconds": 7.0,
        "transport": httpx.MockTransport(recording),
    }
    values.update(overrides)
    return OllamaProvider(**values), seen


def respond(body=None, status=200, **kwargs):
    return lambda request: httpx.Response(
        status, json=chat_body() if body is None else body, **kwargs
    )


# -- request and response ----------------------------------------------------


def test_successful_call_returns_text_usage_and_model():
    provider, _ = make_provider(respond())
    result = provider.generate(REQUEST)
    assert result.text == "Answer [S1]"
    assert result.model == MODEL
    assert (result.input_tokens, result.output_tokens) == (40, 7)
    assert result.stop_reason == "end_turn"


def test_request_payload_url_and_model_selection():
    provider, seen = make_provider(respond(), model="llama3.2:1b")
    provider.generate(REQUEST)
    assert len(seen) == 1
    call = seen[0]
    assert call.method == "POST"
    assert str(call.url) == "http://ollama.test:11434/api/chat"
    payload = json.loads(call.content)
    assert payload == {
        "model": "llama3.2:1b",
        "messages": [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "hello"},
        ],
        "stream": False,
        "truncate": False,
        "options": {"temperature": 0.2, "num_predict": 50, "num_ctx": NUM_CTX},
    }
    assert "authorization" not in {key.lower() for key in call.headers}


def test_length_stop_maps_to_max_tokens_for_truncation_reporting():
    provider, _ = make_provider(respond(chat_body(done_reason="length")))
    assert provider.generate(REQUEST).stop_reason == "max_tokens"


def test_missing_usage_fields_are_none():
    body = chat_body()
    del body["prompt_eval_count"], body["eval_count"], body["done_reason"]
    provider, _ = make_provider(respond(body))
    result = provider.generate(REQUEST)
    assert (result.input_tokens, result.output_tokens, result.stop_reason) == (
        None,
        None,
        None,
    )


def test_response_text_is_stripped():
    provider, _ = make_provider(respond(chat_body("  padded  \n")))
    assert provider.generate(REQUEST).text == "padded"


# -- failure handling --------------------------------------------------------


def test_connection_failure_is_unavailable():
    def refuse(request):
        raise httpx.ConnectError("secret detail", request=request)

    provider, _ = make_provider(refuse)
    with pytest.raises(LLMUnavailableError) as info:
        provider.generate(REQUEST)
    assert "secret" not in str(info.value)


@pytest.mark.parametrize("error", [httpx.ReadTimeout, httpx.ConnectTimeout])
def test_timeout_is_mapped(error):
    def slow(request):
        raise error("secret detail", request=request)

    provider, _ = make_provider(slow)
    with pytest.raises(LLMTimeoutError) as info:
        provider.generate(REQUEST)
    assert "secret" not in str(info.value)


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (404, {"error": "model 'qwen2.5:3b' not found"}, LLMNotConfiguredError),
        (429, {"error": "slow down"}, LLMRateLimitedError),
        (503, {"error": "server busy"}, LLMRateLimitedError),
        (500, {"error": "secret detail"}, LLMUnavailableError),
        (401, {"error": "secret detail"}, LLMUnavailableError),
        (400, {"error": "input length exceeds context"}, ContextTooLargeError),
        (400, {"error": "other secret detail"}, LLMUnavailableError),
    ],
)
def test_http_errors_map_to_fixed_safe_errors(status, body, expected):
    provider, _ = make_provider(respond(body, status))
    with pytest.raises(expected) as info:
        provider.generate(REQUEST)
    assert "secret" not in str(info.value)


def test_non_json_error_body_does_not_break_mapping():
    provider, _ = make_provider(lambda r: httpx.Response(400, text="<html>nope</html>"))
    with pytest.raises(LLMUnavailableError):
        provider.generate(REQUEST)


@pytest.mark.parametrize(
    "handler",
    [
        lambda r: httpx.Response(200, text="not json at all"),
        lambda r: httpx.Response(200, json=["a", "list"]),
        lambda r: httpx.Response(200, json={"done": True}),
        lambda r: httpx.Response(200, json={"message": {}, "done": True}),
        respond(chat_body(content=None)),
        respond(chat_body(content=123)),
        respond(chat_body(content="   ")),
        respond(chat_body(done=False)),
        respond({"message": {"content": "x"}}),
    ],
)
def test_malformed_or_empty_response_is_invalid(handler):
    provider, _ = make_provider(handler)
    with pytest.raises(LLMInvalidResponseError):
        provider.generate(REQUEST)


def test_overlong_prompt_is_refused_by_ollama_and_reported_as_too_large():
    # Real Ollama 0.40.26 reply when "truncate": false and the prompt is too long.
    message = (
        "request (8523 tokens) exceeds the available context size (2048 tokens), "
        "try increasing it"
    )
    provider, seen = make_provider(respond({"error": message}, 400))
    with pytest.raises(ContextTooLargeError):
        provider.generate(REQUEST)
    assert json.loads(seen[0].content)["truncate"] is False


def test_invalid_base_url_is_unavailable_not_a_crash():
    def bad_url(request):
        raise httpx.InvalidURL("bad")

    provider, _ = make_provider(bad_url)
    with pytest.raises(LLMUnavailableError):
        provider.generate(REQUEST)


@pytest.mark.parametrize(
    "overrides",
    [{"base_url": " "}, {"model": ""}],
)
def test_missing_base_url_or_model_is_not_configured(overrides):
    with pytest.raises(LLMNotConfiguredError):
        make_provider(respond(), **overrides)


@pytest.mark.parametrize("overrides", [{"num_ctx": 0}, {"timeout_seconds": 0}])
def test_invalid_limits_rejected(overrides):
    with pytest.raises(ValueError):
        make_provider(respond(), **overrides)


# -- configuration -----------------------------------------------------------


def test_ollama_config_uses_ollama_model_window_and_no_preflight():
    config = LLMConfig(provider="ollama", token_preflight=True)
    assert config.model == "qwen2.5:3b"
    assert config.context_window == 8192
    assert config.token_preflight is False
    assert config.input_limit() == 8192 - config.max_output_tokens - int(8192 * 0.1)


def test_ollama_config_honours_explicit_model_and_window():
    config = LLMConfig(provider="ollama", model="llama3.2:3b", context_window=16_384)
    assert (config.model, config.context_window) == ("llama3.2:3b", 16_384)


def test_ollama_config_rejects_output_larger_than_window():
    with pytest.raises(ValueError):
        LLMConfig(provider="ollama", context_window=512, max_output_tokens=1024)


def test_anthropic_config_is_unchanged_by_ollama_support():
    config = LLMConfig(provider="anthropic")
    assert config.model == "claude-haiku-4-5-20251001"
    assert config.context_window == 200_000


# -- /ask flow with the Ollama provider ---------------------------------------


@pytest.fixture
def project_id(test_project, db_session):
    value = test_project.id
    db_session.rollback()
    return value


def build_service(db_session, provider, search, config):
    db_session.rollback()
    return AnswerService(
        uow=SqlAlchemyUnitOfWork(db_session),
        search=search,
        provider=lambda: provider,
        counter=ApproxTokenCounter(),
        llm_config=config,
        config=make_answer_config(),
    )


def test_answer_flow_keeps_citations_evidence_and_history_with_ollama(
    db_session, project_id
):
    provider, seen = make_provider(
        respond(chat_body("Retries use exponential backoff [S1]. Bogus [S9]."))
    )
    hits = [make_hit(1, "Retries use exponential backoff with jitter, three attempts.")]
    config = LLMConfig(provider="ollama", max_output_tokens=256)
    service = build_service(db_session, provider, FakeSearch(hits, project_id), config)

    first = service.ask(AskRequest("How do retries work?", project_id=project_id))

    assert first.status == "answered"
    assert [c.source_id for c in first.citations] == ["S1"]
    assert "invalid_citations_removed" in first.degraded
    assert first.generation["model"] == MODEL
    assert first.generation["context_window"] == 8192
    assert first.generation["provider_input_tokens"] == 40
    sent = json.loads(seen[0].content)
    assert sent["options"]["num_ctx"] == NUM_CTX
    assert sent["options"]["num_predict"] == 256
    assert "Retries use exponential backoff" in sent["messages"][1]["content"]
    assert "How do retries work?" in sent["messages"][1]["content"]

    follow = service.ask(
        AskRequest(
            "And the jitter?",
            project_id=project_id,
            conversation_id=first.conversation_id,
        )
    )
    assert follow.status == "answered"
    history_prompt = json.loads(seen[1].content)["messages"][1]["content"]
    assert "How do retries work?" in history_prompt


def test_ollama_failure_surfaces_as_fixed_error_in_answer_flow(db_session, project_id):
    def refuse(request):
        raise httpx.ConnectError("boom", request=request)

    provider, _ = make_provider(refuse)
    hits = [make_hit(1)]
    service = build_service(
        db_session,
        provider,
        FakeSearch(hits, project_id),
        LLMConfig(provider="ollama"),
    )
    with pytest.raises(LLMUnavailableError):
        service.ask(AskRequest("How do retries work?", project_id=project_id))


# -- provider-specific evidence limit ------------------------------------------


def test_evidence_limit_defaults_are_provider_specific(monkeypatch):
    from backend.app.core.config import _evidence_chunks

    monkeypatch.delenv("ASK_MAX_EVIDENCE_CHUNKS", raising=False)
    assert _evidence_chunks("anthropic") == 8
    assert _evidence_chunks("ollama") == 1
    assert _evidence_chunks("something-else") == 8


@pytest.mark.parametrize("provider", ["anthropic", "ollama"])
def test_explicit_evidence_limit_overrides_the_provider_default(monkeypatch, provider):
    from backend.app.core.config import _evidence_chunks

    monkeypatch.setenv("ASK_MAX_EVIDENCE_CHUNKS", "3")
    assert _evidence_chunks(provider) == 3


def test_default_evidence_limit_feeds_answer_config():
    from backend.app.core.config import settings
    from backend.app.core.llm_config import AnswerConfig

    assert AnswerConfig().max_evidence_chunks == settings.ASK_MAX_EVIDENCE_CHUNKS
    assert AnswerConfig(max_evidence_chunks=2).max_evidence_chunks == 2
