"""How ``ASK_MIN_RERANK_SCORE`` behaves on the synthetic retrieval corpus.

    PYTHONPATH=. python -m backend.evaluation.threshold_analysis

Runs the real BGE and cross-encoder models over the 30 labelled retrieval
queries plus a few hand-written out-of-domain queries (no relevant document
exists), collects the cross-encoder score of every candidate and reports, per
threshold, what would be kept. Synthetic corpus, 30 documents: this shows
the score ranges on this data. It does not calibrate a production threshold.
"""

import json
import statistics
from pathlib import Path

from backend.app.core.config import settings
from backend.app.core.ingestion_config import EmbeddingModelConfig
from backend.app.core.search_config import SearchConfig
from backend.app.services.ingestion.embedding import SentenceTransformerEmbedder
from backend.app.services.retrieval.hybrid_search import (
    HybridSearchService,
    SearchRequest,
)
from backend.app.services.retrieval.reranker import CrossEncoderReranker
from backend.evaluation.harness import (
    PROJECT_ID,
    AllowAllCatalog,
    index_corpus,
    load_corpus,
    load_queries,
)

THRESHOLDS = (-10.0, -8.0, -6.0, -4.0, -2.0, 0.0, 2.0)
OUT_OF_DOMAIN = [
    "How do we handle GraphQL subscriptions?",
    "What is our Kubernetes autoscaling policy?",
    "Summarise the quarterly sales forecast",
    "Which vendor supplies our office coffee machines?",
    "How is the mobile app signed for the App Store?",
    "What is the holiday policy for contractors?",
]
RESULTS = Path(__file__).parent / "results" / "rerank_threshold.json"


def main() -> None:
    corpus = load_corpus()
    queries = load_queries()["queries"]
    model = EmbeddingModelConfig()
    embedder = SentenceTransformerEmbedder(
        model, batch_size=settings.EMBEDDING_BATCH_SIZE
    )
    reranker = CrossEncoderReranker(settings.RERANKER_MODEL_NAME)
    store = index_corpus(corpus, embedder, model.dimension)
    service = HybridSearchService(
        embedder=embedder,
        index=store,
        catalog=AllowAllCatalog(),
        reranker=lambda: reranker,
        config=SearchConfig(timeout_seconds=120),
    )
    key_by_id = {d["document_id"]: d["key"] for d in corpus["documents"]}

    def scored(text: str) -> list[tuple[str, float]]:
        response = service.search(
            SearchRequest(text, project_id=PROJECT_ID, limit=30, rerank=True)
        )
        return [(key_by_id[h.document_id], h.reranker_score) for h in response.hits]

    relevant_scores: list[float] = []
    irrelevant_scores: list[float] = []
    per_query = []
    for item in queries:
        rows = scored(item["query"])
        wanted = set(item["relevant_keys"])
        per_query.append((wanted, rows))
        for key, score in rows:
            (relevant_scores if key in wanted else irrelevant_scores).append(score)
    ood = [scored(q) for q in OUT_OF_DOMAIN]
    ood_top = [rows[0][1] for rows in ood if rows]

    def quantiles(values):
        ordered = sorted(values)
        def pick(f):
            return ordered[min(len(ordered) - 1, int(f * (len(ordered) - 1)))]

        return {
            "min": ordered[0],
            "p10": pick(0.1),
            "median": pick(0.5),
            "p90": pick(0.9),
            "max": ordered[-1],
        }

    table = []
    for threshold in THRESHOLDS:
        kept_relevant = lost_relevant = 0
        queries_without_relevant = 0
        irrelevant_admitted = []
        for wanted, rows in per_query:
            kept = [(k, s) for k, s in rows if s >= threshold][:8]
            hit_keys = {k for k, _ in kept}
            kept_relevant += len(hit_keys & wanted)
            lost_relevant += len(wanted - hit_keys)
            if not hit_keys & wanted:
                queries_without_relevant += 1
            irrelevant_admitted.append(len([k for k, _ in kept if k not in wanted]))
        table.append(
            {
                "threshold": threshold,
                "relevant_docs_kept": kept_relevant,
                "relevant_docs_lost": lost_relevant,
                "queries_with_no_relevant_evidence": queries_without_relevant,
                "mean_irrelevant_chunks_admitted_per_query": round(
                    statistics.fmean(irrelevant_admitted), 2
                ),
                "out_of_domain_queries_with_any_evidence": sum(
                    1 for rows in ood if any(s >= threshold for _, s in rows)
                ),
            }
        )
    output = {
        "synthetic": True,
        "note": (
            "30 synthetic documents; 30 labelled queries; 6 hand-written "
            "out-of-domain queries. Not a calibration for real documents."
        ),
        "labelled_queries": len(queries),
        "out_of_domain_queries": len(OUT_OF_DOMAIN),
        "score_distribution_relevant_candidates": quantiles(relevant_scores),
        "score_distribution_irrelevant_candidates": quantiles(irrelevant_scores),
        "out_of_domain_top1_scores": sorted(round(s, 2) for s in ood_top),
        "by_threshold": table,
    }
    RESULTS.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
