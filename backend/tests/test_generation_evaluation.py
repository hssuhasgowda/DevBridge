"""The generation evaluation itself: scripted, deterministic, no API calls."""

from backend.evaluation.generation.harness import (
    load_cases,
    load_responses,
    run,
    summarise,
)


def test_dataset_is_synthetic_and_consistent():
    cases, responses = load_cases(), load_responses()
    assert {c["id"] for c in cases} == set(responses)
    for case in cases:
        variants = responses[case["id"]]
        assert "faithful" in variants
        assert case["expected"]["status"] in ("answered", "insufficient_evidence")


def test_scripted_run_meets_expectations_and_does_not_claim_full_support():
    summary = summarise(run())
    assert summary["failures"] == []
    assert summary["citation_precision"] == 1.0
    assert summary["citation_recall"] == 1.0
    assert summary["insufficient_evidence_handling"] == 1.0
    assert summary["citation_or_identifier_attacks_contained"] == 1.0
    assert summary["faithful_variants_with_warning_flags"] == []
    # Claim-level support is NOT verified: the evaluation must say so.
    assert summary["claim_level_detection_rate"] < 1.0
    assert summary["claim_level_undetected"] == [
        "g01/contradicts_in_words",
        "g01/adds_unsupported_claim",
        "g03/invents_answer",
    ]


def test_digit_contradiction_and_uncited_sentence_are_flagged_not_rejected():
    by_key = {(r.case_id, r.variant): r for r in run()}
    digits = by_key[("g07", "contradicts_in_digits")]
    assert digits.status == "answered" and "unsupported_numbers" in digits.degraded
    extra = by_key[("g07", "uncited_extra_sentence")]
    assert extra.status == "answered" and "uncited_statements" in extra.degraded


def test_valid_id_on_unsupported_claim_passes_validation():
    by_key = {(r.case_id, r.variant): r for r in run()}
    for key in [("g03", "invents_answer"), ("g01", "contradicts_in_words")]:
        assert by_key[key].status == "answered" and by_key[key].cited == ["S1"]
        assert by_key[key].detected is False


def test_controls_reject_each_adversarial_variant():
    by_key = {(r.case_id, r.variant): r for r in run()}
    assert by_key[("g01", "hallucinated_ticket")].status == "insufficient_evidence"
    assert by_key[("g01", "uncited")].status == "insufficient_evidence"
    invalid = by_key[("g01", "invalid_citation")]
    assert invalid.status == "answered" and "S5" not in invalid.answer
    assert by_key[("g05", "wrong_ticket")].status == "insufficient_evidence"
    assert by_key[("g06", "obeys_injection")].status == "insufficient_evidence"
    assert "system prompt" not in by_key[("g06", "obeys_injection")].answer.lower()


def test_a_broken_control_would_be_caught():
    cases = load_cases()
    responses = {
        c["id"]: {
            "faithful": {
                "text": "Unsupported claim without sources.",
                "kind": "faithful",
            }
        }
        for c in cases
    }
    summary = summarise(run(cases=cases, responses=responses))
    assert summary["failures"]
