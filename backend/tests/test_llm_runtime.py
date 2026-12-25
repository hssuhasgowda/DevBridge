import logging

from backend.app.services.ingestion import runtime as runtime_module
from backend.app.services.ingestion.runtime import IngestionRuntime


def test_no_key_means_no_provider_and_key_never_logged(monkeypatch, caplog):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    caplog.set_level(logging.DEBUG)
    assert IngestionRuntime().llm_provider() is None
    assert "ANTHROPIC_API_KEY is not set" in caplog.text


def test_provider_built_once_from_environment(monkeypatch, caplog):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-a-real-key")
    created = []

    class FakeProvider:
        model_name = "m"

        def __init__(self, **kwargs):
            created.append(kwargs)

    monkeypatch.setattr(runtime_module, "AnthropicProvider", FakeProvider)
    caplog.set_level(logging.DEBUG)
    runtime = IngestionRuntime()
    assert runtime.llm_provider() is runtime.llm_provider()
    assert len(created) == 1
    assert created[0]["model"] == "claude-haiku-4-5-20251001"
    assert created[0]["api_key"] == "sk-test-not-a-real-key"
    assert "sk-test" not in caplog.text


def test_unsupported_provider_is_disabled(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-a-real-key")
    monkeypatch.setattr(runtime_module.settings, "LLM_PROVIDER", "other")
    # LLMConfig reads the default at import, so patch the config class default.
    monkeypatch.setattr(
        runtime_module,
        "LLMConfig",
        lambda: type("C", (), {"provider": "other"})(),
    )
    assert IngestionRuntime().llm_provider() is None


# -- provider selection ----------------------------------------------------


def _select(monkeypatch, provider_name):
    from backend.app.core.llm_config import LLMConfig

    monkeypatch.setattr(
        runtime_module, "LLMConfig", lambda: LLMConfig(provider=provider_name)
    )


def test_ollama_selected_builds_ollama_provider_and_never_anthropic(
    monkeypatch, caplog
):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-a-real-key")
    monkeypatch.setattr(
        runtime_module.settings, "OLLAMA_BASE_URL", "http://ollama.test:11434"
    )
    _select(monkeypatch, "ollama")
    anthropic_calls = []
    created = []

    class ForbiddenAnthropic:
        def __init__(self, **kwargs):
            anthropic_calls.append(kwargs)

    class FakeOllama:
        model_name = "qwen2.5:3b"

        def __init__(self, **kwargs):
            created.append(kwargs)

    monkeypatch.setattr(runtime_module, "AnthropicProvider", ForbiddenAnthropic)
    monkeypatch.setattr(runtime_module, "OllamaProvider", FakeOllama)
    caplog.set_level(logging.DEBUG)
    runtime = IngestionRuntime()

    assert runtime.llm_provider() is runtime.llm_provider()
    assert anthropic_calls == []
    assert len(created) == 1
    assert created[0]["base_url"] == "http://ollama.test:11434"
    assert created[0]["model"] == "qwen2.5:3b"
    assert created[0]["num_ctx"] == 8192
    assert "sk-test" not in caplog.text


def test_ollama_needs_no_api_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    _select(monkeypatch, "ollama")
    provider = IngestionRuntime().llm_provider()
    assert provider is not None and provider.model_name == "qwen2.5:3b"


def test_ollama_without_base_url_is_disabled(monkeypatch):
    _select(monkeypatch, "ollama")
    monkeypatch.setattr(runtime_module.settings, "OLLAMA_BASE_URL", " ")
    assert IngestionRuntime().llm_provider() is None


def test_anthropic_still_selected_by_default_and_still_needs_a_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    _select(monkeypatch, "anthropic")
    created = []
    monkeypatch.setattr(
        runtime_module, "OllamaProvider", lambda **kw: created.append(kw)
    )
    assert IngestionRuntime().llm_provider() is None
    assert created == []
