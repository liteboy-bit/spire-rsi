"""Check a local W3 import, not bundled with source control. Never read the teacher partition."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from spire_rsi.explain.history_groups import group_import, review_answers
from spire_rsi.explain.records import loads
from spire_rsi.explain.splits import public_signature


def run(bundle, output):
    bundle, output = Path(bundle), Path(output)
    cases = loads((bundle / "public/cases.json").read_text(encoding="utf-8-sig"))
    index = loads((bundle / "restricted/index.json").read_text(encoding="utf-8-sig"))
    groups = group_import(cases, index)
    names = {r["case_id"]: r.get("alias") for r in index}
    def label(c):
        return names[c] if names[c] in ("A", "A_follow", "B", "B_alt", "C", "D") else None

    sig = []
    for case in cases:
        try:
            public_signature(case)
            sig.append({"case_id": case["case_id"], "status": "pass"})
        except ValueError as ex:
            sig.append({"case_id": case["case_id"], "status": "blocked", "reason": str(ex)})
    primary = set(groups["primary_case_ids"])
    summary = {
        "schema": "ex.history_group_audit/1", "historical_screens": len(cases),
        "observed_development_groups": groups["candidate_group_count"],
        "formal_independent_evaluation_groups": 0,
        "selected_aliases": [label(i) for i in groups["primary_case_ids"]],
        "pair_checks": len(groups["pair_checks"]),
        "near_comparisons": sum(p["near_similarity"] is not None for p in groups["pair_checks"]),
        "confirmed_links": [
            {"aliases": [label(c) for c in p["cases"]], "reasons": p["link_reasons"]}
            for p in groups["pair_checks"] if p["link_reasons"]
        ],
        "signature_gate": {
            status: sum(s["status"] == status for s in sig) for status in ("pass", "blocked")
        },
        "planned_primary_pairs": 2 * len(primary), "planned_primary_requests": 4 * len(primary),
        "real_answers": 0, "substitute_answers": 0, "actual_spend": 0,
        "semantic_status": "unknown", "reason": "no_real_answers_in_preflight",
    }
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ValueError("refuse_to_overwrite_previous_run")
    for folder in ("restricted", "metrics", "reports"):
        (output / folder).mkdir(parents=True, exist_ok=True)

    def save(path, value):
        with (output / path).open("x", encoding="utf8") as stream:
            json.dump(value, stream, ensure_ascii=False, allow_nan=False, indent=2)
            stream.write("\n")

    save("restricted/groups.json", groups)
    save("restricted/signature-gate.json", sig)
    save("metrics/summary.json", summary)
    save("reports/semantic-review.json", [
        {**review_answers(c, mode=mode),
         "role": "primary" if c["case_id"] in primary else "related_not_in_primary_count"}
        for c in cases for mode in ("quick", "compare")
    ])
    return summary


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--bundle", type=Path, required=True)
    cli.add_argument("--output-dir", type=Path, required=True)
    args = cli.parse_args()
    print(json.dumps(run(args.bundle, args.output_dir), ensure_ascii=False, indent=2))
