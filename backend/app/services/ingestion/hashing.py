import hashlib
import uuid
from collections.abc import Iterable

from backend.app.services.ingestion.structure import Block

# Fixed namespace so chunk identities are reproducible across processes.
CHUNK_NAMESPACE = uuid.UUID("6f1d3c52-0b7e-5a44-9d1a-2c8e4f7b9a10")

_FIELD_SEPARATOR = "\x1f"
_BLOCK_SEPARATOR = "\x1e"


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def content_hash(blocks: Iterable[Block]) -> str:
    """Hash the normalised content of a document.

    The hash covers block kinds and normalised text in order. It does not
    cover page numbers, PDF metadata or the file representation, so
    re-saving a PDF without changing its text yields the same hash. As a
    consequence, a change that only repaginates the document is treated as
    unchanged content.
    """

    canonical = _BLOCK_SEPARATOR.join(
        f"{block.kind}{_FIELD_SEPARATOR}{block.text}" for block in blocks
    )
    return sha256_text(canonical)


def chunk_identity(
    document_id: int,
    chunk_content_hash: str,
    occurrence: int,
) -> uuid.UUID:
    """Return the stable identity of a chunk and of its vector point.

    Identity depends on the document, the chunk text hash and how many
    identical chunks precede it, never on the chunk's position. Inserting
    content earlier in the document therefore leaves the identity of every
    unchanged chunk untouched.
    """

    return uuid.uuid5(
        CHUNK_NAMESPACE,
        f"{document_id}:{chunk_content_hash}:{occurrence}",
    )
