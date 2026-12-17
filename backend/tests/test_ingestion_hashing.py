import uuid

from backend.app.services.ingestion.hashing import (
    chunk_identity,
    content_hash,
    sha256_text,
)
from backend.app.services.ingestion.structure import Block


def blocks(*texts, page=1):
    return [Block("paragraph", text, page) for text in texts]


def test_sha256_text_is_a_stable_lowercase_hex_digest():
    assert sha256_text("abc") == (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )


def test_content_hash_ignores_page_numbers():
    assert content_hash(blocks("a", "b", page=1)) == content_hash(
        blocks("a", "b", page=7)
    )


def test_content_hash_changes_with_text_order_and_kind():
    base = content_hash(blocks("a", "b"))

    assert content_hash(blocks("b", "a")) != base
    assert content_hash(blocks("a", "c")) != base
    assert content_hash([Block("heading", "a", 1), *blocks("b")]) != base


def test_content_hash_distinguishes_block_boundaries():
    assert content_hash(blocks("ab", "c")) != content_hash(blocks("a", "bc"))
    assert content_hash(blocks("a b")) != content_hash(blocks("a", "b"))


def test_chunk_identity_is_deterministic_and_a_uuid():
    first = chunk_identity(1, "a" * 64, 0)

    assert isinstance(first, uuid.UUID)
    assert first == chunk_identity(1, "a" * 64, 0)


def test_chunk_identity_depends_on_every_input():
    base = chunk_identity(1, "a" * 64, 0)

    assert chunk_identity(2, "a" * 64, 0) != base
    assert chunk_identity(1, "b" * 64, 0) != base
    assert chunk_identity(1, "a" * 64, 1) != base
