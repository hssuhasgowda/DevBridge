"""Search against real PostgreSQL eligibility and real ingestion."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from backend.app.core.unit_of_work import SqlAlchemyUnitOfWork
from backend.app.models import Document, Project
from backend.app.services.document_ingestion_service import (
    DocumentIngestionService,
    IngestionGate,
)
from backend.app.services.ingestion.filenames import sanitise_filename
from backend.app.services.ingestion.structure import Block
from backend.app.services.retrieval.bm25 import SPARSE_VECTOR_NAME
from backend.app.services.retrieval.catalog import DatabaseSearchCatalog
from backend.app.services.retrieval.hybrid_search import (
    HybridSearchService,
    SearchRequest,
)
from backend.tests.ingestion_support import (
    FakeEmbedder,
    FlakyStore,
    SimulatedCrash,
    make_client_and_store,
    make_prepared,
    stored_points,
)

TICKET_BLOCKS = [
    Block("heading", "Incident notes", 1),
    Block(
        "paragraph",
        "Ticket ERSL-1045 covers the nightly export failure and its retry fix "
        "using an idempotency key across the billing pipeline.",
        1,
    ),
]


@pytest.fixture
def project_id(test_project, db_session):
    value = test_project.id
    db_session.rollback()
    return value


@pytest.fixture
def qdrant():
    client, store = make_client_and_store()
    return client, FlakyStore(store)


@pytest.fixture
def embedder():
    return FakeEmbedder()


@pytest.fixture
def ingestion(db_session, embedder, qdrant):
    return DocumentIngestionService(
        SqlAlchemyUnitOfWork(db_session),
        embedder,
        qdrant[1],
        gate=IngestionGate(2),
        lease_seconds=900,
    )


def ingest(service, project, blocks, name="notes.pdf"):
    return service.ingest_prepared(
        sanitise_filename(name),
        make_prepared(blocks),
        project_id=project,
    )


def searcher(db_session, embedder, qdrant):
    db_session.rollback()
    return HybridSearchService(
        embedder=embedder,
        index=qdrant[1]._store,
        catalog=DatabaseSearchCatalog(SqlAlchemyUnitOfWork(db_session)),
    )


def test_ingestion_stores_identifiers_and_sparse_vector(ingestion, project_id, qdrant):
    ingest(ingestion, project_id, TICKET_BLOCKS)
    points = stored_points(qdrant[0], with_vectors=True)
    record = next(iter(points.values()))
    assert "ERSL-1045" in record.payload["identifiers"]
    assert SPARSE_VECTOR_NAME in record.vector


def test_completed_document_is_searchable_by_id_and_text(
    ingestion, project_id, qdrant, embedder, db_session
):
    outcome = ingest(ingestion, project_id, TICKET_BLOCKS)
    service = searcher(db_session, embedder, qdrant)

    by_id = service.search(
        SearchRequest("Find ERSL-1045", project_id=project_id, rerank=False)
    )
    assert by_id.hits[0].document_id == outcome.document_id
    assert by_id.hits[0].exact_rank == 1

    by_text = service.search(
        SearchRequest("idempotency key", project_id=project_id, rerank=False)
    )
    assert by_text.hits[0].sparse_rank == 1
    assert by_text.hits[0].project_id == project_id


def test_other_projects_are_isolated(
    ingestion, project_id, qdrant, embedder, db_session
):
    ingest(ingestion, project_id, TICKET_BLOCKS)
    other = Project(name="Other project", description="isolation test")
    db_session.add(other)
    db_session.flush()
    other_id = other.id
    db_session.commit()
    service = searcher(db_session, embedder, qdrant)

    response = service.search(
        SearchRequest("idempotency key", project_id=other_id, rerank=False)
    )
    assert response.hits == ()


def test_unfinished_version_is_excluded_even_if_points_exist(
    ingestion, project_id, qdrant, embedder, db_session
):
    client, store = qdrant
    store.crash_on = {"document_point_ids"}
    with pytest.raises(SimulatedCrash):
        ingest(ingestion, project_id, TICKET_BLOCKS)
    # Points reached Qdrant, but the version never completed.
    assert stored_points(client)
    service = searcher(db_session, embedder, qdrant)

    response = service.search(
        SearchRequest("Find ERSL-1045", project_id=project_id, rerank=False)
    )
    assert response.hits == ()


def test_soft_deleted_document_is_excluded(
    ingestion, project_id, qdrant, embedder, db_session
):
    outcome = ingest(ingestion, project_id, TICKET_BLOCKS)
    document = db_session.scalars(
        select(Document).where(Document.id == outcome.document_id)
    ).one()
    document.is_deleted = True
    document.deleted_at = datetime.now(UTC)
    document.deleted_by = "test"
    db_session.commit()
    service = searcher(db_session, embedder, qdrant)

    response = service.search(
        SearchRequest("idempotency key", project_id=project_id, rerank=False)
    )
    assert response.hits == ()


def test_rebuild_vectors_into_new_collection_restores_search(
    ingestion, project_id, qdrant, embedder, db_session
):
    outcome = ingest(ingestion, project_id, TICKET_BLOCKS)
    new_client, new_store = make_client_and_store()
    rebuilt = DocumentIngestionService(
        SqlAlchemyUnitOfWork(db_session),
        embedder,
        FlakyStore(new_store),
        gate=IngestionGate(2),
    )

    result = rebuilt.rebuild_vectors(outcome.document_id)

    assert result.status == "completed"
    assert result.embedded == result.chunk_count > 0
    assert len(stored_points(new_client)) == result.chunk_count
    service = HybridSearchService(
        embedder=embedder,
        index=new_store,
        catalog=DatabaseSearchCatalog(SqlAlchemyUnitOfWork(db_session)),
    )
    db_session.rollback()
    response = service.search(
        SearchRequest("Find ERSL-1045", project_id=project_id, rerank=False)
    )
    assert response.hits and response.hits[0].exact_rank == 1
