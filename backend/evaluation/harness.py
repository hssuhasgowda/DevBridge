"""Runs the retrieval modes over the synthetic corpus and scores them.

The corpus is indexed into in-memory Qdrant with the real embedding model, so
dense, BM25, fusion and reranking behave as in production. PostgreSQL is not
involved: a catalog that accepts every chunk replaces the eligibility check.
Qdrant local mode is exact brute force, so HNSW is NOT exercised here.
"""

import json
import statistics
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from qdrant_client import QdrantClient

from backend.app.services.ingestion.vector_store import (
    QdrantVectorStore,
    VectorPoint,
)
from backend.app.services.retrieval.bm25 import encode_document
from backend.app.services.retrieval.hybrid_search import (
    HybridSearchService,
    SearchRequest,
)
from backend.app.services.retrieval.identifiers import extract_identifiers
from backend.evaluation.metrics import (
    ndcg_at_k,
    percentile,
    recall_at_k,
    reciprocal_rank,
)

DATA_DIR = Path(__file__).parent / "data"
PROJECT_ID = 1
COLLECTION = "evaluation"

# mode label -> (SearchRequest mode, rerank)
MODES: dict[str, tuple[str, bool]] = {
    "dense_only": ("dense", False),
    "bm25_only": ("sparse", False),
    "hybrid_rrf": ("hybrid", False),
    "hybrid_rrf_rerank": ("hybrid", True),
}


class AllowAllCatalog:
    def project_names(self):
        return {}

    def default_project_id(self):
        return PROJECT_ID

    def eligible_chunks(self, chunk_ids, project_id, document_ids):
        return set(chunk_ids)


def load_corpus(path: Path = DATA_DIR / "corpus.json") -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def load_queries(path: Path = DATA_DIR / "queries.json") -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def index_corpus(corpus: dict, embedder, dimension: int) -> QdrantVectorStore:
    client = QdrantClient(":memory:")
    store = QdrantVectorStore(client, COLLECTION, dimension)
    store.ensure_collection()
    documents = corpus["documents"]
    vectors = embedder.embed_documents([d["text"] for d in documents])
    points = []
    for document, vector in zip(documents, vectors, strict=True):
        chunk_id = uuid5(NAMESPACE_URL, f"evaluation:{document['key']}")
        text = document["text"]
        payload = {
            "project_id": PROJECT_ID,
            "document_id": document["document_id"],
            "document_name": document["name"],
            "chunk_id": str(chunk_id),
            "document_version": 1,
            "content_hash": document["key"],
            "occurrence": 0,
            "chunk_index": 0,
            "page_start": 1,
            "page_end": 1,
            "heading": document["title"],
            "text": text,
            "identifiers": sorted(
                set(extract_identifiers(text + " " + document["name"]))
            ),
        }
        points.append(
            VectorPoint(
                chunk_id,
                vector,
                payload,
                encode_document(f"{document['name']}\n{text}"),
            )
        )
    store.upsert(points)
    return store


@dataclass
class QueryResult:
    query_id: str
    category: str
    ranking: list[str]
    metrics: dict[str, float]
    timings_ms: dict[str, float]
    degraded: tuple[str, ...]


@dataclass
class ModeReport:
    mode: str
    per_query: list[QueryResult] = field(default_factory=list)

    def mean(self, metric: str, category: str | None = None) -> float:
        values = [
            r.metrics[metric] for r in self.per_query if category in (None, r.category)
        ]
        return statistics.fmean(values) if values else float("nan")


def evaluate_mode(
    service: HybridSearchService,
    mode: str,
    queries: Sequence[dict],
    key_by_document_id: dict[int, str],
    *,
    limit: int = 10,
) -> ModeReport:
    search_mode, rerank = MODES[mode]
    report = ModeReport(mode)
    for item in queries:
        response = service.search(
            SearchRequest(
                item["query"],
                project_id=PROJECT_ID,
                limit=limit,
                rerank=rerank,
                mode=search_mode,
            )
        )
        ranking = [key_by_document_id[h.document_id] for h in response.hits]
        relevant = item["relevant_keys"]
        report.per_query.append(
            QueryResult(
                item["id"],
                item["category"],
                ranking,
                {
                    "recall@5": recall_at_k(ranking, relevant, 5),
                    "recall@10": recall_at_k(ranking, relevant, 10),
                    "mrr": reciprocal_rank(ranking, relevant),
                    "ndcg@10": ndcg_at_k(ranking, relevant, 10),
                },
                dict(response.timings_ms),
                response.degraded,
            )
        )
    return report


def measure_latency(
    service: HybridSearchService,
    mode: str,
    queries: Sequence[dict],
    *,
    repeats: int,
    warmup: int = 1,
    clock: Callable[[], float] | None = None,
) -> dict[str, dict[str, float]]:
    """p50/p95/p99 of each stage over ``repeats`` passes through the queries."""

    search_mode, rerank = MODES[mode]
    samples: dict[str, list[float]] = {}
    for round_number in range(warmup + repeats):
        for item in queries:
            response = service.search(
                SearchRequest(
                    item["query"],
                    project_id=PROJECT_ID,
                    limit=10,
                    rerank=rerank,
                    mode=search_mode,
                )
            )
            if round_number < warmup:
                continue
            for stage, value in response.timings_ms.items():
                samples.setdefault(stage, []).append(value)
    return {
        stage: {
            "p50": percentile(values, 0.50),
            "p95": percentile(values, 0.95),
            "p99": percentile(values, 0.99),
            "samples": len(values),
        }
        for stage, values in samples.items()
    }
