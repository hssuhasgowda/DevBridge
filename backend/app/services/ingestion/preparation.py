from dataclasses import dataclass
from typing import Any

from backend.app.core.ingestion_config import (
    ChunkingConfig,
    EmbeddingModelConfig,
    UploadLimits,
)
from backend.app.services.ingestion.chunker import CHUNKER_VERSION, Chunker, TextChunk
from backend.app.services.ingestion.errors import NoExtractableTextError
from backend.app.services.ingestion.hashing import content_hash
from backend.app.services.ingestion.normalizer import (
    NORMALIZER_VERSION,
    normalize_text,
)
from backend.app.services.ingestion.pdf_extractor import PdfExtractor
from backend.app.services.ingestion.structure import (
    STRUCTURE_VERSION,
    Block,
    build_blocks,
)
from backend.app.services.ingestion.upload import ValidatedUpload


@dataclass(frozen=True)
class PreparedDocument:
    """Everything derived from one upload, before any storage happens."""

    file_sha256: str
    content_sha256: str
    page_count: int
    extracted_char_count: int
    empty_page_numbers: tuple[int, ...]
    blocks: tuple[Block, ...]
    chunks: tuple[TextChunk, ...]
    extraction_metadata: dict[str, Any]


def prepare_document(
    upload: ValidatedUpload,
    extractor: PdfExtractor,
    chunker: Chunker,
    limits: UploadLimits,
    chunking: ChunkingConfig,
    model: EmbeddingModelConfig,
) -> PreparedDocument:
    """Extract, normalise, structure, hash and chunk a validated upload.

    This performs no storage, embedding or network access. Raises an
    ``IngestionError`` subclass for every expected failure.
    """

    extracted = extractor.extract(upload.file, limits)

    pages = [
        (page.page_number, normalize_text(page.text))
        for page in extracted.pages
    ]
    empty_pages = tuple(number for number, text in pages if not text)
    if len(empty_pages) == len(pages):
        raise NoExtractableTextError

    blocks = build_blocks(pages)
    chunks = chunker.chunk(blocks)

    return PreparedDocument(
        file_sha256=upload.file_sha256,
        content_sha256=content_hash(blocks),
        page_count=extracted.page_count,
        extracted_char_count=sum(len(text) for _, text in pages),
        empty_page_numbers=empty_pages,
        blocks=tuple(blocks),
        chunks=tuple(chunks),
        extraction_metadata={
            "extractor": extracted.extractor_name,
            "extractor_version": extracted.extractor_version,
            "normalizer_version": NORMALIZER_VERSION,
            "structure_version": STRUCTURE_VERSION,
            "chunker_version": CHUNKER_VERSION,
            "empty_pages": list(empty_pages),
            "tokenizer": model.model_name,
            "chunking": {
                "target_tokens": chunking.target_tokens,
                "max_tokens": chunking.max_tokens,
                "overlap_tokens": chunking.overlap_tokens,
            },
        },
    )
