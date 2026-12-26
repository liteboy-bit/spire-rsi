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
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    parser.print_help()
    return 0
