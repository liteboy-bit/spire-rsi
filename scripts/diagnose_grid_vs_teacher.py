"""Compare policy-grid choices with SpireNet greedy choices on the same frames.

This is a diagnostic/teacher-data utility only: the SpireNet policy runs in a
separate local process and its decisions are logged as labels. The H grid does
not load teacher weights at evaluation time.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

from spire_rsi.baselines.spirenet import (
    SpireNetBaseline,
    _host_env,
    resolve_runtime_paths,
)
from spire_rsi.config import load_config
from spire_rsi.llm.policy_grid import PolicyGrid
from spire_rsi.llm.run_plan import default_run_plan
from spire_rsi.llm.spire_obs import KIND_NAMES, PublicFrameRenderer


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", nargs="+", type=int, default=[2000])
    parser.add_argument("--ascension", type=int, default=10)
    parser.add_argument(
        "--out", default="artifacts/llm-eval/grid-vs-teacher.jsonl"
    )
    args = parser.parse_args()
    paths = resolve_runtime_paths(load_config())
    renderer = PublicFrameRenderer(paths)
    grid = PolicyGrid(renderer)
    plan = default_run_plan()
    baseline = SpireNetBaseline(paths, "IRONCLAD")
    engine = baseline.create_engine()
    host_config = baseline._host_config_cls(
        command=(str(paths.host_dist / "SpireHost.exe"), "--serve"),
        cwd=str(Path.cwd() / "vendor" / "spirenet"),
        env=_host_env(paths.game_dir),
        start_timeout=180.0,
        reset_timeout=180.0,
        step_timeout=30.0,
        verify_hashes=True,
        expected_hashes=(renderer.vocab.hash, renderer.catalog.hash),
        name="grid-teacher-diagnostic",
        transport="stdio",
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as handle:
        for seed in args.seeds:
            stats = Counter()
            started = time.perf_counter()
            prev_action = -1
            req_id = 0
            with baseline._host_process_cls(host_config) as host:
                frame = host.reset(
                    seed,
                    [baseline.character_id],
                    ascension=args.ascension,
                    flags=int(baseline.model.reset_flags),
                )
                while not frame.is_terminal:
                    req_id += 1
                    observation, labels = renderer.render(frame)
                    from spire.schema import G  # type: ignore

                    kind = int(frame.gvals[G.KIND])
                    grid_decision = grid.select(
                        frame,
                        KIND_NAMES.get(kind, str(kind)),
                        plan,
                        labels,
                    )
                    response = engine.infer(
                        req_id=req_id,
                        game=f"grid-teacher-{seed}",
                        frame_bytes=bytes(frame.payload),
                        prev_action=prev_action,
                        peek=False,
                    )
                    candidates = [
                        item
                        for item in response.get("actions", [])
                        if not item.get("banned") and float(item.get("prob", 0.0)) > 0.0
                    ]
                    if not candidates:
                        raise RuntimeError("teacher returned no selectable action")
                    teacher = int(max(candidates, key=lambda item: item["prob"])["row"])
                    stats["decisions"] += 1
                    stats["agree" if teacher == grid_decision.action else "disagree"] += 1
                    handle.write(
                        json.dumps(
                            {
                                "seed": seed,
                                "step": int(frame.step_id),
                                "kind": KIND_NAMES.get(kind, str(kind)),
                                "teacher_action": teacher,
                                "teacher_label": labels[teacher],
                                "teacher_prob": float(
                                    next(
                                        (item["prob"] for item in candidates if item["row"] == teacher),
                                        0.0,
                                    )
                                ),
                                "grid_action": grid_decision.action,
                                "grid_label": labels[grid_decision.action],
                                "grid_score": grid_decision.score,
                                "grid_reason": grid_decision.reason,
                                "grid_cell": grid_decision.cell,
                                "observation": observation,
                                "labels": labels,
                            }
                        )
                        + "\n"
                    )
                    frame = host.step(teacher)
                    prev_action = teacher
            print(
                f"seed={seed} terminal={frame.is_terminal} "
                f"decisions={stats['decisions']} agree={stats['agree']} "
                f"disagree={stats['disagree']} "
                f"agree_rate={stats['agree']/max(1,stats['decisions']):.3f} "
                f"seconds={time.perf_counter()-started:.1f}",
                flush=True,
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
