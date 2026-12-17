"""Hybrid search with in-memory Qdrant, a fake embedder and fake catalog."""

import time
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

import pytest
from qdrant_client import QdrantClient

from backend.app.core.search_config import SearchConfig
from backend.app.services.document_ingestion_service import IngestionGate
from backend.app.services.ingestion.errors import VectorStoreError
from backend.app.services.ingestion.vector_store import (
    QdrantVectorStore,
    SearchFilter,
    VectorPoint,
)
from backend.app.services.retrieval.bm25 import encode_document, encode_query
from backend.app.services.retrieval.errors import (
    RetrievalUnavailableError,
    SearchBusyError,
    SearchTimeoutError,
)
from backend.app.services.retrieval.hybrid_search import (
    HybridSearchService,
    SearchRequest,
)
from backend.app.services.retrieval.identifiers import extract_identifiers
from backend.tests.ingestion_support import DIMENSION, FakeEmbedder

COLLECTION = "search_test"


class Catalog:
    def __init__(self, projects=None, default=1):
        self.projects = projects or {}
        self.default = default
        self.blocked: set[UUID] = set()
        self.fail = False

    def project_names(self):
        return self.projects

    def default_project_id(self):
        return self.default

    def eligible_chunks(self, chunk_ids, project_id, document_ids):
        if self.fail:
            raise RuntimeError("db down")
        return {c for c in chunk_ids if c not in self.blocked}


class FakeReranker:
    model_name = "fake"

    def __init__(self, fail=False):
        self.fail = fail
        self.seen = []

    def score(self, query, passages):
        if self.fail:
            raise RuntimeError("boom")
        self.seen.append((query, list(passages)))
        words = set(query.lower().split())
        return [float(len(words & set(p.lower().split()))) for p in passages]


class Corpus:
    def __init__(self):
        self.client = QdrantClient(":memory:")
        self.embedder = FakeEmbedder()
        self.store = QdrantVectorStore(self.client, COLLECTION, DIMENSION)
        self.store.ensure_collection()
        self.ids: dict[str, UUID] = {}
        self.counter = 0

    def add(
        self,
        key,
        text,
        *,
        project=1,
        doc=1,
        name="guide.pdf",
        version=1,
        dense_text=None,
    ):
        self.counter += 1
        cid = uuid4()
        self.ids[key] = cid
        payload = {
            "project_id": project,
            "document_id": doc,
            "document_name": name,
            "chunk_id": str(cid),
            "document_version": version,
            "content_hash": f"h-{key}",
            "occurrence": 0,
            "chunk_index": self.counter,
            "page_start": 1,
            "page_end": 2,
            "heading": f"H {key}",
            "text": text,
            "identifiers": sorted(set(extract_identifiers(text + " " + name))),
        }
        self.store.upsert(
            [
                VectorPoint(
                    cid,
                    self.embedder.vector_for(dense_text or text),
                    payload,
                    encode_document(f"{name}\n{text}"),
                )
            ]
        )
        return cid


@pytest.fixture
def corpus():
    c = Corpus()
    c.add("timeout", "SQL timeout occurs when the retry policy is missing", doc=1)
    c.add(
        "invoice",
        "Duplicate invoice generation was fixed with an idempotency key",
        doc=2,
    )
    c.add("ticket", "ERSL-1045 describes the nightly export failure", doc=3)
    c.add("other_project", "SQL timeout in another project", project=2, doc=4)
    return c


def make_service(corpus, catalog=None, reranker=None, **kw):
    kw.setdefault("config", SearchConfig(timeout_seconds=5))
    return HybridSearchService(
        embedder=kw.pop("embedder", corpus.embedder),
        index=kw.pop("index", corpus.store),
        catalog=catalog or Catalog(),
        reranker=(lambda: reranker),
        **kw,
    )


def ids(response):
    return [h.chunk_id for h in response.hits]


# -- vector store ----------------------------------------------------------


def test_dense_search_ranks_identical_text_first_and_respects_project(corpus):
    text = "SQL timeout occurs when the retry policy is missing"
    hits = corpus.store.search_dense(
        corpus.embedder.vector_for(text), SearchFilter(1, None), 10
    )
    assert hits[0].id == corpus.ids["timeout"]
    assert corpus.ids["other_project"] not in {h.id for h in hits}


def test_sparse_search_matches_terms_and_filters_documents(corpus):
    hits = corpus.store.search_sparse(
        encode_query("idempotency key"), SearchFilter(1, (2,)), 10
    )
    assert [h.id for h in hits] == [corpus.ids["invoice"]]
    assert corpus.store.search_sparse(
        encode_query("idempotency"), SearchFilter(1, (1,)), 10
    ) == [] or all(
        h.id != corpus.ids["invoice"]
        for h in corpus.store.search_sparse(
            encode_query("idempotency"), SearchFilter(1, (1,)), 10
        )
    )


def test_sparse_search_with_only_stopwords_returns_nothing(corpus):
    assert (
        corpus.store.search_sparse(encode_query("the of"), SearchFilter(1, None), 5)
        == []
    )


def test_exact_lookup_is_exact_not_partial(corpus):
    flt = SearchFilter(1, None)
    assert [h.id for h in corpus.store.find_by_identifiers(["ERSL-1045"], flt, 10)] == [
        corpus.ids["ticket"]
    ]
    assert corpus.store.find_by_identifiers(["ERSL-104"], flt, 10) == []
    assert corpus.store.find_by_identifiers(["ERSL-10456"], flt, 10) == []
    assert (
        corpus.store.find_by_identifiers(["ERSL-1045"], SearchFilter(2, None), 10) == []
    )


def test_legacy_collection_without_sparse_is_dense_only():
    client = QdrantClient(":memory:")
    from qdrant_client import models

    client.create_collection(
        "legacy",
        vectors_config=models.VectorParams(
            size=DIMENSION, distance=models.Distance.COSINE
        ),
    )
    store = QdrantVectorStore(client, "legacy", DIMENSION)
    store.ensure_collection()
    assert store.sparse_enabled is False
    with pytest.raises(VectorStoreError):
        store.search_sparse(encode_query("invoice"), SearchFilter(1, None), 5)


# -- service ---------------------------------------------------------------


def test_hybrid_returns_evidence_with_provenance_and_timings(corpus):
    reranker = FakeReranker()
    response = make_service(corpus, reranker=reranker).search(
        SearchRequest("SQL timeout retry policy", project_id=1)
    )
    top = response.hits[0]
    assert top.chunk_id == corpus.ids["timeout"]
    assert (top.document_id, top.document_version, top.project_id) == (1, 1, 1)
    assert top.document_name == "guide.pdf"
    assert (top.page_start, top.page_end, top.heading) == (1, 2, "H timeout")
    assert top.dense_rank and top.sparse_rank
    assert set(top.retrieval_sources) >= {"dense", "sparse"}
    assert top.fusion_score > 0 and top.fusion_rank >= 1
    assert top.reranker_score is not None and response.reranked
    for stage in ("query_processing", "fusion", "eligibility", "rerank", "total"):
        assert response.timings_ms[stage] >= 0
    assert response.degraded == ()


def test_project_isolation_never_returns_other_project(corpus):
    response = make_service(corpus).search(SearchRequest("SQL timeout", project_id=1))
    assert corpus.ids["other_project"] not in ids(response)
    other = make_service(corpus).search(SearchRequest("SQL timeout", project_id=2))
    assert ids(other) == [corpus.ids["other_project"]]


def test_default_project_used_when_none_given(corpus):
    response = make_service(corpus, Catalog(default=2)).search(
        SearchRequest("SQL timeout")
    )
    assert response.project_id == 2


def test_exact_identifier_match_ranks_first_with_source(corpus):
    response = make_service(corpus, reranker=FakeReranker()).search(
        SearchRequest("Find ticket ERSL-1045", project_id=1)
    )
    top = response.hits[0]
    assert top.chunk_id == corpus.ids["ticket"]
    assert top.exact_rank == 1
    assert "exact" in top.retrieval_sources
    assert top.matched_identifiers == ("ERSL-1045",)
    assert top.identifier_source == "chunk_text"
    assert ids(response).count(top.chunk_id) == 1


def test_ineligible_chunks_are_excluded(corpus):
    catalog = Catalog()
    catalog.blocked.add(corpus.ids["timeout"])
    response = make_service(corpus, catalog).search(
        SearchRequest("SQL timeout retry policy", project_id=1)
    )
    assert corpus.ids["timeout"] not in ids(response)


def test_eligibility_failure_fails_closed(corpus):
    catalog = Catalog()
    catalog.fail = True
    with pytest.raises(RetrievalUnavailableError):
        make_service(corpus, catalog).search(SearchRequest("SQL timeout", project_id=1))


def test_duplicate_text_in_one_document_is_collapsed(corpus):
    first = corpus.add("dup1", "Unique zebra pattern text", doc=9)
    corpus.ids["dup2"] = second = corpus.add("dup2", "Unique zebra pattern text", doc=9)
    # same content_hash for both
    corpus.client.set_payload(
        COLLECTION, {"content_hash": "same"}, points=[first, second]
    )
    response = make_service(corpus).search(SearchRequest("zebra pattern", project_id=1))
    assert len([i for i in ids(response) if i in (first, second)]) == 1


def test_limit_and_document_filter(corpus):
    service = make_service(corpus)
    assert (
        len(
            service.search(
                SearchRequest("SQL invoice ERSL", project_id=1, limit=2)
            ).hits
        )
        <= 2
    )
    scoped = service.search(
        SearchRequest("SQL invoice timeout", project_id=1, document_ids=(2,))
    )
    assert {h.document_id for h in scoped.hits} == {2}


def test_rerank_reorders_and_keeps_fusion_rank_for_diagnostics(corpus):
    service = make_service(corpus, reranker=FakeReranker())
    response = service.search(
        SearchRequest("SQL timeout invoice idempotency", project_id=1)
    )
    scores = [h.reranker_score for h in response.hits]
    assert scores == sorted(scores, reverse=True)
    assert all(h.fusion_rank >= 1 for h in response.hits)


def test_rerank_disabled_keeps_fused_order_and_no_scores(corpus):
    response = make_service(corpus, reranker=FakeReranker()).search(
        SearchRequest("SQL timeout retry policy", project_id=1, rerank=False)
    )
    assert not response.reranked
    assert all(h.reranker_score is None for h in response.hits)
    assert [h.fusion_rank for h in response.hits] == sorted(
        h.fusion_rank for h in response.hits
    )


def test_reranker_failure_degrades_instead_of_failing(corpus):
    response = make_service(corpus, reranker=FakeReranker(fail=True)).search(
        SearchRequest("SQL timeout retry policy", project_id=1)
    )
    assert response.hits and not response.reranked
    assert "rerank_unavailable" in response.degraded


def test_missing_reranker_degrades(corpus):
    response = make_service(corpus, reranker=None).search(
        SearchRequest("SQL timeout", project_id=1)
    )
    assert "rerank_unavailable" in response.degraded


def test_embedding_failure_degrades_to_sparse(corpus):
    corpus.embedder.fail_with = RuntimeError("model gone")
    response = make_service(corpus).search(
        SearchRequest("idempotency key", project_id=1)
    )
    assert "dense_unavailable" in response.degraded
    assert response.hits[0].chunk_id == corpus.ids["invoice"]
    assert response.hits[0].dense_rank is None


class BrokenIndex:
    def __init__(self, inner, dense=False, sparse=False):
        self._inner, self._dense, self._sparse = inner, dense, sparse

    def search_dense(self, *a):
        if self._dense:
            raise VectorStoreError
        return self._inner.search_dense(*a)

    def search_sparse(self, *a):
        if self._sparse:
            raise VectorStoreError
        return self._inner.search_sparse(*a)

    def find_by_identifiers(self, *a):
        return self._inner.find_by_identifiers(*a)


def test_sparse_failure_degrades_to_dense(corpus):
    index = BrokenIndex(corpus.store, sparse=True)
    response = make_service(corpus, index=index).search(
        SearchRequest("SQL timeout retry policy", project_id=1)
    )
    assert "sparse_unavailable" in response.degraded
    assert response.hits and response.hits[0].sparse_rank is None


def test_both_ranked_branches_failing_raises_503_error(corpus):
    index = BrokenIndex(corpus.store, dense=True, sparse=True)
    with pytest.raises(RetrievalUnavailableError):
        make_service(corpus, index=index).search(
            SearchRequest("SQL timeout", project_id=1)
        )


def test_dense_only_and_sparse_only_modes(corpus):
    service = make_service(corpus)
    dense = service.search(
        SearchRequest(
            "SQL timeout retry policy", project_id=1, mode="dense", rerank=False
        )
    )
    sparse = service.search(
        SearchRequest("idempotency key", project_id=1, mode="sparse", rerank=False)
    )
    assert all(h.sparse_rank is None and h.exact_rank is None for h in dense.hits)
    assert all(h.dense_rank is None for h in sparse.hits)
    assert sparse.hits[0].chunk_id == corpus.ids["invoice"]


def test_complex_query_is_decomposed_and_original_kept(corpus):
    response = make_service(corpus).search(
        SearchRequest(
            "Compare previous solutions for SQL timeout and "
            "invoice idempotency problems.",
            project_id=1,
        )
    )
    assert response.processed.kind.value == "complex"
    assert response.queries_used[0] == response.processed.search_text
    assert len(response.queries_used) >= 2
    assert response.query.startswith("Compare")


class SlowIndex(BrokenIndex):
    def search_dense(self, *a):
        time.sleep(0.5)
        return self._inner.search_dense(*a)

    def search_sparse(self, *a):
        time.sleep(0.5)
        return self._inner.search_sparse(*a)


def test_timeout_raises_search_timeout(corpus):
    pool = ThreadPoolExecutor(4)
    try:
        service = make_service(
            corpus,
            index=SlowIndex(corpus.store),
            executor=pool,
            config=SearchConfig(timeout_seconds=0.05),
        )
        with pytest.raises(SearchTimeoutError):
            service.search(SearchRequest("SQL timeout", project_id=1))
    finally:
        pool.shutdown(wait=True, cancel_futures=True)


def test_gate_rejects_excess_concurrency(corpus):
    gate = IngestionGate(1, SearchBusyError)
    service = make_service(corpus, gate=gate)
    with gate.slot(), pytest.raises(SearchBusyError):
        service.search(SearchRequest("SQL timeout", project_id=1))
    assert service.search(SearchRequest("SQL timeout", project_id=1)).hits


def test_threaded_executor_gives_same_results(corpus):
    request = SearchRequest(
        "SQL timeout retry policy ERSL-1045", project_id=1, rerank=False
    )
    inline = make_service(corpus).search(request)
    with ThreadPoolExecutor(4) as pool:
        threaded = make_service(corpus, executor=pool).search(request)
    assert ids(inline) == ids(threaded)


def test_logs_never_contain_query_or_chunk_text(corpus, caplog):
    caplog.set_level("DEBUG")
    make_service(corpus, reranker=FakeReranker(fail=True)).search(
        SearchRequest("idempotency key confidential", project_id=1)
    )
    assert "confidential" not in caplog.text
    assert "idempotency" not in caplog.text
