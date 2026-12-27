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
from spire_rsi.harness.runtime import (  # noqa: E402
    HarnessRuntimeError,
    load_harness_artifact,
    resolve_observation_mode,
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


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(REPO_ROOT / "configs" / "dsh-volcano-gateway.yaml"))
    parser.add_argument("--split", default="meta-val", help="non-sealed split name")
    parser.add_argument("--character", default="IRONCLAD")
    parser.add_argument("--ascension", type=int, default=None)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--limit", type=int, default=None, help="evaluate first N split seeds")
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
    parser.add_argument("--harness-arm", choices=["D", "E"], default=None)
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

    config = load_config(args.config)
    splits = load_data_splits()
    try:
        seeds = list(splits.seeds(args.split))[: args.limit]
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

    if artifact is not None:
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
    paths = resolve_runtime_paths(config)
    protocol = "json" if args.action_format == "json" else "legacy_text"
    batch_started = time.perf_counter()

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
        aggregate["batch_elapsed_seconds"] = round(time.perf_counter() - batch_started, 3)
        aggregate["output_dir"] = str(output_dir)
        _write_json(output_dir / "aggregate.json", aggregate)
        print(json.dumps(aggregate, ensure_ascii=False, indent=2), flush=True)

    complete = {int(row.get("seed", -1)) for row in summaries if not row.get("error")}
    return 0 if all(seed in complete for seed in seeds) else 1


if __name__ == "__main__":
    raise SystemExit(main())
