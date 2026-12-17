"""Hybrid retrieval: dense + BM25 + exact identifiers, fused with RRF.

    query -> process -> [exact | sparse] and [embed -> dense] in parallel
          -> RRF -> dedupe -> eligibility (PostgreSQL) -> cross-encoder
          -> top-K with provenance

Every stage is timed. A branch that fails is reported in ``degraded`` and the
search continues with the rest; if no ranked branch (dense or BM25) works the
search fails instead of returning something that looks complete.
"""

import logging
import time
from collections.abc import Callable, Iterator
from concurrent.futures import Executor, Future
from concurrent.futures import TimeoutError as FutureTimeout
from contextlib import AbstractContextManager, contextmanager, nullcontext
from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import UUID

from backend.app.core.search_config import SearchConfig
from backend.app.services.exceptions import DefaultProjectNotFoundError
from backend.app.services.ingestion.embedding import Embedder
from backend.app.services.ingestion.vector_store import (
    ChunkHit,
    SearchFilter,
    SearchIndex,
)
from backend.app.services.retrieval.bm25 import encode_query
from backend.app.services.retrieval.catalog import SearchCatalog
from backend.app.services.retrieval.errors import (
    RetrievalUnavailableError,
    SearchTimeoutError,
)
from backend.app.services.retrieval.fusion import (
    FusedCandidate,
    reciprocal_rank_fusion,
)
from backend.app.services.retrieval.identifiers import extract_identifiers
from backend.app.services.retrieval.query_processing import (
    ProcessedQuery,
    QueryProcessor,
)
from backend.app.services.retrieval.reranker import Reranker

logger = logging.getLogger(__name__)

Mode = Literal["hybrid", "dense", "sparse"]


class InlineExecutor(Executor):
    """Runs tasks immediately in the caller's thread (tests, simple use)."""

    def submit(self, fn: Callable[..., Any], /, *args: Any, **kwargs: Any):
        future: Future = Future()
        try:
            future.set_result(fn(*args, **kwargs))
        except BaseException as error:  # noqa: BLE001 - delivered via future
            future.set_exception(error)
        return future


@dataclass(frozen=True)
class SearchRequest:
    """One search. ``mode`` selects the ranked branches (evaluation uses
    ``dense`` and ``sparse``); the API always searches in ``hybrid`` mode."""

    query: str
    project_id: int | None = None
    document_ids: tuple[int, ...] | None = None
    limit: int | None = None
    rerank: bool = True
    mode: Mode = "hybrid"


@dataclass(frozen=True)
class SearchHit:
    chunk_id: UUID
    document_id: int
    document_version: int
    project_id: int
    document_name: str
    page_start: int
    page_end: int
    heading: str | None
    text: str
    dense_rank: int | None
    sparse_rank: int | None
    exact_rank: int | None
    fusion_score: float
    fusion_rank: int
    reranker_score: float | None
    retrieval_sources: tuple[str, ...]
    matched_identifiers: tuple[str, ...]
    identifier_source: str | None


@dataclass(frozen=True)
class SearchResponse:
    query: str
    processed: ProcessedQuery
    project_id: int
    queries_used: tuple[str, ...]
    hits: tuple[SearchHit, ...]
    timings_ms: dict[str, float]
    degraded: tuple[str, ...]
    reranked: bool


@dataclass
class _Branch:
    name: str  # "dense", "sparse" or "exact"
    ranking: str  # Name of the ranking it feeds, e.g. "dense#1".
    future: Future


@dataclass
class _Run:
    """Mutable state of one search."""

    started: float
    deadline: float
    timings: dict[str, float] = field(default_factory=dict)
    degraded: list[str] = field(default_factory=list)

    def remaining(self, now: float) -> float:
        return self.deadline - now


class HybridSearchService:
    def __init__(
        self,
        *,
        embedder: Embedder,
        index: SearchIndex,
        catalog: SearchCatalog,
        reranker: Callable[[], Reranker | None] | None = None,
        executor: Executor | None = None,
        gate: Any = None,
        config: SearchConfig | None = None,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        self._embedder = embedder
        self._index = index
        self._catalog = catalog
        self._reranker = reranker or (lambda: None)
        self._executor = executor or InlineExecutor()
        self._gate = gate
        self._config = config or SearchConfig()
        self._clock = clock

    # -- public API ---------------------------------------------------

    def search(self, request: SearchRequest) -> SearchResponse:
        slot: AbstractContextManager = (
            self._gate.slot() if self._gate is not None else nullcontext()
        )
        with slot:
            return self._search(request)

    def _search(self, request: SearchRequest) -> SearchResponse:
        config = self._config
        run = _Run(
            started=self._clock(),
            deadline=self._clock() + config.timeout_seconds,
        )

        with self._stage(run, "query_processing"):
            processed = QueryProcessor(self._catalog.project_names).process(
                request.query
            )
            project_id = self._resolve_project(request, processed)
        queries = processed.retrieval_queries
        flt = SearchFilter(project_id, request.document_ids)

        rankings, payloads = self._retrieve(run, request, processed, queries, flt)

        with self._stage(run, "fusion"):
            fused = reciprocal_rank_fusion(
                rankings,
                k=config.rrf_k,
                weights={"exact": config.exact_weight},
            )
            pool = self._deduplicate(
                fused, payloads, limit=config.rerank_candidates * 2
            )

        with self._stage(run, "eligibility"):
            candidates = self._eligible(
                pool, project_id, request.document_ids, config.rerank_candidates
            )

        scores, reranked = self._rerank(run, request, processed, candidates, payloads)

        hits = self._build_hits(
            candidates, payloads, scores, processed, request, config
        )
        run.timings["total"] = self._ms(run.started)
        self._log(processed, hits, run)
        return SearchResponse(
            query=request.query,
            processed=processed,
            project_id=project_id,
            queries_used=queries,
            hits=tuple(hits),
            timings_ms={k: round(v, 3) for k, v in run.timings.items()},
            degraded=tuple(run.degraded),
            reranked=reranked,
        )

    # -- stages -------------------------------------------------------

    def _resolve_project(
        self, request: SearchRequest, processed: ProcessedQuery
    ) -> int:
        if request.project_id is not None:
            return request.project_id
        if processed.project_id is not None:
            return processed.project_id
        default = self._catalog.default_project_id()
        if default is None:
            raise DefaultProjectNotFoundError
        return default

    def _retrieve(
        self,
        run: _Run,
        request: SearchRequest,
        processed: ProcessedQuery,
        queries: tuple[str, ...],
        flt: SearchFilter,
    ) -> tuple[dict[str, list[UUID]], dict[UUID, ChunkHit]]:
        config = self._config
        use_dense = request.mode in ("hybrid", "dense")
        use_sparse = request.mode in ("hybrid", "sparse")
        use_exact = request.mode == "hybrid" and bool(processed.identifiers)

        branches: list[_Branch] = []
        # BM25 and exact lookup need no embedding, so they start first and run
        # while the query is embedded.
        if use_sparse:
            for index, text in enumerate(queries):
                branches.append(
                    _Branch(
                        "sparse",
                        _ranking_name("sparse", index),
                        self._executor.submit(
                            self._timed,
                            self._index.search_sparse,
                            encode_query(text),
                            flt,
                            config.sparse_limit,
                        ),
                    )
                )
        if use_exact:
            branches.append(
                _Branch(
                    "exact",
                    "exact",
                    self._executor.submit(
                        self._timed,
                        self._index.find_by_identifiers,
                        list(processed.identifiers),
                        flt,
                        config.exact_limit,
                    ),
                )
            )

        embedded_ok = False
        if use_dense:
            try:
                with self._stage(run, "query_embedding"):
                    vectors = self._embedder.embed_queries(list(queries))
                embedded_ok = True
            except Exception as error:
                logger.warning("Query embedding failed (%s).", type(error).__name__)
                run.degraded.append("dense_unavailable")
            if embedded_ok:
                for index, vector in enumerate(vectors):
                    branches.append(
                        _Branch(
                            "dense",
                            _ranking_name("dense", index),
                            self._executor.submit(
                                self._timed,
                                self._index.search_dense,
                                vector,
                                flt,
                                config.dense_limit,
                            ),
                        )
                    )

        rankings: dict[str, list[UUID]] = {}
        payloads: dict[UUID, ChunkHit] = {}
        succeeded: set[str] = set()
        durations: dict[str, float] = {}
        for branch in branches:
            try:
                remaining = run.remaining(self._clock())
                hits, duration = branch.future.result(timeout=max(remaining, 0.001))
            except FutureTimeout:
                branch.future.cancel()
                self._mark(run, branch.name, "timeout")
                continue
            except Exception as error:
                logger.warning(
                    "Retrieval branch %s failed (%s).",
                    branch.name,
                    type(error).__name__,
                )
                self._mark(run, branch.name, "unavailable")
                continue
            succeeded.add(branch.name)
            durations[branch.name] = max(durations.get(branch.name, 0.0), duration)
            rankings[branch.ranking] = [hit.id for hit in hits]
            for hit in hits:
                payloads.setdefault(hit.id, hit)
        run.timings.update(durations)

        ranked_requested = use_dense or use_sparse
        if ranked_requested and not ({"dense", "sparse"} & succeeded):
            if any(m.endswith("_timeout") for m in run.degraded):
                raise SearchTimeoutError
            raise RetrievalUnavailableError
        return rankings, payloads

    @staticmethod
    def _mark(run: _Run, branch: str, reason: str) -> None:
        label = f"{branch}_{reason}"
        if label not in run.degraded:
            run.degraded.append(label)

    def _timed(self, function: Callable[..., Any], *args: Any):
        started = self._clock()
        result = function(*args)
        return result, (self._clock() - started) * 1000

    @staticmethod
    def _deduplicate(
        fused: list[FusedCandidate],
        payloads: dict[UUID, ChunkHit],
        *,
        limit: int,
    ) -> list[FusedCandidate]:
        """Drop repeats of the same text within one document."""

        seen: set[tuple[Any, Any]] = set()
        unique: list[FusedCandidate] = []
        for candidate in fused:
            payload = payloads[candidate.chunk_id].payload
            key = (payload.get("document_id"), payload.get("content_hash"))
            if key in seen:
                continue
            seen.add(key)
            unique.append(candidate)
            if len(unique) >= limit:
                break
        return unique

    def _eligible(
        self,
        pool: list[FusedCandidate],
        project_id: int,
        document_ids: tuple[int, ...] | None,
        limit: int,
    ) -> list[FusedCandidate]:
        """Keep chunks PostgreSQL confirms as completed and in scope.

        Qdrant can hold points of a version still being written, so its
        payload alone never decides what is shown. If PostgreSQL cannot
        confirm, the search fails rather than showing unchecked chunks.
        """

        if not pool:
            return []
        try:
            allowed = self._catalog.eligible_chunks(
                [c.chunk_id for c in pool], project_id, document_ids
            )
        except Exception as error:
            logger.error("Eligibility check failed (%s).", type(error).__name__)
            raise RetrievalUnavailableError from None
        return [c for c in pool if c.chunk_id in allowed][:limit]

    def _rerank(
        self,
        run: _Run,
        request: SearchRequest,
        processed: ProcessedQuery,
        candidates: list[FusedCandidate],
        payloads: dict[UUID, ChunkHit],
    ) -> tuple[dict[UUID, float], bool]:
        if not request.rerank or not candidates:
            return {}, False
        if run.remaining(self._clock()) <= 0:
            run.degraded.append("rerank_timeout")
            return {}, False
        try:
            reranker = self._reranker()
            if reranker is None:
                raise RuntimeError("no reranker")
            with self._stage(run, "rerank"):
                values = reranker.score(
                    processed.normalised,
                    [payloads[c.chunk_id].payload["text"] for c in candidates],
                )
        except Exception as error:
            logger.warning("Reranking skipped (%s).", type(error).__name__)
            run.degraded.append("rerank_unavailable")
            return {}, False
        return (
            {c.chunk_id: v for c, v in zip(candidates, values, strict=True)},
            True,
        )

    def _build_hits(
        self,
        candidates: list[FusedCandidate],
        payloads: dict[UUID, ChunkHit],
        scores: dict[UUID, float],
        processed: ProcessedQuery,
        request: SearchRequest,
        config: SearchConfig,
    ) -> list[SearchHit]:
        limit = min(request.limit or config.default_limit, config.max_limit)
        order = {c.chunk_id: position for position, c in enumerate(candidates, 1)}

        def exact_first(candidate: FusedCandidate) -> int:
            return 0 if candidate.best_rank("exact") is not None else 1

        # A chunk that matched a requested ticket id stays above semantic
        # matches: the user asked for that ticket. Within each group the
        # reranker decides, falling back to the fused order.
        ranked = sorted(
            candidates,
            key=lambda c: (
                exact_first(c),
                -scores.get(c.chunk_id, 0.0) if scores else 0.0,
                order[c.chunk_id],
            ),
        )
        hits: list[SearchHit] = []
        for candidate in ranked[:limit]:
            payload = payloads[candidate.chunk_id].payload
            name = payload.get("document_name", "")
            text = payload["text"]
            matched = tuple(
                identifier
                for identifier in processed.identifiers
                if identifier in payload.get("identifiers", [])
            )
            in_name = set(extract_identifiers(name))
            in_text = set(extract_identifiers(text))
            source = None
            if matched:
                names = any(i in in_name for i in matched)
                texts = any(i in in_text for i in matched)
                source = (
                    "document_name_and_text"
                    if names and texts
                    else "document_name"
                    if names
                    else "chunk_text"
                )
            hits.append(
                SearchHit(
                    chunk_id=candidate.chunk_id,
                    document_id=payload["document_id"],
                    document_version=payload["document_version"],
                    project_id=payload["project_id"],
                    document_name=name,
                    page_start=payload["page_start"],
                    page_end=payload["page_end"],
                    heading=payload.get("heading"),
                    text=text,
                    dense_rank=candidate.best_rank("dense"),
                    sparse_rank=candidate.best_rank("sparse"),
                    exact_rank=candidate.best_rank("exact"),
                    fusion_score=round(candidate.score, 6),
                    fusion_rank=order[candidate.chunk_id],
                    reranker_score=scores.get(candidate.chunk_id),
                    retrieval_sources=tuple(
                        source_name
                        for source_name in ("dense", "sparse", "exact")
                        if candidate.best_rank(source_name) is not None
                    ),
                    matched_identifiers=matched,
                    identifier_source=source,
                )
            )
        return hits

    # -- instrumentation ----------------------------------------------

    def _ms(self, since: float) -> float:
        return (self._clock() - since) * 1000

    @contextmanager
    def _stage(self, run: _Run, name: str) -> Iterator[None]:
        started = self._clock()
        try:
            yield
        finally:
            run.timings[name] = run.timings.get(name, 0.0) + self._ms(started)

    @staticmethod
    def _log(processed: ProcessedQuery, hits: list[SearchHit], run: _Run) -> None:
        # Query and chunk text are deliberately not logged.
        logger.info(
            "search kind=%s hits=%d degraded=%s timings_ms=%s",
            processed.kind.value,
            len(hits),
            ",".join(run.degraded) or "none",
            {k: round(v, 1) for k, v in run.timings.items()},
        )


def _ranking_name(branch: str, index: int) -> str:
    return branch if index == 0 else f"{branch}#{index}"
