import pytest

from backend.app.core.ingestion_config import MAX_FILENAME_LENGTH
from backend.app.services.ingestion.errors import (
    InvalidFilenameError,
    UnsupportedFileTypeError,
)
from backend.app.services.ingestion.filenames import sanitise_filename


def test_plain_pdf_name_is_kept_with_a_case_folded_key():
    result = sanitise_filename("Design Notes.PDF")

    assert result.display_name == "Design Notes.pdf"
    assert result.source_key == "design notes.pdf"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("../../etc/passwd.pdf", "passwd.pdf"),
        ("..\\..\\windows\\system32\\evil.pdf", "evil.pdf"),
        ("/absolute/path/evil.pdf", "evil.pdf"),
        ("C:\\Users\\someone\\evil.pdf", "evil.pdf"),
        ("folder/./../evil.pdf", "evil.pdf"),
    ],
)
def test_directory_components_never_survive(raw, expected):
    result = sanitise_filename(raw)

    assert result.display_name == expected
    assert "/" not in result.display_name
    assert "\\" not in result.display_name
    assert ".." not in result.display_name


def test_control_and_bidirectional_characters_are_removed():
    # U+202E (right-to-left override) is used to disguise extensions.
    result = sanitise_filename("report\x00\n\u202egnp.pdf")

    assert result.display_name == "reportgnp.pdf"


def test_reserved_characters_are_replaced():
    assert sanitise_filename('a<b>c:d"e|f?g*h.pdf').display_name == (
        "a_b_c_d_e_f_g_h.pdf"
    )


def test_leading_dots_and_spaces_are_stripped():
    assert sanitise_filename("  ..hidden.pdf").display_name == "hidden.pdf"


def test_unicode_is_composed_so_equivalent_names_share_a_key():
    composed = sanitise_filename("caf\u00e9.pdf")
    decomposed = sanitise_filename("cafe\u0301.pdf")

    assert composed.display_name == decomposed.display_name
    assert composed.source_key == decomposed.source_key


def test_case_differences_share_a_key():
    assert (
        sanitise_filename("README.pdf").source_key
        == sanitise_filename("readme.PDF").source_key
    )


@pytest.mark.parametrize(
    "raw",
    ["notes.txt", "notes.pdf.exe", "notes", "notes.docx", "pdf"],
)
def test_other_extensions_are_rejected(raw):
    with pytest.raises(UnsupportedFileTypeError):
        sanitise_filename(raw)


@pytest.mark.parametrize(
    "raw",
    [None, "", "   ", "/", "\\", ".pdf", "...pdf", 42],
)
def test_missing_or_empty_names_are_rejected(raw):
    with pytest.raises((InvalidFilenameError, UnsupportedFileTypeError)):
        sanitise_filename(raw)


def test_long_names_are_truncated_to_fit_storage():
    result = sanitise_filename("a" * 1000 + ".pdf")

    assert len(result.display_name) == MAX_FILENAME_LENGTH
    assert result.display_name.endswith(".pdf")
    assert len(result.source_key) <= MAX_FILENAME_LENGTH


def test_case_folding_that_lengthens_a_name_still_fits_storage():
    # "ß" folds to "ss", doubling the key length.
    result = sanitise_filename("\u00df" * 300 + ".pdf")

    assert len(result.source_key) <= MAX_FILENAME_LENGTH
    assert result.display_name.endswith(".pdf")
