class LLMError(Exception):
    """A generation failure that is safe to show to a client.

    ``message`` is fixed text: it never contains prompts, evidence, provider
    messages or credentials.
    """

    code = "llm_error"
    message = "The answer could not be generated."

    def __init__(self) -> None:
        super().__init__(self.message)


class LLMNotConfiguredError(LLMError):
    code = "llm_not_configured"
    message = "Answer generation is not configured."


class LLMTimeoutError(LLMError):
    code = "llm_timeout"
    message = "The language model did not respond in time."


class LLMRateLimitedError(LLMError):
    code = "llm_rate_limited"
    message = "The language model is rate limited. Try again shortly."


class LLMUnavailableError(LLMError):
    code = "llm_unavailable"
    message = "The language model is temporarily unavailable."


class LLMInvalidResponseError(LLMError):
    code = "llm_invalid_response"
    message = "The language model returned an unusable response."


class ContextTooLargeError(LLMError):
    code = "context_too_large"
    message = "The question is too long to fit the model context window."
