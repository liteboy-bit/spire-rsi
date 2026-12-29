"""Turn offline failure reports into attributed, gated harness candidates.

This is the offline feedback entry point for the v0.2 harness.  It never calls a
live game or an online LLM.  A candidate produced here is only a proposal: run
its tests and a meta-train holdout evaluation before promoting it.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from spire_rsi.llm.evolve import FailureCase, HarnessEvolver


def _failure_cases(payload: Any) -> list[FailureCase]:
    if isinstance(payload, dict):
        records = payload.get("episodes", payload.get("failures", []))
    else:
        records = payload
    if not isinstance(records, list):
        raise ValueError("failure input must be a list or an object with episodes/failures")

    cases: list[FailureCase] = []
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            continue
        if record.get("result") == "WIN" and not record.get("has_error"):
            continue
        category = record.get("category")
        if not category:
            if int(record.get("invalid_replies", 0) or 0) > 0:
                category = "strategy"
            elif int(record.get("fallbacks", 0) or 0) > 0:
                category = "execution"
            else:
                category = "unknown"
        summary = (
            record.get("summary")
            or record.get("error")
            or f"result={record.get('result', 'UNKNOWN')} "
            f"floor={record.get('furthest_floor', 0)}"
        )
        cases.append(
            FailureCase(
                failure_id=str(record.get("failure_id", f"episode-{index}")),
                category=str(category),
                summary=str(summary),
                state={
                    "seed": record.get("seed"),
                    "max_act": record.get("max_act"),
                    "furthest_floor": record.get("furthest_floor"),
                },
                observed=str(record.get("result", "")),
                evidence=(str(record.get("source", "failure-report")),),
                tags=tuple(record.get("tags", ())),
            )
        )
    return cases


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--failures", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    payload = json.loads(Path(args.failures).read_text(encoding="utf-8"))
    cases = _failure_cases(payload)
    evolver = HarnessEvolver()
    attribution = evolver.attribute(cases)
    candidates = evolver.propose(cases)
    output = {
        "schema_version": "spire-harness-feedback-v1",
        "failure_count": len(cases),
        "attribution": attribution,
        "candidates": [candidate.as_dict() for candidate in candidates],
        "gate": "not_run",
        "promotion_rule": (
            "unit tests + meta-train holdout + paired meta-val gate; "
            "never train or tune on meta-val"
        ),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"failures={len(cases)} clusters={len(attribution['counts'])} "
        f"candidates={len(candidates)} -> {out}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
