"""Command-line entry point for the spire-rsi scaffold."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .config import REPO_ROOT, load_config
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

    evaluate = subparsers.add_parser(
        "spirenet-eval",
        help="run the SpireNet v2.2 baseline through SpireHost",
    )
    evaluate.add_argument("--config", default=None, help="path to a YAML config file")
    evaluate.add_argument(
        "--characters",
        nargs="+",
        default=None,
        help="characters to evaluate (default: config eval.characters, else all six)",
    )
    evaluate.add_argument(
        "--seeds",
        nargs="+",
        type=int,
        default=None,
        help="seeds (default: config eval.seeds, else [11])",
    )
    evaluate.add_argument("--ascension", type=int, default=None)
    evaluate.add_argument("--max-decisions", type=int, default=None)
    evaluate.add_argument("--checkpoint", type=Path, default=None)
    evaluate.add_argument("--server-dir", type=Path, default=None)
    evaluate.add_argument("--vocab-dir", type=Path, default=None)
    evaluate.add_argument("--models-dir", type=Path, default=None)
    evaluate.add_argument("--host-dist", type=Path, default=None)
    evaluate.add_argument("--game-dir", type=Path, default=None)
    evaluate.add_argument("--device", default="cpu")
    evaluate.add_argument("--ux-guard", action="store_true")
    evaluate.add_argument("--output", type=Path, default=None)

    llm_eval = subparsers.add_parser(
        "llm-eval",
        help="run one frozen-LLM episode through SpireHost using public observations",
    )
    llm_eval.add_argument("--config", default=None, help="path to a YAML config file")
    llm_eval.add_argument("--character", default="IRONCLAD")
    llm_eval.add_argument("--seed", type=int, default=11)
    llm_eval.add_argument("--ascension", type=int, default=None)
    llm_eval.add_argument("--max-decisions", type=int, default=None)
    llm_eval.add_argument("--server-dir", type=Path, default=None)
    llm_eval.add_argument("--vocab-dir", type=Path, default=None)
    llm_eval.add_argument("--models-dir", type=Path, default=None)
    llm_eval.add_argument("--host-dist", type=Path, default=None)
    llm_eval.add_argument("--game-dir", type=Path, default=None)
    llm_eval.add_argument("--reasoning-effort", default=None)
    llm_eval.add_argument("--temperature", type=float, default=None)
    llm_eval.add_argument("--max-tokens", type=int, default=None)
    llm_eval.add_argument("--timeout", type=float, default=None)
    llm_eval.add_argument("--decision-log", type=Path, default=None)
    llm_eval.add_argument(
        "--action-format",
        choices=["json", "legacy-text"],
        default="json",
        help="LLM reply contract (default: strict JSON action schema)",
    )
    llm_eval.add_argument("--output", type=Path, default=None)
    subparsers.add_parser("explain", help="isolated decision-explanation research")
    return parser


def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    if arguments[:1] == ["explain"]:
        from .explain.commands import main as explain_main

        return explain_main(arguments[1:])
    parser = _build_parser()
    args = parser.parse_args(arguments)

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

    if args.command == "spirenet-eval":
        from .baselines.spirenet import (
            DEFAULT_CHARACTERS,
            evaluate_characters,
            resolve_runtime_paths,
        )

        cfg = load_config(args.config)
        characters = tuple(
            character.upper()
            for character in (args.characters or cfg.eval.characters or DEFAULT_CHARACTERS)
        )
        seeds = list(args.seeds if args.seeds is not None else (cfg.eval.seeds or [11]))
        ascension = cfg.eval.ascension if args.ascension is None else args.ascension
        max_decisions = (
            cfg.runtime.max_decisions if args.max_decisions is None else args.max_decisions
        )
        try:
            paths = resolve_runtime_paths(
                cfg,
                server_dir=args.server_dir,
                vocab_dir=args.vocab_dir,
                models_dir=args.models_dir,
                host_dist=args.host_dist,
                game_dir=args.game_dir,
            )
            result = evaluate_characters(
                paths,
                characters,
                seeds,
                ascension=ascension,
                max_decisions=max_decisions,
                device=args.device,
                ux_guard=args.ux_guard,
                checkpoint=args.checkpoint,
                log_dir=REPO_ROOT / "artifacts" / "baseline",
                progress=lambda message: print(
                    f"[spirenet-eval] {message}", file=sys.stderr, flush=True
                ),
            )
        except (FileNotFoundError, ImportError, ModuleNotFoundError, ValueError) as exc:
            print(str(exc), file=sys.stderr)
            return 2
        text = json.dumps(result, ensure_ascii=False, indent=2)
        print(text)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(text + "\n", encoding="utf-8")
        summary = result["summary"]
        return 0 if summary["completed"] == summary["episodes"] and summary["errors"] == 0 else 1

    if args.command == "llm-eval":
        from dataclasses import replace

        from .baselines.spirenet import resolve_runtime_paths
        from .llm.spire_episode import run_llm_episode

        cfg = load_config(args.config)
        overrides = {}
        if args.reasoning_effort is not None:
            overrides["reasoning_effort"] = args.reasoning_effort
        if args.temperature is not None:
            overrides["temperature"] = args.temperature
        if args.max_tokens is not None:
            overrides["max_tokens"] = args.max_tokens
        if args.timeout is not None:
            overrides["timeout_seconds"] = args.timeout
        llm_config = replace(cfg.llm, **overrides) if overrides else cfg.llm
        try:
            paths = resolve_runtime_paths(
                cfg,
                server_dir=args.server_dir,
                vocab_dir=args.vocab_dir,
                models_dir=args.models_dir,
                host_dist=args.host_dist,
                game_dir=args.game_dir,
            )
            result = run_llm_episode(
                cfg,
                paths,
                character=args.character,
                seed=args.seed,
                ascension=cfg.eval.ascension if args.ascension is None else args.ascension,
                max_decisions=args.max_decisions,
                llm_config=llm_config,
                output_log=args.decision_log,
                action_protocol="json" if args.action_format == "json" else "legacy_text",
                progress=lambda message: print(
                    f"[llm-eval] {message}", file=sys.stderr, flush=True
                ),
            )
        except (FileNotFoundError, ImportError, ModuleNotFoundError, ValueError) as exc:
            print(str(exc), file=sys.stderr)
            return 2
        text = json.dumps(result, ensure_ascii=False, indent=2)
        print(text)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(text + "\n", encoding="utf-8")
        return 0 if not result.get("error") else 1

    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
