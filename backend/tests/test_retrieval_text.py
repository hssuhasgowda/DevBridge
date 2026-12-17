"""BM25 encoding, identifier extraction, fusion and reranker (database-free)."""

from uuid import UUID

import pytest

from backend.app.services.retrieval.bm25 import (
    encode_document,
    encode_query,
    term_id,
    tokenize,
)
from backend.app.services.retrieval.errors import RerankFailedError
from backend.app.services.retrieval.fusion import reciprocal_rank_fusion
from backend.app.services.retrieval.identifiers import (
    extract_identifiers,
    normalise_identifier,
)
from backend.app.services.retrieval.reranker import CrossEncoderReranker


def uid(n: int) -> UUID:
    return UUID(int=n)


# -- BM25 ------------------------------------------------------------------


def test_tokenize_lowercases_and_drops_stopwords():
    assert tokenize("The Invoice IS Duplicated") == ["invoice", "duplicated"]


def test_tokenize_compound_identifier_keeps_whole_and_parts():
    terms = tokenize("See ERSL-1045 now")
    assert {"ersl-1045", "ersl", "1045"} <= set(terms)


def test_term_id_is_stable_and_32_bit():
    assert term_id("invoice") == term_id("invoice")
    assert 0 <= term_id("invoice") < 2**32


def test_encode_document_sorted_positive_and_saturating():
    short = encode_document("invoice")
    repeated = encode_document("invoice " * 50)
    assert list(short.indices) == sorted(short.indices)
    assert all(v > 0 for v in short.values)
    # TF saturates: 50 repeats weigh far less than 50 times one mention.
    assert repeated.values[0] < 50 * short.values[0]


def test_encode_query_uses_unit_weights_and_empty_is_falsy():
    encoding = encode_query("invoice retry")
    assert set(encoding.values) == {1.0}
    assert not encode_query("the of and")


# -- identifiers -----------------------------------------------------------


def test_identifiers_are_uppercased_and_deduplicated():
    assert extract_identifiers("see ersl-1045 and ERSL-1045, plus ABC-7") == [
        "ERSL-1045",
        "ABC-7",
    ]


def test_identifiers_reject_partial_and_embedded_matches():
    assert extract_identifiers("XERSL-10456A and 12-34 and A-1") == []
    assert extract_identifiers("ERSL-1045x") == []


def test_identifiers_ignore_well_known_codes():
    assert extract_identifiers("UTF-8 and ISO-8601 and SHA-256") == []


def test_normalise_identifier():
    assert normalise_identifier("ersl", "1045") == "ERSL-1045"


# -- RRF -------------------------------------------------------------------


def test_rrf_scores_use_ranks_only_and_record_provenance():
    fused = reciprocal_rank_fusion(
        {"dense": [uid(1), uid(2)], "sparse": [uid(2), uid(3)]}, k=60
    )
    by_id = {c.chunk_id: c for c in fused}
    assert by_id[uid(2)].score == pytest.approx(1 / 62 + 1 / 61)
    assert by_id[uid(2)].ranks == {"dense": 2, "sparse": 1}
    assert fused[0].chunk_id == uid(2)
    assert by_id[uid(1)].best_rank("sparse") is None


def test_rrf_weight_and_prefix_ranks():
    fused = reciprocal_rank_fusion(
        {"dense": [uid(1)], "dense#1": [uid(2), uid(1)], "exact": [uid(3)]},
        k=60,
        weights={"exact": 2.0},
    )
    assert fused[0].chunk_id == uid(3)
    assert fused[0].score == pytest.approx(2 / 61)
    assert {c.chunk_id: c for c in fused}[uid(1)].best_rank("dense") == 1


def test_rrf_duplicate_in_one_ranking_counts_once_and_ties_are_stable():
    fused = reciprocal_rank_fusion({"a": [uid(1), uid(1)], "b": [uid(2)]})
    assert [c.chunk_id for c in fused] == [uid(1), uid(2)]
    assert fused[0].score == pytest.approx(1 / 61)


def test_rrf_rejects_invalid_k_and_handles_empty():
    with pytest.raises(ValueError):
        reciprocal_rank_fusion({"a": [uid(1)]}, k=0)
    assert reciprocal_rank_fusion({}) == []


# -- reranker --------------------------------------------------------------


class FakeModel:
    def __init__(self, scores=None, error=None):
        self.scores = scores
        self.error = error
        self.calls = []

    def predict(self, pairs, batch_size, show_progress_bar):
        self.calls.append((list(pairs), batch_size))
        if self.error:
            raise self.error
        return self.scores if self.scores is not None else [len(p[1]) for p in pairs]


def make_reranker(model, batch_size=4):
    return CrossEncoderReranker(
        "fake", batch_size=batch_size, model_factory=lambda _name: model
    )


def test_reranker_scores_pairs_in_one_batched_call():
    model = FakeModel()
    scores = make_reranker(model, 7).score("q", ["a", "bbb"])
    assert scores == [1.0, 3.0]
    assert model.calls == [([("q", "a"), ("q", "bbb")], 7)]


def test_reranker_empty_input_does_not_call_model():
    model = FakeModel()
    assert make_reranker(model).score("q", []) == []
    assert model.calls == []


def test_reranker_wraps_errors_without_leaking_text():
    reranker = make_reranker(FakeModel(error=RuntimeError("secret passage")))
    with pytest.raises(RerankFailedError) as info:
        reranker.score("q", ["a"])
    assert "secret" not in str(info.value)


@pytest.mark.parametrize("scores", [[1.0], [1.0, float("nan")]])
def test_reranker_rejects_wrong_count_or_non_finite(scores):
    with pytest.raises(RerankFailedError):
        make_reranker(FakeModel(scores=scores)).score(
            "q", ["a", "b"] if len(scores) == 2 else ["a", "b"]
        )


def test_reranker_rejects_bad_batch_size():
    with pytest.raises(ValueError):
        make_reranker(FakeModel(), 0)
