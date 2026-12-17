import re
import unicodedata
from dataclasses import dataclass

from backend.app.core.ingestion_config import MAX_FILENAME_LENGTH
from backend.app.services.ingestion.errors import (
    InvalidFilenameError,
    UnsupportedFileTypeError,
)

PDF_EXTENSION = ".pdf"

_UNSAFE_CHARACTERS = re.compile(r'[<>:"|?*]')
_WHITESPACE = re.compile(r"\s+")


@dataclass(frozen=True)
class SanitisedFilename:
    """A filename safe to store and display, and its matching key.

    The name is only ever a label. It is never used to build a filesystem
    path: uploads go to anonymous temporary files.
    """

    display_name: str
    source_key: str


def _strip_invisible(value: str) -> str:
    # Control (Cc) and format (Cf) characters include NUL, newlines and the
    # bidirectional overrides used to disguise file extensions.
    return "".join(
        character
        for character in value
        if unicodedata.category(character) not in {"Cc", "Cf"}
    )


def sanitise_filename(raw_name: str | None) -> SanitisedFilename:
    """Reduce a client-supplied filename to a safe label and matching key.

    Directory components (either separator style) are discarded, so path
    traversal sequences cannot survive. Only a ``.pdf`` extension is accepted.
    The extension is a first filter only; content is verified separately.
    """

    if not isinstance(raw_name, str) or not raw_name.strip():
        raise InvalidFilenameError

    name = unicodedata.normalize("NFC", raw_name)
    segments = [segment for segment in re.split(r"[\\/]", name) if segment]
    if not segments:
        raise InvalidFilenameError

    name = _strip_invisible(segments[-1])
    name = _UNSAFE_CHARACTERS.sub("_", name)
    name = _WHITESPACE.sub(" ", name).strip().lstrip(".").strip()
    if not name:
        raise InvalidFilenameError

    stem, dot, extension = name.rpartition(".")
    if not dot or f".{extension.lower()}" != PDF_EXTENSION:
        raise UnsupportedFileTypeError
    stem = stem.rstrip(". ")
    if not stem:
        raise InvalidFilenameError

    stem = stem[: MAX_FILENAME_LENGTH - len(PDF_EXTENSION)].rstrip()
    while True:
        display_name = f"{stem}{PDF_EXTENSION}"
        source_key = unicodedata.normalize("NFC", display_name.casefold())
        # Case folding can lengthen a name (for example "ß" becomes "ss").
        if len(source_key) <= MAX_FILENAME_LENGTH:
            break
        stem = stem[:-1].rstrip()
        if not stem:
            raise InvalidFilenameError
    return SanitisedFilename(display_name=display_name, source_key=source_key)
