"""Runs the real evaluation: BGE + cross-encoder + in-memory Qdrant.

    PYTHONPATH=. .venv/Scripts/python.exe -m backend.evaluation.run

Writes ``results/evaluation.json`` and ``results/evaluation.md``. Numbers come
only from this run; nothing is precomputed. The corpus and labels are
synthetic (see ``data/``), so results show relative behaviour of the modes on
this small set and do not predict accuracy on real documents.
"""

import json
import platform
import sys
from datetime import UTC, datetime
from pathlib import Path

from backend.app.core.config import settings
from backend.app.core.ingestion_config import EmbeddingModelConfig
from backend.app.core.search_config import SearchConfig
from backend.app.services.ingestion.embedding import SentenceTransformerEmbedder
from backend.app.services.retrieval.hybrid_search import HybridSearchService
from backend.app.services.retrieval.reranker import CrossEncoderReranker
from backend.evaluation.harness import (
    MODES,
    AllowAllCatalog,
    evaluate_mode,
    index_corpus,
    load_corpus,
    load_queries,
    measure_latency,
)

RESULTS = Path(__file__).parent / "results"
REPEATS = 5
METRICS = ("recall@5", "recall@10", "mrr", "ndcg@10")


def main() -> None:
    corpus = load_corpus()
    queries = load_queries()["queries"]
    model = EmbeddingModelConfig()
    embedder = SentenceTransformerEmbedder(
        model, batch_size=settings.EMBEDDING_BATCH_SIZE
    )
    reranker = CrossEncoderReranker(
        settings.RERANKER_MODEL_NAME, batch_size=settings.RERANKER_BATCH_SIZE
    )
    store = index_corpus(corpus, embedder, model.dimension)
    service = HybridSearchService(
        embedder=embedder,
        index=store,
        catalog=AllowAllCatalog(),
        reranker=lambda: reranker,
        config=SearchConfig(timeout_seconds=120),
    )
    key_by_id = {d["document_id"]: d["key"] for d in corpus["documents"]}
    categories = sorted({q["category"] for q in queries})

    quality: dict[str, dict] = {}
    latency: dict[str, dict] = {}
    for mode in MODES:
        report = evaluate_mode(service, mode, queries, key_by_id)
        quality[mode] = {
            "overall": {m: report.mean(m) for m in METRICS},
            "by_category": {
                c: {m: report.mean(m, c) for m in METRICS} for c in categories
            },
            "degraded_queries": [r.query_id for r in report.per_query if r.degraded],
            "per_query": {r.query_id: r.metrics for r in report.per_query},
        }
        latency[mode] = measure_latency(service, mode, queries, repeats=REPEATS)
        print(f"done: {mode}", flush=True)

    output = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "synthetic": True,
        "documents": len(corpus["documents"]),
        "queries": len(queries),
        "queries_by_category": {
            c: sum(q["category"] == c for q in queries) for c in categories
        },
        "latency_repeats": REPEATS,
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "embedding_model": model.model_name,
            "reranker_model": settings.RERANKER_MODEL_NAME,
            "qdrant_mode": "in-memory local (exact search, HNSW not exercised)",
            "device": "cpu",
        },
        "quality": quality,
        "latency_ms": latency,
    }
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "evaluation.json").write_text(
        json.dumps(output, indent=2), encoding="utf-8"
    )
    (RESULTS / "evaluation.md").write_text(render(output), encoding="utf-8")
    print(render(output))


def render(output: dict) -> str:
    lines = [
        "# Retrieval evaluation (synthetic data)",
        "",
        f"Generated {output['generated_at']}. {output['documents']} synthetic "
        f"documents, {output['queries']} labelled queries "
        f"({output['queries_by_category']}).",
        "",
        "Limitations: synthetic corpus and hand-assigned document-level labels; "
        "Qdrant local mode is exact search so HNSW is not exercised; one CPU "
        "machine; small sample, so differences of a few points are noise.",
        "",
        "## Quality (mean over queries)",
        "",
        "| Mode | Recall@5 | Recall@10 | MRR | nDCG@10 |",
        "|---|---|---|---|---|",
    ]
    for mode, data in output["quality"].items():
        o = data["overall"]
        lines.append(
            f"| {mode} | {o['recall@5']:.3f} | {o['recall@10']:.3f} | "
            f"{o['mrr']:.3f} | {o['ndcg@10']:.3f} |"
        )
    for category in output["queries_by_category"]:
        lines += [
            "",
            f"### Category: {category}",
            "",
            "| Mode | Recall@5 | Recall@10 | MRR | nDCG@10 |",
            "|---|---|---|---|---|",
        ]
        for mode, data in output["quality"].items():
            o = data["by_category"][category]
            lines.append(
                f"| {mode} | {o['recall@5']:.3f} | {o['recall@10']:.3f} | "
                f"{o['mrr']:.3f} | {o['ndcg@10']:.3f} |"
            )
    lines += [
        "",
        f"## Latency (ms, {output['latency_repeats']} repeats after warm-up)",
        "",
        "| Mode | Stage | p50 | p95 | p99 | n |",
        "|---|---|---|---|---|---|",
    ]
    for mode, stages in output["latency_ms"].items():
        for stage, v in stages.items():
            lines.append(
                f"| {mode} | {stage} | {v['p50']:.1f} | {v['p95']:.1f} | "
                f"{v['p99']:.1f} | {v['samples']} |"
            )
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
