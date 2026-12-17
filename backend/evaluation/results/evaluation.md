# Retrieval evaluation (synthetic data)

Generated 2026-12-17T08:17:27+00:00. 30 synthetic documents, 30 labelled queries ({'complex': 4, 'id': 4, 'lex': 8, 'sem': 14}).

Limitations: synthetic corpus and hand-assigned document-level labels; Qdrant local mode is exact search so HNSW is not exercised; one CPU machine; small sample, so differences of a few points are noise.

## Quality (mean over queries)

| Mode | Recall@5 | Recall@10 | MRR | nDCG@10 |
|---|---|---|---|---|
| dense_only | 0.908 | 0.975 | 0.931 | 0.908 |
| bm25_only | 0.864 | 0.889 | 0.844 | 0.831 |
| hybrid_rrf | 0.908 | 0.983 | 0.917 | 0.913 |
| hybrid_rrf_rerank | 0.925 | 0.958 | 0.953 | 0.912 |

### Category: complex

| Mode | Recall@5 | Recall@10 | MRR | nDCG@10 |
|---|---|---|---|---|
| dense_only | 0.812 | 0.938 | 1.000 | 0.913 |
| bm25_only | 0.688 | 0.875 | 0.875 | 0.792 |
| hybrid_rrf | 0.812 | 1.000 | 0.875 | 0.885 |
| hybrid_rrf_rerank | 0.812 | 0.812 | 1.000 | 0.819 |

### Category: id

| Mode | Recall@5 | Recall@10 | MRR | nDCG@10 |
|---|---|---|---|---|
| dense_only | 0.750 | 1.000 | 0.667 | 0.747 |
| bm25_only | 1.000 | 1.000 | 1.000 | 1.000 |
| hybrid_rrf | 1.000 | 1.000 | 1.000 | 1.000 |
| hybrid_rrf_rerank | 1.000 | 1.000 | 1.000 | 1.000 |

### Category: lex

| Mode | Recall@5 | Recall@10 | MRR | nDCG@10 |
|---|---|---|---|---|
| dense_only | 0.938 | 0.938 | 1.000 | 0.952 |
| bm25_only | 1.000 | 1.000 | 1.000 | 0.985 |
| hybrid_rrf | 0.938 | 1.000 | 1.000 | 0.979 |
| hybrid_rrf_rerank | 0.938 | 0.938 | 1.000 | 0.952 |

### Category: sem

| Mode | Recall@5 | Recall@10 | MRR | nDCG@10 |
|---|---|---|---|---|
| dense_only | 0.964 | 1.000 | 0.946 | 0.927 |
| bm25_only | 0.798 | 0.798 | 0.702 | 0.707 |
| hybrid_rrf | 0.893 | 0.964 | 0.857 | 0.858 |
| hybrid_rrf_rerank | 0.929 | 1.000 | 0.899 | 0.891 |

## Latency (ms, 5 repeats after warm-up)

| Mode | Stage | p50 | p95 | p99 | n |
|---|---|---|---|---|---|
| dense_only | query_processing | 0.0 | 0.1 | 0.1 | 150 |
| dense_only | query_embedding | 29.7 | 68.5 | 85.1 | 150 |
| dense_only | dense | 2.2 | 3.1 | 3.6 | 150 |
| dense_only | fusion | 0.2 | 0.3 | 0.4 | 150 |
| dense_only | eligibility | 0.0 | 0.0 | 0.0 | 150 |
| dense_only | total | 32.7 | 76.2 | 95.0 | 150 |
| bm25_only | query_processing | 0.0 | 0.1 | 0.1 | 150 |
| bm25_only | sparse | 1.2 | 2.1 | 2.5 | 150 |
| bm25_only | fusion | 0.0 | 0.1 | 0.1 | 150 |
| bm25_only | eligibility | 0.0 | 0.0 | 0.0 | 150 |
| bm25_only | total | 1.6 | 5.2 | 6.0 | 150 |
| hybrid_rrf | query_processing | 0.1 | 0.1 | 0.2 | 150 |
| hybrid_rrf | query_embedding | 37.3 | 83.9 | 125.2 | 150 |
| hybrid_rrf | sparse | 2.4 | 3.9 | 4.5 | 150 |
| hybrid_rrf | dense | 2.6 | 4.1 | 4.8 | 150 |
| hybrid_rrf | fusion | 0.2 | 0.5 | 0.7 | 150 |
| hybrid_rrf | eligibility | 0.0 | 0.0 | 0.0 | 150 |
| hybrid_rrf | total | 44.0 | 102.7 | 140.1 | 150 |
| hybrid_rrf | exact | 1.1 | 1.6 | 1.9 | 20 |
| hybrid_rrf_rerank | query_processing | 0.1 | 0.1 | 0.1 | 150 |
| hybrid_rrf_rerank | query_embedding | 28.5 | 67.5 | 91.8 | 150 |
| hybrid_rrf_rerank | sparse | 2.1 | 3.5 | 4.1 | 150 |
| hybrid_rrf_rerank | dense | 2.1 | 3.3 | 4.0 | 150 |
| hybrid_rrf_rerank | fusion | 0.2 | 0.4 | 0.7 | 150 |
| hybrid_rrf_rerank | eligibility | 0.0 | 0.0 | 0.0 | 150 |
| hybrid_rrf_rerank | rerank | 528.3 | 697.2 | 785.2 | 150 |
| hybrid_rrf_rerank | total | 566.0 | 755.3 | 864.7 | 150 |
| hybrid_rrf_rerank | exact | 1.3 | 2.3 | 2.9 | 20 |
