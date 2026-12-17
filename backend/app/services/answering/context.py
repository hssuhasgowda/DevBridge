"""Context assembly: choose evidence and history that fit the token budget.

Priority when the budget is tight: the system prompt and the current
question are never cut; evidence is next; history is reduced first. Every
reduction removes whole items (nothing is truncated mid-text) and the prompt
is recounted afterwards, so the final count is of the exact prompt sent.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from backend.app.core.llm_config import AnswerConfig, LLMConfig
from backend.app.services.answering.prompts import (
    SYSTEM_PROMPT,
    HistoryTurn,
    build_user_message,
    render_history,
    render_source,
    strip_citations,
)
from backend.app.services.llm.errors import ContextTooLargeError
from backend.app.services.llm.tokens import TokenCounter
from backend.app.services.retrieval.bm25 import tokenize
from backend.app.services.retrieval.hybrid_search import SearchHit

NEAR_DUPLICATE_OVERLAP = 0.9


@dataclass(frozen=True)
class Evidence:
    source_id: str
    hit: SearchHit
    rendered: str
    tokens: int


@dataclass(frozen=True)
class StoredTurn:
    sequence: int
    role: str
    content: str


@dataclass(frozen=True)
class HistoryInput:
    """The stored conversation, as the assembler needs it."""

    summary: str | None
    summarised_through: int
    messages: Sequence[StoredTurn]


@dataclass
class AssembledContext:
    system: str
    user: str
    evidence: list[Evidence]
    evidence_omitted: int
    history_included: int
    history_dropped: int
    summary_included: bool
    input_limit: int
    tokens: dict[str, int] = field(default_factory=dict)

    @property
    def estimated_input_tokens(self) -> int:
        return self.tokens["total"]


def _terms(text: str) -> set[str]:
    return set(tokenize(text))


def _normalised(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


def _overlap(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))


class ContextAssembler:
    def __init__(
        self,
        counter: TokenCounter,
        llm: LLMConfig,
        answer: AnswerConfig,
    ) -> None:
        self._count = counter.count
        self._llm = llm
        self._answer = answer

    # -- evidence -------------------------------------------------------

    def select_evidence(
        self, hits: Sequence[SearchHit], budget: int
    ) -> tuple[list[Evidence], int]:
        """Pick usable hits in rank order within ``budget`` tokens.

        Skipped: hits the reranker scored below the floor (unless they
        matched a requested identifier), repeats of the same text and
        near-identical passages, and hits that do not fit (a smaller later
        hit may still fit). Returns the evidence and how many hits were
        left out.
        """

        floor = self._answer.min_rerank_score
        chosen: list[Evidence] = []
        seen_text: set[str] = set()
        seen_terms: list[set[str]] = []
        used = 0
        for hit in hits:
            if len(chosen) >= self._answer.max_evidence_chunks:
                break
            if (
                hit.reranker_score is not None
                and hit.reranker_score < floor
                and not hit.matched_identifiers
            ):
                continue
            key = _normalised(hit.text)
            terms = _terms(hit.text)
            if key in seen_text or any(
                _overlap(terms, other) >= NEAR_DUPLICATE_OVERLAP
                for other in seen_terms
            ):
                continue
            source_id = f"S{len(chosen) + 1}"
            rendered = render_source(
                source_id,
                hit.document_name,
                hit.page_start,
                hit.page_end,
                hit.heading,
                hit.text,
            )
            tokens = self._count(rendered)
            if used + tokens > budget:
                continue
            chosen.append(Evidence(source_id, hit, rendered, tokens))
            seen_text.add(key)
            seen_terms.append(terms)
            used += tokens
        return chosen, len(hits) - len(chosen)

    # -- history --------------------------------------------------------

    def select_history(
        self, history: HistoryInput, question: str
    ) -> tuple[list[StoredTurn], list[StoredTurn]]:
        """(earlier relevant messages, recent messages), oldest first.

        Recent messages are the last ``recent_messages``. From the older
        ones, up to ``relevant_older_messages`` that share at least two
        terms with the question are added. Summarised messages are still
        eligible: the summary is lossy, the stored text is not.
        """

        messages = list(history.messages)
        n = self._answer.recent_messages
        recent = messages[-n:] if n else []
        older = messages[: len(messages) - len(recent)]
        recent_keys = {_normalised(strip_citations(m.content)) for m in recent}
        question_terms = _terms(question)
        scored: list[tuple[int, StoredTurn]] = []
        seen: set[str] = set()
        for message in older:
            key = _normalised(strip_citations(message.content))
            if key in recent_keys or key in seen:
                continue
            seen.add(key)
            shared = len(question_terms & _terms(message.content))
            if shared >= 2:
                scored.append((shared, message))
        scored.sort(key=lambda item: (-item[0], -item[1].sequence))
        picked = sorted(
            (m for _, m in scored[: self._answer.relevant_older_messages]),
            key=lambda m: m.sequence,
        )
        return picked, recent

    # -- assembly -------------------------------------------------------

    def assemble(
        self,
        question: str,
        hits: Sequence[SearchHit],
        history: HistoryInput | None,
        *,
        max_output_tokens: int,
    ) -> AssembledContext:
        limit = self._llm.input_limit(max_output_tokens)
        fixed = self._count(SYSTEM_PROMPT) + self._count(
            build_user_message(question, [], "")
        )
        if fixed >= limit:
            raise ContextTooLargeError

        evidence_budget = min(self._answer.evidence_token_budget, limit - fixed)
        evidence, omitted = self.select_evidence(hits, evidence_budget)

        earlier: list[StoredTurn] = []
        recent: list[StoredTurn] = []
        summary = None
        if history is not None and self._answer.history_token_budget > 0:
            earlier, recent = self.select_history(history, question)
            summary = history.summary
        total_history = len(earlier) + len(recent)

        def render() -> tuple[str, str, int]:
            block = render_history(
                summary,
                [HistoryTurn(m.role, m.content) for m in earlier],
                [HistoryTurn(m.role, m.content) for m in recent],
            )
            user = build_user_message(
                question, [e.rendered for e in evidence], block
            )
            return user, block, self._count(SYSTEM_PROMPT) + self._count(user)

        # Reduce history until it fits its own budget and the model limit,
        # dropping the least valuable first: earlier-relevant messages, then
        # the oldest recent ones, then the summary. Evidence is touched only
        # if history is already gone.
        history_cap = self._answer.history_token_budget
        while True:
            user, block, total = render()
            history_tokens = self._count(block)
            if total <= limit and history_tokens <= history_cap:
                break
            if earlier:
                earlier.pop(0)
            elif recent:
                recent.pop(0)
            elif summary:
                summary = None
            elif len(evidence) > 1:
                evidence.pop()
                omitted += 1
            else:
                raise ContextTooLargeError

        return AssembledContext(
            system=SYSTEM_PROMPT,
            user=user,
            evidence=evidence,
            evidence_omitted=omitted,
            history_included=len(earlier) + len(recent),
            history_dropped=total_history - len(earlier) - len(recent),
            summary_included=bool(summary),
            input_limit=limit,
            tokens={
                "system": self._count(SYSTEM_PROMPT),
                "question": self._count(question),
                "evidence": sum(e.tokens for e in evidence),
                "history": history_tokens,
                "total": total,
            },
        )
