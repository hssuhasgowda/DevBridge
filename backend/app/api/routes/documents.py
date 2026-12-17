from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    Form,
    Header,
    HTTPException,
    Response,
    UploadFile,
    status,
)

from backend.app.api.dependencies import get_ingestion_service
from backend.app.core.ingestion_config import UploadLimits
from backend.app.schemas.document_schema import DocumentIngestionResponse
from backend.app.services.document_ingestion_service import (
    DocumentIngestionService,
)
from backend.app.services.ingestion.errors import IngestionError
from backend.app.services.ingestion.upload import accept_pdf_upload

router = APIRouter()

# Multipart framing adds a little to the file itself.
MULTIPART_OVERHEAD_BYTES = 1024 * 1024

STATUS_BY_CODE = {
    "invalid_filename": status.HTTP_400_BAD_REQUEST,
    "empty_file": status.HTTP_400_BAD_REQUEST,
    "unsupported_file_type": status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
    "file_too_large": status.HTTP_413_CONTENT_TOO_LARGE,
    "malformed_pdf": status.HTTP_422_UNPROCESSABLE_CONTENT,
    "encrypted_pdf": status.HTTP_422_UNPROCESSABLE_CONTENT,
    "too_many_pages": status.HTTP_422_UNPROCESSABLE_CONTENT,
    "extracted_text_too_large": status.HTTP_422_UNPROCESSABLE_CONTENT,
    "processing_timeout": status.HTTP_422_UNPROCESSABLE_CONTENT,
    "no_extractable_text": status.HTTP_422_UNPROCESSABLE_CONTENT,
    "chunking_failed": status.HTTP_422_UNPROCESSABLE_CONTENT,
    "document_not_found": status.HTTP_404_NOT_FOUND,
    "ambiguous_document": status.HTTP_409_CONFLICT,
    "document_name_mismatch": status.HTTP_409_CONFLICT,
    "concurrent_ingestion": status.HTTP_409_CONFLICT,
    "ingestion_busy": status.HTTP_429_TOO_MANY_REQUESTS,
    "embedding_failed": status.HTTP_503_SERVICE_UNAVAILABLE,
    "vector_store_failed": status.HTTP_503_SERVICE_UNAVAILABLE,
}


def _http_error(error: IngestionError) -> HTTPException:
    return HTTPException(
        status_code=STATUS_BY_CODE.get(
            error.code, status.HTTP_500_INTERNAL_SERVER_ERROR
        ),
        detail={"code": error.code, "message": error.message},
    )


@router.post(
    "/documents",
    response_model=DocumentIngestionResponse,
    status_code=status.HTTP_201_CREATED,
)
def upload_document(
    response: Response,
    file: UploadFile,
    document_id: Annotated[int | None, Form()] = None,
    content_length: Annotated[int | None, Header()] = None,
    service: DocumentIngestionService = Depends(get_ingestion_service),
) -> DocumentIngestionResponse:
    limits = UploadLimits()
    if (
        content_length is not None
        and content_length > limits.max_file_bytes + MULTIPART_OVERHEAD_BYTES
    ):
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail={
                "code": "file_too_large",
                "message": "The file exceeds the maximum permitted size.",
            },
        )
    try:
        with accept_pdf_upload(file.file, file.filename, limits) as upload:
            outcome = service.ingest(upload, document_id=document_id)
    except IngestionError as error:
        raise _http_error(error) from error

    if outcome.status == "unchanged":
        response.status_code = status.HTTP_200_OK
    return DocumentIngestionResponse.from_outcome(outcome)


@router.post(
    "/documents/{document_id}/reconcile",
    response_model=DocumentIngestionResponse,
)
def reconcile_document(
    document_id: int,
    service: DocumentIngestionService = Depends(get_ingestion_service),
) -> DocumentIngestionResponse:
    try:
        return DocumentIngestionResponse.from_outcome(
            service.reconcile(document_id)
        )
    except IngestionError as error:
        raise _http_error(error) from error
