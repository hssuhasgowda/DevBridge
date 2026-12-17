import threading

import pytest

from backend.app.services.ingestion import runtime as runtime_module
from backend.app.services.ingestion.runtime import IngestionRuntime
from backend.app.services.retrieval.errors import SearchBusyError


class FakeReranker:
    def __init__(self, *args, **kwargs):
        pass


def test_reranker_loads_once_and_is_shared(monkeypatch):
    created = []

    def factory(*args, **kwargs):
        created.append(1)
        return FakeReranker()

    monkeypatch.setattr(runtime_module, "CrossEncoderReranker", factory)
    runtime = IngestionRuntime()
    assert runtime.reranker() is runtime.reranker()
    assert created == [1]


def test_failed_reranker_load_is_not_retried_immediately(monkeypatch):
    attempts = []

    def factory(*args, **kwargs):
        attempts.append(1)
        raise RuntimeError("no weights")

    monkeypatch.setattr(runtime_module, "CrossEncoderReranker", factory)
    clock = [1000.0]
    monkeypatch.setattr(runtime_module.time, "monotonic", lambda: clock[0])
    runtime = IngestionRuntime()

    assert runtime.reranker() is None
    assert runtime.reranker() is None
    assert attempts == [1]

    clock[0] += runtime_module.RERANKER_RETRY_SECONDS + 1
    monkeypatch.setattr(runtime_module, "CrossEncoderReranker", FakeReranker)
    assert isinstance(runtime.reranker(), FakeReranker)


def test_search_gate_is_shared_and_rejects_when_full(monkeypatch):
    monkeypatch.setattr(runtime_module.settings, "SEARCH_MAX_CONCURRENT", 1)
    runtime = IngestionRuntime()
    gate = runtime.search_gate()
    assert gate is runtime.search_gate()
    with gate.slot(), pytest.raises(SearchBusyError), gate.slot():
        pass


def test_executor_is_shared_and_closed_with_runtime():
    runtime = IngestionRuntime()
    pool = runtime.search_executor()
    assert pool is runtime.search_executor()
    done = threading.Event()
    pool.submit(done.set).result(timeout=5)
    runtime.close()
    with pytest.raises(RuntimeError):
        pool.submit(done.set)
