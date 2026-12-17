from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError

from backend.app.models import Document, DocumentChunk, DocumentVersion, Project
from backend.tests.document_schema_verification import verify_document_tables

SHA_A = "a" * 64
SHA_B = "b" * 64


def make_document(project, key="guide.pdf", **overrides):
    values = {
        "project_id": project.id,
        "source_name": key,
        "source_key": key.casefold(),
    }
    values.update(overrides)
    return Document(**values)


def make_version(document, number=1, content=SHA_A, **overrides):
    values = {
        "document_id": document.id,
        "version_number": number,
        "file_sha256": SHA_A,
        "content_sha256": content,
        "page_count": 1,
        "extracted_char_count": 100,
        "chunk_count": 1,
        "embedding_model": "BAAI/bge-small-en-v1.5",
        "embedding_dimension": 384,
        "extraction_metadata": {"extractor": "pypdf"},
    }
    values.update(overrides)
    return DocumentVersion(**values)


def make_chunk(document, version, **overrides):
    values = {
        "id": uuid4(),
        "document_id": document.id,
        "document_version_id": version.id,
        "content_hash": SHA_A,
        "occurrence": 0,
        "chunk_index": 0,
        "text": "Some chunk text.",
        "token_count": 4,
        "page_start": 1,
        "page_end": 1,
        "embedding_model": "BAAI/bge-small-en-v1.5",
    }
    values.update(overrides)
    return DocumentChunk(**values)


def rejects(db_session, *objects):
    db_session.add_all(objects)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


@pytest.fixture
def document(db_session, test_project):
    row = make_document(test_project)
    db_session.add(row)
    db_session.flush()
    return row


@pytest.fixture
def version(db_session, document):
    row = make_version(document)
    db_session.add(row)
    db_session.flush()
    return row


def test_schema_matches_the_expected_structure(db_connection):
    verify_document_tables(db_connection)


def test_defaults_are_applied(db_session, document, version):
    chunk = make_chunk(document, version)
    db_session.add(chunk)
    db_session.flush()
    db_session.refresh(document)
    db_session.refresh(version)
    db_session.refresh(chunk)

    assert document.last_version_number == 0
    assert document.is_deleted is False
    assert version.status == "pending"
    assert version.completed_at is None
    assert chunk.vector_state == "pending"


def test_active_documents_need_a_unique_key_per_project(
    db_session, test_project, document
):
    rejects(db_session, make_document(test_project, key="GUIDE.pdf"))


def test_same_key_is_allowed_in_another_project(db_session, document):
    other = Project(name="Another project")
    db_session.add(other)
    db_session.flush()

    db_session.add(make_document(other, key=document.source_key))
    db_session.flush()


def test_soft_deleted_document_frees_its_key(db_session, test_project, document):
    document.is_deleted = True
    document.deleted_at = datetime.now(UTC)
    document.deleted_by = "system:devbridge"
    db_session.flush()

    db_session.add(make_document(test_project, key=document.source_key))
    db_session.flush()


@pytest.mark.parametrize(
    "overrides",
    [
        {"is_deleted": True},
        {"is_deleted": True, "deleted_at": datetime.now(UTC)},
        {"is_deleted": False, "deleted_by": "someone"},
        {"source_key": ""},
        {"source_name": ""},
        {"last_version_number": -1},
    ],
)
def test_document_check_constraints(db_session, test_project, overrides):
    rejects(db_session, make_document(test_project, **overrides))


def test_document_requires_an_existing_project(db_session):
    rejects(
        db_session, Document(project_id=-1, source_name="a.pdf", source_key="a.pdf")
    )


def test_project_with_documents_cannot_be_physically_deleted(
    db_session, test_project, document
):
    db_session.delete(test_project)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_version_numbers_are_unique_per_document(db_session, document, version):
    rejects(db_session, make_version(document, number=1, content=SHA_B))


def test_history_may_return_to_earlier_content(db_session, document, version):
    # Versions: A (fixture), B, then A again.
    db_session.add_all(
        [
            make_version(document, number=2, content=SHA_B),
            make_version(document, number=3, content=SHA_A),
        ]
    )
    db_session.flush()

    rows = (
        db_session.query(DocumentVersion)
        .filter_by(document_id=document.id)
        .order_by(DocumentVersion.version_number)
        .all()
    )
    assert [row.content_sha256 for row in rows] == [SHA_A, SHA_B, SHA_A]


def test_same_content_hash_is_allowed_for_another_document(
    db_session, test_project, version
):
    other = make_document(test_project, key="other.pdf")
    db_session.add(other)
    db_session.flush()

    db_session.add(make_version(other, number=1, content=SHA_A))
    db_session.flush()


@pytest.mark.parametrize(
    "overrides",
    [
        {"version_number": 0},
        {"file_sha256": "A" * 64},
        {"file_sha256": "a" * 63},
        {"content_sha256": "not-a-hash"},
        {"status": "done"},
        {"status": "failed"},
        {"status": "completed"},
        {"status": "pending", "completed_at": datetime.now(UTC)},
        {"page_count": -1},
        {"chunk_count": -1},
        {"extracted_char_count": -1},
        {"page_count": 0},
        {"embedding_dimension": 0},
    ],
)
def test_version_check_constraints(db_session, document, overrides):
    rejects(db_session, make_version(document, number=5, content=SHA_B, **overrides))


def test_failed_and_completed_versions_with_required_fields_are_accepted(
    db_session, document
):
    now = datetime.now(UTC)
    db_session.add_all(
        [
            make_version(
                document,
                number=2,
                content=SHA_B,
                status="failed",
                error_code="malformed_pdf",
            ),
            make_version(
                document,
                number=3,
                content="c" * 64,
                status="completed",
                completed_at=now,
            ),
        ]
    )
    db_session.flush()


def test_version_requires_an_existing_document(db_session):
    rejects(db_session, make_version(Document(id=-1)))


def test_chunk_identity_is_unique_per_document(db_session, document, version):
    db_session.add(make_chunk(document, version))
    db_session.flush()

    rejects(db_session, make_chunk(document, version, chunk_index=1))


def test_identical_text_is_allowed_with_a_different_occurrence(
    db_session, document, version
):
    db_session.add_all(
        [
            make_chunk(document, version),
            make_chunk(document, version, occurrence=1, chunk_index=1),
        ]
    )
    db_session.flush()


@pytest.mark.parametrize(
    "overrides",
    [
        {"content_hash": "xyz"},
        {"occurrence": -1},
        {"chunk_index": -1},
        {"token_count": 0},
        {"page_start": 0},
        {"page_start": 3, "page_end": 2},
        {"vector_state": "unknown"},
        {"text": ""},
    ],
)
def test_chunk_check_constraints(db_session, document, version, overrides):
    rejects(db_session, make_chunk(document, version, **overrides))


def test_chunk_requires_existing_document_and_version(db_session, document, version):
    rejects(db_session, make_chunk(document, version, document_id=-1))
    rejects(db_session, make_chunk(document, version, document_version_id=-1))


def test_version_with_chunks_cannot_be_deleted(db_session, document, version):
    db_session.add(make_chunk(document, version))
    db_session.flush()

    db_session.delete(version)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()
