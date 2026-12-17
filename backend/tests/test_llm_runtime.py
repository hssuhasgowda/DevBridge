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
