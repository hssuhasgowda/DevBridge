import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from backend.app.core.ingestion_config import (
    MAX_HEADING_LENGTH,
    ChunkingConfig,
    EmbeddingModelConfig,
)
from backend.app.services.ingestion.errors import ChunkingError
from backend.app.services.ingestion.hashing import sha256_text
from backend.app.services.ingestion.structure import Block
from backend.app.services.ingestion.tokens import TokenCounter

# Bump when chunk boundaries or chunk text construction change.
CHUNKER_VERSION = 1

# Headings longer than this many tokens are not repeated inside each chunk.
MAX_HEADING_PREFIX_TOKENS = 64

# Smallest body budget a chunk must keep after the heading and overlap.
MIN_PIECE_TOKENS = 16

# Tokens kept free when splitting oversized text, in case a tokenizer does not
# count text exactly additively across joined pieces.
PIECE_SAFETY_MARGIN = 2

_SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True)
class TextChunk:
    """A chunk ready for embedding and storage.

    ``text`` is exactly what will be embedded: an optional heading line, an
    optional overlap taken from the previous chunk of the same section, then
    the chunk's own paragraphs. ``occurrence`` counts identical chunk texts
    earlier in the document so that identical chunks stay distinguishable.
    """

    chunk_index: int
    text: str
    token_count: int
    page_start: int
    page_end: int
    heading: str | None
    content_hash: str
    occurrence: int


@dataclass
class _Unit:
    text: str
    page: int


@dataclass
class _Section:
    heading: str | None
    units: list[_Unit]
    first_page: int


@dataclass
class _Draft:
    units: list[_Unit] = field(default_factory=list)
    overlap: str = ""


def _split_lines(text: str) -> list[str]:
    return text.split("\n")


def _split_sentences(text: str) -> list[str]:
    return [part for part in _SENTENCE_BREAK.split(text) if part]


def _split_words(text: str) -> list[str]:
    return text.split()


# Coarse to fine: lines, sentences, words. Characters are the last resort.
_SPLIT_LEVELS: tuple[tuple[Callable[[str], list[str]], str], ...] = (
    (_split_lines, "\n"),
    (_split_sentences, " "),
    (_split_words, " "),
)


class Chunker:
    """Structure-aware recursive chunking measured in embedding tokens.

    Documents are split into sections at headings, and chunks never span a
    section boundary, so an edit changes only the chunks of its own section.
    Within a section, paragraphs are packed up to the target size (and up to
    the maximum to avoid small fragments); oversized paragraphs are split
    recursively by line, sentence, word and finally character. Consecutive
    chunks of one section share a short overlap. Sections too small to stand
    alone are merged into their neighbour.
    """

    def __init__(
        self,
        counter: TokenCounter,
        config: ChunkingConfig,
        model: EmbeddingModelConfig,
    ) -> None:
        if config.max_tokens + counter.special_token_count > (
            model.max_sequence_length
        ):
            raise ValueError(
                "max_tokens plus the model's special tokens exceeds the "
                "model's maximum sequence length."
            )
        self._heading_cap = min(
            MAX_HEADING_PREFIX_TOKENS,
            config.max_tokens // 4,
        )
        if (
            config.max_tokens - config.overlap_tokens - self._heading_cap
            < MIN_PIECE_TOKENS
        ):
            raise ValueError(
                "max_tokens leaves too little room after the heading and "
                "overlap budgets."
            )
        self._counter = counter
        self._config = config
        self._min_tokens = max(1, config.target_tokens // 4)

    def chunk(self, blocks: Sequence[Block]) -> list[TextChunk]:
        sections = self._merge_small_sections(self._sections(blocks))
        drafted: list[tuple[_Section, str, _Draft]] = []
        for section in sections:
            prefix = self._heading_prefix(section)
            for draft in self._chunk_section(section, prefix):
                drafted.append((section, prefix, draft))

        chunks: list[TextChunk] = []
        seen: dict[str, int] = {}
        for section, prefix, draft in drafted:
            text = self._chunk_text(prefix, draft.overlap, draft.units)
            tokens = self._counter.count(text)
            if not text or tokens < 1 or tokens > self._config.max_tokens:
                raise ChunkingError
            digest = sha256_text(text)
            occurrence = seen.get(digest, 0)
            seen[digest] = occurrence + 1
            pages = [unit.page for unit in draft.units]
            chunks.append(
                TextChunk(
                    chunk_index=len(chunks),
                    text=text,
                    token_count=tokens,
                    page_start=min(pages),
                    page_end=max(pages),
                    heading=(
                        section.heading[:MAX_HEADING_LENGTH]
                        if section.heading
                        else None
                    ),
                    content_hash=digest,
                    occurrence=occurrence,
                )
            )
        return chunks

    # Sections ---------------------------------------------------------

    @staticmethod
    def _sections(blocks: Sequence[Block]) -> list[_Section]:
        sections: list[_Section] = []
        for block in blocks:
            if block.kind == "heading":
                last = sections[-1] if sections else None
                if last is not None and not last.units and last.heading:
                    # Consecutive headings share one section.
                    last.heading = f"{last.heading} > {block.text}"
                else:
                    sections.append(_Section(block.text, [], block.page_number))
            else:
                if not sections:
                    sections.append(_Section(None, [], block.page_number))
                sections[-1].units.append(_Unit(block.text, block.page_number))
        for section in sections:
            if section.heading and not section.units:
                # A trailing heading with no body is kept as plain text.
                section.units.append(_Unit(section.heading, section.first_page))
                section.heading = None
        return sections

    def _section_tokens(self, section: _Section) -> int:
        parts = ([section.heading] if section.heading else []) + [
            unit.text for unit in section.units
        ]
        return self._counter.count("\n\n".join(parts))

    @staticmethod
    def _absorb(first: _Section, following: _Section) -> _Section:
        """Append a section to another; its heading becomes a paragraph."""

        inline = (
            [_Unit(following.heading, following.first_page)]
            if following.heading
            else []
        )
        return _Section(
            first.heading,
            [*first.units, *inline, *following.units],
            first.first_page,
        )

    def _merge_small_sections(
        self,
        sections: list[_Section],
    ) -> list[_Section]:
        merged: list[_Section] = []
        carried: _Section | None = None
        for section in sections:
            if carried is not None:
                section = self._absorb(carried, section)
                carried = None
            if self._section_tokens(section) >= self._min_tokens:
                merged.append(section)
            elif merged:
                merged[-1] = self._absorb(merged[-1], section)
            else:
                carried = section
        if carried is not None:
            merged.append(carried)
        return merged

    # Chunks -----------------------------------------------------------

    def _heading_prefix(self, section: _Section) -> str:
        heading = section.heading
        if heading and self._counter.count(heading) <= self._heading_cap:
            return heading
        return ""

    @staticmethod
    def _chunk_text(
        prefix: str,
        overlap: str,
        units: Sequence[_Unit],
    ) -> str:
        parts = [part for part in (prefix, overlap) if part]
        parts.extend(unit.text for unit in units)
        return "\n\n".join(parts)

    def _tokens(
        self,
        prefix: str,
        overlap: str,
        units: Sequence[_Unit],
    ) -> int:
        return self._counter.count(self._chunk_text(prefix, overlap, units))

    def _chunk_section(self, section: _Section, prefix: str) -> list[_Draft]:
        config = self._config
        prefix_tokens = self._counter.count(prefix) if prefix else 0
        piece_limit = (
            config.max_tokens
            - prefix_tokens
            - config.overlap_tokens
            - PIECE_SAFETY_MARGIN
        )

        units: list[_Unit] = []
        for unit in section.units:
            units.extend(
                _Unit(piece, unit.page)
                for piece in self._split(unit.text, piece_limit)
            )

        drafts: list[_Draft] = []
        current = _Draft()
        for unit in units:
            if not current.units:
                current.units.append(unit)
                continue
            candidate = [*current.units, unit]
            candidate_tokens = self._tokens(prefix, current.overlap, candidate)
            fits_target = candidate_tokens <= config.target_tokens
            fills_fragment = (
                candidate_tokens <= config.max_tokens
                and self._tokens(prefix, current.overlap, current.units)
                < config.target_tokens // 2
            )
            if fits_target or fills_fragment:
                current.units = candidate
                continue
            drafts.append(current)
            current = _Draft(
                units=[unit],
                overlap=self._overlap_for(prefix, current.units, unit),
            )
        if current.units:
            drafts.append(current)

        self._merge_trailing_fragment(drafts, prefix)
        return drafts

    def _merge_trailing_fragment(
        self,
        drafts: list[_Draft],
        prefix: str,
    ) -> None:
        if len(drafts) < 2:
            return
        last, previous = drafts[-1], drafts[-2]
        if self._tokens(prefix, "", last.units) >= self._min_tokens:
            return
        merged = [*previous.units, *last.units]
        if (
            self._tokens(prefix, previous.overlap, merged)
            <= self._config.max_tokens
        ):
            previous.units = merged
            drafts.pop()

    def _overlap_for(
        self,
        prefix: str,
        previous_units: Sequence[_Unit],
        next_unit: _Unit,
    ) -> str:
        """Pick overlap text for the chunk starting with ``next_unit``.

        The overlap is dropped if it would push the chunk over the maximum.
        """

        overlap = self._overlap_from(previous_units)
        if overlap and (
            self._tokens(prefix, overlap, [next_unit])
            > self._config.max_tokens
        ):
            return ""
        return overlap

    def _overlap_from(self, units: Sequence[_Unit]) -> str:
        """Trailing sentences (or words) of a chunk body, within the budget."""

        budget = self._config.overlap_tokens
        if budget <= 0:
            return ""
        body = "\n\n".join(unit.text for unit in units)
        if self._counter.count(body) <= budget * 2:
            # Repeating most of a short chunk would add nothing.
            return ""

        for parts in (_split_sentences(body), _split_words(body)):
            tail: list[str] = []
            for part in reversed(parts):
                candidate = " ".join([part, *tail])
                if self._counter.count(candidate) > budget:
                    break
                tail.insert(0, part)
            if tail:
                return " ".join(tail)
        return ""

    # Splitting --------------------------------------------------------

    def _split(self, text: str, limit: int, level: int = 0) -> list[str]:
        """Split text into pieces of at most ``limit`` tokens, coarse first."""

        if self._counter.count(text) <= limit:
            return [text]
        if level >= len(_SPLIT_LEVELS):
            return self._split_characters(text, limit)

        splitter, joiner = _SPLIT_LEVELS[level]
        parts = splitter(text)
        if len(parts) <= 1:
            return self._split(text, limit, level + 1)

        pieces: list[str] = []
        current = ""
        for part in parts:
            for sub in self._split(part, limit, level + 1):
                candidate = f"{current}{joiner}{sub}" if current else sub
                if not current or self._counter.count(candidate) <= limit:
                    current = candidate
                else:
                    pieces.append(current)
                    current = sub
        if current:
            pieces.append(current)
        return pieces

    def _split_characters(self, text: str, limit: int) -> list[str]:
        pieces: list[str] = []
        remaining = text
        while remaining:
            low, high = 1, len(remaining)
            while low < high:
                middle = (low + high + 1) // 2
                if self._counter.count(remaining[:middle]) <= limit:
                    low = middle
                else:
                    high = middle - 1
            pieces.append(remaining[:low])
            remaining = remaining[low:]
        return pieces
