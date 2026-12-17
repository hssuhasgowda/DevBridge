from dataclasses import dataclass

from backend.app.core.config import settings

# Maximum filename length stored for a document (display and matching key).
MAX_FILENAME_LENGTH = 255

# Maximum length of a heading stored as chunk metadata.
MAX_HEADING_LENGTH = 500


@dataclass(frozen=True)
class UploadLimits:
    """Limits applied to an uploaded PDF before and during extraction."""

    max_file_bytes: int = settings.INGEST_MAX_FILE_BYTES
    max_pages: int = settings.INGEST_MAX_PAGES
    max_extracted_chars: int = settings.INGEST_MAX_EXTRACTED_CHARS
    max_processing_seconds: float = settings.INGEST_MAX_PROCESSING_SECONDS

    def __post_init__(self) -> None:
        if min(
            self.max_file_bytes,
            self.max_pages,
            self.max_extracted_chars,
            self.max_processing_seconds,
        ) < 1:
            raise ValueError("Upload limits must all be at least 1.")


@dataclass(frozen=True)
class ChunkingConfig:
    """Token budgets for chunking, measured with the embedding tokenizer."""

    target_tokens: int = settings.CHUNK_TARGET_TOKENS
    max_tokens: int = settings.CHUNK_MAX_TOKENS
    overlap_tokens: int = settings.CHUNK_OVERLAP_TOKENS

    def __post_init__(self) -> None:
        if self.target_tokens < 1:
            raise ValueError("target_tokens must be at least 1.")
        if self.max_tokens < self.target_tokens:
            raise ValueError("max_tokens must be at least target_tokens.")
        if not 0 <= self.overlap_tokens < self.target_tokens:
            raise ValueError(
                "overlap_tokens must be at least 0 and below target_tokens."
            )


@dataclass(frozen=True)
class EmbeddingModelConfig:
    """Embedding model identity and limits."""

    model_name: str = settings.EMBEDDING_MODEL_NAME
    dimension: int = settings.EMBEDDING_DIMENSION
    max_sequence_length: int = settings.EMBEDDING_MAX_SEQUENCE_LENGTH

    def __post_init__(self) -> None:
        if not self.model_name.strip():
            raise ValueError("model_name must not be empty.")
        if self.dimension < 1 or self.max_sequence_length < 1:
            raise ValueError("dimension and max_sequence_length must be >= 1.")
