"""Command-line entry point for the spire-rsi scaffold."""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .config import load_config
from .doctor import render_report, run_doctor
from .llm.client import LLMRequestError, OpenAIChatClient


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="spire-rsi")
    parser.add_argument("--version", action="store_true", help="print package version")
    subparsers = parser.add_subparsers(dest="command")

    doctor = subparsers.add_parser("doctor", help="check local environment and runtime paths")
    doctor.add_argument("--config", default=None, help="path to a YAML config file")
    doctor.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    doctor.add_argument(
        "--strict",
        action="store_true",
        help="return non-zero when any optional/artifact check is not ok",
    )
    smoke = subparsers.add_parser("llm-smoke", help="test the configured OpenAI-compatible gateway")
    smoke.add_argument("--config", default=None, help="path to a YAML config file")
    smoke.add_argument("--prompt", default="ping", help="user message for the smoke test")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.version:
        print(__version__)
        return 0

    if args.command == "doctor":
        report = run_doctor(load_config(args.config))
        if args.json:
            print(render_report(report, as_json=True))
        else:
            render_report(report)
        if args.strict:
            return 0 if all(check.ok for check in report.checks) else 1
        return 0 if report.ready_for_m0 else 1

    if args.command == "llm-smoke":
        cfg = load_config(args.config)
        try:
            response = OpenAIChatClient(cfg.llm).chat(
                [
                    {"role": "system", "content": "Reply with exactly OK."},
                    {"role": "user", "content": args.prompt},
                ],
                max_tokens=64,
                temperature=0.0,
            )
        except LLMRequestError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        print(
            json.dumps(
                {
                    "ok": True,
                    "model": response.model,
                    "finish_reason": response.finish_reason,
                    "text": response.text,
                    "reasoning_chars": len(response.reasoning),
                    "usage": {
                        "prompt_tokens": response.usage.prompt_tokens,
                        "completion_tokens": response.usage.completion_tokens,
                        "reasoning_tokens": response.usage.reasoning_tokens,
                        "total_tokens": response.usage.total_tokens,
                    },
                    "latency_seconds": round(response.latency_seconds, 3),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
