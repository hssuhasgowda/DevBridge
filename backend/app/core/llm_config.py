from dataclasses import dataclass

from backend.app.core.config import settings

# Context window and maximum output (tokens) of models DevBridge knows.
# Taken from Anthropic's published model limits; set LLM_CONTEXT_WINDOW to
# override, which is required for any model not listed here.
KNOWN_MODEL_LIMITS: dict[str, tuple[int, int]] = {
    "claude-haiku-4-5-20251001": (200_000, 64_000),
    "claude-haiku-4-5": (200_000, 64_000),
}


@dataclass(frozen=True)
class LLMConfig:
    """Model, limits and generation parameters, validated once."""

    provider: str = settings.LLM_PROVIDER
    model: str = settings.LLM_MODEL
    context_window: int = settings.LLM_CONTEXT_WINDOW
    max_output_tokens: int = settings.LLM_MAX_OUTPUT_TOKENS
    temperature: float = settings.LLM_TEMPERATURE
    timeout_seconds: float = settings.LLM_TIMEOUT_SECONDS
    max_retries: int = settings.LLM_MAX_RETRIES
    safety_margin: float = settings.LLM_SAFETY_MARGIN
    token_preflight: bool = settings.LLM_TOKEN_PREFLIGHT

    def __post_init__(self) -> None:
        if self.provider == "ollama":
            # LLM_MODEL defaults to a Claude model, so OLLAMA_MODEL applies
            # unless a different model was passed explicitly. The window is
            # the num_ctx sent to Ollama, which would otherwise be its own
            # (small) default. Ollama has no token-counting endpoint.
            if self.model == settings.LLM_MODEL:
                object.__setattr__(self, "model", settings.OLLAMA_MODEL)
            if self.context_window <= 0:
                object.__setattr__(self, "context_window", settings.OLLAMA_NUM_CTX)
            object.__setattr__(self, "token_preflight", False)
        known = KNOWN_MODEL_LIMITS.get(self.model)
        if self.context_window <= 0:
            if known is None:
                raise ValueError(
                    "Unknown model: set LLM_CONTEXT_WINDOW for this model."
                )
            object.__setattr__(self, "context_window", known[0])
        if known is not None and self.max_output_tokens > known[1]:
            raise ValueError("max_output_tokens exceeds the model maximum.")
        if not 1 <= self.max_output_tokens < self.context_window:
            raise ValueError("max_output_tokens must fit in the context window.")
        if not 0 <= self.safety_margin < 0.5:
            raise ValueError("safety_margin must be from 0 up to 0.5.")
        if not 0 <= self.temperature <= 1:
            raise ValueError("temperature must be between 0 and 1.")
        if self.timeout_seconds <= 0 or self.max_retries < 0:
            raise ValueError("Invalid timeout or retry setting.")

    def input_limit(self, max_output_tokens: int | None = None) -> int:
        """Tokens the prompt may use: window minus output and safety margin.

        ``safety_margin`` is headroom for error in the local token estimate
        (it can be wrong in either direction). It reduces the chance of
        exceeding the window; it does not rule it out. Enable
        ``token_preflight`` for an exact count before each call.
        """

        output = max_output_tokens or self.max_output_tokens
        return self.context_window - output - int(
            self.context_window * self.safety_margin
        )


@dataclass(frozen=True)
class AnswerConfig:
    """Evidence, history and conversation limits for ``/ask``."""

    evidence_token_budget: int = settings.ASK_EVIDENCE_TOKEN_BUDGET
    history_token_budget: int = settings.ASK_HISTORY_TOKEN_BUDGET
    max_evidence_chunks: int = settings.ASK_MAX_EVIDENCE_CHUNKS
    retrieval_limit: int = settings.ASK_RETRIEVAL_LIMIT
    min_rerank_score: float = settings.ASK_MIN_RERANK_SCORE
    recent_messages: int = settings.ASK_RECENT_MESSAGES
    relevant_older_messages: int = settings.ASK_RELEVANT_OLDER_MESSAGES
    summary_trigger_messages: int = settings.ASK_SUMMARY_TRIGGER_MESSAGES
    summary_max_tokens: int = settings.ASK_SUMMARY_MAX_TOKENS
    max_conversation_messages: int = settings.ASK_MAX_CONVERSATION_MESSAGES
    max_question_chars: int = settings.ASK_MAX_QUESTION_CHARS

    def __post_init__(self) -> None:
        if min(
            self.evidence_token_budget,
            self.max_evidence_chunks,
            self.retrieval_limit,
            self.summary_max_tokens,
            self.max_conversation_messages,
            self.max_question_chars,
        ) < 1:
            raise ValueError("Answer limits must be at least 1.")
        if min(
            self.history_token_budget,
            self.recent_messages,
            self.relevant_older_messages,
        ) < 0:
            raise ValueError("History limits must not be negative.")
        if self.summary_trigger_messages < 2:
            raise ValueError("summary_trigger_messages must be at least 2.")
