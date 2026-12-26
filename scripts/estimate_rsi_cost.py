"""Estimate RSI per-round and total cost from a measured episode aggregate."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from spire_rsi.cost_estimate import estimate_rsi_cost  # noqa: E402


def _load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise SystemExit(f"{path} is not a JSON object")
    return value


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--aggregate",
        type=Path,
        required=True,
        help="aggregate.json from a measured episode baseline (e.g. M1-03)",
    )
    parser.add_argument("--notes", type=Path, default=None, help="optional notes.json")
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--candidates-per-round", type=int, default=4)
    parser.add_argument("--proposal-calls-per-candidate", type=int, default=1)
    parser.add_argument("--proposal-prompt-tokens", type=float, default=0.0)
    parser.add_argument("--proposal-completion-tokens", type=float, default=0.0)
    parser.add_argument("--train-episodes-per-candidate", type=int, default=0)
    parser.add_argument("--validation-episodes-per-candidate", type=int, default=30)
    parser.add_argument("--reflection-calls-per-candidate", type=int, default=1)
    parser.add_argument("--reflection-prompt-tokens", type=float, default=0.0)
    parser.add_argument("--reflection-completion-tokens", type=float, default=0.0)
    parser.add_argument("--final-test-episodes", type=int, default=30)
    parser.add_argument(
        "--episode-overhead-factor",
        type=float,
        default=1.0,
        help="multiplier for failed/retried episodes not in completed-only averages",
    )
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--input-price-per-mtok", type=float, default=None)
    parser.add_argument("--output-price-per-mtok", type=float, default=None)
    parser.add_argument("--currency", default=None)
    parser.add_argument("--output", type=Path, default=None)
    return parser


def _reflection_average(notes_path: Path) -> tuple[float, float, int]:
    state = _load_json(notes_path)
    history = state.get("history")
    if not isinstance(history, list):
        return 0.0, 0.0, 0
    prompt = 0
    completion = 0
    calls = 0
    for item in history:
        if not isinstance(item, dict):
            continue
        usage = item.get("usage")
        if not isinstance(usage, list):
            continue
        for row in usage:
            if not isinstance(row, dict):
                continue
            calls += 1
            prompt += int(row.get("prompt_tokens", 0) or 0)
            completion += int(row.get("completion_tokens", 0) or 0)
    if not calls:
        return 0.0, 0.0, 0
    return prompt / calls, completion / calls, calls


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    aggregate = _load_json(args.aggregate)
    completed = int(aggregate.get("n_completed", 0) or 0)
    attempted = int(aggregate.get("n_attempted", completed) or completed)
    if completed <= 0:
        raise SystemExit(f"{args.aggregate} has no completed episodes")
    if attempted > completed and args.episode_overhead_factor == 1.0:
        print(
            f"warning: aggregate has {attempted - completed} error attempts; "
            "completed-only tokens exclude them. Raise --episode-overhead-factor "
            "or measure their tokens separately.",
            file=sys.stderr,
        )
    episode_prompt = float(aggregate.get("prompt_tokens", 0) or 0) / completed
    episode_completion = float(aggregate.get("completion_tokens", 0) or 0) / completed
    episode_seconds = float(aggregate.get("mean_episode_wall_seconds", 0) or 0)

    reflection_prompt = args.reflection_prompt_tokens
    reflection_completion = args.reflection_completion_tokens
    reflection_source = "caller"
    if args.notes is not None:
        measured_prompt, measured_completion, measured_calls = _reflection_average(
            args.notes
        )
        reflection_source = "measured notes history"
        if not (reflection_prompt or reflection_completion) and measured_calls:
            reflection_prompt = measured_prompt
            reflection_completion = measured_completion
        else:
            reflection_source = "caller (notes history available)"

    estimate = estimate_rsi_cost(
        episode_prompt_tokens=episode_prompt,
        episode_completion_tokens=episode_completion,
        episode_wall_seconds=episode_seconds,
        rounds=args.rounds,
        candidates_per_round=args.candidates_per_round,
        proposal_calls_per_candidate=args.proposal_calls_per_candidate,
        proposal_prompt_tokens=args.proposal_prompt_tokens,
        proposal_completion_tokens=args.proposal_completion_tokens,
        train_episodes_per_candidate=args.train_episodes_per_candidate,
        validation_episodes_per_candidate=args.validation_episodes_per_candidate,
        reflection_calls_per_candidate=args.reflection_calls_per_candidate,
        reflection_prompt_tokens=reflection_prompt,
        reflection_completion_tokens=reflection_completion,
        final_test_episodes=args.final_test_episodes,
        episode_overhead_factor=args.episode_overhead_factor,
        input_price_per_mtok=args.input_price_per_mtok,
        output_price_per_mtok=args.output_price_per_mtok,
        currency=args.currency,
        workers=args.workers,
    )
    estimate["source"] = {
        "aggregate": str(args.aggregate),
        "n_attempted": attempted,
        "n_completed": completed,
        "n_errors": max(0, attempted - completed),
        "suggested_attempt_factor": attempted / completed,
        "notes": str(args.notes) if args.notes else None,
        "reflection_token_source": reflection_source,
    }
    text = json.dumps(estimate, ensure_ascii=False, indent=2) + "\n"
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
