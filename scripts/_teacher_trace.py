"""Temporary: log SpireNet greedy trajectory for side-by-side inspection."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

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
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--out", required=True)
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
        name="teacher-trace",
        transport="stdio",
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    prev_action = -1
    req_id = 0
    with out.open("w", encoding="utf-8") as handle, baseline._host_process_cls(
        host_config
    ) as host:
        frame = host.reset(
            args.seed,
            [baseline.character_id],
            ascension=10,
            flags=int(baseline.model.reset_flags),
        )
        while not frame.is_terminal:
            req_id += 1
            observation, labels = renderer.render(frame)
            from spire.schema import G  # type: ignore

            kind = int(frame.gvals[G.KIND])
            kind_name = KIND_NAMES.get(kind, str(kind))
            response = engine.infer(
                req_id=req_id,
                game=f"teacher-trace-{args.seed}",
                frame_bytes=bytes(frame.payload),
                prev_action=prev_action,
                peek=False,
            )
            candidates = [
                item
                for item in response.get("actions", [])
                if not item.get("banned") and float(item.get("prob", 0.0)) > 0.0
            ]
            teacher = int(max(candidates, key=lambda item: item["prob"])["row"])
            state = grid._state(frame, plan)
            decision = grid.select(frame, kind_name, plan, labels)
            handle.write(
                json.dumps(
                    {
                        "seed": args.seed,
                        "step": int(frame.step_id),
                        "kind": kind_name,
                        "teacher_action": teacher,
                        "teacher_label": labels[teacher],
                        "grid_label": labels[decision.action],
                        "grid_score": decision.score,
                        "grid_reason": decision.reason,
                        "observation": observation,
                        "state": {
                            "hp": state["hp"],
                            "enemy_priority": state["enemy_priority"],
                            "enemy_enrage": state["enemy_enrage"],
                            "enemy_scaling": state["enemy_scaling"],
                        },
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
            frame = host.step(teacher)
            prev_action = teacher
    print("terminal", frame.is_terminal, "steps", req_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
