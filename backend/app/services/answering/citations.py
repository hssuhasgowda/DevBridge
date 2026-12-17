"""Validation of model output against the evidence that was supplied.

What this proves: every kept citation names a source that was really
supplied, the answer cites at least one, and ticket-style identifiers in the
answer occur in the evidence or the question.

What it does NOT prove: that a cited source actually supports the sentence it
is attached to. A real id on an unsupported or contradictory claim passes.
Two report-only signals narrow the gap without closing it: numbers that occur
nowhere in the evidence, and sentences with no citation.
"""

import re
from collections.abc import Collection, Iterable
from dataclasses import dataclass

from backend.app.services.answering.prompts import INSUFFICIENT_MARKER
from backend.app.services.retrieval.identifiers import extract_identifiers

_MARKER = re.compile(r"\[\s*(S\d+(?:\s*,\s*S\d+)*)\s*\]")
_ID = re.compile(r"S\d+")
_NUMBER = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?%?")
_LIST_MARKER = re.compile(r"^\s*(?:\d+[.)]|[-*\u2022])\s+", re.MULTILINE)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")
MIN_STATEMENT_WORDS = 4


def _numbers(text: str) -> set[str]:
    return {m.rstrip("%").replace(",", "") for m in _NUMBER.findall(text)}


def _count_uncited(text: str) -> int:
    count = 0
    for part in _SENTENCE_END.split(_LIST_MARKER.sub("", text)):
        if len(part.split()) >= MIN_STATEMENT_WORDS and not _MARKER.search(part):
            count += 1
    return count


@dataclass(frozen=True)
class ValidatedAnswer:
    text: str
    cited_ids: tuple[str, ...]  # valid ids, in order of first use
    invalid_ids: tuple[str, ...]  # ids removed because no such source exists
    unsupported_identifiers: tuple[str, ...]
    insufficient: bool
    unsupported_numbers: tuple[str, ...] = ()
    uncited_statements: int = 0


def is_insufficient(text: str) -> bool:
    return text.strip().upper().startswith(INSUFFICIENT_MARKER)


def validate_answer(
    text: str,
    valid_ids: Collection[str],
    allowed_text: Iterable[str],
) -> ValidatedAnswer:
    """Check citations and identifiers in a generated answer.

    - A marker naming a source that was not supplied is removed; valid ids
      inside the same marker are kept.
    - Ticket-style identifiers in the answer must appear in the supplied
      evidence or the question (``allowed_text``); others are reported so
      the caller can reject the answer.
    """

    if is_insufficient(text):
        return ValidatedAnswer("", (), (), (), True)

    valid = set(valid_ids)
    cited: list[str] = []
    invalid: list[str] = []

    def replace(match: re.Match[str]) -> str:
        keep = []
        for source_id in _ID.findall(match.group(1)):
            if source_id in valid:
                keep.append(source_id)
                if source_id not in cited:
                    cited.append(source_id)
            elif source_id not in invalid:
                invalid.append(source_id)
        return "".join(f"[{source_id}]" for source_id in keep)

    cleaned = _MARKER.sub(replace, text)
    cleaned = re.sub(r"[ \t]+([.,;:])", r"\1", cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned).strip()

    allowed = list(allowed_text)
    known = {
        identifier
        for chunk in allowed
        for identifier in extract_identifiers(chunk)
    }
    evidence_numbers: set[str] = set()
    for chunk in allowed:
        evidence_numbers |= _numbers(chunk)
    answer_numbers = _numbers(_LIST_MARKER.sub("", _MARKER.sub("", cleaned)))
    unsupported_numbers = tuple(sorted(answer_numbers - evidence_numbers))
    unsupported = tuple(
        identifier
        for identifier in extract_identifiers(cleaned)
        if identifier not in known
    )
    return ValidatedAnswer(
        cleaned,
        tuple(cited),
        tuple(invalid),
        unsupported,
        False,
        unsupported_numbers,
        _count_uncited(cleaned),
    )
