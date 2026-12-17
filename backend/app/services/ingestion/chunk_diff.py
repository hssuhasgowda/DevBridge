from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from uuid import UUID

from backend.app.repositories.document_repository import StoredChunk
from backend.app.services.ingestion.chunker import TextChunk
from backend.app.services.ingestion.hashing import chunk_identity


@dataclass(frozen=True)
class DesiredChunk:
    """A newly prepared chunk with its stable identity."""

    id: UUID
    chunk: TextChunk


@dataclass(frozen=True)
class ChunkPlan:
    """What changes between the stored chunks and a new version's chunks.

    ``add`` chunks are new text (inserted or modified paragraphs). ``keep``
    chunks have identical text, so their vectors are reused; ``stale`` is the
    subset of ``keep`` whose stored vector came from a different embedding
    model and must be recomputed. ``remove`` identities no longer exist.
    """

    add: tuple[DesiredChunk, ...]
    keep: tuple[DesiredChunk, ...]
    stale: frozenset[UUID]
    remove: frozenset[UUID]


def desired_chunks(
    document_id: int, chunks: Sequence[TextChunk]
) -> list[DesiredChunk]:
    return [
        DesiredChunk(
            chunk_identity(document_id, chunk.content_hash, chunk.occurrence),
            chunk,
        )
        for chunk in chunks
    ]


def plan_chunks(
    desired: Sequence[DesiredChunk],
    stored: Mapping[UUID, StoredChunk],
    embedding_model: str,
) -> ChunkPlan:
    """Compare by chunk identity, never by position.

    Identity covers the text hash and its occurrence count, so an unchanged
    chunk matches even when its index, page or neighbours moved.
    """

    wanted = {item.id for item in desired}
    add = tuple(item for item in desired if item.id not in stored)
    keep = tuple(item for item in desired if item.id in stored)
    stale = frozenset(
        item.id
        for item in keep
        if stored[item.id].embedding_model != embedding_model
    )
    remove = frozenset(set(stored) - wanted)
    return ChunkPlan(add=add, keep=keep, stale=stale, remove=remove)
