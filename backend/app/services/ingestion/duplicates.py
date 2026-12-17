from dataclasses import dataclass
from enum import StrEnum


class UploadDecision(StrEnum):
    NEW_DOCUMENT = "new_document"
    NEW_VERSION = "new_version"
    UNCHANGED_FILE = "unchanged_file"
    UNCHANGED_CONTENT = "unchanged_content"

    @property
    def creates_version(self) -> bool:
        return self in (self.NEW_DOCUMENT, self.NEW_VERSION)


@dataclass(frozen=True)
class CurrentVersion:
    """The latest completed version of a document: its active content."""

    version_number: int
    file_sha256: str
    content_sha256: str


def decide_upload(
    current: CurrentVersion | None,
    *,
    file_sha256: str,
    content_sha256: str,
) -> UploadDecision:
    """Decide whether an upload needs a new version.

    Only the active content counts. Content equal to an older, superseded
    version is a genuine change (A, B, A gives three versions), whereas
    content equal to the active version creates nothing. Identical content
    from different bytes (such as changed PDF metadata) is reported separately
    from a byte-identical upload. Identical bytes with different content (the
    pipeline changed since) re-ingest as a new version.
    """

    if current is None:
        return UploadDecision.NEW_DOCUMENT
    if content_sha256 != current.content_sha256:
        return UploadDecision.NEW_VERSION
    if file_sha256 == current.file_sha256:
        return UploadDecision.UNCHANGED_FILE
    return UploadDecision.UNCHANGED_CONTENT
