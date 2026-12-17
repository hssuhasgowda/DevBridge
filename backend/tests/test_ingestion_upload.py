import hashlib
import io
import tempfile

import pytest

from backend.app.core.ingestion_config import UploadLimits
from backend.app.services.ingestion import upload as upload_module
from backend.app.services.ingestion.errors import (
    EmptyFileError,
    FileTooLargeError,
    InvalidFilenameError,
    MalformedPdfError,
    UnsupportedFileTypeError,
)
from backend.app.services.ingestion.pdf_extractor import PypdfExtractor
from backend.app.services.ingestion.upload import (
    READ_CHUNK_BYTES,
    accept_pdf_upload,
)
from backend.tests.ingestion_fakes import LIMITS
from backend.tests.pdf_factory import build_pdf


class CountingStream(io.RawIOBase):
    """A stream that records how many bytes were actually read from it."""

    def __init__(self, size: int, header: bytes = b"%PDF-1.4\n") -> None:
        self._remaining = size
        self._header = header
        self.bytes_read = 0

    def readable(self) -> bool:
        return True

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            size = self._remaining
        size = min(size, self._remaining)
        data = (self._header + b"x" * size)[:size]
        self._header = b""
        self._remaining -= size
        self.bytes_read += size
        return data


def test_valid_pdf_is_accepted_with_hash_size_and_clean_name():
    pdf = build_pdf([["Hello"]])

    with accept_pdf_upload(io.BytesIO(pdf), "../My Doc.PDF", LIMITS) as upload:
        assert upload.file.read() == pdf
        assert upload.size_bytes == len(pdf)
        assert upload.file_sha256 == hashlib.sha256(pdf).hexdigest()
        assert upload.filename.display_name == "My Doc.pdf"


def test_file_is_positioned_at_the_start_for_the_parser():
    pdf = build_pdf([["Hello"]])

    with accept_pdf_upload(io.BytesIO(pdf), "a.pdf", LIMITS) as upload:
        assert upload.file.tell() == 0


def test_text_file_with_pdf_extension_is_rejected():
    with (
        pytest.raises(UnsupportedFileTypeError),
        accept_pdf_upload(io.BytesIO(b"just text"), "a.pdf", LIMITS),
    ):
        pass


def test_png_with_pdf_extension_is_rejected():
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64

    with (
        pytest.raises(UnsupportedFileTypeError),
        accept_pdf_upload(io.BytesIO(png), "image.pdf", LIMITS),
    ):
        pass


def test_real_pdf_with_wrong_extension_is_rejected():
    with (
        pytest.raises(UnsupportedFileTypeError),
        accept_pdf_upload(io.BytesIO(build_pdf([["Hello"]])), "notes.txt", LIMITS),
    ):
        pass


def test_signature_after_the_search_window_is_rejected():
    data = b"x" * 1020 + b"%PDF-1.4 hidden"

    with (
        pytest.raises(UnsupportedFileTypeError),
        accept_pdf_upload(io.BytesIO(data), "a.pdf", LIMITS),
    ):
        pass


def test_signature_must_fit_entirely_inside_the_window():
    data = b"x" * 1020 + b"%PDF-" + b"y" * 50

    with (
        pytest.raises(UnsupportedFileTypeError),
        accept_pdf_upload(io.BytesIO(data), "a.pdf", LIMITS),
    ):
        pass


@pytest.mark.parametrize("prefix_length", [1, 15, 1019])
def test_signature_inside_the_first_1024_bytes_is_accepted(prefix_length):
    pdf = build_pdf([["Hello"]])
    prefix = b"\n" * prefix_length

    with accept_pdf_upload(io.BytesIO(prefix + pdf), "a.pdf", LIMITS) as upload:
        assert upload.header_offset == prefix_length
        assert upload.file.read() == pdf
        assert upload.size_bytes == prefix_length + len(pdf)
        assert upload.file_sha256 == hashlib.sha256(prefix + pdf).hexdigest()


def test_prefixed_pdf_is_parsed_from_its_header():
    pdf = build_pdf([["Prefixed text."]])

    with accept_pdf_upload(
        io.BytesIO(b"\r\n\x00junk\n" + pdf), "a.pdf", LIMITS
    ) as upload:
        document = PypdfExtractor().extract(upload.file, LIMITS)

    assert "Prefixed text." in document.pages[0].text


def test_prefixed_pdf_larger_than_one_read_chunk_is_intact():
    pdf = build_pdf([["Big."]]) + b"\n%" + b"0" * (3 * READ_CHUNK_BYTES)
    prefix = b"x" * 40

    with accept_pdf_upload(io.BytesIO(prefix + pdf), "a.pdf", LIMITS) as upload:
        assert upload.file.read() == pdf
        assert upload.header_offset == 40


def test_signature_alone_does_not_make_a_valid_pdf():
    garbage = b"junk\n%PDF-1.7\nnot a pdf at all"

    with (
        accept_pdf_upload(io.BytesIO(garbage), "a.pdf", LIMITS) as upload,
        pytest.raises(MalformedPdfError),
    ):
        PypdfExtractor().extract(upload.file, LIMITS)


def test_truncated_signature_is_rejected():
    with (
        pytest.raises(UnsupportedFileTypeError),
        accept_pdf_upload(io.BytesIO(b"%PDF"), "a.pdf", LIMITS),
    ):
        pass


def test_empty_file_is_rejected():
    with (
        pytest.raises(EmptyFileError),
        accept_pdf_upload(io.BytesIO(b""), "a.pdf", LIMITS),
    ):
        pass


def test_invalid_filename_is_rejected_before_reading_the_stream():
    stream = CountingStream(1000)

    with pytest.raises(InvalidFilenameError), accept_pdf_upload(stream, "   ", LIMITS):
        pass

    assert stream.bytes_read == 0


def test_oversized_upload_is_rejected():
    limits = UploadLimits(
        max_file_bytes=100,
        max_pages=1,
        max_extracted_chars=1,
        max_processing_seconds=1,
    )

    with (
        pytest.raises(FileTooLargeError),
        accept_pdf_upload(io.BytesIO(b"%PDF-1.4\n" + b"x" * 200), "a.pdf", limits),
    ):
        pass


def test_file_exactly_at_the_limit_is_accepted():
    limits = UploadLimits(
        max_file_bytes=100,
        max_pages=1,
        max_extracted_chars=1,
        max_processing_seconds=1,
    )

    with accept_pdf_upload(
        io.BytesIO(b"%PDF-1.4\n" + b"x" * 91), "a.pdf", limits
    ) as upload:
        assert upload.size_bytes == 100


def test_oversized_upload_is_not_read_to_the_end():
    limits = UploadLimits(
        max_file_bytes=1024 * 1024,
        max_pages=1,
        max_extracted_chars=1,
        max_processing_seconds=1,
    )
    stream = CountingStream(500 * 1024 * 1024)

    with pytest.raises(FileTooLargeError), accept_pdf_upload(stream, "a.pdf", limits):
        pass

    # Reading stops one chunk after the limit instead of buffering 500 MiB.
    assert stream.bytes_read <= limits.max_file_bytes + 2 * (
        upload_module.READ_CHUNK_BYTES
    )


def test_upload_uses_a_bounded_memory_spool(monkeypatch):
    sizes = []
    original = tempfile.SpooledTemporaryFile

    def recording_spool(*args, **kwargs):
        sizes.append(kwargs.get("max_size"))
        return original(*args, **kwargs)

    monkeypatch.setattr(
        upload_module.tempfile,
        "SpooledTemporaryFile",
        recording_spool,
    )

    with accept_pdf_upload(io.BytesIO(build_pdf([["Hello"]])), "a.pdf", LIMITS):
        pass

    assert sizes == [upload_module.MEMORY_SPOOL_BYTES]


def test_spool_is_closed_after_success_and_after_an_error():
    spools = []
    original = tempfile.SpooledTemporaryFile

    def recording_spool(*args, **kwargs):
        spool = original(*args, **kwargs)
        spools.append(spool)
        return spool

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(upload_module.tempfile, "SpooledTemporaryFile", recording_spool)
        with accept_pdf_upload(
            io.BytesIO(build_pdf([["Hello"]])), "a.pdf", LIMITS
        ) as upload:
            kept = upload.file
        with (
            pytest.raises(RuntimeError),
            accept_pdf_upload(io.BytesIO(build_pdf([["Hello"]])), "a.pdf", LIMITS),
        ):
            raise RuntimeError("caller failure")
        with (
            pytest.raises(UnsupportedFileTypeError),
            accept_pdf_upload(io.BytesIO(b"nope"), "a.pdf", LIMITS),
        ):
            pass

    assert kept.closed
    assert len(spools) == 3
    assert all(spool.closed for spool in spools)


def test_declared_mime_type_is_not_an_input():
    # The API accepts only a stream and a filename, so a client-supplied
    # content type cannot influence acceptance.
    import inspect

    parameters = inspect.signature(accept_pdf_upload).parameters

    assert list(parameters) == ["stream", "filename", "limits"]
