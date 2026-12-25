import logging
from typing import Any

import httpx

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

CONNECT_TIMEOUT_SECONDS = 5.0

# Ollama's ``done_reason`` mapped to the stop reasons DevBridge understands.
_STOP_REASONS = {"stop": "end_turn", "length": "max_tokens"}


class OllamaProvider:
    """Ollama's chat API behind the ``LLMProvider`` interface.

    Calls ``POST {base_url}/api/chat`` without streaming. No credentials are
    involved. Failures map to the same fixed DevBridge errors as the Anthropic
    provider; only exception types and status codes are logged, never prompts,
    evidence or response bodies.

    By default Ollama silently cuts a prompt that exceeds ``num_ctx`` (observed
    on 0.40.26: a prompt of 8,523 tokens at ``num_ctx`` 2048 was answered from
    about 1,000 tokens, with no error and no sign in the usage counts). So
    ``num_ctx`` and ``truncate: false`` are sent with every request, which makes
    Ollama refuse such a prompt with HTTP 400; that is reported as
    ``context_too_large``. A server too old to know ``truncate`` would ignore
    it and truncate silently. Retries are not performed: a timeout would
    otherwise double a wait that is already long on local hardware.
    """

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        num_ctx: int,
        timeout_seconds: float,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not base_url.strip() or not model.strip():
            raise LLMNotConfiguredError
        if num_ctx < 1 or timeout_seconds <= 0:
            raise ValueError("num_ctx and timeout_seconds must be positive.")
        self.model_name = model
        self._num_ctx = num_ctx
        self._client = httpx.Client(
            base_url=base_url.strip().rstrip("/"),
            timeout=httpx.Timeout(
                timeout_seconds, connect=min(CONNECT_TIMEOUT_SECONDS, timeout_seconds)
            ),
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def generate(self, request: LLMRequest) -> LLMResult:
        payload = {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.user},
            ],
            "stream": False,
            "truncate": False,
            "options": {
                "temperature": request.temperature,
                "num_predict": request.max_output_tokens,
                "num_ctx": self._num_ctx,
            },
        }
        try:
            response = self._client.post("/api/chat", json=payload)
        except httpx.TimeoutException:
            raise LLMTimeoutError from None
        except (httpx.HTTPError, httpx.InvalidURL) as error:
            logger.error("Ollama request failed (%s).", type(error).__name__)
            raise LLMUnavailableError from None

        if response.status_code != 200:
            raise self._translate_status(response)
        return self._parse(response)

    @staticmethod
    def _translate_status(response: httpx.Response) -> LLMError:
        code = response.status_code
        logger.error("Ollama returned HTTP %d.", code)
        if code == 404:
            # Model not pulled, or the base URL is not an Ollama server.
            return LLMNotConfiguredError()
        if code in (429, 503):
            return LLMRateLimitedError()
        if code == 400:
            try:
                detail = str(response.json().get("error", "")).lower()
            except Exception:
                detail = ""
            if "context" in detail or "too long" in detail or "too large" in detail:
                return ContextTooLargeError()
        return LLMUnavailableError()

    def _parse(self, response: httpx.Response) -> LLMResult:
        try:
            data: Any = response.json()
            text = data["message"]["content"]
            if not isinstance(text, str) or data.get("done") is not True:
                raise LLMInvalidResponseError
            prompt_tokens = _count(data.get("prompt_eval_count"))
            output_tokens = _count(data.get("eval_count"))
            reason = data.get("done_reason")
            result = LLMResult(
                text=text.strip(),
                model=str(data.get("model") or self.model_name),
                stop_reason=_STOP_REASONS.get(reason, reason)
                if isinstance(reason, str)
                else None,
                input_tokens=prompt_tokens,
                output_tokens=output_tokens,
            )
        except Exception:
            raise LLMInvalidResponseError from None
        if not result.text:
            raise LLMInvalidResponseError
        return result


def _count(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None
