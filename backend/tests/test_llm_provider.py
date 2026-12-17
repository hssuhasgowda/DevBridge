import anthropic
import httpx2
import pytest

from backend.app.core.llm_config import LLMConfig
from backend.app.services.llm.anthropic_provider import AnthropicProvider
from backend.app.services.llm.errors import (
    ContextTooLargeError,
    LLMInvalidResponseError,
    LLMNotConfiguredError,
    LLMRateLimitedError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from backend.app.services.llm.provider import LLMRequest
from backend.app.services.llm.tokens import ApproxTokenCounter

REQUEST = LLMRequest(system="sys", user="hello", max_output_tokens=50, temperature=0.0)
HTTP_REQUEST = httpx2.Request("POST", "https://example.invalid/v1/messages")


def status_error(cls, code, message="boom"):
    return cls(
        message,
        response=httpx2.Response(code, request=HTTP_REQUEST),
        body=None,
    )


class Block:
    def __init__(self, text, type="text"):
        self.text, self.type = text, type


class Response:
    def __init__(self, blocks, stop="end_turn"):
        self.content = blocks
        self.model = "m"
        self.stop_reason = stop
        self.usage = type("U", (), {"input_tokens": 12, "output_tokens": 3})()


class FakeMessages:
    def __init__(self, outcome):
        self.outcome = outcome
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        return self.outcome


def make_provider(outcome):
    messages = FakeMessages(outcome)
    seen = {}

    def factory(**kwargs):
        seen.update(kwargs)
        return type("C", (), {"messages": messages})()

    provider = AnthropicProvider(
        api_key="test-key-not-real",
        model="claude-haiku-4-5-20251001",
        timeout_seconds=7.0,
        max_retries=1,
        client_factory=factory,
    )
    return provider, messages, seen


def test_successful_call_sends_system_separately_and_returns_usage():
    provider, messages, seen = make_provider(Response([Block("Answer [S1]")]))
    result = provider.generate(REQUEST)
    assert result.text == "Answer [S1]"
    assert (result.input_tokens, result.output_tokens) == (12, 3)
    call = messages.calls[0]
    assert call["system"] == "sys"
    assert call["messages"] == [{"role": "user", "content": "hello"}]
    assert call["max_tokens"] == 50 and call["temperature"] == 0.0
    assert call["model"] == "claude-haiku-4-5-20251001"
    assert seen["timeout"] == 7.0 and seen["max_retries"] == 1


def test_non_text_blocks_are_ignored():
    provider, _, _ = make_provider(
        Response([Block("hidden", "thinking"), Block("Visible")])
    )
    assert provider.generate(REQUEST).text == "Visible"


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (anthropic.APITimeoutError(request=HTTP_REQUEST), LLMTimeoutError),
        (status_error(anthropic.RateLimitError, 429), LLMRateLimitedError),
        (status_error(anthropic.AuthenticationError, 401), LLMNotConfiguredError),
        (
            status_error(anthropic.BadRequestError, 400, "prompt is too long"),
            ContextTooLargeError,
        ),
        (status_error(anthropic.BadRequestError, 400, "other"), LLMUnavailableError),
        (status_error(anthropic.InternalServerError, 500), LLMUnavailableError),
        (anthropic.APIConnectionError(request=HTTP_REQUEST), LLMUnavailableError),
        (RuntimeError("secret detail"), LLMUnavailableError),
    ],
)
def test_sdk_errors_map_to_fixed_safe_errors(error, expected):
    provider, _, _ = make_provider(error)
    with pytest.raises(expected) as info:
        provider.generate(REQUEST)
    assert "secret" not in str(info.value)


@pytest.mark.parametrize("blocks", [[], [Block("   ")], [Block("x", "tool_use")]])
def test_empty_response_is_invalid(blocks):
    provider, _, _ = make_provider(Response(blocks))
    with pytest.raises(LLMInvalidResponseError):
        provider.generate(REQUEST)


def test_missing_key_is_not_configured():
    with pytest.raises(LLMNotConfiguredError):
        AnthropicProvider(api_key="", model="m", timeout_seconds=1, max_retries=0)


# -- configuration and counting -------------------------------------------


def test_default_model_and_known_window():
    config = LLMConfig()
    assert config.model == "claude-haiku-4-5-20251001"
    assert config.context_window == 200_000
    assert config.input_limit() == 200_000 - config.max_output_tokens - 20_000


def test_unknown_model_requires_explicit_window():
    with pytest.raises(ValueError):
        LLMConfig(model="some-new-model", context_window=0)
    assert LLMConfig(model="some-new-model", context_window=8000).context_window == 8000


@pytest.mark.parametrize(
    "overrides",
    [
        {"max_output_tokens": 0},
        {"max_output_tokens": 70_000},
        {"safety_margin": 0.6},
        {"temperature": 2},
        {"timeout_seconds": 0},
    ],
)
def test_invalid_llm_config_rejected(overrides):
    with pytest.raises(ValueError):
        LLMConfig(**overrides)


def test_token_counter_is_conservative():
    counter = ApproxTokenCounter(3.0)
    assert counter.count("") == 0
    assert counter.count("abcdefg") == 3
    with pytest.raises(ValueError):
        ApproxTokenCounter(0)


# -- optional token-counting preflight ------------------------------------------


def test_count_tokens_uses_counting_api_without_generating():
    class Counting(FakeMessages):
        def count_tokens(self, **kwargs):
            self.calls.append(kwargs)
            return type("T", (), {"input_tokens": 321})()

    messages = Counting(None)
    provider = AnthropicProvider(
        api_key="test-key-not-real",
        model="claude-haiku-4-5-20251001",
        timeout_seconds=1,
        max_retries=0,
        client_factory=lambda **_: type("C", (), {"messages": messages})(),
    )
    assert provider.count_tokens("sys", "user text") == 321
    assert messages.calls[0]["system"] == "sys"
    assert messages.calls[0]["messages"] == [{"role": "user", "content": "user text"}]


def test_count_tokens_errors_are_mapped():
    class Failing:
        def count_tokens(self, **kwargs):
            raise status_error(anthropic.RateLimitError, 429)

    provider = AnthropicProvider(
        api_key="test-key-not-real",
        model="m",
        timeout_seconds=1,
        max_retries=0,
        client_factory=lambda **_: type("C", (), {"messages": Failing()})(),
    )
    with pytest.raises(LLMRateLimitedError):
        provider.count_tokens("s", "u")


def test_scaled_counter_rounds_up():
    from backend.app.services.llm.tokens import ScaledTokenCounter

    counter = ScaledTokenCounter(ApproxTokenCounter(1.0), 1.5)
    assert counter.count("abc") == 5
    with pytest.raises(ValueError):
        ScaledTokenCounter(ApproxTokenCounter(), 0)
