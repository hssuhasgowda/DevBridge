import math
from typing import Protocol


class TokenCounter(Protocol):
    def count(self, text: str) -> int: ...


class ScaledTokenCounter:
    """Another counter's result multiplied by ``scale`` (rounded up).

    Used after a preflight shows the estimate was too low.
    """

    def __init__(self, inner: TokenCounter, scale: float) -> None:
        if scale <= 0:
            raise ValueError("scale must be positive.")
        self._inner = inner
        self._scale = scale

    def count(self, text: str) -> int:
        return math.ceil(self._inner.count(text) * self._scale)


class ApproxTokenCounter:
    """Rough token estimate: one token per ``chars_per_token`` characters.

    This is a heuristic, not a bound. Anthropic publishes no local tokenizer
    for current Claude models; exact counts need the provider's token-counting
    API (``LLM_TOKEN_PREFLIGHT``). English prose usually averages more than
    three characters per token, so the estimate tends to run high, but code,
    identifiers, numbers and non-Latin text can tokenise at fewer characters
    per token and exceed it. The context safety margin and the provider's
    reported usage exist because of that uncertainty.

    The same heuristic is used with Ollama, whose model tokenisers (for
    example Qwen's) differ from Claude's and have no counting endpoint. The
    estimate can be low for code and non-English text; the Ollama provider
    therefore sends ``truncate: false`` so an over-long prompt is refused, not
    silently cut.
    """

    def __init__(self, chars_per_token: float = 3.0) -> None:
        if chars_per_token <= 0:
            raise ValueError("chars_per_token must be positive.")
        self._chars_per_token = chars_per_token

    def count(self, text: str) -> int:
        return math.ceil(len(text) / self._chars_per_token) if text else 0
