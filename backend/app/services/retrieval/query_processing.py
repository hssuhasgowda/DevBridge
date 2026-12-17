"""Deterministic query understanding: normalise, classify, decompose.

No model is involved. The rules are deliberately narrow so that an ordinary
question is searched as written and only a clearly multi-part request is
split. The original query always travels with the processed one.
"""

import re
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum

from backend.app.services.retrieval.identifiers import extract_identifiers

MAX_SUBQUERIES = 3

_LEAD_IN = re.compile(
    r"^(?:(?:please|kindly)\s+)?(?:(?:can|could)\s+you\s+)?"
    r"(?:find|show(?:\s+me)?|list|get|search(?:\s+for)?|look\s+up|"
    r"give\s+me|retrieve)\s+",
    re.IGNORECASE,
)
_PROJECT_HINT = re.compile(r"\b(?:in|for|from|within|under|project)\b", re.IGNORECASE)
_COMPARE = re.compile(
    r"^compare\s+(?P<what>.+?)\s+(?:for|of|between|on)\s+(?P<a>.+?)"
    r"\s+and\s+(?P<b>.+)$",
    re.IGNORECASE,
)
_ENUMERATION_SPLIT = re.compile(r",\s*(?:and\s+)?|\s+and\s+", re.IGNORECASE)
_DETERMINERS = frozenset({"their", "its", "the", "any", "all", "associated"})
_REQUIREMENT_NOUNS = frozenset(
    """
    fix fixes solution solutions implementation implementations cause
    causes workaround workarounds example examples component components
    pattern patterns resolution resolutions approach approaches test tests
    """.split()  # noqa: SIM905
)
_TRAILING_PUNCTUATION = " \t.?!;:"


class QueryKind(StrEnum):
    SIMPLE = "simple"
    SPECIFIC = "specific"
    COMPLEX = "complex"


@dataclass(frozen=True)
class ProcessedQuery:
    """A query after normalisation and classification.

    ``original`` is what the user typed and is never altered.
    ``search_text`` is what retrieval uses for the whole query; it differs
    from ``normalised`` only for specific and complex queries, where a leading
    request verb and a recognised project phrase are removed.
    """

    original: str
    normalised: str
    search_text: str
    kind: QueryKind
    identifiers: tuple[str, ...] = ()
    project_id: int | None = None
    project_name: str | None = None
    subqueries: tuple[str, ...] = ()
    signals: tuple[str, ...] = ()

    @property
    def retrieval_queries(self) -> tuple[str, ...]:
        """Distinct texts to retrieve for: the whole query, then subqueries."""

        queries: list[str] = []
        for text in (self.search_text, *self.subqueries):
            if text and text.casefold() not in {q.casefold() for q in queries}:
                queries.append(text)
        return tuple(queries)


def normalise_query(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = text.replace("‘", "'").replace("’", "'")
    text = text.replace("“", '"').replace("”", '"')
    text = " ".join(text.split())
    return text.rstrip(_TRAILING_PUNCTUATION)


def _strip_determiners(phrase: str) -> str:
    words = phrase.split()
    while words and words[0].lower() in _DETERMINERS:
        words.pop(0)
    return " ".join(words)


def _is_requirement(phrase: str) -> bool:
    words = phrase.lower().split()
    return 0 < len(words) <= 3 and any(word in _REQUIREMENT_NOUNS for word in words[:2])


def decompose(text: str, *, has_lead_in: bool) -> tuple[tuple[str, ...], str]:
    """Split a genuinely multi-part request; returns (subqueries, signal)."""

    compare = _COMPARE.match(text)
    if compare:
        what = compare["what"].strip()
        subqueries = tuple(
            f"{what} for {subject.strip()}" for subject in (compare["a"], compare["b"])
        )
        return subqueries, "compare_pattern"

    parts = [part.strip() for part in _ENUMERATION_SPLIT.split(text) if part.strip()]
    if len(parts) < 2 or len(parts[0].split()) < 2:
        return (), ""
    # A bare "x and y" is too weak a signal: it needs a request verb, and a
    # later part naming what is wanted about the topic (fixes, solutions...).
    later = [_strip_determiners(part) for part in parts[1:]]
    if not has_lead_in or not any(_is_requirement(part) for part in later):
        return (), ""

    topic = parts[0]
    subqueries = [topic]
    for phrase in later[: MAX_SUBQUERIES - 1]:
        subqueries.append(
            f"{phrase} for {topic}" if _is_requirement(phrase) else phrase
        )
    return tuple(subqueries), "enumeration"


class QueryProcessor:
    """Normalises and classifies a query.

    ``known_projects`` supplies ``{project name: project id}`` for projects
    that really exist. It is called only when the query contains a word that
    could introduce a project (in, for, from, project...), so most queries
    cost no lookup. A project is recognised only by exact name; nothing is
    guessed.
    """

    def __init__(
        self,
        known_projects: Callable[[], Mapping[str, int]] | None = None,
    ) -> None:
        self._known_projects = known_projects

    def process(self, query: str) -> ProcessedQuery:
        normalised = normalise_query(query)
        signals: list[str] = []

        identifiers = tuple(extract_identifiers(normalised))
        if identifiers:
            signals.append("identifier")

        working = normalised
        project_id, project_name, working = self._extract_project(working)
        if project_id is not None:
            signals.append("project_filter")

        lead_in = _LEAD_IN.match(working)
        has_lead_in = lead_in is not None
        if lead_in:
            working = working[lead_in.end() :]
            signals.append("lookup_verb")
        working = working.strip() or normalised

        subqueries, signal = decompose(working, has_lead_in=has_lead_in)
        if signal:
            signals.append(signal)

        if len(subqueries) >= 2:
            kind = QueryKind.COMPLEX
        elif identifiers or project_id is not None or has_lead_in:
            kind = QueryKind.SPECIFIC
        else:
            kind = QueryKind.SIMPLE
        if kind is QueryKind.SIMPLE:
            working = normalised  # Simple questions are searched as asked.

        return ProcessedQuery(
            original=query,
            normalised=normalised,
            search_text=working,
            kind=kind,
            identifiers=identifiers,
            project_id=project_id,
            project_name=project_name,
            subqueries=subqueries if kind is QueryKind.COMPLEX else (),
            signals=tuple(signals),
        )

    def _extract_project(self, text: str) -> tuple[int | None, str | None, str]:
        if self._known_projects is None or not _PROJECT_HINT.search(text):
            return None, None, text
        for name, project_id in sorted(
            self._known_projects().items(), key=lambda item: -len(item[0])
        ):
            pattern = re.compile(
                r"\s*\b(?:(?:in|for|from|within|under)\s+(?:the\s+)?"
                r"(?:project\s+)?|project\s+)" + re.escape(name) + r"(?:\s+project)?\b",
                re.IGNORECASE,
            )
            match = pattern.search(text)
            if match:
                remainder = (text[: match.start()] + text[match.end() :]).strip()
                return project_id, name, remainder or text
        return None, None, text
