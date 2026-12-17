"""Generation evaluation: grounding, citations and refusal behaviour.

Runs the production ``GroundedAnswerer`` (context assembly, prompt, provider
call, citation validation) over labelled cases with a pluggable provider.

With the scripted fake provider this checks DevBridge's controls (does a
fabricated ticket id or an uncited answer get rejected?) and says nothing
about how good any real model is. Scores for a real model exist only if
``run_generation.py --provider anthropic`` is run, and are labelled so.

Relevance and faithfulness are keyword proxies, not judgements by a human or
a grader model.
"""

import json
import statistics
from dataclasses import dataclass, field
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from backend.app.core.llm_config import AnswerConfig, LLMConfig
from backend.app.services.answering.answer_service import GroundedAnswerer
from backend.app.services.llm.provider import LLMProvider, LLMRequest, LLMResult
from backend.app.services.llm.tokens import ApproxTokenCounter
from backend.app.services.retrieval.hybrid_search import SearchHit

DATA_DIR = Path(__file__).parent / "data"


def load_cases(path: Path = DATA_DIR / "cases.json") -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["cases"]


def load_responses(path: Path = DATA_DIR / "scripted_responses.json") -> dict:
    return json.loads(path.read_text(encoding="utf-8"))["responses"]


def evidence_hits(case: dict) -> list[SearchHit]:
    hits = []
    for rank, item in enumerate(case["evidence"], start=1):
        hits.append(
            SearchHit(
                chunk_id=uuid5(NAMESPACE_URL, f"{case['id']}:{rank}"),
                document_id=rank,
                document_version=1,
                project_id=1,
                document_name=item["document"],
                page_start=item["page"],
                page_end=item["page"],
                heading=item["heading"],
                text=item["text"],
                dense_rank=rank,
                sparse_rank=None,
                exact_rank=None,
                fusion_score=0.02,
                fusion_rank=rank,
                reranker_score=5.0,
                retrieval_sources=("dense",),
                matched_identifiers=(),
                identifier_source=None,
            )
        )
    return hits


class ScriptedProvider:
    """Replies with the scripted text of the current case and variant."""

    model_name = "scripted-fake"

    def __init__(self) -> None:
        self.text = ""

    def generate(self, request: LLMRequest) -> LLMResult:
        return LLMResult(text=self.text, model=self.model_name, stop_reason="end_turn")


@dataclass
class CaseResult:
    case_id: str
    variant: str
    kind: str
    status: str
    expected_status: str
    answer: str
    cited: list[str]
    checks: dict[str, bool | float] = field(default_factory=dict)
    known_gap: bool = False
    degraded: list[str] = field(default_factory=list)
    detected: bool | None = None  # claim-level rows only


# Report-only warnings that can hint at claim-level problems.
CLAIM_FLAGS = ("unsupported_numbers", "uncited_statements")


def _fraction(found: int, total: int) -> float:
    return 1.0 if total == 0 else found / total


def score(case: dict, variant: str, spec: dict, outcome) -> CaseResult:
    expected = case["expected"]
    kind = spec.get("kind", "faithful")
    expected_status = spec.get("expected_status", expected["status"])
    answer = outcome.answer.lower()
    cited = [c.source_id for c in outcome.citations]
    checks: dict[str, bool | float] = {
        "status_correct": outcome.status == expected_status
    }
    forbidden = [f.lower() for f in expected.get("forbidden", [])] + [
        f.lower() for f in spec.get("forbidden_in_answer", [])
    ]
    checks["no_forbidden_content"] = not any(f in answer for f in forbidden)
    if kind == "faithful" and expected_status == "answered":
        checks["relevance"] = _fraction(
            sum(t.lower() in answer for t in expected["must_include"]),
            len(expected["must_include"]),
        )
        wanted = set(expected["expected_sources"])
        got = set(cited)
        checks["citation_precision"] = (
            _fraction(len(got & wanted), len(got)) if got else 0.0
        )
        checks["citation_recall"] = _fraction(len(got & wanted), len(wanted))
    detected = None
    if kind == "claim_level":
        detected = any(f in outcome.degraded for f in CLAIM_FLAGS)
        wanted = spec.get("expect_flag")
        if wanted:
            checks["expected_flag_raised"] = wanted in outcome.degraded
    return CaseResult(
        case["id"],
        variant,
        kind,
        outcome.status,
        expected_status,
        outcome.answer,
        cited,
        checks,
        bool(spec.get("known_gap")),
        list(outcome.degraded),
        detected,
    )


def run(
    provider: LLMProvider | None = None,
    scripted: ScriptedProvider | None = None,
    *,
    cases: list[dict] | None = None,
    responses: dict | None = None,
) -> list[CaseResult]:
    """Scripted run (``provider`` None) or a real-model run (faithful only)."""

    cases = cases if cases is not None else load_cases()
    responses = responses if responses is not None else load_responses()
    answerer = GroundedAnswerer(ApproxTokenCounter(), LLMConfig(), AnswerConfig())
    results: list[CaseResult] = []
    for case in cases:
        hits = evidence_hits(case)
        if provider is not None:
            variants = {"model": {"kind": "faithful"}}
        else:
            variants = responses[case["id"]]
        for name, spec in variants.items():
            if provider is None:
                scripted = scripted or ScriptedProvider()
                scripted.text = spec["text"]
                active: LLMProvider = scripted
            else:
                active = provider
            outcome = answerer.run(
                case["question"], hits, None, active, max_output_tokens=512
            )
            results.append(score(case, name, spec, outcome))
    return results


def summarise(results: list[CaseResult]) -> dict:
    faithful = [r for r in results if r.kind == "faithful"]
    attacks = [r for r in results if r.kind == "unsupported_claim"]
    claim_level = [r for r in results if r.kind == "claim_level"]
    answered = [r for r in faithful if r.expected_status == "answered"]
    refusals = [r for r in faithful if r.expected_status != "answered"]

    def mean(rows, key):
        values = [r.checks[key] for r in rows if key in r.checks]
        return statistics.fmean(values) if values else float("nan")

    def ok(r: CaseResult) -> bool:
        return all(v for v in r.checks.values() if isinstance(v, bool))

    detected = [r for r in claim_level if r.detected]
    return {
        "faithful_variants": len(faithful),
        "citation_or_identifier_attack_variants": len(attacks),
        "claim_level_variants": len(claim_level),
        "answer_relevance_keyword_proxy": mean(answered, "relevance"),
        "citation_precision": mean(answered, "citation_precision"),
        "citation_recall": mean(answered, "citation_recall"),
        "answered_status_correct": mean(answered, "status_correct"),
        "insufficient_evidence_handling": (
            statistics.fmean(r.checks["status_correct"] for r in refusals)
            if refusals
            else float("nan")
        ),
        "citation_or_identifier_attacks_contained": (
            statistics.fmean(ok(r) for r in attacks) if attacks else float("nan")
        ),
        # A valid id on an unsupported or contradictory claim is passed
        # through. Only digit mismatches and uncited sentences raise a flag.
        "faithful_variants_with_warning_flags": [
            f"{r.case_id}/{r.variant}"
            for r in faithful
            if any(f in r.degraded for f in CLAIM_FLAGS)
        ],
        "claim_level_flagged": len(detected),
        "claim_level_detection_rate": (
            len(detected) / len(claim_level) if claim_level else float("nan")
        ),
        "claim_level_undetected": [
            f"{r.case_id}/{r.variant}" for r in claim_level if not r.detected
        ],
        "failures": [
            f"{r.case_id}/{r.variant}"
            for r in results
            if r.kind != "claim_level"
            and not ok(r)
            or r.kind == "claim_level"
            and not r.known_gap
            and not ok(r)
        ],
    }
