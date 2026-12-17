from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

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
from backend.app.services.ingestion.chunk_diff import desired_chunks
from backend.app.services.ingestion.duplicates import UploadDecision
from backend.app.services.ingestion.errors import (
    AmbiguousDocumentError,
    ConcurrentIngestionError,
    DocumentNameMismatchError,
    DocumentNotFoundError,
    EmbeddingFailedError,
    IngestionBusyError,
    VectorStoreError,
)
from backend.app.services.ingestion.filenames import sanitise_filename
from backend.app.services.ingestion.structure import Block
from backend.app.services.ingestion.vector_store import VectorPoint
from backend.tests.ingestion_fakes import sentence
from backend.tests.ingestion_support import (
    FakeEmbedder,
    FlakyStore,
    SimulatedCrash,
    dense_vector,
    doc_a,
    make_client_and_store,
    make_prepared,
    section_blocks,
    stored_points,
)

FILE = sanitise_filename("guide.pdf")


# -- helpers -------------------------------------------------------------


@pytest.fixture
def project_id(test_project, db_session):
    """The project id as a plain int, with no session transaction left open."""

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
def service(db_session, embedder, qdrant):
    return DocumentIngestionService(
        SqlAlchemyUnitOfWork(db_session),
        embedder,
        qdrant[1],
        gate=IngestionGate(2),
        lease_seconds=900,
    )


def ingest(service, project, blocks, *, salt="", filename=FILE, document_id=None):
    return service.ingest_prepared(
        filename,
        make_prepared(blocks, file_salt=salt),
        document_id=document_id,
        project_id=project,
    )


def chunk_ids(document_id, blocks):
    return {
        str(item.id)
        for item in desired_chunks(document_id, make_prepared(blocks).chunks)
    }


def read_versions(db_session, document_id):
    rows = db_session.scalars(
        select(DocumentVersion)
        .where(DocumentVersion.document_id == document_id)
        .order_by(DocumentVersion.version_number)
    ).all()
    result = [
        (v.version_number, v.status, v.error_code, v.content_sha256) for v in rows
    ]
    db_session.rollback()
    return result


def read_chunks(db_session, document_id):
    rows = db_session.scalars(
        select(DocumentChunk).where(DocumentChunk.document_id == document_id)
    ).all()
    result = {
        str(c.id): (c.vector_state, c.chunk_index, c.embedding_model) for c in rows
    }
    db_session.rollback()
    return result


def backdate_versions(db_session, document_id, hours=1):
    db_session.execute(
        update(DocumentVersion)
        .where(DocumentVersion.document_id == document_id)
        .values(updated_at=datetime.now(UTC) - timedelta(hours=hours))
    )
    db_session.commit()


def edit_paragraph(blocks, section, paragraph_index, text_topic="edited"):
    """Replace one paragraph of a section (headings are not counted)."""

    result = list(blocks)
    heading_at = next(
        i
        for i, block in enumerate(result)
        if block.kind == "heading" and block.text == f"Section {section}"
    )
    result[heading_at + 1 + paragraph_index] = Block(
        "paragraph", sentence(text_topic, 30), 1
    )
    return result


def insert_paragraph(blocks, section, paragraph_index):
    result = list(blocks)
    heading_at = next(
        i
        for i, block in enumerate(result)
        if block.kind == "heading" and block.text == f"Section {section}"
    )
    result.insert(
        heading_at + 1 + paragraph_index,
        Block("paragraph", sentence("inserted", 30), 1),
    )
    return result


def remove_paragraph(blocks, section, paragraph_index):
    result = list(blocks)
    heading_at = next(
        i
        for i, block in enumerate(result)
        if block.kind == "heading" and block.text == f"Section {section}"
    )
    del result[heading_at + 1 + paragraph_index]
    return result


def assert_consistent(db_session, client, document_id):
    """Qdrant holds exactly the document's chunk rows, all synced."""

    chunks = read_chunks(db_session, document_id)
    points = {
        key: point
        for key, point in stored_points(client).items()
        if point.payload["document_id"] == document_id
    }
    assert set(points) == set(chunks)
    assert {state for state, _, _ in chunks.values()} <= {"synced"}
    for chunk_id, (_, index, _) in chunks.items():
        assert points[chunk_id].payload["chunk_index"] == index


# -- first ingestion and unchanged uploads ----------------------------------


def test_first_ingestion_embeds_stores_and_completes(
    service, project_id, embedder, qdrant, db_session
):
    client, _ = qdrant
    blocks = doc_a()
    expected = len(make_prepared(blocks).chunks)

    outcome = ingest(service, project_id, blocks)

    assert outcome.status == "completed"
    assert outcome.decision is UploadDecision.NEW_DOCUMENT
    assert outcome.version_number == 1
    assert (outcome.embedded, outcome.reused, outcome.deleted) == (
        expected,
        0,
        0,
    )
    points = stored_points(client, with_vectors=True)
    assert set(points) == chunk_ids(outcome.document_id, blocks)
    assert all(len(dense_vector(p)) == embedder.dimension for p in points.values())
    assert_consistent(db_session, client, outcome.document_id)

    version = db_session.scalars(select(DocumentVersion)).one()
    assert version.status == "completed"
    assert version.completed_at is not None
    assert version.chunk_count == expected
    assert version.embedding_model == "fake-model"
    db_session.rollback()


def test_points_carry_the_required_payload(service, project_id, qdrant):
    client, _ = qdrant
    outcome = ingest(service, project_id, doc_a())

    payload = next(iter(stored_points(client).values())).payload

    assert payload["document_id"] == outcome.document_id
    assert payload["document_version"] == 1
    assert payload["project_id"] == project_id
    assert {
        "chunk_id",
        "content_hash",
        "occurrence",
        "chunk_index",
        "page_start",
        "page_end",
        "heading",
        "text",
        "embedding_model",
        "document_name",
    } <= set(payload)
    assert payload["document_name"] == "guide.pdf"


def test_identical_upload_creates_nothing_and_embeds_nothing(
    service, project_id, embedder, qdrant, db_session
):
    first = ingest(service, project_id, doc_a())
    embedded_before = list(embedder.embedded_texts)

    second = ingest(service, project_id, doc_a())

    assert second.status == "unchanged"
    assert second.decision is UploadDecision.UNCHANGED_FILE
    assert second.version_number == 1
    assert embedder.embedded_texts == embedded_before
    assert len(read_versions(db_session, first.document_id)) == 1
    assert_consistent(db_session, qdrant[0], first.document_id)


def test_same_content_in_different_bytes_creates_no_version(
    service, project_id, embedder, db_session
):
    first = ingest(service, project_id, doc_a())
    embedded_before = len(embedder.embedded_texts)

    second = ingest(service, project_id, doc_a(), salt="re-saved")

    assert second.decision is UploadDecision.UNCHANGED_CONTENT
    assert second.status == "unchanged"
    assert len(embedder.embedded_texts) == embedded_before
    assert len(read_versions(db_session, first.document_id)) == 1


# -- incremental processing -------------------------------------------------


def test_modified_paragraph_embeds_only_new_chunks(
    service, project_id, embedder, qdrant, db_session
):
    client, _ = qdrant
    first = ingest(service, project_id, doc_a())
    old_ids = chunk_ids(first.document_id, doc_a())
    embedder.embedded_texts.clear()
    edited = edit_paragraph(doc_a(), "C", 1)

    outcome = ingest(service, project_id, edited)

    new_ids = chunk_ids(first.document_id, edited)
    assert outcome.version_number == 2
    assert outcome.embedded == len(new_ids - old_ids) > 0
    assert outcome.deleted == len(old_ids - new_ids) > 0
    assert outcome.reused == len(new_ids & old_ids) > 0
    assert len(embedder.embedded_texts) == outcome.embedded
    assert all(
        text.startswith("Section C") or "edited" in text
        for text in embedder.embedded_texts
    )
    assert set(stored_points(client)) == new_ids
    assert_consistent(db_session, client, first.document_id)


def test_unchanged_chunks_keep_their_original_vectors(service, project_id, qdrant):
    client, _ = qdrant
    first = ingest(service, project_id, doc_a())
    before = {
        key: dense_vector(point)
        for key, point in stored_points(client, with_vectors=True).items()
    }

    ingest(service, project_id, edit_paragraph(doc_a(), "C", 1))

    after = stored_points(client, with_vectors=True)
    shared = set(before) & set(after)
    assert shared
    assert all(before[key] == dense_vector(after[key]) for key in shared)
    assert first.document_id


def test_inserted_paragraph_refreshes_metadata_of_shifted_chunks(
    service, project_id, embedder, qdrant, db_session
):
    client, _ = qdrant
    first = ingest(service, project_id, doc_a())
    old_ids = chunk_ids(first.document_id, doc_a())
    embedder.embedded_texts.clear()
    edited = insert_paragraph(doc_a(), "A", 1)

    outcome = ingest(service, project_id, edited)

    new_ids = chunk_ids(first.document_id, edited)
    assert outcome.embedded == len(new_ids - old_ids)
    assert 0 < outcome.embedded < len(new_ids)
    unchanged = new_ids & old_ids
    assert unchanged
    points = stored_points(client)
    # Sections after the insertion kept their vectors but moved position,
    # and every point now reports the new version.
    assert {p.payload["document_version"] for p in points.values()} == {2}
    assert_consistent(db_session, client, first.document_id)


def test_deleted_paragraph_removes_obsolete_vectors(
    service, project_id, embedder, qdrant, db_session
):
    client, _ = qdrant
    first = ingest(service, project_id, doc_a())
    old_ids = chunk_ids(first.document_id, doc_a())
    edited = remove_paragraph(doc_a(), "D", 3)

    outcome = ingest(service, project_id, edited)

    new_ids = chunk_ids(first.document_id, edited)
    assert outcome.deleted == len(old_ids - new_ids) > 0
    assert set(stored_points(client)) == new_ids
    assert_consistent(db_session, client, first.document_id)


def test_a_b_a_history_keeps_versions_and_restores_the_content(
    service, project_id, embedder, qdrant, db_session
):
    client, _ = qdrant
    first = ingest(service, project_id, doc_a())
    document_id = first.document_id
    changed = edit_paragraph(doc_a(), "B", 0)
    ingest(service, project_id, changed)
    embedder.embedded_texts.clear()

    third = ingest(service, project_id, doc_a())

    hash_a = make_prepared(doc_a()).content_sha256
    hash_b = make_prepared(changed).content_sha256
    assert third.decision is UploadDecision.NEW_VERSION
    assert third.version_number == 3
    versions = read_versions(db_session, document_id)
    assert [(n, status, h) for n, status, _, h in versions] == [
        (1, "completed", hash_a),
        (2, "completed", hash_b),
        (3, "completed", hash_a),
    ]
    assert set(stored_points(client)) == chunk_ids(document_id, doc_a())
    # A's removed chunks were deleted, so returning to A embeds them again.
    only_a = chunk_ids(document_id, doc_a()) - chunk_ids(document_id, changed)
    assert third.embedded == len(only_a)
    assert_consistent(db_session, client, document_id)

    again = ingest(service, project_id, doc_a())
    assert again.status == "unchanged"
    assert len(read_versions(db_session, document_id)) == 3


def test_a_model_change_reembeds_kept_chunks(db_session, project_id, qdrant, embedder):
    client, store = qdrant
    old_service = DocumentIngestionService(
        SqlAlchemyUnitOfWork(db_session), embedder, store, gate=IngestionGate(1)
    )
    first = ingest(old_service, project_id, doc_a())
    new_embedder = FakeEmbedder(model_name="newer-model")
    new_service = DocumentIngestionService(
        SqlAlchemyUnitOfWork(db_session),
        new_embedder,
        store,
        gate=IngestionGate(1),
    )

    outcome = ingest(new_service, project_id, edit_paragraph(doc_a(), "C", 0))

    total = len(make_prepared(edit_paragraph(doc_a(), "C", 0)).chunks)
    assert outcome.embedded == total
    chunks = read_chunks(db_session, first.document_id)
    assert {model for _, _, model in chunks.values()} == {"newer-model"}


def test_repeated_synchronisation_of_one_version_is_a_no_op(
    service, project_id, embedder, qdrant, db_session
):
    first = ingest(service, project_id, doc_a())
    before = stored_points(qdrant[0], with_vectors=True)
    embedder.embedded_texts.clear()

    for _ in range(2):
        outcome = service.reconcile(first.document_id)
        assert outcome.status == "completed"
        assert (outcome.embedded, outcome.deleted) == (0, 0)
        assert outcome.version_number == 1

    after = stored_points(qdrant[0], with_vectors=True)
    assert {k: dense_vector(v) for k, v in after.items()} == {
        k: dense_vector(v) for k, v in before.items()
    }
    assert embedder.embedded_texts == []
    assert len(read_versions(db_session, first.document_id)) == 1


# -- failure and recovery ---------------------------------------------------


def test_embedding_failure_leaves_a_failed_version_that_retries_safely(
    service, project_id, embedder, qdrant, db_session
):
    client, _ = qdrant
    embedder.fail_with = EmbeddingFailedError()
    blocks = doc_a()

    with pytest.raises(EmbeddingFailedError):
        ingest(service, project_id, blocks)

    document_id = db_session.scalars(select(Document.id)).one()
    db_session.rollback()
    assert [v[:3] for v in read_versions(db_session, document_id)] == [
        (1, "failed", "embedding_failed")
    ]
    chunks = read_chunks(db_session, document_id)
    assert {state for state, _, _ in chunks.values()} == {"pending"}
    assert stored_points(client) == {}

    embedder.fail_with = None
    outcome = ingest(service, project_id, blocks)

    assert outcome.status == "completed"
    assert outcome.version_number == 1
    assert [v[:3] for v in read_versions(db_session, document_id)] == [
        (1, "completed", None)
    ]
    assert_consistent(db_session, client, document_id)


def test_vector_store_failure_on_upsert_retries_safely(
    service, project_id, qdrant, db_session
):
    client, store = qdrant
    store.fail_on = {"upsert"}

    with pytest.raises(VectorStoreError):
        ingest(service, project_id, doc_a())

    document_id = db_session.scalars(select(Document.id)).one()
    db_session.rollback()
    assert read_versions(db_session, document_id)[0][1] == "failed"

    outcome = ingest(service, project_id, doc_a())

    assert outcome.status == "completed"
    assert_consistent(db_session, client, document_id)


def test_failure_after_upsert_never_completes_and_old_and_new_coexist(
    service, project_id, qdrant, db_session
):
    client, store = qdrant
    first = ingest(service, project_id, doc_a())
    document_id = first.document_id
    edited = edit_paragraph(doc_a(), "C", 1)
    store.fail_on = {"delete"}

    with pytest.raises(VectorStoreError):
        ingest(service, project_id, edited)

    versions = read_versions(db_session, document_id)
    assert [v[:2] for v in versions] == [(1, "completed"), (2, "failed")]
    old_ids = chunk_ids(document_id, doc_a())
    new_ids = chunk_ids(document_id, edited)
    # Both generations are in Qdrant until the delete is retried.
    assert set(stored_points(client)) == old_ids | new_ids

    outcome = service.reconcile(document_id)

    assert outcome.status == "completed"
    assert outcome.deleted == len(old_ids - new_ids)
    assert set(stored_points(client)) == new_ids
    assert read_versions(db_session, document_id)[1][1] == "completed"
    assert_consistent(db_session, client, document_id)


def test_a_crashed_ingestion_blocks_others_until_its_lease_expires(
    service, project_id, qdrant, db_session
):
    client, store = qdrant
    store.crash_on = {"upsert"}

    with pytest.raises(SimulatedCrash):
        ingest(service, project_id, doc_a())

    document_id = db_session.scalars(select(Document.id)).one()
    db_session.rollback()
    assert read_versions(db_session, document_id)[0][1] == "processing"
    with pytest.raises(ConcurrentIngestionError):
        ingest(service, project_id, doc_a())
    with pytest.raises(ConcurrentIngestionError):
        service.reconcile(document_id)

    backdate_versions(db_session, document_id)
    outcome = ingest(service, project_id, doc_a())

    assert outcome.status == "completed"
    assert outcome.version_number == 1
    assert_consistent(db_session, client, document_id)


def test_reconcile_finishes_a_crashed_ingestion_from_stored_text(
    service, project_id, embedder, qdrant, db_session
):
    client, store = qdrant
    store.crash_on = {"document_point_ids"}
    with pytest.raises(SimulatedCrash):
        ingest(service, project_id, doc_a())
    document_id = db_session.scalars(select(Document.id)).one()
    db_session.rollback()
    backdate_versions(db_session, document_id)
    embedder.embedded_texts.clear()

    outcome = service.reconcile(document_id)

    assert outcome.status == "completed"
    # The crash came after the upsert, but nothing was marked synced, so
    # the stored text is embedded and upserted again (idempotently).
    assert len(embedder.embedded_texts) == outcome.embedded
    assert_consistent(db_session, client, document_id)
    assert len(stored_points(client)) == outcome.chunk_count


def test_newer_upload_supersedes_an_abandoned_version(
    service, project_id, qdrant, db_session
):
    client, store = qdrant
    store.crash_on = {"upsert"}
    with pytest.raises(SimulatedCrash):
        ingest(service, project_id, doc_a())
    document_id = db_session.scalars(select(Document.id)).one()
    db_session.rollback()
    backdate_versions(db_session, document_id)
    other = edit_paragraph(doc_a(), "A", 0)

    outcome = ingest(service, project_id, other)

    assert outcome.version_number == 2
    assert [v[:3] for v in read_versions(db_session, document_id)] == [
        (1, "failed", "superseded"),
        (2, "completed", None),
    ]
    assert set(stored_points(client)) == chunk_ids(document_id, other)
    assert_consistent(db_session, client, document_id)


def test_a_superseded_run_cannot_complete_the_newer_version(
    service, project_id, qdrant, db_session
):
    client, store = qdrant
    ingest(service, project_id, doc_a())
    document_id = db_session.scalars(select(Document.id)).one()
    db_session.rollback()

    version_id = db_session.scalars(select(DocumentVersion.id)).one()
    db_session.rollback()
    db_session.execute(
        update(DocumentVersion)
        .where(DocumentVersion.id == version_id)
        .values(status="failed", error_code="superseded", completed_at=None)
    )
    db_session.commit()

    with pytest.raises(ConcurrentIngestionError):
        service._complete(document_id, version_id, [], 0)

    assert read_versions(db_session, document_id)[0][1] == "failed"


def test_reverting_after_a_failed_change_converges_on_the_reverted_content(
    service, project_id, qdrant, db_session
):
    client, store = qdrant
    first = ingest(service, project_id, doc_a())
    document_id = first.document_id
    store.fail_on = {"delete"}
    with pytest.raises(VectorStoreError):
        ingest(service, project_id, edit_paragraph(doc_a(), "C", 1))

    outcome = ingest(service, project_id, doc_a())

    # Not "unchanged": the stored chunk set was mid-change.
    assert outcome.status == "completed"
    assert outcome.version_number == 3
    assert set(stored_points(client)) == chunk_ids(document_id, doc_a())
    assert [v[1] for v in read_versions(db_session, document_id)] == [
        "completed",
        "failed",
        "completed",
    ]
    assert_consistent(db_session, client, document_id)


def test_stray_points_for_a_document_are_swept(service, project_id, qdrant, db_session):
    client, store = qdrant
    first = ingest(service, project_id, doc_a())
    stray = VectorPoint(
        __import__("uuid").uuid4(),
        [0.1] * 8,
        {"document_id": first.document_id},
    )
    store._store.upsert([stray])

    outcome = service.reconcile(first.document_id)

    assert outcome.deleted == 1
    assert str(stray.id) not in stored_points(client)
    assert_consistent(db_session, client, first.document_id)


def test_reconcile_unfinished_resumes_failed_documents_only(
    service, project_id, qdrant, db_session
):
    client, store = qdrant
    ingest(service, project_id, doc_a(), filename=sanitise_filename("ok.pdf"))
    store.fail_on = {"upsert"}
    with pytest.raises(VectorStoreError):
        ingest(
            service,
            project_id,
            doc_a(),
            filename=sanitise_filename("broken.pdf"),
        )
    broken_id = db_session.scalars(
        select(Document.id).where(Document.source_key == "broken.pdf")
    ).one()
    db_session.rollback()

    results = service.reconcile_unfinished()

    assert results == {broken_id: "completed"}
    assert_consistent(db_session, client, broken_id)
    assert service.reconcile_unfinished() == {}


def test_a_fresh_processing_version_is_not_reconciled_automatically(
    service, project_id, qdrant, db_session
):
    client, store = qdrant
    store.crash_on = {"upsert"}
    with pytest.raises(SimulatedCrash):
        ingest(service, project_id, doc_a())
    document_id = db_session.scalars(select(Document.id)).one()
    db_session.rollback()

    assert service.reconcile_unfinished() == {}

    backdate_versions(db_session, document_id)
    assert service.reconcile_unfinished() == {document_id: "completed"}


# -- document identity -------------------------------------------------------


def test_case_only_filename_difference_is_ambiguous(service, project_id, db_session):
    first = ingest(
        service, project_id, doc_a(), filename=sanitise_filename("Guide.pdf")
    )

    with pytest.raises(AmbiguousDocumentError):
        ingest(
            service,
            project_id,
            edit_paragraph(doc_a(), "A", 0),
            filename=sanitise_filename("guide.pdf"),
        )

    assert db_session.scalars(select(Document.id)).all() == [first.document_id]
    db_session.rollback()
    assert len(read_versions(db_session, first.document_id)) == 1


def test_explicit_document_id_resolves_an_ambiguous_name(service, project_id):
    first = ingest(
        service, project_id, doc_a(), filename=sanitise_filename("Guide.pdf")
    )

    outcome = ingest(
        service,
        project_id,
        edit_paragraph(doc_a(), "A", 0),
        filename=sanitise_filename("guide.pdf"),
        document_id=first.document_id,
    )

    assert outcome.document_id == first.document_id
    assert outcome.version_number == 2


def test_explicit_document_id_with_another_filename_is_refused(service, project_id):
    first = ingest(service, project_id, doc_a())

    with pytest.raises(DocumentNameMismatchError):
        ingest(
            service,
            project_id,
            edit_paragraph(doc_a(), "A", 0),
            filename=sanitise_filename("other.pdf"),
            document_id=first.document_id,
        )


def test_unknown_document_id_is_not_found(service, project_id):
    with pytest.raises(DocumentNotFoundError):
        ingest(service, project_id, doc_a(), document_id=999_999)


def test_document_of_another_project_is_not_found(service, project_id, db_session):
    first = ingest(service, project_id, doc_a())
    other = Project(name="Another project for documents")
    db_session.add(other)
    db_session.flush()
    other_id = other.id
    db_session.commit()

    with pytest.raises(DocumentNotFoundError):
        ingest(service, other_id, doc_a(), document_id=first.document_id)


def test_documents_with_different_names_stay_independent(
    service, project_id, qdrant, db_session
):
    client, _ = qdrant
    one = ingest(service, project_id, doc_a(), filename=sanitise_filename("one.pdf"))
    two = ingest(service, project_id, doc_a(), filename=sanitise_filename("two.pdf"))

    assert one.document_id != two.document_id
    assert one.embedded == two.embedded > 0
    ids_one = chunk_ids(one.document_id, doc_a())
    ids_two = chunk_ids(two.document_id, doc_a())
    assert not ids_one & ids_two
    assert set(stored_points(client)) == ids_one | ids_two

    ingest(
        service,
        project_id,
        edit_paragraph(doc_a(), "A", 0),
        filename=sanitise_filename("one.pdf"),
    )
    assert {
        key
        for key, p in stored_points(client).items()
        if p.payload["document_id"] == two.document_id
    } == ids_two


# -- concurrency limits ----------------------------------------------------------


def test_fresh_processing_version_refuses_a_concurrent_upload(
    service, project_id, db_session
):
    first = ingest(service, project_id, doc_a())
    db_session.execute(
        update(DocumentVersion)
        .where(DocumentVersion.document_id == first.document_id)
        .values(status="processing", completed_at=None)
    )
    db_session.commit()

    with pytest.raises(ConcurrentIngestionError):
        ingest(service, project_id, edit_paragraph(doc_a(), "A", 0))


def test_gate_rejects_work_beyond_the_limit_and_releases_slots():
    gate = IngestionGate(1)

    with gate.slot(), pytest.raises(IngestionBusyError), gate.slot():
        pass
    with gate.slot():
        pass


def test_gate_requires_a_positive_limit():
    with pytest.raises(ValueError):
        IngestionGate(0)


def test_ingest_requires_a_preparation_step(service):
    with pytest.raises(RuntimeError):
        service.ingest(object())


def test_section_blocks_helper_builds_distinct_sections():
    assert section_blocks("X") != section_blocks("Y")
