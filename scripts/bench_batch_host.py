"""M0-06: batch SpireHost throughput benchmark.

The benchmark uses a deterministic non-LLM policy (first legal action) so the
number measures host transport, rollout stepping and process overhead without
LLM latency.  The same wrapper can host any policy later.

Run from the repository root:
    python scripts/bench_batch_host.py --seeds 11 12 13 14 --batch-size 4
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path
from typing import Any

import psutil

from spire_rsi.baselines.spirenet import RESULT_NAMES, resolve_runtime_paths
from spire_rsi.config import REPO_ROOT, load_config
from spire_rsi.envs.spire_host_batch import SpireHostBatchEnv


def _first_legal_action(frame: Any, S: Any) -> int:
    """Return action row 0, the deterministic first-legal baseline policy."""

    actions = frame.tables[int(S.Table.ACTIONS)]
    n = int(actions.shape[0])
    if n <= 0:
        raise RuntimeError("non-terminal frame has no legal actions")
    return 0


def _memory_snapshot() -> dict[str, float]:
    try:
        proc = psutil.Process()
        own = proc.memory_info().rss
        children = proc.children(recursive=True)
        child_rss = 0
        for child in children:
            try:
                child_rss += child.memory_info().rss
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        return {
            "benchmark_rss_mb": round(own / (1024 * 1024), 3),
            "children_rss_mb": round(child_rss / (1024 * 1024), 3),
            "total_rss_mb": round((own + child_rss) / (1024 * 1024), 3),
            "children_count": float(len(children)),
        }
    except Exception:
        return {}


def run_benchmark(
    *,
    seeds: list[int],
    batch_size: int,
    character: str,
    ascension: int,
    flags: int,
    workers: int,
    max_decisions: int,
    output: Path,
) -> dict[str, Any]:
    cfg = load_config()
    paths = resolve_runtime_paths(cfg)
    # Resolve S only after the host vendor path has been added by the env.
    env = SpireHostBatchEnv(
        paths,
        character=character,
        ascension=ascension,
        flags=flags,
        workers=workers,
    )
    import spire.schema as S  # type: ignore

    batch_size = max(1, min(int(batch_size), len(seeds)))
    pending = list(seeds)
    initial = [pending.pop(0) for _ in range(batch_size)]
    results: list[dict[str, Any]] = []
    step_batches = 0
    max_memory: dict[str, float] = {}
    started = time.perf_counter()

    try:
        env.reset_many(initial)

        def observe_memory() -> None:
            nonlocal max_memory
            snap = _memory_snapshot()
            if snap.get("total_rss_mb", 0) >= max_memory.get("total_rss_mb", 0):
                max_memory = snap

        observe_memory()
        while any(slot is not None for slot in env.slots):
            slots = env.slots
            actions: list[int | None] = []
            for slot in slots:
                if slot is None or slot.terminal:
                    actions.append(None)
                else:
                    actions.append(_first_legal_action(slot.frame, S))
            frames = env.step_many(actions)
            step_batches += 1

            if step_batches <= 5 or step_batches % 50 == 0:
                observe_memory()

            for index, slot in enumerate(env.slots):
                if slot is None:
                    continue
                frame = frames[index]
                if frame is None:
                    continue
                truncated = slot.decisions >= max_decisions and not slot.terminal
                if not slot.terminal and not truncated:
                    continue
                results.append(
                    {
                        "seed": slot.seed,
                        "decisions": slot.decisions,
                        "terminal": bool(slot.terminal),
                        "truncated": bool(truncated),
                        "result": RESULT_NAMES.get(int(getattr(frame, "result", 0)), "UNKNOWN"),
                    }
                )
                env.release([index])
                if pending:
                    env.reset_at(index, pending.pop(0))
    finally:
        final_memory = _memory_snapshot()
        env.close()
        elapsed = time.perf_counter() - started
        if final_memory.get("total_rss_mb", 0) >= max_memory.get("total_rss_mb", 0):
            max_memory = final_memory

    total_decisions = sum(item["decisions"] for item in results)
    complete_games = sum(1 for item in results if item["terminal"])
    truncated_games = sum(1 for item in results if item["truncated"])
    decision_counts = [item["decisions"] for item in results]
    summary: dict[str, Any] = {
        "benchmark": "m0-06-spirehost-batch",
        "transport": "SpireHost stdio subprocesses",
        "policy": "first_legal",
        "character": character.upper(),
        "ascension": int(ascension),
        "flags": int(flags),
        "batch_size": batch_size,
        "workers": int(workers),
        "seeds": [int(seed) for seed in seeds],
        "games_started": len(results),
        "games_completed": complete_games,
        "games_truncated": truncated_games,
        "games_per_hour": round(complete_games / elapsed * 3600, 3) if elapsed else 0.0,
        "total_decisions": total_decisions,
        "decisions_per_second": round(total_decisions / elapsed, 3) if elapsed else 0.0,
        "wall_seconds": round(elapsed, 3),
        "mean_decisions_per_game": (
            round(statistics.mean(decision_counts), 2) if decision_counts else 0.0
        ),
        "median_decisions_per_game": (
            round(statistics.median(decision_counts), 2) if decision_counts else 0.0
        ),
        "step_batches": step_batches,
        "max_memory": max_memory,
        "final_memory": final_memory,
        "results": results,
        "note": (
            "first_legal policy; no LLM calls. See A10 LLM run for 98 requests over 92 decisions."
        ),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", nargs="+", type=int, default=[11, 12, 13, 14])
    parser.add_argument("--batch-size", type=int, default=4)
    parser.add_argument("--character", default="IRONCLAD")
    parser.add_argument("--ascension", type=int, default=None)
    parser.add_argument("--flags", type=int, default=None)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--max-decisions", type=int, default=5000)
    parser.add_argument(
        "--output",
        type=Path,
        default=REPO_ROOT / "artifacts" / "throughput" / "batch-benchmark.json",
    )
    args = parser.parse_args(argv)
    cfg = load_config()
    ascension = args.ascension if args.ascension is not None else cfg.eval.ascension
    flags = args.flags if args.flags is not None else cfg.runtime.reset_flags
    summary = run_benchmark(
        seeds=args.seeds,
        batch_size=args.batch_size,
        character=args.character,
        ascension=ascension,
        flags=flags,
        workers=args.workers,
        max_decisions=args.max_decisions,
        output=args.output,
    )
    print(
        json.dumps(
            {k: v for k, v in summary.items() if k != "results"},
            ensure_ascii=False,
            indent=2,
        )
    )
    print(f"wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
