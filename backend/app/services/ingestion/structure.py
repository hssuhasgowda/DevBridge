import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

# Bump when block detection changes; see NORMALIZER_VERSION for the reason.
STRUCTURE_VERSION = 1

BlockKind = Literal["heading", "paragraph"]


@dataclass(frozen=True)
class Block:
    """A heading or paragraph with the page it starts on (from 1)."""

    kind: BlockKind
    text: str
    page_number: int


_MARKDOWN_HEADING = re.compile(r"^#{1,6}\s+(\S.*)$")
_MULTI_LEVEL_NUMBER = re.compile(r"^\d+(?:\.\d+)+\.?\s+\S")
_SINGLE_LEVEL_NUMBER = re.compile(r"^\d+\.?\s+[A-Z]")
_NAMED_SECTION = re.compile(
    r"^(?:chapter|section|appendix|part)\s+[\dIVXLC]+\b",
    re.IGNORECASE,
)
_LIST_ITEM = re.compile(
    r"^(?:[-*•●▪–]\s+|\d{1,3}[.)]\s+|[A-Za-z][.)]\s+)\S"
)
_TERMINAL_PUNCTUATION = (".", "!", "?", ";", ",")
_SENTENCE_END = (".", "!", "?", ":", ";")
_SMALL_WORDS = {
    "a", "an", "and", "as", "at", "by", "for", "in", "of", "on", "or",
    "the", "to", "vs", "with",
}  # fmt: skip

MAX_HEADING_CHARACTERS = 100
MAX_HEADING_WORDS = 14

# A line ending a sentence that is shorter than this share of the longest line
# on the page is taken to end its paragraph.
SHORT_LINE_RATIO = 0.6


def _is_title_case(words: list[str]) -> bool:
    significant = [word for word in words if word.lower() not in _SMALL_WORDS]
    if not significant:
        return False
    # The first word must be capitalised even if it is a small word.
    return all(
        word[0].isupper() or not word[0].isalpha()
        for word in [words[0], *significant]
    )


def _heading_text(line: str, *, after_break: bool) -> str | None:
    """Return the heading text if the line looks like a heading, else None.

    Without font information this is a heuristic. Strong signals (Markdown
    hashes, section numbers, ALL CAPS) apply anywhere; Title Case applies only
    when the line follows a sentence end or the start of a page.
    """

    markdown = _MARKDOWN_HEADING.match(line)
    if markdown:
        return markdown.group(1).strip()

    words = line.split()
    if (
        not words
        or len(line) > MAX_HEADING_CHARACTERS
        or len(words) > MAX_HEADING_WORDS
        or line.endswith(_TERMINAL_PUNCTUATION)
    ):
        return None

    letters = [character for character in line if character.isalpha()]
    if (
        _MULTI_LEVEL_NUMBER.match(line)
        or _NAMED_SECTION.match(line)
        or (_SINGLE_LEVEL_NUMBER.match(line) and len(words) <= 10)
        or (len(letters) >= 3 and line == line.upper())
    ):
        return line
    # A line ending in a colon introduces what follows (such as a list).
    if (
        after_break
        and not line.endswith(":")
        and len(line) <= 80
        and _is_title_case(words)
    ):
        return line
    return None


def _join_lines(previous: str, current: str) -> str:
    if previous.endswith("-") and current[:1].islower():
        return previous + current
    return f"{previous} {current}"


def _page_blocks(page_number: int, text: str) -> list[Block]:
    lines = text.split("\n")
    longest = max((len(line) for line in lines), default=0)

    blocks: list[Block] = []
    paragraph: list[str] = []  # Lines of the paragraph being assembled.
    last_line = ""  # The last physical line added, before any joining.
    previous_was_break = True  # True at page start and after a blank line.

    def flush() -> None:
        if paragraph:
            blocks.append(Block("paragraph", "\n".join(paragraph), page_number))
            paragraph.clear()

    for line in lines:
        if not line:
            flush()
            previous_was_break = True
            continue

        heading = _heading_text(line, after_break=previous_was_break)
        if heading is not None:
            flush()
            blocks.append(Block("heading", heading, page_number))
            previous_was_break = True
            continue

        if not paragraph:
            paragraph.append(line)
        elif _LIST_ITEM.match(line):
            # Each list item keeps its own line inside one block.
            if not _LIST_ITEM.match(paragraph[0]):
                flush()
            paragraph.append(line)
        else:
            ends_paragraph = (
                last_line.endswith(_SENTENCE_END)
                and len(last_line) < SHORT_LINE_RATIO * longest
                and not _LIST_ITEM.match(paragraph[0])
            )
            if ends_paragraph:
                flush()
                paragraph.append(line)
            else:
                paragraph[-1] = _join_lines(paragraph[-1], line)

        last_line = line
        previous_was_break = line.endswith(_SENTENCE_END)

    flush()
    return blocks


def build_blocks(pages: Iterable[tuple[int, str]]) -> list[Block]:
    """Turn normalised page texts into ordered heading and paragraph blocks.

    Blank lines separate paragraphs. Soft-wrapped lines are joined with a
    space (or directly after a trailing hyphen followed by a lowercase
    letter, without removing the hyphen). List items stay on separate lines.
    Paragraphs are never merged across pages.
    """

    blocks: list[Block] = []
    for page_number, text in pages:
        if text:
            blocks.extend(_page_blocks(page_number, text))
    return blocks
