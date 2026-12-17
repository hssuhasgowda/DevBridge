import logging
from collections.abc import Callable
from typing import Any

from backend.app.services.llm.errors import (
    ContextTooLargeError,
    LLMError,
    LLMInvalidResponseError,
    LLMNotConfiguredError,
    LLMRateLimitedError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from backend.app.services.llm.provider import LLMRequest, LLMResult

logger = logging.getLogger(__name__)


class AnthropicProvider:
    """Anthropic Messages API behind the ``LLMProvider`` interface.

    This is the only module that imports the SDK. The API key is passed in
    by the runtime from the process environment, held only by the client and
    never logged. SDK errors are mapped to fixed DevBridge errors; only the
    exception type is logged.
    """

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        timeout_seconds: float,
        max_retries: int,
        client_factory: Callable[..., Any] | None = None,
    ) -> None:
        if not api_key:
            raise LLMNotConfiguredError
        self.model_name = model
        self._sdk = self._import_sdk()
        factory = client_factory or self._sdk.Anthropic
        self._client = factory(
            api_key=api_key, timeout=timeout_seconds, max_retries=max_retries
        )

    @staticmethod
    def _import_sdk() -> Any:
        import anthropic

        return anthropic

    def count_tokens(self, system: str, user: str) -> int:
        """Exact input tokens for a prompt, from Anthropic's counting API."""

        try:
            counted = self._client.messages.count_tokens(
                model=self.model_name,
                system=system,
                messages=[{"role": "user", "content": user}],
            )
            return int(counted.input_tokens)
        except Exception as error:
            raise self._translate(error) from None

    def _translate(self, error: Exception) -> LLMError:
        sdk = self._sdk
        if isinstance(error, sdk.APITimeoutError):
            return LLMTimeoutError()
        if isinstance(error, sdk.RateLimitError):
            return LLMRateLimitedError()
        if isinstance(error, sdk.AuthenticationError):
            logger.error("The LLM provider rejected the configured credentials.")
            return LLMNotConfiguredError()
        if isinstance(error, sdk.BadRequestError):
            logger.error("LLM request rejected (%s).", type(error).__name__)
            if "too long" in str(error).lower():
                return ContextTooLargeError()
            return LLMUnavailableError()
        logger.error("LLM call failed (%s).", type(error).__name__)
        return LLMUnavailableError()

    def generate(self, request: LLMRequest) -> LLMResult:
        try:
            response = self._client.messages.create(
                model=self.model_name,
                max_tokens=request.max_output_tokens,
                temperature=request.temperature,
                system=request.system,
                messages=[{"role": "user", "content": request.user}],
            )
        except Exception as error:
            raise self._translate(error) from None

        try:
            text = "".join(
                block.text
                for block in response.content
                if getattr(block, "type", None) == "text"
            ).strip()
            usage = response.usage
            result = LLMResult(
                text=text,
                model=str(response.model),
                stop_reason=getattr(response, "stop_reason", None),
                input_tokens=getattr(usage, "input_tokens", None),
                output_tokens=getattr(usage, "output_tokens", None),
            )
        except Exception:
            raise LLMInvalidResponseError from None
        if not result.text:
            raise LLMInvalidResponseError
        return result
