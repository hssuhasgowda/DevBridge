import pytest

from backend.app.services.ingestion.normalizer import normalize_text


def test_line_endings_are_unified():
    assert normalize_text("one\r\ntwo\rthree four") == (
        "one\ntwo\nthree\nfour"
    )


def test_excess_spaces_and_tabs_collapse_and_lines_are_trimmed():
    assert normalize_text("  alpha \t  beta   \n   gamma  ") == (
        "alpha beta\ngamma"
    )


def test_non_breaking_and_other_unicode_spaces_become_plain_spaces():
    assert normalize_text("a b c") == "a b c"


def test_three_or_more_newlines_become_one_blank_line():
    assert normalize_text("a\n\n\n\n\nb") == "a\n\nb"


def test_a_single_blank_line_is_preserved():
    assert normalize_text("a\n\nb") == "a\n\nb"


def test_leading_and_trailing_blank_lines_are_removed():
    assert normalize_text("\n\n  text \n\n") == "text"


def test_latin_ligatures_are_expanded():
    assert normalize_text("oﬃce ﬁle ﬂow") == "office file flow"


def test_unicode_is_composed():
    assert normalize_text("café") == "café"


@pytest.mark.parametrize("invisible", ["­", "​", "⁠", "﻿"])
def test_meaningless_invisible_characters_are_removed(invisible):
    assert normalize_text(f"co{invisible}operate") == "cooperate"


def test_control_characters_are_dropped():
    assert normalize_text("a\x00b\x07c") == "abc"


def test_meaningful_text_is_not_altered():
    text = "Use `kubectl get pods -n prod`; it returns 3 results (see §2.1)."

    assert normalize_text(text) == text


def test_hyphens_case_and_punctuation_are_preserved():
    text = "Well-known HTTP/2 — “quoted”, e.g. A.B-c."

    assert normalize_text(text) == text


def test_normalisation_is_idempotent():
    once = normalize_text("  A\r\n\r\n\r\n\r\nB  cﬁ  ")

    assert normalize_text(once) == once


def test_empty_and_whitespace_only_input_become_empty():
    assert normalize_text("") == ""
    assert normalize_text(" \n\t\n ") == ""
