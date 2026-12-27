#!/usr/bin/env python
"""Operate the durable harness RSI outer loop (M2-00/M2-03/M2-04).

The runner records real gate outcomes and stagnation reviews.  It does not
evaluate model episodes itself; a separate long-running batch produces the
paired ``meta-val`` aggregates consumed by ``record-gate``.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from spire_rsi.adaptation import AdaptationChoice
from spire_rsi.adaptation_journal import AdaptationJournal
from spire_rsi.gate import GateRun, evaluate_gate
from spire_rsi.harness.lineage import LineageArchive
from spire_rsi.harness.runtime import load_harness_artifact
from spire_rsi.outer_loop import OuterLoop


def _read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return payload


def _paths(run_dir: Path) -> tuple[Path, Path, Path]:
    return (
        run_dir / "adaptation.json",
        run_dir / "adaptation.jsonl",
        run_dir / "lineage.jsonl",
    )


def _open(run_dir: Path) -> tuple[OuterLoop, LineageArchive]:
    adaptation_path, ledger_path, lineage_path = _paths(run_dir)
    lineage = LineageArchive(lineage_path)
    baseline_id = lineage.incumbent_id
    if baseline_id is None:
        raise ValueError(f"lineage has no incumbent: {lineage_path}")
    journal = AdaptationJournal(adaptation_path, ledger_path)
    loop = OuterLoop(journal=journal, lineage=lineage, baseline_id=baseline_id)
    return loop, lineage


def _init(args: argparse.Namespace) -> dict[str, Any]:
    run_dir = Path(args.run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    _, _, lineage_path = _paths(run_dir)
    if lineage_path.exists():
        raise ValueError(f"lineage already exists: {lineage_path}")
    lineage = LineageArchive(lineage_path)
    root = load_harness_artifact(args.root_artifact)
    lineage.register_root(
        root.version,
        root,
        args.rationale or root.note or "frozen root",
    )

    registered: list[str] = []
    for raw_path in args.candidate_artifact:
        candidate = load_harness_artifact(raw_path)
        incumbent = lineage.candidate(lineage.incumbent_id)
        if candidate.parent != incumbent["artifact"]["version"]:
            raise ValueError(
                f"candidate parent {candidate.parent!r} must equal incumbent "
                f"{incumbent['artifact']['version']!r}"
            )
        lineage.register_candidate(
            candidate.version,
            candidate,
            args.rationale or candidate.note or "candidate",
        )
        registered.append(candidate.version)

    return {
        "run_dir": str(run_dir),
        "root": root.version,
        "candidates": registered,
        "lineage_events": lineage.event_count,
    }


def _register_candidate(args: argparse.Namespace) -> dict[str, Any]:
    _, lineage = _open(Path(args.run_dir))
    candidate = load_harness_artifact(args.artifact)
    incumbent_id = lineage.incumbent_id
    if incumbent_id is None:
        raise ValueError("lineage has no incumbent")
    incumbent = lineage.candidate(incumbent_id)
    if candidate.parent != incumbent["artifact"]["version"]:
        raise ValueError(
            f"candidate parent {candidate.parent!r} must equal incumbent "
            f"{incumbent['artifact']['version']!r}"
        )
    lineage.register_candidate(
        candidate.version,
        candidate,
        args.rationale or candidate.note or "candidate",
    )
    return {
        "registered": candidate.version,
        "parent": candidate.parent,
        "lineage_events": lineage.event_count,
    }


def _record_gate(args: argparse.Namespace) -> dict[str, Any]:
    loop, _ = _open(Path(args.run_dir))
    baseline_aggregate = _read_json(Path(args.baseline_aggregate))
    baseline = GateRun.from_aggregate(
        loop.lineage.incumbent_id or loop.baseline_id,
        baseline_aggregate,
    )

    candidate_ids = args.candidate_id
    candidate_aggregates = args.candidate_aggregate
    if len(candidate_ids) != len(candidate_aggregates) or not candidate_ids:
        raise ValueError(
            "provide one --candidate-id and --candidate-aggregate per candidate"
        )
    candidates = [
        GateRun.from_aggregate(
            candidate_id,
            _read_json(Path(aggregate_path)),
        )
        for candidate_id, aggregate_path in zip(
            candidate_ids,
            candidate_aggregates,
            strict=True,
        )
    ]
    report = evaluate_gate(baseline, candidates)
    result = loop.record_gate(
        round_id=args.round_id,
        report=report,
        note=args.note,
    )
    return {
        "result": result.as_dict(),
        "gate": {
            "baseline_id": report["baseline_id"],
            "selected_candidate": report["selected_candidate"],
            "complete": report["n_candidates_complete"],
        },
        "status": loop.status(),
    }


def _review(args: argparse.Namespace) -> dict[str, Any]:
    loop, _ = _open(Path(args.run_dir))
    record = loop.record_review(
        choice=AdaptationChoice(args.choice),
        rationale=args.rationale,
        evidence_ref=args.evidence_ref,
        change_record=args.change_record,
    )
    return {"review": record, "status": loop.status()}


def _status(args: argparse.Namespace) -> dict[str, Any]:
    loop, _ = _open(Path(args.run_dir))
    return {
        "status": loop.status(),
        "journal_events": len(loop.journal.history),
        "lineage_events": loop.lineage.event_count,
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="create lineage and register artifacts")
    init.add_argument("--run-dir", required=True)
    init.add_argument("--root-artifact", required=True)
    init.add_argument("--candidate-artifact", action="append", default=[])
    init.add_argument("--rationale", default="")
    init.set_defaults(func=_init)

    register = sub.add_parser(
        "register-candidate",
        help="register a candidate whose parent is the current incumbent",
    )
    register.add_argument("--run-dir", required=True)
    register.add_argument("--artifact", required=True)
    register.add_argument("--rationale", default="")
    register.set_defaults(func=_register_candidate)

    gate = sub.add_parser("record-gate", help="record one paired gate outcome")
    gate.add_argument("--run-dir", required=True)
    gate.add_argument("--round-id", required=True)
    gate.add_argument("--baseline-aggregate", required=True)
    gate.add_argument("--candidate-id", action="append", required=True)
    gate.add_argument("--candidate-aggregate", action="append", required=True)
    gate.add_argument("--note", default="")
    gate.set_defaults(func=_record_gate)

    review = sub.add_parser("review", help="record a pending stagnation review")
    review.add_argument("--run-dir", required=True)
    review.add_argument(
        "--choice",
        required=True,
        choices=[choice.value for choice in AdaptationChoice],
    )
    review.add_argument("--rationale", required=True)
    review.add_argument("--evidence-ref", required=True)
    review.add_argument("--change-record", default="")
    review.set_defaults(func=_review)

    status = sub.add_parser("status", help="print incumbent and feedback state")
    status.add_argument("--run-dir", required=True)
    status.set_defaults(func=_status)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    payload = args.func(args)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
