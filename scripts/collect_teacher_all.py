"""Collect teacher decisions for every public decision kind.

The existing ``collect_teacher_combat.py`` only stores COMBAT or CARD_REWARD.
This collector is the data foundation for a dedicated low-level policy: it
records every decision kind, the public candidate labels, the teacher's full
probability distribution, shared state features, and optional entity hashes.

Only meta-train seeds are accepted.  Meta-val and test seeds stay untouched.
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path
from typing import Any

import numpy as np

from spire_rsi.baselines.spirenet import (
    DEFAULT_CHARACTERS,
    SpireNetBaseline,
    _host_env,
    resolve_runtime_paths,
)
from spire_rsi.config import load_config
from spire_rsi.llm.decision_features import (
    GENERIC_ACTION_FEATURE_COUNT,
    GENERIC_FEATURE_VERSION,
    generic_action_features,
)
from spire_rsi.llm.distilled_policy import (
    DistilledLowLevelPolicy,
    load_model_dir,
)
from spire_rsi.llm.entity_features import (
    ENTITY_FEATURE_COUNT,
    ENTITY_FEATURE_VERSION,
    entity_features,
)
from spire_rsi.llm.policy_grid import (
    PolicyGrid,
    combat_feature_names,
    combat_feature_names_v2,
    combat_state_features,
)
from spire_rsi.llm.run_plan import default_run_plan
from spire_rsi.llm.run_state import (
    RUN_STATE_FEATURE_VERSION,
    encode_run_state,
    extract_run_state,
    run_state_dim,
    run_state_summary,
)
from spire_rsi.llm.spire_obs import KIND_NAMES, PublicFrameRenderer
from spire_rsi.splits import load_data_splits


def _empty_kind_store() -> dict[str, Any]:
    return {
        "groups": [],
        "chosen": [],
        "probs": [],
        "seeds": [],
        "steps": [],
        "values": [],
        "pwins": [],
        "states": [],
        "entities": [],
    }


def _kind_feature_metadata(kind: str, combat_version: str = "v1") -> dict[str, Any]:
    if kind == "COMBAT":
        if combat_version == "v2":
            return {
                "feature_version": "combat-feature-v2",
                "feature_dim": len(combat_feature_names_v2()),
            }
        return {
            "feature_version": "combat-feature-v1",
            "feature_dim": len(combat_feature_names()),
        }
    return {
        "feature_version": GENERIC_FEATURE_VERSION,
        "feature_dim": GENERIC_ACTION_FEATURE_COUNT,
    }


def _save_kind(
    out_dir: Path,
    kind: str,
    store: dict[str, Any],
    *,
    entity_feature_version: str,
    combat_version: str = "v1",
) -> dict[str, Any]:
    if not store["groups"]:
        return {"decisions": 0, **_kind_feature_metadata(kind, combat_version)}
    width = max(group.shape[0] for group in store["groups"])
    metadata = _kind_feature_metadata(kind, combat_version)
    dim = int(metadata["feature_dim"])
    feature = np.zeros((len(store["groups"]), width, dim), dtype=np.float32)
    mask = np.zeros((len(store["groups"]), width), dtype=np.bool_)
    probability = np.zeros((len(store["groups"]), width), dtype=np.float32)
    for index, group in enumerate(store["groups"]):
        count = group.shape[0]
        feature[index, :count] = group
        mask[index, :count] = True
        probability[index, :count] = store["probs"][index]
    arrays = {
        "feature": feature,
        "mask": mask,
        "chosen": np.asarray(store["chosen"], dtype=np.int16),
        "probs": probability,
        "seeds": np.asarray(store["seeds"], dtype=np.int32),
        "steps": np.asarray(store["steps"], dtype=np.int32),
        "value": np.asarray(store["values"], dtype=np.float32),
        "pwin": np.asarray(store["pwins"], dtype=np.float32),
        "state": np.asarray(store["states"], dtype=np.float32),
        "feature_version": np.asarray(metadata["feature_version"]),
        "kind": np.asarray(kind),
    }
    if entity_feature_version != "none":
        arrays["entity"] = np.asarray(store["entities"], dtype=np.float32)
        arrays["entity_features"] = np.asarray(entity_feature_version)
    path = out_dir / f"{kind}.npz"
    np.savez_compressed(path, **arrays)
    return {
        "decisions": len(store["groups"]),
        "width": width,
        "file": str(path),
        **metadata,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", nargs="+", type=int, required=True)
    parser.add_argument("--ascension", type=int, default=10)
    parser.add_argument(
        "--character",
        choices=list(DEFAULT_CHARACTERS),
        default="IRONCLAD",
    )
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--episode-log", default=None)
    parser.add_argument("--decision-log", default=None)
    parser.add_argument(
        "--model-dir",
        default=None,
        help=(
            "Execute with DistilledLowLevelPolicy from this directory "
            "instead of the heuristic grid."
        ),
    )
    parser.add_argument(
        "--entity-features",
        choices=["none", ENTITY_FEATURE_VERSION],
        default=ENTITY_FEATURE_VERSION,
    )
    parser.add_argument(
        "--combat-feature-version",
        choices=["v1", "v2"],
        default="v1",
    )
    parser.add_argument(
        "--execute-teacher",
        action="store_true",
        help=(
            "Execute the SpireNet teacher action instead of the student. "
            "Used to collect successful offline trajectories; not a runtime mode."
        ),
    )
    parser.add_argument(
        "--run-state-log",
        default=None,
        help="Optional JSONL for run-state embedding rows.",
    )
    parser.add_argument(
        "--action-noise",
        type=float,
        default=0.0,
        help=(
            "With --execute-teacher, choose a random legal action with this "
            "probability. Used to collect both winning and losing outcomes."
        ),
    )
    parser.add_argument(
        "--action-noise-seed",
        type=int,
        default=0,
        help=(
            "Offset for the action-noise RNG. Use different values to sample "
            "another exploratory trajectory for the same game seed."
        ),
    )
    args = parser.parse_args()

    allowed = set(load_data_splits().seeds("meta_train"))
    rejected = [seed for seed in args.seeds if seed not in allowed]
    if rejected:
        raise SystemExit(
            "all-decision teacher collection must use meta-train seeds only; "
            f"rejected non-meta-train seeds: {rejected}"
        )

    paths = resolve_runtime_paths(load_config())
    renderer = PublicFrameRenderer(paths)
    grid = PolicyGrid(renderer)
    plan = default_run_plan()
    executor: Any = (
        DistilledLowLevelPolicy(grid, load_model_dir(args.model_dir))
        if args.model_dir
        else grid
    )
    baseline = SpireNetBaseline(paths, args.character)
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
        name="teacher-all-collect",
        transport="stdio",
    )

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    episode_log = (
        Path(args.episode_log)
        if args.episode_log
        else out_dir / "episodes.jsonl"
    )
    decision_log = (
        Path(args.decision_log)
        if args.decision_log
        else out_dir / "decisions.jsonl"
    )
    episode_log.parent.mkdir(parents=True, exist_ok=True)
    decision_log.parent.mkdir(parents=True, exist_ok=True)
    decision_handle = decision_log.open("w", encoding="utf-8")
    run_state_log = (
        Path(args.run_state_log) if args.run_state_log else None
    )
    if run_state_log is not None:
        run_state_log.parent.mkdir(parents=True, exist_ok=True)
    run_state_handle = (
        run_state_log.open("w", encoding="utf-8")
        if run_state_log is not None
        else None
    )

    stores = {name: _empty_kind_store() for name in KIND_NAMES.values()}
    try:
        for seed in args.seeds:
            prev_action = -1
            req_id = 0
            noise_rng = random.Random(
                seed * 1000003 + int(args.action_noise_seed)
            )
            last_state: dict[str, Any] = {}
            per_kind = {name: 0 for name in KIND_NAMES.values()}
            with baseline._host_process_cls(host_config) as host:
                frame = host.reset(
                    seed,
                    [baseline.character_id],
                    ascension=args.ascension,
                    flags=int(baseline.model.reset_flags),
                )
                while not frame.is_terminal:
                    req_id += 1
                    _observation, labels = renderer.render(frame)
                    from spire.schema import G  # type: ignore

                    kind = int(frame.gvals[G.KIND])
                    kind_name = KIND_NAMES.get(kind, str(kind))
                    response = engine.infer(
                        req_id=req_id,
                        game=f"teacher-all-{seed}",
                        frame_bytes=bytes(frame.payload),
                        prev_action=prev_action,
                        peek=False,
                    )
                    action_rows = response.get("actions", [])
                    by_row = {
                        int(item["row"]): item for item in action_rows
                    }
                    candidates = [
                        item
                        for item in action_rows
                        if not item.get("banned")
                        and float(item.get("prob", 0.0)) > 0.0
                    ]
                    if not candidates and action_rows:
                        candidates = list(action_rows)
                    if not candidates:
                        raise RuntimeError(
                            f"teacher returned no legal action at seed={seed} "
                            f"step={req_id} kind={kind_name}"
                        )
                    teacher = int(
                        max(candidates, key=lambda item: item["prob"])["row"]
                    )
                    state = grid._state(frame, plan)
                    last_state = state
                    run_state = extract_run_state(frame, renderer)
                    run_vector, run_tokens = encode_run_state(
                        run_state, renderer
                    )
                    contexts = grid.action_contexts(frame, labels)
                    if kind_name == "COMBAT":
                        builder = (
                            grid.combat_features_v2
                            if args.combat_feature_version == "v2"
                            else grid.combat_features
                        )
                        rows = [
                            builder(frame, state, context)
                            for context in contexts
                        ]
                    else:
                        rows = [
                            generic_action_features(
                                grid, frame, state, context
                            )
                            for context in contexts
                        ]
                    group = np.asarray(rows, dtype=np.float32)
                    probability = np.asarray(
                        [
                            float(by_row.get(index, {}).get("prob", 0.0))
                            for index in range(len(contexts))
                        ],
                        dtype=np.float32,
                    )
                    store = stores[kind_name]
                    store["groups"].append(group)
                    store["chosen"].append(teacher)
                    store["probs"].append(probability)
                    store["seeds"].append(seed)
                    store["steps"].append(req_id)
                    store["values"].append(float(response.get("value", 0.0)))
                    store["pwins"].append(float(response.get("pwin", 0.0)))
                    store["states"].append(combat_state_features(state))
                    if args.entity_features != "none":
                        store["entities"].append(
                            entity_features(frame, renderer)
                        )
                    per_kind[kind_name] = per_kind.get(kind_name, 0) + 1
                    if args.execute_teacher:
                        student_action = teacher
                        if (
                            args.action_noise > 0.0
                            and len(labels) > 1
                            and noise_rng.random() < args.action_noise
                        ):
                            student_action = noise_rng.randrange(len(labels))
                    else:
                        student_decision = executor.select(
                            frame, kind_name, plan, labels
                        )
                        student_action = int(student_decision.action)
                    if not 0 <= student_action < len(labels):
                        raise RuntimeError(
                            f"student selected illegal action {student_action} at "
                            f"seed={seed} step={req_id} kind={kind_name}"
                        )
                    decision_handle.write(
                        json.dumps(
                            {
                                "seed": seed,
                                "step": req_id,
                                "kind": kind_name,
                                "labels": list(labels),
                                "chosen": teacher,
                                "teacher_label": (
                                    labels[teacher]
                                    if 0 <= teacher < len(labels)
                                    else ""
                                ),
                                "student_action": student_action,
                                "student_label": labels[student_action],
                                "probs": probability.tolist(),
                                "value": float(response.get("value", 0.0)),
                                "pwin": float(response.get("pwin", 0.0)),
                                "floor": int(state.get("total_floor", 0)),
                                "hp_fraction": float(
                                    state.get("hp_fraction", 0.0)
                                ),
                                "gold": int(state.get("gold", 0)),
                                "deck_count": int(state.get("deck_count", 0)),
                                "act_index": int(state.get("act_index", 0)),
                            },
                            ensure_ascii=False,
                        )
                        + "\n"
                    )
                    if run_state_handle is not None:
                        run_state_handle.write(
                            json.dumps(
                                {
                                    "seed": seed,
                                    "step": req_id,
                                    "kind": kind_name,
                                    "feature_version": RUN_STATE_FEATURE_VERSION,
                                    "vector": run_vector.tolist(),
                                    "tokens": run_tokens,
                                    "summary": run_state_summary(run_state),
                                    "value": float(response.get("value", 0.0)),
                                    "pwin": float(response.get("pwin", 0.0)),
                                    "floor": int(
                                        state.get("total_floor", 0)
                                    ),
                                    "chosen": teacher,
                                },
                                ensure_ascii=False,
                            )
                            + "\n"
                        )
                    frame = host.step(student_action)
                    prev_action = student_action
            episode_record = {
                "seed": seed,
                "terminal": bool(frame.is_terminal),
                "steps": req_id,
                "decisions": per_kind,
                "final_floor": int(last_state.get("total_floor", 0)),
                "final_hp_fraction": float(
                    last_state.get("hp_fraction", 0.0)
                ),
                "final_act": int(last_state.get("act_index", 0)),
                "result": int(frame.result),
                "execute_teacher": bool(args.execute_teacher),
                "character": args.character,
                "action_noise": float(args.action_noise),
                "action_noise_seed": int(args.action_noise_seed),
            }
            with episode_log.open("a", encoding="utf-8") as handle:
                handle.write(
                    json.dumps(episode_record, ensure_ascii=False) + "\n"
                )
            print(
                f"seed={seed} terminal={frame.is_terminal} steps={req_id} "
                f"floor={episode_record['final_floor']} "
                f"decisions={sum(per_kind.values())}",
                flush=True,
            )
    finally:
        decision_handle.close()
        if run_state_handle is not None:
            run_state_handle.close()

    report: dict[str, Any] = {
        "schema": "spire-teacher-all-v1",
        "seeds": list(args.seeds),
        "ascension": args.ascension,
        "entity_features": args.entity_features,
        "state_dim": len(combat_state_features({})),
        "entity_dim": (
            ENTITY_FEATURE_COUNT if args.entity_features != "none" else 0
        ),
        "run_state_feature_version": RUN_STATE_FEATURE_VERSION,
        "run_state_dim": run_state_dim(),
        "execute_teacher": bool(args.execute_teacher),
        "kinds": {},
    }
    for kind, store in stores.items():
        if not store["groups"]:
            continue
        report["kinds"][kind] = _save_kind(
            out_dir,
            kind,
            store,
            entity_feature_version=args.entity_features,
            combat_version=args.combat_feature_version,
        )
    report_path = out_dir / "metadata.json"
    report_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    total = sum(item["decisions"] for item in report["kinds"].values())
    print(f"saved {total} decisions across {len(report['kinds'])} kinds -> {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
