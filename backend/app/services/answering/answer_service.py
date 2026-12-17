"""Grounded answer generation on top of hybrid retrieval.

    question -> retrieval (existing service) -> context assembly ->
    prompt -> LLM -> citation validation -> structured answer

The model sees only the selected evidence, the bounded conversation context
and the question. It never searches anything itself.
"""

import logging
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from backend.app.core.llm_config import AnswerConfig, LLMConfig
from backend.app.core.unit_of_work import SqlAlchemyUnitOfWork
from backend.app.services.answering.citations import validate_answer
from backend.app.services.answering.context import (
    AssembledContext,
    ContextAssembler,
    Evidence,
    HistoryInput,
    StoredTurn,
)
from backend.app.services.answering.errors import (
    ConversationFullError,
    ConversationNotFoundError,
    ProjectNotFoundError,
)
from backend.app.services.answering.prompts import (
    PROMPT_VERSION,
    SUMMARY_PROMPT_VERSION,
    SUMMARY_SYSTEM_PROMPT,
    HistoryTurn,
    build_summary_message,
    strip_citations,
)
from backend.app.services.llm.errors import (
    ContextTooLargeError,
    LLMError,
    LLMNotConfiguredError,
)
from backend.app.services.llm.provider import LLMProvider, LLMRequest, LLMResult
from backend.app.services.llm.tokens import ScaledTokenCounter, TokenCounter
from backend.app.services.retrieval.hybrid_search import (
    SearchHit,
    SearchRequest,
    SearchResponse,
)

logger = logging.getLogger(__name__)

NO_EVIDENCE_ANSWER = (
    "The retrieved documents do not contain enough evidence to answer this "
    "question."
)
UNGROUNDED_ANSWER = (
    "A reliable, source-backed answer could not be produced from the "
    "retrieved documents. The most relevant sources are listed below."
)
SHORT_FOLLOW_UP_WORDS = 5
MAX_RETRIEVAL_QUERY_CHARS = 500
SUMMARY_INPUT_TOKENS = 4000
EXCERPT_CHARS = 300


class SearchService(Protocol):
    def search(self, request: SearchRequest) -> SearchResponse: ...


@dataclass(frozen=True)
class AskRequest:
    question: str
    project_id: int | None = None
    document_ids: tuple[int, ...] | None = None
    conversation_id: uuid.UUID | None = None
    rerank: bool = True
    max_output_tokens: int | None = None


@dataclass(frozen=True)
class Citation:
    source_id: str
    document_id: int
    document_version: int
    chunk_id: uuid.UUID
    project_id: int
    document_name: str
    page_start: int
    page_end: int
    heading: str | None
    excerpt: str
    retrieval_sources: tuple[str, ...]
    matched_identifiers: tuple[str, ...]
    fusion_rank: int
    reranker_score: float | None


@dataclass
class AskResult:
    conversation_id: uuid.UUID
    project_id: int
    status: str  # "answered" or "insufficient_evidence"
    reason: str | None
    answer: str
    citations: list[Citation]
    related_sources: list[Citation]
    retrieval: dict[str, Any]
    generation: dict[str, Any]
    degraded: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class _Snapshot:
    project_id: int
    history: HistoryInput
    last_sequence: int


def to_citation(evidence: Evidence) -> Citation:
    hit: SearchHit = evidence.hit
    text = hit.text.strip()
    excerpt = text if len(text) <= EXCERPT_CHARS else text[:EXCERPT_CHARS] + "..."
    return Citation(
        source_id=evidence.source_id,
        document_id=hit.document_id,
        document_version=hit.document_version,
        chunk_id=hit.chunk_id,
        project_id=hit.project_id,
        document_name=hit.document_name,
        page_start=hit.page_start,
        page_end=hit.page_end,
        heading=hit.heading,
        excerpt=excerpt,
        retrieval_sources=hit.retrieval_sources,
        matched_identifiers=hit.matched_identifiers,
        fusion_rank=hit.fusion_rank,
        reranker_score=hit.reranker_score,
    )


@dataclass
class GroundedOutcome:
    status: str
    reason: str | None
    answer: str
    citations: list[Citation]
    related: list[Citation]
    context: AssembledContext
    generation: dict[str, Any]
    degraded: list[str]


class GroundedAnswerer:
    """Evidence + question (+ history) -> validated answer. No database.

    Shared by ``AnswerService`` and the generation evaluation, so both run
    exactly the same context assembly, prompt and validation.
    """

    def __init__(
        self,
        counter: TokenCounter,
        llm_config: LLMConfig,
        config: AnswerConfig,
    ) -> None:
        self._llm_config = llm_config
        self._counter = counter
        self._config = config
        self._assembler = ContextAssembler(counter, llm_config, config)

    def run(
        self,
        question: str,
        hits: Sequence[SearchHit],
        history: HistoryInput | None,
        provider: LLMProvider,
        *,
        max_output_tokens: int,
    ) -> GroundedOutcome:
        context = self._assembler.assemble(
            question, hits, history, max_output_tokens=max_output_tokens
        )
        degraded: list[str] = []
        preflight: int | None = None
        scale = 1.0
        if context.evidence and self._llm_config.token_preflight:
            count = getattr(provider, "count_tokens", None)
            try:
                if count is None:
                    raise LLMNotConfiguredError
                preflight = count(context.system, context.user)
                if preflight > context.input_limit:
                    # The estimate was too low: rebuild with it scaled up to
                    # the measured size, then measure again.
                    scale = preflight / max(context.estimated_input_tokens, 1)
                    context = ContextAssembler(
                        ScaledTokenCounter(self._counter, scale),
                        self._llm_config,
                        self._config,
                    ).assemble(
                        question, hits, history, max_output_tokens=max_output_tokens
                    )
                    preflight = count(context.system, context.user)
                    if preflight > context.input_limit:
                        raise ContextTooLargeError
            except ContextTooLargeError:
                raise
            except LLMError:
                preflight = None
                degraded.append("token_preflight_unavailable")
        if not context.evidence:
            return GroundedOutcome(
                "insufficient_evidence",
                "no_relevant_evidence",
                NO_EVIDENCE_ANSWER,
                [],
                [],
                context,
                self._generation_info(
                    provider, context, None, 0.0, [], max_output_tokens, called=False
                ),
                degraded,
            )

        started = time.perf_counter()
        result = provider.generate(
            LLMRequest(
                system=context.system,
                user=context.user,
                max_output_tokens=max_output_tokens,
                temperature=self._llm_config.temperature,
            )
        )
        latency_ms = (time.perf_counter() - started) * 1000
        if result.stop_reason == "max_tokens":
            degraded.append("answer_truncated")

        by_id = {e.source_id: e for e in context.evidence}
        # Identifiers the user typed earlier may be repeated; assistant turns
        # are not evidence and never extend the allowed set.
        user_turns = [
            m.content for m in (history.messages if history else []) if m.role == "user"
        ]
        validated = validate_answer(
            result.text,
            by_id,
            [e.hit.text for e in context.evidence]
            + [e.hit.document_name for e in context.evidence]
            + [question]
            + user_turns,
        )
        invalid = list(validated.invalid_ids)
        all_sources = [to_citation(e) for e in context.evidence]

        status, reason, answer = "answered", None, validated.text
        citations = [to_citation(by_id[i]) for i in validated.cited_ids]
        related: list[Citation] = []
        if validated.insufficient:
            status, reason, answer = (
                "insufficient_evidence",
                "model_declined",
                NO_EVIDENCE_ANSWER,
            )
        elif validated.unsupported_identifiers:
            status, reason, answer = (
                "insufficient_evidence",
                "unsupported_identifier",
                UNGROUNDED_ANSWER,
            )
        elif not citations:
            status, reason, answer = (
                "insufficient_evidence",
                "uncited_answer",
                UNGROUNDED_ANSWER,
            )
        if status != "answered":
            citations, related = [], all_sources
        if invalid:
            degraded.append("invalid_citations_removed")
        if status == "answered":
            if validated.unsupported_numbers:
                degraded.append("unsupported_numbers")
            if validated.uncited_statements:
                degraded.append("uncited_statements")
        generation = self._generation_info(
            provider, context, result, latency_ms, invalid, max_output_tokens
        )
        generation["preflight_input_tokens"] = preflight
        generation["token_estimate_scale"] = round(scale, 3)
        generation["unsupported_numbers"] = list(validated.unsupported_numbers)
        generation["uncited_statements"] = validated.uncited_statements
        return GroundedOutcome(
            status,
            reason,
            answer,
            citations,
            related,
            context,
            generation,
            degraded,
        )

    def _generation_info(
        self,
        provider: LLMProvider,
        context: AssembledContext,
        result: LLMResult | None,
        latency_ms: float,
        invalid: list[str],
        max_output: int,
        *,
        called: bool = True,
    ) -> dict[str, Any]:
        return {
            "called_model": called,
            "model": provider.model_name,
            "prompt_version": PROMPT_VERSION,
            "latency_ms": round(latency_ms, 1),
            "stop_reason": result.stop_reason if result else None,
            "max_output_tokens": max_output,
            "context_window": self._llm_config.context_window,
            "input_limit": context.input_limit,
            "estimated_tokens": dict(context.tokens),
            "provider_input_tokens": result.input_tokens if result else None,
            "provider_output_tokens": result.output_tokens if result else None,
            "history_messages_included": context.history_included,
            "history_messages_dropped": context.history_dropped,
            "summary_included": context.summary_included,
            "invalid_citations_removed": invalid,
        }



class AnswerService:
    def __init__(
        self,
        *,
        uow: SqlAlchemyUnitOfWork,
        search: SearchService,
        provider: Callable[[], LLMProvider | None],
        counter: TokenCounter,
        llm_config: LLMConfig | None = None,
        config: AnswerConfig | None = None,
        gate: Any = None,
    ) -> None:
        self._uow = uow
        self._search = search
        self._provider = provider
        self._llm_config = llm_config or LLMConfig()
        self._config = config or AnswerConfig()
        self._grounded = GroundedAnswerer(counter, self._llm_config, self._config)
        self._count = counter.count
        self._gate = gate

    # -- public ---------------------------------------------------------

    def ask(self, request: AskRequest) -> AskResult:
        if self._gate is None:
            return self._ask(request)
        with self._gate.slot():
            return self._ask(request)

    # -- flow -----------------------------------------------------------

    def _ask(self, request: AskRequest) -> AskResult:
        provider = self._provider()
        if provider is None:
            raise LLMNotConfiguredError
        max_output = min(
            request.max_output_tokens or self._llm_config.max_output_tokens,
            self._llm_config.max_output_tokens,
        )

        snapshot = self._load(request)
        project_id = snapshot.project_id if snapshot else request.project_id

        search = self._search.search(
            SearchRequest(
                query=self._retrieval_query(request.question, snapshot),
                project_id=project_id,
                document_ids=request.document_ids,
                limit=self._config.retrieval_limit,
                rerank=request.rerank,
            )
        )
        self._end_read()
        if snapshot is None:
            with self._uow.transaction():
                if not self._uow.projects.is_active(search.project_id):
                    raise ProjectNotFoundError

        outcome = self._grounded.run(
            request.question,
            search.hits,
            snapshot.history if snapshot else None,
            provider,
            max_output_tokens=max_output,
        )
        degraded = list(search.degraded) + outcome.degraded
        retrieval = self._retrieval_info(search, outcome.context)
        return self._finish(
            request,
            search,
            snapshot,
            status=outcome.status,
            reason=outcome.reason,
            answer=outcome.answer,
            citations=outcome.citations,
            related=outcome.related,
            retrieval=retrieval,
            generation=outcome.generation,
            degraded=degraded,
            provider=provider,
        )

    # -- helpers --------------------------------------------------------

    def _end_read(self) -> None:
        """Close the read transaction a query left open (UoW needs none)."""

        if self._uow.session.in_transaction():
            self._uow.session.rollback()

    def _retrieval_query(self, question: str, snapshot: _Snapshot | None) -> str:
        """Search text. A very short follow-up borrows the last user
        question, because 'and its retry policy?' alone retrieves nothing.
        No model rewrite is used."""

        query = question
        if snapshot and len(question.split()) <= SHORT_FOLLOW_UP_WORDS:
            previous = [
                m.content for m in snapshot.history.messages if m.role == "user"
            ]
            if previous:
                query = f"{previous[-1]} {question}"
        return query[:MAX_RETRIEVAL_QUERY_CHARS]

    def _load(self, request: AskRequest) -> _Snapshot | None:
        if request.conversation_id is None:
            return None
        self._end_read()
        with self._uow.transaction():
            conversation = self._uow.conversations.get_active(
                request.conversation_id, request.project_id
            )
            if conversation is None:
                raise ConversationNotFoundError
            rows = self._uow.conversations.messages(conversation.id)
            snapshot = _Snapshot(
                project_id=conversation.project_id,
                history=HistoryInput(
                    summary=conversation.summary,
                    summarised_through=conversation.summarised_through,
                    messages=[StoredTurn(r.sequence, r.role, r.content) for r in rows],
                ),
                last_sequence=rows[-1].sequence if rows else 0,
            )
        if snapshot.last_sequence + 2 > self._config.max_conversation_messages:
            raise ConversationFullError
        return snapshot

    @staticmethod
    def _retrieval_info(search: SearchResponse, context: AssembledContext) -> dict:
        return {
            "query_kind": search.processed.kind.value,
            "queries_used": list(search.queries_used),
            "identifiers": list(search.processed.identifiers),
            "hits_retrieved": len(search.hits),
            "evidence_used": len(context.evidence),
            "evidence_omitted": context.evidence_omitted,
            "reranked": search.reranked,
            "timings_ms": dict(search.timings_ms),
            "degraded": list(search.degraded),
        }

    def _finish(
        self,
        request: AskRequest,
        search: SearchResponse,
        snapshot: _Snapshot | None,
        *,
        status: str,
        reason: str | None,
        answer: str,
        citations: list[Citation],
        related: list[Citation],
        retrieval: dict,
        generation: dict,
        degraded: list[str],
        provider: LLMProvider,
    ) -> AskResult:
        conversation_id = self._persist(
            request, search.project_id, snapshot, status, reason, answer, citations,
            provider.model_name,
        )
        if self._maybe_summarise(conversation_id, provider) is False:
            degraded.append("summary_unavailable")
        return AskResult(
            conversation_id=conversation_id,
            project_id=search.project_id,
            status=status,
            reason=reason,
            answer=answer,
            citations=citations,
            related_sources=related,
            retrieval=retrieval,
            generation=generation,
            degraded=degraded,
        )

    def _persist(
        self,
        request: AskRequest,
        project_id: int,
        snapshot: _Snapshot | None,
        status: str,
        reason: str | None,
        answer: str,
        citations: list[Citation],
        model: str,
    ) -> uuid.UUID:
        details = {
            "status": status,
            "reason": reason,
            "model": model,
            "prompt_version": PROMPT_VERSION,
            "citations": [
                {
                    "source_id": c.source_id,
                    "document_id": c.document_id,
                    "document_version": c.document_version,
                    "chunk_id": str(c.chunk_id),
                    "document_name": c.document_name,
                    "page_start": c.page_start,
                    "page_end": c.page_end,
                }
                for c in citations
            ],
        }
        self._end_read()
        with self._uow.transaction():
            repo = self._uow.conversations
            if request.conversation_id is not None:
                conversation = repo.get_active(
                    request.conversation_id, project_id, lock=True
                )
                if conversation is None:
                    raise ConversationNotFoundError
                if (
                    repo.last_sequence(conversation.id) + 2
                    > self._config.max_conversation_messages
                ):
                    raise ConversationFullError
            else:
                conversation = repo.create(project_id)
            repo.append(
                conversation.id,
                [
                    ("user", request.question, None),
                    ("assistant", answer, details),
                ],
            )
            return conversation.id

    def _maybe_summarise(
        self, conversation_id: uuid.UUID, provider: LLMProvider
    ) -> bool | None:
        """Fold older turns into the rolling summary when enough piled up.

        Returns None when nothing was due, True on success and False when
        the model call failed; a failure never fails the answer.
        """

        cfg = self._config
        with self._uow.transaction():
            conversation = self._uow.conversations.get_active(conversation_id, None)
            if conversation is None:
                return None
            rows = self._uow.conversations.messages(conversation_id)
            previous = conversation.summary
            through = conversation.summarised_through
            older = (
                rows[: -cfg.recent_messages] if cfg.recent_messages else list(rows)
            )
            pending = [
                HistoryTurn(r.role, r.content) for r in older if r.sequence > through
            ]
            sequences = [r.sequence for r in older if r.sequence > through]
        if len(pending) < cfg.summary_trigger_messages:
            return None

        take: list[HistoryTurn] = []
        budget = SUMMARY_INPUT_TOKENS
        for turn in pending:
            cost = self._count(strip_citations(turn.content))
            if cost > budget:
                break
            budget -= cost
            take.append(turn)
        if not take:
            return None
        covered = sequences[len(take) - 1]
        try:
            result = provider.generate(
                LLMRequest(
                    system=SUMMARY_SYSTEM_PROMPT,
                    user=build_summary_message(previous, take),
                    max_output_tokens=cfg.summary_max_tokens,
                    temperature=0.0,
                )
            )
        except LLMError:
            logger.warning(
                "Conversation summary skipped (%s).", SUMMARY_PROMPT_VERSION
            )
            return False
        summary = strip_citations(result.text)
        with self._uow.transaction():
            conversation = self._uow.conversations.get_active(
                conversation_id, None, lock=True
            )
            if conversation is not None and conversation.summarised_through == through:
                self._uow.conversations.set_summary(conversation, summary, covered)
        return True
