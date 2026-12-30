"""Run the M1-03 zero-shot baseline over a non-sealed data split.

The runner is resumable: every seed has an atomic per-episode summary file, and
the aggregate is rebuilt from those files at the end.  A sealed split is never
accepted because seeds are obtained through the RSI split loader with its
default access level.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from spire_rsi.baselines.spirenet import SpireNetBaseline, resolve_runtime_paths  # noqa: E402
from spire_rsi.config import REPO_ROOT, load_config  # noqa: E402
from spire_rsi.eval_stats import aggregate_summaries  # noqa: E402
from spire_rsi.harness.runtime import (  # noqa: E402
    HarnessRuntimeError,
    load_harness_artifact,
    resolve_observation_mode,
)
from spire_rsi.llm.macro import MacroPolicy, SpireNetExecutor  # noqa: E402
from spire_rsi.llm.spire_episode import run_llm_episode  # noqa: E402
from spire_rsi.llm.spire_obs import KIND_NAMES  # noqa: E402
from spire_rsi.llm.strategy import StrategyConfig, plan_hash  # noqa: E402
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


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(REPO_ROOT / "configs" / "dsh-volcano-gateway.yaml"))
    parser.add_argument("--split", default="meta-val", help="non-sealed split name")
    parser.add_argument("--character", default="IRONCLAD")
    parser.add_argument("--ascension", type=int, default=None)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--limit", type=int, default=None, help="evaluate first N split seeds")
    parser.add_argument(
        "--seeds",
        nargs="+",
        type=int,
        default=None,
        help="explicit non-sealed seeds from the chosen split (overrides --limit)",
    )
    parser.add_argument("--max-decisions", type=int, default=None)
    parser.add_argument(
        "--action-format",
        choices=["json", "legacy-text"],
        default="json",
    )
    parser.add_argument(
        "--observation-mode",
        choices=["default", "full_public_cards"],
        default=None,
    )
    parser.add_argument(
        "--harness-artifact",
        type=Path,
        default=None,
        help="M2-05 harness artifact JSON; requires --harness-arm",
    )
    parser.add_argument(
        "--macro-executor",
        choices=["none", "spirenet"],
        default="none",
        help="delegate non-selected decision kinds to a local low-latency executor",
    )
    parser.add_argument(
        "--macro-llm-kinds",
        default="CARD_REWARD,EVENT,SHOP,REST",
        help="comma-separated KIND_NAMES where the LLM remains the decision maker",
    )
    parser.add_argument("--harness-arm", choices=["D", "E"], default=None)
    parser.add_argument(
        "--strategy-mode",
        choices=["none", "grid", "llm"],
        default="none",
        help="H arm: none (legacy), grid (A0/A1 policy grid), llm (H strategic LLM + grid)",
    )
    parser.add_argument(
        "--strategy-max-calls",
        type=int,
        default=12,
        help="hard strategic LLM call cap per game (maximum 12)",
    )
    parser.add_argument(
        "--strategy-fixed-plan",
        type=Path,
        default=None,
        help="JSON RunPlan used as the initial/fixed plan (A1)",
    )
    parser.add_argument("--strategy-low-confidence", type=float, default=0.35)
    parser.add_argument("--strategy-reserve", type=int, default=3)
    parser.add_argument(
        "--low-level-model-dir",
        type=Path,
        default=None,
        help="H low-level distilled policy model directory (teacher-assisted)",
    )
    parser.add_argument(
        "--concept-model",
        type=Path,
        default=None,
        help="H concept value model JSON used as a strategic signal",
    )
    parser.add_argument(
        "--concept-low-win",
        type=float,
        default=None,
        help="trigger a strategic call when concept P(win) <= this threshold",
    )
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--force", action="store_true", help="rerun successful seeds")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.workers < 1:
        raise SystemExit("--workers must be >= 1")
    if args.limit is not None and args.limit < 1:
        raise SystemExit("--limit must be >= 1")
    if args.harness_artifact is None and args.harness_arm is not None:
        raise SystemExit("--harness-arm requires --harness-artifact")
    if args.harness_artifact is not None and args.harness_arm is None:
        raise SystemExit("--harness-artifact requires --harness-arm")
    macro_llm_kinds = sorted(
        {part.strip().upper() for part in args.macro_llm_kinds.split(",") if part.strip()}
    )
    if args.macro_executor != "none":
        if not macro_llm_kinds:
            raise SystemExit("--macro-llm-kinds must name at least one decision kind")
        unknown_kinds = set(macro_llm_kinds) - set(KIND_NAMES.values())
        if unknown_kinds:
            raise SystemExit(
                f"unknown --macro-llm-kinds entries: {', '.join(sorted(unknown_kinds))}"
            )
    artifact = None
    if args.harness_artifact is not None:
        try:
            artifact = load_harness_artifact(args.harness_artifact)
            effective_observation_mode = resolve_observation_mode(
                artifact, args.observation_mode
            )
        except HarnessRuntimeError as exc:
            raise SystemExit(str(exc)) from exc
    else:
        effective_observation_mode = args.observation_mode or "default"

    if args.strategy_max_calls < 0 or args.strategy_max_calls > 12:
        raise SystemExit("--strategy-max-calls must be between 0 and 12")
    if args.strategy_reserve < 0:
        raise SystemExit("--strategy-reserve must be >= 0")
    if not 0.0 <= args.strategy_low_confidence <= 1.0:
        raise SystemExit("--strategy-low-confidence must be in [0, 1]")
    if args.concept_low_win is not None and not 0.0 <= args.concept_low_win <= 1.0:
        raise SystemExit("--concept-low-win must be in [0, 1]")
    strategy_config = None
    if args.strategy_mode != "none":
        if args.macro_executor != "none":
            raise SystemExit("--strategy-mode is exclusive with --macro-executor")
        if args.harness_artifact is not None:
            raise SystemExit("--strategy-mode is exclusive with --harness-artifact")
    if args.strategy_fixed_plan is not None:
        if args.strategy_mode == "none":
            raise SystemExit("--strategy-fixed-plan requires --strategy-mode")
        try:
            fixed_plan = json.loads(
                args.strategy_fixed_plan.read_text(encoding="utf-8")
            )
        except (OSError, json.JSONDecodeError) as exc:
            raise SystemExit(f"cannot read --strategy-fixed-plan: {exc}") from exc
        if not isinstance(fixed_plan, dict):
            raise SystemExit("--strategy-fixed-plan must contain a JSON object")
        try:
            strategy_config = StrategyConfig(
                mode=args.strategy_mode,
                max_calls_per_game=args.strategy_max_calls,
                reserve_for_mandatory=args.strategy_reserve,
                low_confidence_threshold=args.strategy_low_confidence,
                fixed_plan=fixed_plan,
                low_level_model_dir=(
                    str(args.low_level_model_dir)
                    if args.low_level_model_dir is not None
                    else None
                ),
                concept_model_path=(
                    str(args.concept_model)
                    if args.concept_model is not None
                    else None
                ),
                concept_low_win_threshold=args.concept_low_win,
            )
            strategy_plan_hash = plan_hash(strategy_config.initial_plan())
        except Exception as exc:  # noqa: BLE001 - report invalid initial plan cleanly
            raise SystemExit(f"invalid strategy fixed plan: {exc}") from exc
    elif args.strategy_mode != "none":
        strategy_config = StrategyConfig(
            mode=args.strategy_mode,
            max_calls_per_game=args.strategy_max_calls,
            reserve_for_mandatory=args.strategy_reserve,
            low_confidence_threshold=args.strategy_low_confidence,
            low_level_model_dir=(
                str(args.low_level_model_dir)
                if args.low_level_model_dir is not None
                else None
            ),
            concept_model_path=(
                str(args.concept_model)
                if args.concept_model is not None
                else None
            ),
            concept_low_win_threshold=args.concept_low_win,
        )
        strategy_plan_hash = plan_hash(strategy_config.initial_plan())
    else:
        strategy_plan_hash = None

    config = load_config(args.config)
    splits = load_data_splits()
    try:
        split_seeds = list(splits.seeds(args.split))
        if args.seeds is not None:
            allowed = set(split_seeds)
            unknown = [seed for seed in args.seeds if seed not in allowed]
            if unknown:
                raise SystemExit(
                    f"seeds not in split {args.split}: {unknown}"
                )
            seeds = list(dict.fromkeys(args.seeds))
        else:
            seeds = split_seeds[: args.limit]
    except SealedSplitError as exc:
        raise SystemExit(str(exc)) from exc
    if not seeds:
        raise SystemExit("no seeds selected")
    if args.character.upper() not in splits.characters:
        raise SystemExit(
            f"character {args.character!r} is not in split manifest {splits.characters}"
        )
    if args.ascension is not None and args.ascension != splits.ascension:
        raise SystemExit(
            f"--ascension {args.ascension} disagrees with split manifest {splits.ascension}"
        )

    if args.strategy_mode != "none":
        plan_label = "fixed" if args.strategy_fixed_plan is not None else "default"
        default_output = (
            REPO_ROOT
            / "artifacts"
            / "llm-eval"
            / f"h-{args.strategy_mode}-{plan_label}-{args.split}"
        )
    elif args.macro_executor != "none":
        arm_label = (
            f"{args.harness_arm.lower()}-{artifact.version}"
            if artifact is not None
            else "seed"
        )
        kind_label = "-".join(kind.lower() for kind in macro_llm_kinds)
        default_output = (
            REPO_ROOT
            / "artifacts"
            / "llm-eval"
            / f"m2-06-{args.macro_executor}-{arm_label}-{kind_label}-{args.split}"
        )
    elif artifact is not None:
        default_output = (
            REPO_ROOT
            / "artifacts"
            / "llm-eval"
            / f"m2-05-{args.harness_arm.lower()}-{artifact.version}-{args.split}"
        )
    elif effective_observation_mode == "full_public_cards":
        default_output = REPO_ROOT / "artifacts" / "llm-eval" / "m1-08-b2-meta-val-json"
    else:
        default_output = REPO_ROOT / "artifacts" / "llm-eval" / "m1-03-meta-val-json"
    output_dir = args.output_dir or default_output
    output_dir = output_dir.expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    for seed in seeds:
        existing = (
            _load_summary(output_dir / f"seed-{seed}.json")
            if (output_dir / f"seed-{seed}.json").is_file()
            else None
        )
        if existing is None:
            continue
        existing_policy = existing.get("policy")
        existing_mode = (
            existing_policy.get("observation_mode", "default")
            if isinstance(existing_policy, dict)
            else "default"
        )
        if existing_mode != effective_observation_mode:
            raise SystemExit(
                f"seed summary {output_dir / f'seed-{seed}.json'} has "
                f"observation_mode={existing_mode!r}, refusing to overwrite with "
                f"{effective_observation_mode!r}"
            )
        existing_harness = (
            existing_policy.get("harness_version") if isinstance(existing_policy, dict) else None
        )
        desired_harness = artifact.version if artifact is not None else None
        if existing_harness != desired_harness:
            raise SystemExit(
                f"seed summary {output_dir / f'seed-{seed}.json'} has "
                f"harness_version={existing_harness!r}, refusing to overwrite with "
                f"{desired_harness!r}"
            )
        existing_macro = (
            existing.get("macro") if isinstance(existing, dict) else None
        )
        if args.macro_executor == "none":
            if isinstance(existing_macro, dict):
                raise SystemExit(
                    f"seed summary {output_dir / f'seed-{seed}.json'} is a macro run; "
                    "use the same --macro-executor and --macro-llm-kinds"
                )
        else:
            if not isinstance(existing_macro, dict):
                raise SystemExit(
                    f"seed summary {output_dir / f'seed-{seed}.json'} has no macro "
                    "metadata; refusing to mix a macro run into a plain LLM directory"
                )
            if (
                existing_macro.get("mode") != "spirenet_executor"
                or existing_macro.get("llm_kinds") != macro_llm_kinds
            ):
                raise SystemExit(
                    f"seed summary {output_dir / f'seed-{seed}.json'} has "
                    f"macro={existing_macro!r}, refusing to overwrite with "
                    f"executor={args.macro_executor!r} kinds={macro_llm_kinds!r}"
                )
        existing_strategy = existing.get("strategy")
        if strategy_config is None:
            if isinstance(existing_strategy, dict):
                raise SystemExit(
                    f"seed summary {output_dir / f'seed-{seed}.json'} is a strategy run; "
                    "use the same --strategy-mode and plan"
                )
        else:
            if not isinstance(existing_strategy, dict):
                raise SystemExit(
                    f"seed summary {output_dir / f'seed-{seed}.json'} has no strategy "
                    "metadata; refusing to mix strategy and legacy runs"
                )
            if (
                existing_strategy.get("mode") != strategy_config.mode
                or existing_strategy.get("initial_plan_hash") != strategy_plan_hash
                or existing_strategy.get("max_calls_per_game")
                != strategy_config.effective_max_calls
            ):
                raise SystemExit(
                    f"seed summary {output_dir / f'seed-{seed}.json'} has "
                    f"strategy={existing_strategy!r}, refusing to overwrite with "
                    f"mode={strategy_config.mode!r} plan_hash={strategy_plan_hash!r}"
                )
    paths = resolve_runtime_paths(config)
    protocol = "json" if args.action_format == "json" else "legacy_text"
    batch_started = time.perf_counter()
    macro_local = threading.local()

    def macro_policy_for_thread() -> MacroPolicy | None:
        if args.macro_executor == "none":
            return None
        baseline = getattr(macro_local, "baseline", None)
        if baseline is None:
            baseline = SpireNetBaseline(
                paths,
                args.character,
                log_dir=output_dir / "macro-engine",
            )
            macro_local.baseline = baseline
        return MacroPolicy(
            llm_kinds=frozenset(macro_llm_kinds),
            executor=SpireNetExecutor(baseline),
        )

    def run_seed(seed: int) -> dict[str, Any]:
        summary_path = output_dir / f"seed-{seed}.json"
        existing = _load_summary(summary_path) if summary_path.is_file() else None
        if (
            existing is not None
            and not args.force
            and not existing.get("error")
            and existing.get("result_name") in {"WIN", "LOSS"}
        ):
            print(
                f"[seed {seed}] skip completed ({existing.get('result_name')}, "
                f"decisions={existing.get('decisions')})",
                flush=True,
            )
            return existing
        print(f"[seed {seed}] start", flush=True)
        macro_policy = macro_policy_for_thread()
        try:
            result = run_llm_episode(
                config,
                paths,
                character=args.character,
                seed=seed,
                ascension=splits.ascension if args.ascension is None else args.ascension,
                max_decisions=args.max_decisions,
                output_log=output_dir / f"seed-{seed}.jsonl",
                action_protocol=protocol,
                observation_mode=effective_observation_mode,
                harness_artifact=artifact,
                harness_arm=args.harness_arm,
                macro=macro_policy,
                strategy_config=strategy_config,
                progress=lambda message: print(f"[seed {seed}] {message}", flush=True),
            )
        except Exception as exc:  # noqa: BLE001 - keep the batch resumable
            result = {
                "seed": seed,
                "error": f"{type(exc).__name__}: {exc}",
                "result_name": "ERROR",
            }
        _write_json(summary_path, result)
        print(
            f"[seed {seed}] done result={result.get('result_name')} "
            f"decisions={result.get('decisions')} error={result.get('error')}",
            flush=True,
        )
        return result

    try:
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = {pool.submit(run_seed, seed): seed for seed in seeds}
            for future in as_completed(futures):
                future.result()
    finally:
        summaries: list[dict[str, Any]] = []
        for seed in seeds:
            summary = _load_summary(output_dir / f"seed-{seed}.json")
            if summary is not None:
                summaries.append(summary)
        aggregate = aggregate_summaries(summaries, seeds=seeds)
        aggregate["split"] = args.split
        aggregate["character"] = args.character.upper()
        aggregate["ascension"] = splits.ascension if args.ascension is None else args.ascension
        aggregate["action_protocol"] = protocol
        aggregate["observation_mode"] = effective_observation_mode
        aggregate["harness"] = (
            {
                "version": artifact.version,
                "parent": artifact.parent,
                "kind": artifact.kind,
                "arm": args.harness_arm,
            }
            if artifact is not None
            else None
        )
        aggregate["macro"] = (
            {
                "executor": args.macro_executor,
                "llm_kinds": macro_llm_kinds,
            }
            if args.macro_executor != "none"
            else None
        )
        aggregate["strategy"] = (
            {
                "mode": strategy_config.mode,
                "max_calls_per_game": strategy_config.effective_max_calls,
                "reserve_for_mandatory": strategy_config.reserve_for_mandatory,
                "low_confidence_threshold": strategy_config.low_confidence_threshold,
                "fixed_plan": strategy_config.fixed_plan is not None,
                "fixed_plan_path": (
                    str(args.strategy_fixed_plan.resolve())
                    if args.strategy_fixed_plan is not None
                    else None
                ),
                "initial_plan_hash": strategy_plan_hash,
            }
            if strategy_config is not None
            else None
        )
        aggregate["batch_elapsed_seconds"] = round(time.perf_counter() - batch_started, 3)
        aggregate["output_dir"] = str(output_dir)
        _write_json(output_dir / "aggregate.json", aggregate)
        print(json.dumps(aggregate, ensure_ascii=False, indent=2), flush=True)

    complete = {int(row.get("seed", -1)) for row in summaries if not row.get("error")}
    return 0 if all(seed in complete for seed in seeds) else 1


if __name__ == "__main__":
    raise SystemExit(main())
