"""Train and evaluate the frozen-LLM bounded-notes baseline (M1-04).

Training is sequential because each episode may append lessons to the notes
state.  Evaluation uses the same runner as the zero-shot baseline, with the
resulting notes block injected into every decision prompt.  The notes block is
frozen during evaluation.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from spire_rsi.baselines.spirenet import resolve_runtime_paths  # noqa: E402
from spire_rsi.config import REPO_ROOT, load_config  # noqa: E402
from spire_rsi.eval_stats import aggregate_summaries  # noqa: E402
from spire_rsi.llm.client import OpenAIChatClient  # noqa: E402
from spire_rsi.llm.notes import (  # noqa: E402
    DEFAULT_MAX_NOTES_CHARS,
    build_episode_digest,
    load_notes_state,
    notes_sha256,
    reflect_notes,
    save_notes_state,
)
from spire_rsi.llm.spire_episode import run_llm_episode  # noqa: E402
from spire_rsi.splits import SealedSplitError, load_data_splits  # noqa: E402


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    temporary.replace(path)


def _load_summary(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def _notes_hash(summary: dict[str, Any]) -> str | None:
    value = summary.get("notes")
    if isinstance(value, dict):
        sha = value.get("sha256")
        return str(sha) if sha else None
    return None


def _notes_training_cost(state: Any) -> dict[str, Any]:
    totals = {
        "requests": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "reasoning_tokens": 0,
        "total_tokens": 0,
    }
    for item in state.history:
        for usage in item.get("usage", []):
            totals["requests"] += 1
            for key in (
                "prompt_tokens",
                "completion_tokens",
                "reasoning_tokens",
                "total_tokens",
            ):
                totals[key] += int(usage.get(key, 0) or 0)
    return totals


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config",
        default=str(REPO_ROOT / "configs" / "dsh-volcano-gateway.yaml"),
    )
    parser.add_argument(
        "--notes",
        type=Path,
        default=None,
        help="bounded notes state JSON (default: OUTPUT_DIR/notes.json)",
    )
    parser.add_argument(
        "--phase",
        choices=["train", "eval", "all"],
        default="all",
    )
    parser.add_argument("--train-split", default="meta-train")
    parser.add_argument("--train-limit", type=int, default=10)
    parser.add_argument("--eval-split", default="meta-val")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--max-decisions", type=int, default=None)
    parser.add_argument("--character", default="IRONCLAD")
    parser.add_argument("--ascension", type=int, default=None)
    parser.add_argument(
        "--max-notes-chars",
        type=int,
        default=DEFAULT_MAX_NOTES_CHARS,
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
    )
    parser.add_argument("--force", action="store_true")
    return parser


def _check_episode_args(args: argparse.Namespace) -> None:
    if args.workers < 1:
        raise SystemExit("--workers must be >= 1")
    if args.train_limit < 1:
        raise SystemExit("--train-limit must be >= 1")
    if args.limit is not None and args.limit < 1:
        raise SystemExit("--limit must be >= 1")
    if args.max_notes_chars < 1:
        raise SystemExit("--max-notes-chars must be >= 1")


def _run_train(
    args: argparse.Namespace,
    *,
    config: Any,
    paths: Any,
    splits: Any,
    state: Any,
    notes_path: Path,
    output_dir: Path,
) -> int:
    try:
        seeds = list(splits.seeds(args.train_split))[: args.train_limit]
    except SealedSplitError as exc:
        raise SystemExit(str(exc)) from exc
    if not seeds:
        raise SystemExit("no training seeds selected")
    if args.character.upper() not in splits.characters:
        raise SystemExit(
            f"character {args.character!r} is not in split manifest {splits.characters}"
        )

    train_dir = output_dir / "train"
    train_dir.mkdir(parents=True, exist_ok=True)
    client = OpenAIChatClient(config.llm)
    failures = 0
    for seed in seeds:
        summary_path = train_dir / f"seed-{seed}.json"
        existing = _load_summary(summary_path)
        if (
            not args.force
            and existing is not None
            and not existing.get("error")
            and existing.get("result_name") in {"WIN", "LOSS"}
        ):
            if seed in state.train_seeds:
                print(f"[train {seed}] skip completed", flush=True)
                continue
            # Episode cost is already paid; only the reflection call failed or
            # the previous run stopped between the summary and notes saves.
            result = existing
            reused = True
        else:
            reused = False
        if not reused:
            print(f"[train {seed}] start", flush=True)
            try:
                result = run_llm_episode(
                    config,
                    paths,
                    character=args.character,
                    seed=seed,
                    ascension=splits.ascension if args.ascension is None else args.ascension,
                    max_decisions=args.max_decisions,
                    output_log=train_dir / f"seed-{seed}.jsonl",
                    action_protocol="json",
                    notes=state.text,
                    progress=lambda message, seed=seed: print(
                        f"[train {seed}] {message}", flush=True
                    ),
                )
            except Exception as exc:  # noqa: BLE001 - keep training resumable
                result = {
                    "seed": seed,
                    "error": f"{type(exc).__name__}: {exc}",
                    "result_name": "ERROR",
                }
            _write_json(summary_path, result)
            if result.get("error"):
                failures += 1
                print(f"[train {seed}] failed: {result['error']}", flush=True)
                continue
        digest = build_episode_digest(result, train_dir / f"seed-{seed}.jsonl")
        update = reflect_notes(
            client,
            state,
            result,
            digest,
            seed=seed,
        )
        save_notes_state(notes_path, state)
        if update.error:
            failures += 1
            print(f"[train {seed}] reflection failed: {update.error}", flush=True)
            continue
        print(
            f"[train {seed}] done result={result.get('result_name')} "
            f"floor={result.get('furthest_floor')} notes_chars={len(update.state.text)} "
            f"updates={update.state.updates}",
            flush=True,
        )
    return failures


def _run_eval(
    args: argparse.Namespace,
    *,
    config: Any,
    paths: Any,
    splits: Any,
    state: Any,
    notes_path: Path,
    output_dir: Path,
) -> int:
    try:
        seeds = list(splits.seeds(args.eval_split))[: args.limit]
    except SealedSplitError as exc:
        raise SystemExit(str(exc)) from exc
    if not seeds:
        raise SystemExit("no evaluation seeds selected")
    if args.character.upper() not in splits.characters:
        raise SystemExit(
            f"character {args.character!r} is not in split manifest {splits.characters}"
        )
    if not state.text.strip():
        raise SystemExit(
            "bounded notes are empty; run with --phase all or --phase train first"
        )

    eval_dir = output_dir / "eval"
    eval_dir.mkdir(parents=True, exist_ok=True)
    current_hash = notes_sha256(state.text)
    batch_started = time.perf_counter()

    def run_seed(seed: int) -> dict[str, Any]:
        summary_path = eval_dir / f"seed-{seed}.json"
        existing = _load_summary(summary_path)
        if (
            not args.force
            and existing is not None
            and not existing.get("error")
            and existing.get("result_name") in {"WIN", "LOSS"}
            and _notes_hash(existing) == current_hash
            and "furthest_floor" in existing
        ):
            print(
                f"[eval {seed}] skip completed ({existing.get('result_name')}, "
                f"decisions={existing.get('decisions')})",
                flush=True,
            )
            return existing
        print(f"[eval {seed}] start", flush=True)
        try:
            result = run_llm_episode(
                config,
                paths,
                character=args.character,
                seed=seed,
                ascension=splits.ascension if args.ascension is None else args.ascension,
                max_decisions=args.max_decisions,
                output_log=eval_dir / f"seed-{seed}.jsonl",
                action_protocol="json",
                notes=state.text,
                progress=lambda message, seed=seed: print(
                    f"[eval {seed}] {message}", flush=True
                ),
            )
        except Exception as exc:  # noqa: BLE001 - keep the batch resumable
            result = {
                "seed": seed,
                "error": f"{type(exc).__name__}: {exc}",
                "result_name": "ERROR",
            }
        _write_json(summary_path, result)
        print(
            f"[eval {seed}] done result={result.get('result_name')} "
            f"decisions={result.get('decisions')} error={result.get('error')}",
            flush=True,
        )
        return result

    summaries: list[dict[str, Any]] = []
    try:
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = {pool.submit(run_seed, seed): seed for seed in seeds}
            for future in as_completed(futures):
                future.result()
    finally:
        summaries = []
        for seed in seeds:
            summary = _load_summary(eval_dir / f"seed-{seed}.json")
            if summary is not None:
                summaries.append(summary)
        aggregate = aggregate_summaries(summaries, seeds=seeds)
        aggregate["split"] = args.eval_split
        aggregate["character"] = args.character.upper()
        aggregate["ascension"] = (
            splits.ascension if args.ascension is None else args.ascension
        )
        aggregate["action_protocol"] = "json"
        aggregate["batch_elapsed_seconds"] = round(
            time.perf_counter() - batch_started, 3
        )
        aggregate["output_dir"] = str(output_dir)
        aggregate["notes"] = {
            "path": str(notes_path),
            "chars": len(state.text),
            "sha256": current_hash,
            "updates": state.updates,
            "train_seeds": list(state.train_seeds),
            "training_cost": _notes_training_cost(state),
        }
        _write_json(output_dir / "aggregate.json", aggregate)
        print(json.dumps(aggregate, ensure_ascii=False, indent=2), flush=True)

    complete = {int(row.get("seed", -1)) for row in summaries if not row.get("error")}
    return 0 if all(seed in complete for seed in seeds) else 1


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    _check_episode_args(args)
    config = load_config(args.config)
    splits = load_data_splits()
    paths = resolve_runtime_paths(config)
    output_dir = (
        args.output_dir
        or REPO_ROOT / "artifacts" / "llm-eval" / "m1-04-bounded-notes"
    )
    output_dir = output_dir.expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    notes_path = (args.notes or (output_dir / "notes.json")).expanduser().resolve()
    state = load_notes_state(notes_path, default_max_chars=args.max_notes_chars)
    if state.max_chars != args.max_notes_chars:
        # Keep an explicitly supplied budget authoritative for this run.
        state.max_chars = int(args.max_notes_chars)
    if args.ascension is not None and args.ascension != splits.ascension:
        raise SystemExit(
            f"--ascension {args.ascension} disagrees with split manifest "
            f"{splits.ascension}"
        )

    failures = 0
    if args.phase in {"train", "all"}:
        train_failures = _run_train(
            args,
            config=config,
            paths=paths,
            splits=splits,
            state=state,
            notes_path=notes_path,
            output_dir=output_dir,
        )
        failures += train_failures
        if train_failures:
            print(
                f"training incomplete ({train_failures} failed); "
                "evaluation skipped",
                flush=True,
            )
            return 1
    if args.phase in {"eval", "all"}:
        failures += _run_eval(
            args,
            config=config,
            paths=paths,
            splits=splits,
            state=state,
            notes_path=notes_path,
            output_dir=output_dir,
        )
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
