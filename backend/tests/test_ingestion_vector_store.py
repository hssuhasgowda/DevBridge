import logging
from uuid import uuid4

import pytest
from qdrant_client import QdrantClient, models

from backend.app.services.ingestion.errors import VectorStoreError
from backend.app.services.ingestion.vector_store import (
    BATCH_SIZE,
    QdrantVectorStore,
    VectorPoint,
)

COLLECTION = "chunks"


@pytest.fixture
def client():
    return QdrantClient(":memory:")


@pytest.fixture
def store(client):
    store = QdrantVectorStore(client, COLLECTION, 4)
    store.ensure_collection()
    return store


def point(document_id=1, vector=None, **payload):
    return VectorPoint(
        uuid4(),
        vector or [1.0, 0.0, 0.0, 0.0],
        {"document_id": document_id, **payload},
    )


def count(client):
    return client.count(COLLECTION, exact=True).count


def test_collection_is_created_with_cosine_and_the_configured_size(client, store):
    params = client.get_collection(COLLECTION).config.params.vectors

    assert params.size == 4
    assert params.distance == models.Distance.COSINE


def test_ensure_collection_is_idempotent(client, store):
    store.upsert([point()])

    store.ensure_collection()

    assert count(client) == 1


def test_existing_collection_with_another_dimension_is_rejected(client):
    client.create_collection(
        COLLECTION,
        vectors_config=models.VectorParams(size=8, distance=models.Distance.COSINE),
    )

    with pytest.raises(VectorStoreError):
        QdrantVectorStore(client, COLLECTION, 4).ensure_collection()


def test_existing_collection_with_another_distance_is_rejected(client):
    client.create_collection(
        COLLECTION,
        vectors_config=models.VectorParams(size=4, distance=models.Distance.DOT),
    )

    with pytest.raises(VectorStoreError):
        QdrantVectorStore(client, COLLECTION, 4).ensure_collection()


def test_upsert_stores_vector_and_payload_under_the_chunk_id(client, store):
    item = point(text="hello", heading="Intro")

    store.upsert([item])

    record = client.retrieve(
        COLLECTION, [str(item.id)], with_vectors=True, with_payload=True
    )[0]
    assert record.vector == item.vector
    assert record.payload["text"] == "hello"
    assert record.payload["heading"] == "Intro"


def test_repeated_upsert_does_not_duplicate_points(client, store):
    item = point()

    store.upsert([item])
    store.upsert([item])

    assert count(client) == 1


def test_upsert_replaces_vector_and_payload_of_an_existing_point(client, store):
    item = point(text="old")
    store.upsert([item])

    store.upsert([VectorPoint(item.id, [0.0, 1.0, 0.0, 0.0], {"text": "new"})])

    record = client.retrieve(
        COLLECTION, [str(item.id)], with_vectors=True, with_payload=True
    )[0]
    assert record.vector == [0.0, 1.0, 0.0, 0.0]
    assert record.payload == {"text": "new"}


def test_set_payloads_updates_metadata_without_touching_vectors(client, store):
    item = point(document_version=1, chunk_index=0)
    store.upsert([item])

    store.set_payloads({item.id: {"document_version": 2, "chunk_index": 5}})

    record = client.retrieve(
        COLLECTION, [str(item.id)], with_vectors=True, with_payload=True
    )[0]
    assert record.vector == item.vector
    assert record.payload["document_version"] == 2
    assert record.payload["chunk_index"] == 5
    assert record.payload["document_id"] == 1


def test_delete_removes_only_the_named_points(client, store):
    keep, drop = point(), point()
    store.upsert([keep, drop])

    store.delete([drop.id])

    assert [str(keep.id)] == [str(record.id) for record in client.scroll(COLLECTION)[0]]


def test_deleting_missing_points_is_not_an_error(store):
    store.delete([uuid4()])
    store.delete([])


def test_document_point_ids_are_filtered_by_document(store):
    first, second, other = point(1), point(1), point(2)
    store.upsert([first, second, other])

    assert store.document_point_ids(1) == {first.id, second.id}
    assert store.document_point_ids(2) == {other.id}
    assert store.document_point_ids(3) == set()


def test_operations_batch_beyond_one_request(client, store):
    points = [point(7) for _ in range(BATCH_SIZE * 2 + 5)]

    store.upsert(points)
    assert store.document_point_ids(7) == {item.id for item in points}

    store.set_payloads({item.id: {"x": 1} for item in points})
    store.delete([item.id for item in points])
    assert count(client) == 0


def test_client_failures_surface_without_server_text(caplog):
    class BrokenClient:
        def __getattr__(self, name):
            def fail(*args, **kwargs):
                raise ConnectionError("SECRET-HOST refused")

            return fail

    store = QdrantVectorStore(BrokenClient(), COLLECTION, 4)

    with caplog.at_level(logging.WARNING):
        for operation in (
            store.ensure_collection,
            lambda: store.upsert([point()]),
            lambda: store.set_payloads({uuid4(): {}}),
            lambda: store.delete([uuid4()]),
            lambda: store.document_point_ids(1),
        ):
            with pytest.raises(VectorStoreError) as raised:
                operation()
            assert "SECRET-HOST" not in str(raised.value)
            assert raised.value.__cause__ is None

    assert "SECRET-HOST" not in caplog.text
