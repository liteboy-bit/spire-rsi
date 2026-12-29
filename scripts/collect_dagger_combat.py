"""DAgger-style collection: grid policy visits states, teacher labels combat actions.

This is an offline policy-iteration experiment.  The grid chooses every action
(so the state distribution is the current policy's), while SpireNet is queried
only for labels/value on COMBAT decisions.  No SpireNet action is executed.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from spire_rsi.baselines.spirenet import (
    SpireNetBaseline,
    _host_env,
    resolve_runtime_paths,
)
from spire_rsi.config import load_config
from spire_rsi.llm.policy_grid import (
    PolicyGrid,
    combat_state_features,
)
from spire_rsi.llm.run_plan import RunPlan, default_run_plan
from spire_rsi.llm.spire_obs import KIND_NAMES, PublicFrameRenderer
from spire_rsi.splits import load_data_splits


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", nargs="+", type=int, required=True)
    parser.add_argument("--ascension", type=int, default=10)
    parser.add_argument("--out", required=True)
    parser.add_argument("--episode-log", default=None)
    parser.add_argument("--plan", default=None)
    args = parser.parse_args()
    allowed = set(load_data_splits().seeds("meta_train"))
    rejected = [seed for seed in args.seeds if seed not in allowed]
    if rejected:
        raise SystemExit(f"DAgger collection must use meta-train seeds only: {rejected}")

    paths = resolve_runtime_paths(load_config())
    renderer = PublicFrameRenderer(paths)
    grid = PolicyGrid(renderer)
    plan = (
        RunPlan.from_mapping(json.loads(Path(args.plan).read_text(encoding="utf-8")))
        if args.plan
        else default_run_plan()
    )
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
        name="dagger-combat-collect",
        transport="stdio",
    )
    groups: list[np.ndarray] = []
    chosen: list[int] = []
    probs: list[np.ndarray] = []
    seeds: list[int] = []
    steps: list[int] = []
    values: list[float] = []
    pwins: list[float] = []
    state_vectors: list[list[float]] = []
    episode_log = Path(args.episode_log) if args.episode_log else None
    if episode_log is not None:
        episode_log.parent.mkdir(parents=True, exist_ok=True)

    for seed in args.seeds:
        prev_action = -1
        req_id = 0
        steps_taken = 0
        collected = 0
        with baseline._host_process_cls(host_config) as host:
            frame = host.reset(
                seed,
                [baseline.character_id],
                ascension=args.ascension,
                flags=int(baseline.model.reset_flags),
            )
            while not frame.is_terminal:
                steps_taken += 1
                observation, labels = renderer.render(frame)
                from spire.schema import G  # type: ignore

                kind = int(frame.gvals[G.KIND])
                kind_name = KIND_NAMES.get(kind, str(kind))
                if kind_name == "COMBAT":
                    req_id += 1
                    response = engine.infer(
                        req_id=req_id,
                        game=f"dagger-combat-{seed}",
                        frame_bytes=bytes(frame.payload),
                        prev_action=prev_action,
                        peek=False,
                    )
                    action_rows = response.get("actions", [])
                    by_row = {int(item["row"]): item for item in action_rows}
                    candidates = [
                        item
                        for item in action_rows
                        if not item.get("banned") and float(item.get("prob", 0.0)) > 0.0
                    ]
                    if not candidates:
                        raise RuntimeError("teacher returned no selectable action")
                    teacher = int(max(candidates, key=lambda item: item["prob"])["row"])
                    state = grid._state(frame, plan)
                    contexts = grid.action_contexts(frame, labels)
                    group = np.asarray(
                        [
                            grid.combat_features(frame, state, context)
                            for context in contexts
                        ],
                        dtype=np.float32,
                    )
                    probability = np.asarray(
                        [
                            float(by_row.get(index, {}).get("prob", 0.0))
                            for index in range(len(contexts))
                        ],
                        dtype=np.float32,
                    )
                    groups.append(group)
                    chosen.append(teacher)
                    probs.append(probability)
                    seeds.append(seed)
                    steps.append(req_id)
                    values.append(float(response.get("value", 0.0)))
                    pwins.append(float(response.get("pwin", 0.0)))
                    state_vectors.append(combat_state_features(state))
                    collected += 1
                decision = grid.select(frame, kind_name, plan, labels)
                action = int(decision.action)
                frame = host.step(action)
                prev_action = action
        if episode_log is not None:
            with episode_log.open("a", encoding="utf-8") as handle:
                handle.write(
                    json.dumps(
                        {
                            "seed": seed,
                            "terminal": bool(frame.is_terminal),
                            "steps": steps_taken,
                            "decisions": collected,
                        }
                    )
                    + "\n"
                )

    width = max((group.shape[0] for group in groups), default=0)
    dim = int(groups[0].shape[1]) if groups else 0
    feature = np.zeros((len(groups), width, dim), dtype=np.float32)
    mask = np.zeros((len(groups), width), dtype=np.bool_)
    probability = np.zeros((len(groups), width), dtype=np.float32)
    for index, group in enumerate(groups):
        count = group.shape[0]
        feature[index, :count] = group
        mask[index, :count] = True
        probability[index, :count] = probs[index]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    arrays = {
        "feature": feature,
        "mask": mask,
        "chosen": np.asarray(chosen, dtype=np.int16),
        "probs": probability,
        "seeds": np.asarray(seeds, dtype=np.int32),
        "steps": np.asarray(steps, dtype=np.int32),
        "value": np.asarray(values, dtype=np.float32),
        "pwin": np.asarray(pwins, dtype=np.float32),
        "state": np.asarray(state_vectors, dtype=np.float32),
    }
    np.savez_compressed(out, **arrays)
    print(
        f"saved {len(groups)} DAgger COMBAT decisions, width={width}, dim={dim} -> {out}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
