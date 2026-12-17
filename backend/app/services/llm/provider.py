from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class LLMRequest:
    """One generation call: instructions, a single user message, limits.

    System instructions travel separately from the user message, which
    holds the evidence and the question.
    """

    system: str
    user: str
    max_output_tokens: int
    temperature: float


@dataclass(frozen=True)
class LLMResult:
    text: str
    model: str
    stop_reason: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None


class LLMProvider(Protocol):
    model_name: str

    def generate(self, request: LLMRequest) -> LLMResult: ...
