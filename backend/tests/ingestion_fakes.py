"""Deterministic stand-ins so ingestion tests need no model downloads."""

from backend.app.core.ingestion_config import (
    ChunkingConfig,
    EmbeddingModelConfig,
    UploadLimits,
)
from backend.app.services.ingestion.chunker import Chunker


class WordCounter:
    """Counts whitespace-separated words as tokens, with two special tokens."""

    special_token_count = 2

    def count(self, text: str) -> int:
        return len(text.split())


SMALL_CHUNKING = ChunkingConfig(
    target_tokens=40,
    max_tokens=60,
    overlap_tokens=8,
)
MODEL = EmbeddingModelConfig(
    model_name="test-model",
    dimension=4,
    max_sequence_length=512,
)
LIMITS = UploadLimits(
    max_file_bytes=1_000_000,
    max_pages=20,
    max_extracted_chars=100_000,
    max_processing_seconds=30,
)


def make_chunker(config: ChunkingConfig = SMALL_CHUNKING) -> Chunker:
    return Chunker(WordCounter(), config, MODEL)


def sentence(topic: str, words: int) -> str:
    """A sentence of exactly ``words`` words, unique per topic."""

    body = [f"{topic}{index}" for index in range(words - 1)]
    return " ".join([*body, f"{topic}end."])
