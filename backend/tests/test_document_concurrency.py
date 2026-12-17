"""Real-connection concurrency tests for document ingestion.

These commit rows to the guarded ``devbridge_test_db`` (two connections
cannot see each other's uncommitted work) and delete them afterwards.
"""

import threading

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend.app.core.unit_of_work import SqlAlchemyUnitOfWork
from backend.app.models import (
    Document,
    DocumentChunk,
    DocumentVersion,
    Project,
)
from backend.app.services.document_ingestion_service import (
    DocumentIngestionService,
    IngestionGate,
)
from backend.app.services.ingestion.errors import ConcurrentIngestionError
from backend.app.services.ingestion.filenames import sanitise_filename
from backend.tests.ingestion_support import (
    FakeEmbedder,
    doc_a,
    make_client_and_store,
    make_prepared,
    stored_points,
)

WAIT_SECONDS = 20


@pytest.fixture
def committed_project(test_engine):
    with Session(test_engine) as session:
        project = Project(name="Concurrency test project")
        session.add(project)
        session.commit()
        project_id = project.id
    try:
        yield project_id
    finally:
        with test_engine.begin() as connection:
            documents = select(Document.id).where(Document.project_id == project_id)
            connection.execute(
                delete(DocumentChunk).where(DocumentChunk.document_id.in_(documents))
            )
            connection.execute(
                delete(DocumentVersion).where(
                    DocumentVersion.document_id.in_(documents)
                )
            )
            connection.execute(
                delete(Document).where(Document.project_id == project_id)
            )
            connection.execute(delete(Project).where(Project.id == project_id))


class BlockingEmbedder(FakeEmbedder):
    """Pauses inside embedding so a test can interleave another request."""

    def __init__(self) -> None:
        super().__init__()
        self.entered = threading.Event()
        self.release = threading.Event()

    def embed_documents(self, texts):
        self.entered.set()
        if not self.release.wait(WAIT_SECONDS):
            raise TimeoutError
        return super().embed_documents(texts)


def run_ingest(test_engine, embedder, store, project_id, name, blocks):
    with Session(test_engine) as session:
        service = DocumentIngestionService(
            SqlAlchemyUnitOfWork(session),
            embedder,
            store,
            gate=IngestionGate(4),
        )
        return service.ingest_prepared(
            sanitise_filename(name),
            make_prepared(blocks),
            project_id=project_id,
        )


def versions_of(test_engine, project_id):
    with Session(test_engine) as session:
        rows = session.execute(
            select(DocumentVersion.version_number, DocumentVersion.status)
            .join(Document, Document.id == DocumentVersion.document_id)
            .where(Document.project_id == project_id)
            .order_by(DocumentVersion.version_number)
        ).all()
        return [tuple(row) for row in rows]


def test_document_row_lock_blocks_a_second_locker(test_engine, committed_project):
    client, store = make_client_and_store()
    outcome = run_ingest(
        test_engine,
        FakeEmbedder(),
        store,
        committed_project,
        "guide.pdf",
        doc_a(),
    )
    holder, contender = Session(test_engine), Session(test_engine)
    try:
        holder.begin()
        assert (
            SqlAlchemyUnitOfWork(holder).documents.lock_active(outcome.document_id)
            is not None
        )

        contender.begin()
        with pytest.raises(OperationalError):
            contender.execute(
                text("SELECT id FROM documents WHERE id = :id FOR UPDATE NOWAIT"),
                {"id": outcome.document_id},
            )
        contender.rollback()

        holder.rollback()
        contender.begin()
        contender.execute(
            text("SELECT id FROM documents WHERE id = :id FOR UPDATE NOWAIT"),
            {"id": outcome.document_id},
        )
    finally:
        holder.close()
        contender.close()
    assert client


def test_an_ingestion_in_flight_refuses_a_second_upload_of_the_document(
    test_engine, committed_project
):
    client, store = make_client_and_store()
    blocking = BlockingEmbedder()
    result: dict = {}

    def first_upload():
        try:
            result["outcome"] = run_ingest(
                test_engine,
                blocking,
                store,
                committed_project,
                "guide.pdf",
                doc_a(),
            )
        except BaseException as error:  # noqa: BLE001 - reported to the test
            result["error"] = error

    worker = threading.Thread(target=first_upload)
    worker.start()
    try:
        assert blocking.entered.wait(WAIT_SECONDS)
        with pytest.raises(ConcurrentIngestionError):
            run_ingest(
                test_engine,
                FakeEmbedder(),
                store,
                committed_project,
                "guide.pdf",
                doc_a()[:-1],
            )
        assert versions_of(test_engine, committed_project) == [(1, "processing")]
    finally:
        blocking.release.set()
        worker.join(WAIT_SECONDS)

    assert "error" not in result, result.get("error")
    assert result["outcome"].status == "completed"
    assert versions_of(test_engine, committed_project) == [(1, "completed")]
    assert len(stored_points(client)) == result["outcome"].chunk_count


@pytest.mark.parametrize("round_number", range(5))
def test_simultaneous_identical_uploads_leave_one_consistent_version(
    test_engine, committed_project, round_number
):
    client, store = make_client_and_store()
    barrier = threading.Barrier(2)
    results: list = []
    guard = threading.Lock()

    def upload():
        embedder = FakeEmbedder()
        try:
            barrier.wait(WAIT_SECONDS)
            outcome = run_ingest(
                test_engine,
                embedder,
                store,
                committed_project,
                "guide.pdf",
                doc_a(),
            )
        except ConcurrentIngestionError as error:
            outcome = error
        except BaseException as error:  # noqa: BLE001 - reported to the test
            outcome = error
        with guard:
            results.append(outcome)

    threads = [threading.Thread(target=upload) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(WAIT_SECONDS)

    unexpected = [
        r
        for r in results
        if isinstance(r, BaseException) and not isinstance(r, ConcurrentIngestionError)
    ]
    assert not unexpected, unexpected
    assert len(results) == 2
    assert any(getattr(r, "status", None) == "completed" for r in results)
    assert versions_of(test_engine, committed_project) == [(1, "completed")]
    expected = len(make_prepared(doc_a()).chunks)
    assert len(stored_points(client)) == expected
