import io
import logging

import pytest

from backend.app.core.ingestion_config import UploadLimits
from backend.app.services.ingestion.errors import (
    EncryptedPdfError,
    ExtractedTextTooLargeError,
    MalformedPdfError,
    NoExtractableTextError,
    ProcessingTimeoutError,
    TooManyPagesError,
)
from backend.app.services.ingestion.pdf_extractor import PypdfExtractor
from backend.app.services.ingestion.preparation import prepare_document
from backend.app.services.ingestion.upload import accept_pdf_upload
from backend.tests.ingestion_fakes import (
    LIMITS,
    MODEL,
    SMALL_CHUNKING,
    make_chunker,
)
from backend.tests.pdf_factory import (
    blank_pdf,
    build_pdf,
    encrypted,
    with_metadata,
)

PARAGRAPH = (
    "DevBridge keeps engineering knowledge searchable so teams can reuse "
    "proven solutions instead of repeating investigation work."
)
WRAPPED = [
    "DevBridge keeps engineering knowledge searchable so teams",
    "can reuse proven solutions instead of repeating work.",
]


def extract(pdf: bytes, limits: UploadLimits = LIMITS, extractor=None):
    extractor = extractor or PypdfExtractor()
    with accept_pdf_upload(io.BytesIO(pdf), "doc.pdf", limits) as upload:
        return extractor.extract(upload.file, limits)


def prepare(pdf: bytes, limits: UploadLimits = LIMITS):
    with accept_pdf_upload(io.BytesIO(pdf), "doc.pdf", limits) as upload:
        return prepare_document(
            upload,
            PypdfExtractor(),
            make_chunker(),
            limits,
            SMALL_CHUNKING,
            MODEL,
        )


def test_text_is_extracted_page_by_page_with_page_numbers():
    pdf = build_pdf([["First page text."], ["Second page text."]])

    document = extract(pdf)

    assert document.page_count == 2
    assert [page.page_number for page in document.pages] == [1, 2]
    assert "First page text." in document.pages[0].text
    assert "Second page text." in document.pages[1].text
    assert document.extractor_name == "pypdf"
    assert document.extractor_version


def test_a_page_without_text_is_returned_as_empty():
    pdf = build_pdf([["Some text here."], []])

    document = extract(pdf)

    assert document.pages[1].text.strip() == ""


def test_malformed_pdf_is_rejected_safely():
    with pytest.raises(MalformedPdfError):
        extract(b"%PDF-1.4\nthis is not a real pdf body at all")


def test_truncated_pdf_is_rejected_safely():
    pdf = build_pdf([["Some text here."]])

    with pytest.raises(MalformedPdfError):
        extract(pdf[: len(pdf) // 2])


def test_parser_failure_does_not_leak_exception_text(caplog):
    with caplog.at_level(logging.WARNING), pytest.raises(MalformedPdfError) as raised:
        extract(b"%PDF-1.4\nSECRET-MARKER garbage")

    assert "SECRET-MARKER" not in str(raised.value)
    assert "SECRET-MARKER" not in caplog.text
    assert raised.value.__cause__ is None
    assert raised.value.__suppress_context__


def test_encrypted_pdf_is_rejected():
    pdf = encrypted(build_pdf([["Hidden text here."]]), "pw-for-test")

    with pytest.raises(EncryptedPdfError):
        extract(pdf)


def test_encrypted_pdf_with_blank_user_password_is_also_rejected():
    pdf = encrypted(build_pdf([["Hidden text here."]]), "")

    with pytest.raises(EncryptedPdfError):
        extract(pdf)


def test_page_count_limit_is_enforced():
    limits = UploadLimits(
        max_file_bytes=1_000_000,
        max_pages=2,
        max_extracted_chars=100_000,
        max_processing_seconds=30,
    )
    pdf = build_pdf([["one"], ["two"], ["three"]])

    with pytest.raises(TooManyPagesError):
        extract(pdf, limits)


def test_page_count_exactly_at_the_limit_is_allowed():
    limits = UploadLimits(
        max_file_bytes=1_000_000,
        max_pages=2,
        max_extracted_chars=100_000,
        max_processing_seconds=30,
    )

    assert extract(build_pdf([["one"], ["two"]]), limits).page_count == 2


def test_extracted_text_limit_is_enforced():
    limits = UploadLimits(
        max_file_bytes=1_000_000,
        max_pages=10,
        max_extracted_chars=30,
        max_processing_seconds=30,
    )
    pdf = build_pdf([[PARAGRAPH]])

    with pytest.raises(ExtractedTextTooLargeError):
        extract(pdf, limits)


def test_processing_time_limit_is_enforced_between_pages():
    ticks = iter(range(0, 1000, 10))
    extractor = PypdfExtractor(clock=lambda: float(next(ticks)))
    limits = UploadLimits(
        max_file_bytes=1_000_000,
        max_pages=10,
        max_extracted_chars=100_000,
        max_processing_seconds=15,
    )
    pdf = build_pdf([["one"], ["two"], ["three"], ["four"]])

    with pytest.raises(ProcessingTimeoutError):
        extract(pdf, limits, extractor)


def test_prepare_document_runs_the_whole_pipeline():
    pdf = build_pdf(
        [
            ["1. Introduction", "", *WRAPPED],
            ["2. Details", "", "More detail text sits on the second page."],
        ]
    )

    prepared = prepare(pdf)

    assert prepared.page_count == 2
    assert [block.kind for block in prepared.blocks][0] == "heading"
    assert prepared.chunks
    assert all(
        chunk.token_count <= SMALL_CHUNKING.max_tokens for chunk in prepared.chunks
    )
    assert prepared.empty_page_numbers == ()
    assert len(prepared.file_sha256) == len(prepared.content_sha256) == 64
    assert prepared.extraction_metadata["extractor"] == "pypdf"
    assert prepared.extraction_metadata["chunking"] == {
        "target_tokens": 40,
        "max_tokens": 60,
        "overlap_tokens": 8,
    }


def test_pdf_without_extractable_text_is_rejected():
    with pytest.raises(NoExtractableTextError):
        prepare(blank_pdf(2))


def test_pdf_with_only_whitespace_text_is_rejected():
    with pytest.raises(NoExtractableTextError):
        prepare(build_pdf([["   ", "   "]]))


def test_pages_without_text_are_recorded_but_not_fatal():
    prepared = prepare(build_pdf([["Real content on page one."], []]))

    assert prepared.empty_page_numbers == (2,)
    assert prepared.extraction_metadata["empty_pages"] == [2]


def test_same_file_gives_identical_hashes_and_chunks():
    pdf = build_pdf([["1. Intro", "", *WRAPPED]])

    first, second = prepare(pdf), prepare(pdf)

    assert first.file_sha256 == second.file_sha256
    assert first.content_sha256 == second.content_sha256
    assert first.chunks == second.chunks


def test_changed_metadata_changes_the_file_hash_but_not_the_content_hash():
    original = build_pdf([["1. Intro", "", *WRAPPED]])
    resaved = with_metadata(original, "A different title")

    first, second = prepare(original), prepare(resaved)

    assert first.file_sha256 != second.file_sha256
    assert first.content_sha256 == second.content_sha256
    assert first.chunks == second.chunks


def test_changed_text_changes_the_content_hash():
    first = prepare(build_pdf([["1. Intro", "", *WRAPPED]]))
    second = prepare(
        build_pdf([["1. Intro", "", *WRAPPED, "An added closing sentence."]])
    )

    assert first.content_sha256 != second.content_sha256
