"""Research-only entry points. No model calls or Host startup by default."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def _read(path: Path) -> Any:
    from .records import loads

    return loads(path.read_text(encoding="utf-8"))


def _print(result: Any) -> None:
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


def _t4():
    from .public import minimal_t4
    from .records import digest

    case, rows = minimal_t4()
    a, b, skip = (rows[i] for i in range(3))
    teacher = {
        "schema": "ex.teacher/1",
        "case_id": case["case_id"],
        "layer": "advisor",
        "ordered_keys": [skip, a, b],
        "allowed_keys": [skip, a, b],
        "banned": {},
        "forced_key": None,
        "top_key": skip,
        "scores": {a: -1.2, b: -2.7, skip: 0.0},
        "history_status": "fixture",
        "source_digest": digest({"source": "manual_T4", "scores": [-1.2, -2.7, 0]}),
    }
    return case, teacher


def _parser():
    parser = argparse.ArgumentParser(prog="spire-rsi explain")
    subs = parser.add_subparsers(dest="command")
    audit = subs.add_parser("audit", help="read-only full-candidate audit; default manual T4")
    audit.add_argument("--case", type=Path)
    audit.add_argument("--teacher", type=Path)
    audit.add_argument("--json", action="store_true")
    smoke = subs.add_parser("smoke", help="EX-S offline request/reply fixture workflow")
    smoke.add_argument("--output-dir", type=Path, required=True)
    answer = subs.add_parser("answer", help="compose a request only; no provider invocation")
    answer.add_argument("--case", type=Path, required=True)
    answer.add_argument("--context", type=Path, required=True)
    answer.add_argument(
        "--mode", choices=["quick", "compare", "alternative", "streamer", "blind"], required=True
    )
    rollout = subs.add_parser("rollout", help="summarize existing paired windows; no Host startup")
    rollout.add_argument("--pairs", type=Path, required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "audit":
            from .audit import compare
            from .records import validate

            if bool(args.case) != bool(args.teacher):
                parser.error("--case and --teacher must be supplied together")
            case, teacher = (
                (_read(args.case), _read(args.teacher)) if args.case else _t4()
            )
            result = compare(validate("case", case), validate("teacher", teacher))
            if args.json:
                _print(result)
            else:
                print("人工 T4 夹具，非实测教师结果。" if not args.case else "输入记录审计。")
                print(result["text"])
            return 0 if result["status"] == "pass" else 1
        if args.command == "smoke":
            from .smoke import demo_cases, run

            output = args.output_dir
            if output.exists() and (not output.is_dir() or any(output.iterdir())):
                parser.error("--output-dir must be new or empty; never overwrite a run")
            result = run(demo_cases(), output)
            _print(result)
            gate_fail = any(
                check["deterministic_gate"] == "fail" for check in result["l1"]
            )
            return 0 if result["flow_status"] == "pass" and not gate_fail else 1
        if args.command == "answer":
            from .questions import compose

            _print(compose(_read(args.case), args.mode, _read(args.context)))
            return 0
        if args.command == "rollout":
            from .branches import summarize

            _print(summarize(_read(args.pairs)))
            return 0
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    parser.print_help()
    return 0
