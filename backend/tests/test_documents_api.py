from types import SimpleNamespace

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_ingestion_service
from backend.app.api.routes import documents as documents_route
from backend.app.core.config import settings
from backend.app.core.database import get_db
from backend.app.core.unit_of_work import SqlAlchemyUnitOfWork
from backend.app.main import app
from backend.app.services.document_ingestion_service import (
    DocumentIngestionService,
    IngestionGate,
)
from backend.app.services.ingestion.pdf_extractor import PypdfExtractor
from backend.app.services.ingestion.preparation import prepare_document
from backend.app.services.ingestion.runtime import IngestionRuntime
from backend.tests.ingestion_fakes import (
    LIMITS,
    MODEL,
    SMALL_CHUNKING,
    make_chunker,
)
from backend.tests.ingestion_support import (
    FakeEmbedder,
    FlakyStore,
    make_client_and_store,
    stored_points,
)
from backend.tests.pdf_factory import build_pdf


def section_lines(number: int, title: str, topic: str) -> list[str]:
    body = [
        " ".join(f"{topic}{line}w{word}" for word in range(12)) for line in range(5)
    ]
    return [f"{number}. {title}", "", *body, ""]


def manual_pdf(third_topic: str = "gamma") -> bytes:
    return build_pdf(
        [
            [
                *section_lines(1, "Overview", "alpha"),
                *section_lines(2, "Design", "beta"),
            ],
            section_lines(3, "Operations", third_topic),
        ]
    )


@pytest.fixture
def ingestion(client):
    qdrant_client, store = make_client_and_store()
    store = FlakyStore(store)
    embedder = FakeEmbedder()
    gate = IngestionGate(2)
    extractor = PypdfExtractor()
    chunker = make_chunker()

    def prepare(upload):
        return prepare_document(
            upload, extractor, chunker, LIMITS, SMALL_CHUNKING, MODEL
        )

    def override(db: Session = Depends(get_db)):
        return DocumentIngestionService(
            SqlAlchemyUnitOfWork(db),
            embedder,
            store,
            prepare=prepare,
            gate=gate,
        )

    app.dependency_overrides[get_ingestion_service] = override
    return SimpleNamespace(
        client=client,
        qdrant=qdrant_client,
        store=store,
        embedder=embedder,
        gate=gate,
    )


def upload(ingestion, pdf, name="manual.pdf", **data):
    return ingestion.client.post(
        "/documents",
        files={"file": (name, pdf, "application/pdf")},
        data=data,
    )


def test_upload_runs_the_full_pipeline(ingestion):
    response = upload(ingestion, manual_pdf())

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "completed"
    assert body["decision"] == "new_document"
    assert body["version_number"] == 1
    assert body["chunk_count"] == body["embedded"] > 1
    assert body["reused"] == body["deleted"] == 0
    assert len(stored_points(ingestion.qdrant)) == body["chunk_count"]
    assert "text" not in body


def test_identical_upload_is_a_200_no_op(ingestion):
    first = upload(ingestion, manual_pdf()).json()
    embedded = len(ingestion.embedder.embedded_texts)

    response = upload(ingestion, manual_pdf())

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "unchanged"
    assert body["document_id"] == first["document_id"]
    assert len(ingestion.embedder.embedded_texts) == embedded


def test_changed_pdf_reuses_unchanged_chunks(ingestion):
    first = upload(ingestion, manual_pdf()).json()

    response = upload(ingestion, manual_pdf(third_topic="delta"))

    assert response.status_code == 201
    body = response.json()
    assert body["document_id"] == first["document_id"]
    assert body["version_number"] == 2
    assert body["reused"] > 0
    assert 0 < body["embedded"] < body["chunk_count"]
    assert body["deleted"] > 0
    assert len(stored_points(ingestion.qdrant)) == body["chunk_count"]


def test_a_b_a_over_http_creates_three_versions(ingestion):
    upload(ingestion, manual_pdf())
    upload(ingestion, manual_pdf(third_topic="delta"))

    response = upload(ingestion, manual_pdf())

    assert response.status_code == 201
    assert response.json()["version_number"] == 3


def test_text_file_named_pdf_is_rejected_with_415(ingestion):
    response = upload(ingestion, b"just some text")

    assert response.status_code == 415
    assert response.json()["detail"]["code"] == "unsupported_file_type"


def test_empty_upload_is_rejected_with_400(ingestion):
    response = upload(ingestion, b"")

    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "empty_file"


def test_corrupt_pdf_is_rejected_with_422_and_no_parser_text(ingestion):
    response = upload(ingestion, b"%PDF-1.4\nSECRET-MARKER garbage")

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "malformed_pdf"
    assert "SECRET-MARKER" not in response.text


def test_pdf_without_text_is_rejected_with_422(ingestion):
    response = upload(ingestion, build_pdf([[], []]))

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "no_extractable_text"


def test_invalid_filename_is_rejected_with_400(ingestion):
    response = upload(ingestion, manual_pdf(), name="notes.txt")

    assert response.status_code == 415
    assert response.json()["detail"]["code"] == "unsupported_file_type"


def test_oversized_upload_is_rejected_with_413(ingestion, monkeypatch):
    small = LIMITS.__class__(
        max_file_bytes=100,
        max_pages=5,
        max_extracted_chars=1000,
        max_processing_seconds=5,
    )
    monkeypatch.setattr(documents_route, "UploadLimits", lambda: small)

    response = upload(ingestion, manual_pdf())

    assert response.status_code == 413
    assert response.json()["detail"]["code"] == "file_too_large"


def test_declared_content_length_rejects_before_processing(ingestion, monkeypatch):
    small = LIMITS.__class__(
        max_file_bytes=100,
        max_pages=5,
        max_extracted_chars=1000,
        max_processing_seconds=5,
    )
    monkeypatch.setattr(documents_route, "UploadLimits", lambda: small)
    body = b"%PDF-1.4\n" + b"x" * (2 * 1024 * 1024)

    response = upload(ingestion, body)

    assert response.status_code == 413


def test_case_only_name_difference_is_a_409(ingestion):
    upload(ingestion, manual_pdf(), name="Manual.pdf")

    response = upload(ingestion, manual_pdf("delta"), name="manual.pdf")

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "ambiguous_document"


def test_explicit_document_id_resolves_the_ambiguity(ingestion):
    first = upload(ingestion, manual_pdf(), name="Manual.pdf").json()

    response = upload(
        ingestion,
        manual_pdf("delta"),
        name="manual.pdf",
        document_id=str(first["document_id"]),
    )

    assert response.status_code == 201
    assert response.json()["version_number"] == 2


def test_document_id_with_another_name_is_a_409(ingestion):
    first = upload(ingestion, manual_pdf()).json()

    response = upload(
        ingestion,
        manual_pdf("delta"),
        name="other.pdf",
        document_id=str(first["document_id"]),
    )

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "document_name_mismatch"


def test_unknown_document_id_is_a_404(ingestion):
    response = upload(ingestion, manual_pdf(), document_id="999999")

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "document_not_found"


def test_busy_server_answers_429(ingestion):
    with ingestion.gate.slot(), ingestion.gate.slot():
        response = upload(ingestion, manual_pdf())

    assert response.status_code == 429
    assert response.json()["detail"]["code"] == "ingestion_busy"


def test_vector_store_outage_is_a_503_and_the_retry_succeeds(ingestion):
    ingestion.store.fail_on = {"upsert"}

    failed = upload(ingestion, manual_pdf())

    assert failed.status_code == 503
    assert failed.json()["detail"]["code"] == "vector_store_failed"

    retried = upload(ingestion, manual_pdf())

    assert retried.status_code == 201
    assert retried.json()["version_number"] == 1


def test_reconcile_endpoint_verifies_a_document(ingestion):
    first = upload(ingestion, manual_pdf()).json()

    response = ingestion.client.post(f"/documents/{first['document_id']}/reconcile")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "completed"
    assert body["embedded"] == body["deleted"] == 0
    assert body["decision"] is None


def test_reconcile_unknown_document_is_a_404(ingestion):
    response = ingestion.client.post("/documents/999999/reconcile")

    assert response.status_code == 404


def test_missing_default_project_uses_the_existing_structured_error(
    ingestion, monkeypatch
):
    monkeypatch.setattr(settings, "DEFAULT_PROJECT_NAME", "No such project")

    response = upload(ingestion, manual_pdf())

    assert response.status_code == 500
    assert response.json()["detail"]["code"] == "default_project_not_found"


# -- runtime and lifecycle ---------------------------------------------------


def test_unavailable_components_answer_503_without_leaking(client, monkeypatch):
    def broken(self):
        raise RuntimeError("SECRET-PATH could not load")

    monkeypatch.setattr(IngestionRuntime, "_build", broken)

    response = client.post(
        "/documents",
        files={"file": ("manual.pdf", manual_pdf(), "application/pdf")},
    )

    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "ingestion_unavailable"
    assert "SECRET-PATH" not in response.text


def test_runtime_loads_components_once_and_reloads_after_close(monkeypatch):
    builds = []
    monkeypatch.setattr(
        IngestionRuntime,
        "_build",
        lambda self: builds.append(1) or object(),
    )
    runtime = IngestionRuntime()

    first = runtime.components()
    assert runtime.components() is first
    assert builds == [1]

    runtime.close()
    runtime.components()
    assert builds == [1, 1]


def test_application_start_does_not_load_the_model_by_default(monkeypatch):
    builds = []
    monkeypatch.setattr(
        IngestionRuntime,
        "_build",
        lambda self: builds.append(1) or object(),
    )
    monkeypatch.setattr(settings, "EMBEDDING_PRELOAD", 0)

    with TestClient(app) as started:
        assert started.get("/health").status_code == 200

    assert builds == []


def test_preload_loads_the_model_once_at_start_and_closes_on_stop(
    monkeypatch,
):
    builds = []
    monkeypatch.setattr(
        IngestionRuntime,
        "_build",
        lambda self: builds.append(1) or object(),
    )
    monkeypatch.setattr(settings, "EMBEDDING_PRELOAD", 1)

    with TestClient(app) as started:
        runtime = started.app.state.ingestion_runtime
        assert builds == [1]
        assert runtime.components() is runtime.components()

    assert builds == [1]
    assert runtime._components is None
