"""Evaluate frozen-LLM candidate aggregates with the M2-03 statistical gate."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from spire_rsi.gate import GateError, GateRun, evaluate_gate  # noqa: E402


def _load_run(run_id: str, path: Path) -> GateRun:
    aggregate = json.loads(path.read_text(encoding="utf-8"))
    return GateRun.from_aggregate(run_id, aggregate)


def _parse_candidate(spec: str) -> tuple[str, Path]:
    if "=" in spec:
        run_id, raw_path = spec.split("=", 1)
    else:
        path = Path(spec)
        run_id, raw_path = path.parent.name, spec
    if not run_id.strip() or not raw_path.strip():
        raise GateError("candidate must be ID=PATH or a path with a parent directory")
    return run_id, Path(raw_path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True, help="incumbent aggregate.json")
    parser.add_argument("--baseline-id", default="incumbent")
    parser.add_argument(
        "--candidate",
        action="append",
        required=True,
        metavar="ID=PATH",
        help="candidate aggregate.json; repeat for one Holm-corrected family",
    )
    parser.add_argument("--output", help="optional JSON report path")
    args = parser.parse_args(argv)

    try:
        baseline = _load_run(args.baseline_id, Path(args.baseline))
        candidates = [
            _load_run(*_parse_candidate(spec)) for spec in args.candidate
        ]
        report = evaluate_gate(baseline, candidates)
    except (GateError, OSError, json.JSONDecodeError) as exc:
        print(f"gate_error: {exc}", file=sys.stderr)
        return 2

    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    print(
        f"selected={report['selected_candidate']} "
        f"complete={report['n_candidates_complete']}/"
        f"{report['n_candidates_submitted']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
