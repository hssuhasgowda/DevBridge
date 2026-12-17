class IngestionError(Exception):
    """Base class for ingestion failures that are safe to show to a client.

    ``code`` is a stable machine-readable identifier and ``message`` is a
    fixed, user-safe description. Neither ever contains parser exception text,
    local paths, database details or content taken from the uploaded file.
    """

    code = "ingestion_error"
    message = "The document could not be ingested."

    def __init__(self) -> None:
        super().__init__(self.message)


class InvalidFilenameError(IngestionError):
    code = "invalid_filename"
    message = "The filename is missing or not usable."


class UnsupportedFileTypeError(IngestionError):
    code = "unsupported_file_type"
    message = "Only PDF files are supported."


class FileTooLargeError(IngestionError):
    code = "file_too_large"
    message = "The file exceeds the maximum permitted size."


class EmptyFileError(IngestionError):
    code = "empty_file"
    message = "The file is empty."


class MalformedPdfError(IngestionError):
    code = "malformed_pdf"
    message = "The PDF could not be read; it may be corrupt."


class EncryptedPdfError(IngestionError):
    code = "encrypted_pdf"
    message = "Encrypted or password-protected PDFs are not supported."


class TooManyPagesError(IngestionError):
    code = "too_many_pages"
    message = "The PDF exceeds the maximum permitted page count."


class ExtractedTextTooLargeError(IngestionError):
    code = "extracted_text_too_large"
    message = "The text extracted from the PDF exceeds the permitted size."


class ProcessingTimeoutError(IngestionError):
    code = "processing_timeout"
    message = "Processing the PDF exceeded the permitted time."


class NoExtractableTextError(IngestionError):
    code = "no_extractable_text"
    message = "The PDF contains no extractable text; scanned PDFs need OCR."


class ChunkingError(IngestionError):
    code = "chunking_failed"
    message = "The document could not be split into chunks."


class EmbeddingFailedError(IngestionError):
    code = "embedding_failed"
    message = "Embeddings could not be generated for the document."


class VectorStoreError(IngestionError):
    code = "vector_store_failed"
    message = "The vector store is unavailable or rejected the request."


class DocumentNotFoundError(IngestionError):
    code = "document_not_found"
    message = "The document does not exist in this project."


class AmbiguousDocumentError(IngestionError):
    code = "ambiguous_document"
    message = (
        "The filename matches an existing document only after case or "
        "Unicode normalisation. Supply document_id to update it explicitly."
    )


class DocumentNameMismatchError(IngestionError):
    code = "document_name_mismatch"
    message = "The filename does not match the document with this id."


class ConcurrentIngestionError(IngestionError):
    code = "concurrent_ingestion"
    message = (
        "Another ingestion of this document is in progress or has "
        "superseded this one. Retry later."
    )


class IngestionBusyError(IngestionError):
    code = "ingestion_busy"
    message = "The server is processing the maximum number of documents."
