import hashlib
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import BinaryIO

from backend.app.core.ingestion_config import UploadLimits
from backend.app.services.ingestion.errors import (
    EmptyFileError,
    FileTooLargeError,
    UnsupportedFileTypeError,
)
from backend.app.services.ingestion.filenames import (
    SanitisedFilename,
    sanitise_filename,
)

PDF_MAGIC = b"%PDF-"

# The PDF specification lets the header appear anywhere in the first 1,024
# bytes (some producers prepend a few bytes). Anything later is rejected.
HEADER_SEARCH_BYTES = 1024
READ_CHUNK_BYTES = 64 * 1024

# Uploads smaller than this stay in memory; larger ones spill to an
# anonymous temporary file that is deleted when it is closed.
MEMORY_SPOOL_BYTES = 1024 * 1024


@dataclass(frozen=True)
class ValidatedUpload:
    """An upload that passed size, signature and filename checks.

    ``file`` is a seekable binary stream positioned at the start. It is only
    valid inside the ``accept_pdf_upload`` context.
    """

    file: BinaryIO
    size_bytes: int
    file_sha256: str
    filename: SanitisedFilename
    header_offset: int = 0


@contextmanager
def accept_pdf_upload(
    stream: BinaryIO,
    filename: str | None,
    limits: UploadLimits,
) -> Iterator[ValidatedUpload]:
    """Validate an uploaded stream and hold it in a self-cleaning spool.

    The signature may sit anywhere in the first ``HEADER_SEARCH_BYTES``. Bytes
    before it are dropped from the spool, so the parser sees a file that starts
    at the header (the offsets inside a PDF are relative to the header).
    ``file_sha256`` and ``size_bytes`` still describe the complete upload.
    A matching signature is only a pre-filter: the parser must still accept
    the content.

    The stream is read in fixed-size chunks and abandoned as soon as the size
    limit is exceeded, so an oversized upload is never fully buffered. The
    client-declared MIME type is deliberately not an input: the file is
    accepted only if it starts with the PDF signature.
    """

    sanitised = sanitise_filename(filename)

    digest = hashlib.sha256()
    size = 0
    head = bytearray()
    header_offset: int | None = None
    with tempfile.SpooledTemporaryFile(max_size=MEMORY_SPOOL_BYTES) as spool:

        def settle_header() -> int:
            window = bytes(head[:HEADER_SEARCH_BYTES])
            offset = window.find(PDF_MAGIC)
            if offset < 0:
                raise UnsupportedFileTypeError
            spool.write(head[offset:])
            return offset

        while True:
            chunk = stream.read(READ_CHUNK_BYTES)
            if not chunk:
                break
            size += len(chunk)
            if size > limits.max_file_bytes:
                raise FileTooLargeError
            digest.update(chunk)
            if header_offset is None:
                head += chunk
                if len(head) >= HEADER_SEARCH_BYTES:
                    header_offset = settle_header()
            else:
                spool.write(chunk)

        if size == 0:
            raise EmptyFileError
        if header_offset is None:
            header_offset = settle_header()

        spool.seek(0)
        yield ValidatedUpload(
            file=spool,
            size_bytes=size,
            file_sha256=digest.hexdigest(),
            filename=sanitised,
            header_offset=header_offset,
        )
