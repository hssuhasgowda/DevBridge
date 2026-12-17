"""Run the generation evaluation.

    PYTHONPATH=. python -m backend.evaluation.generation.run_generation
    ... run_generation --provider anthropic   (same module, real model)

The default scripted run is deterministic, makes no API calls and checks
DevBridge's controls. ``--provider anthropic`` calls the configured real
model (ANTHROPIC_API_KEY from the environment) once per case with the
faithful prompt; it is billed, so run it deliberately. Its output is labelled
as a real-model run on synthetic cases.
"""

import argparse
import json
import os
from pathlib import Path

from backend.app.core.llm_config import LLMConfig
from backend.evaluation.generation.harness import run, summarise

RESULTS = Path(__file__).parent / "results"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--provider", choices=["scripted", "anthropic"], default="scripted"
    )
    args = parser.parse_args()

    provider = None
    label = "SCRIPTED FAKE MODEL: tests DevBridge controls, not model quality"
    if args.provider == "anthropic":
        from backend.app.services.llm.anthropic_provider import AnthropicProvider

        config = LLMConfig()
        provider = AnthropicProvider(
            api_key=os.environ.get("ANTHROPIC_API_KEY", ""),
            model=config.model,
            timeout_seconds=config.timeout_seconds,
            max_retries=config.max_retries,
        )
        label = f"REAL MODEL {config.model} on synthetic cases, single run"

    results = run(provider)
    summary = {"label": label, "synthetic": True, **summarise(results)}
    RESULTS.mkdir(exist_ok=True)
    name = "generation_real.json" if provider else "generation_scripted.json"
    payload = {
        "summary": summary,
        "cases": [
            {
                "case": r.case_id,
                "variant": r.variant,
                "status": r.status,
                "expected_status": r.expected_status,
                "cited": r.cited,
                "checks": r.checks,
            }
            for r in results
        ],
    }
    (RESULTS / name).write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
