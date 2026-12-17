"""Evaluation metrics and a harness smoke test with fakes (no real models)."""

import math

import pytest

from backend.app.core.search_config import SearchConfig
from backend.app.services.retrieval.hybrid_search import HybridSearchService
from backend.evaluation.harness import (
    MODES,
    AllowAllCatalog,
    evaluate_mode,
    index_corpus,
    load_corpus,
    load_queries,
    measure_latency,
)
from backend.evaluation.metrics import (
    dedupe,
    ndcg_at_k,
    percentile,
    recall_at_k,
    reciprocal_rank,
)
from backend.tests.ingestion_support import DIMENSION, FakeEmbedder


def test_recall_at_k():
    assert recall_at_k(["a", "b", "c"], {"a", "c"}, 2) == 0.5
    assert recall_at_k(["a", "b", "c"], {"a", "c"}, 3) == 1.0
    assert recall_at_k([], {"a"}, 5) == 0.0


def test_recall_requires_relevant_items():
    with pytest.raises(ValueError):
        recall_at_k(["a"], set(), 5)


def test_reciprocal_rank():
    assert reciprocal_rank(["x", "a"], {"a"}) == 0.5
    assert reciprocal_rank(["x"], {"a"}) == 0.0


def test_ndcg_perfect_and_partial():
    assert ndcg_at_k(["a", "b"], {"a", "b"}, 10) == pytest.approx(1.0)
    expected = (1 / math.log2(3)) / (1 / math.log2(2))
    assert ndcg_at_k(["x", "a"], {"a"}, 10) == pytest.approx(expected)
    assert ndcg_at_k(["x"], {"a"}, 10) == 0.0


def test_duplicates_count_once():
    assert dedupe(["a", "a", "b"]) == ["a", "b"]
    assert reciprocal_rank(["x", "x", "a"], {"a"}) == 0.5


def test_percentile_interpolates():
    values = [10.0, 20.0, 30.0, 40.0]
    assert percentile(values, 0.0) == 10.0
    assert percentile(values, 0.5) == 25.0
    assert percentile(values, 1.0) == 40.0
    with pytest.raises(ValueError):
        percentile([], 0.5)


def test_labels_reference_existing_documents_and_are_marked_synthetic():
    corpus, queries = load_corpus(), load_queries()
    assert corpus["synthetic"] and queries["synthetic"]
    keys = {d["key"] for d in corpus["documents"]}
    for item in queries["queries"]:
        assert item["relevant_keys"]
        assert set(item["relevant_keys"]) <= keys


def test_harness_runs_all_modes_with_fakes():
    corpus, queries = load_corpus(), load_queries()["queries"][:6]
    embedder = FakeEmbedder()
    store = index_corpus(corpus, embedder, DIMENSION)
    service = HybridSearchService(
        embedder=embedder,
        index=store,
        catalog=AllowAllCatalog(),
        config=SearchConfig(timeout_seconds=30),
    )
    key_by_id = {d["document_id"]: d["key"] for d in corpus["documents"]}
    for mode in ("dense_only", "bm25_only", "hybrid_rrf"):
        report = evaluate_mode(service, mode, queries, key_by_id)
        assert len(report.per_query) == len(queries)
        assert 0.0 <= report.mean("mrr") <= 1.0
    assert set(MODES) == {
        "dense_only",
        "bm25_only",
        "hybrid_rrf",
        "hybrid_rrf_rerank",
    }
    latency = measure_latency(service, "hybrid_rrf", queries, repeats=2, warmup=0)
    assert latency["total"]["samples"] == 2 * len(queries)
    assert latency["total"]["p50"] <= latency["total"]["p99"]


def test_identifier_query_finds_document_via_exact_lookup():
    corpus = load_corpus()
    embedder = FakeEmbedder()
    store = index_corpus(corpus, embedder, DIMENSION)
    service = HybridSearchService(
        embedder=embedder, index=store, catalog=AllowAllCatalog()
    )
    key_by_id = {d["document_id"]: d["key"] for d in corpus["documents"]}
    report = evaluate_mode(
        service,
        "hybrid_rrf",
        [
            {
                "id": "t",
                "category": "id",
                "query": "Find ticket DEMO-118",
                "relevant_keys": ["DEMO-118"],
            }
        ],
        key_by_id,
    )
    assert report.per_query[0].ranking[0] == "DEMO-118"
