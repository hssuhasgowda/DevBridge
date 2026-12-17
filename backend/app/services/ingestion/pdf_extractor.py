import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import BinaryIO, Protocol

import pypdf

from backend.app.core.ingestion_config import UploadLimits
from backend.app.services.ingestion.errors import (
    EncryptedPdfError,
    ExtractedTextTooLargeError,
    MalformedPdfError,
    ProcessingTimeoutError,
    TooManyPagesError,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ExtractedPage:
    """Raw text of one page. ``page_number`` starts at 1."""

    page_number: int
    text: str


@dataclass(frozen=True)
class ExtractedDocument:
    pages: tuple[ExtractedPage, ...]
    extractor_name: str
    extractor_version: str

    @property
    def page_count(self) -> int:
        return len(self.pages)


class PdfExtractor(Protocol):
    """Replaceable text extraction component.

    Implementations must raise ``IngestionError`` subclasses only, and must
    never let parser exception text reach the caller.
    """

    name: str
    version: str

    def extract(
        self,
        file: BinaryIO,
        limits: UploadLimits,
    ) -> ExtractedDocument: ...


class PypdfExtractor:
    """Page-by-page extraction using pypdf.

    The document is treated as untrusted input. Text is only read, never
    interpreted or executed. Encrypted PDFs are rejected without attempting
    decryption. Page count, extracted size and elapsed time are limited.
    pypdf runs in-process, so a single pathological page cannot be
    interrupted; the time limit is checked between pages.
    """

    name = "pypdf"
    version = pypdf.__version__

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock

    def extract(
        self,
        file: BinaryIO,
        limits: UploadLimits,
    ) -> ExtractedDocument:
        started = self._clock()
        try:
            reader = pypdf.PdfReader(file, strict=False)
            if reader.is_encrypted:
                raise EncryptedPdfError
            page_count = len(reader.pages)
        except (EncryptedPdfError, MalformedPdfError):
            raise
        except Exception as error:
            self._log_parser_failure(error)
            raise MalformedPdfError from None

        if page_count < 1:
            raise MalformedPdfError
        if page_count > limits.max_pages:
            raise TooManyPagesError

        pages: list[ExtractedPage] = []
        total_characters = 0
        for index in range(page_count):
            if self._clock() - started > limits.max_processing_seconds:
                raise ProcessingTimeoutError
            try:
                text = reader.pages[index].extract_text() or ""
            except Exception as error:
                self._log_parser_failure(error)
                raise MalformedPdfError from None
            total_characters += len(text)
            if total_characters > limits.max_extracted_chars:
                raise ExtractedTextTooLargeError
            pages.append(ExtractedPage(page_number=index + 1, text=text))

        return ExtractedDocument(
            pages=tuple(pages),
            extractor_name=self.name,
            extractor_version=self.version,
        )

    @staticmethod
    def _log_parser_failure(error: Exception) -> None:
        # Only the exception type is logged: parser messages can echo
        # content or offsets from the untrusted file.
        logger.warning("PDF parsing failed (%s).", type(error).__name__)
