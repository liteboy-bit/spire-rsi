"""Run a bounded coordinate sweep over policy-grid heuristic weights.

Every variant is evaluated on the same public validation seeds. The output is
an inspectable comparison table and per-variant eval directories; no model is
trained and no sealed split is touched.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

VARIANTS: dict[str, dict[str, str]] = {
    "baseline": {},
    "lethal-8": {"SPIRE_GRID_LETHAL_BONUS": "8"},
    "lethal-4": {"SPIRE_GRID_LETHAL_BONUS": "4"},
    "attack-cost-0.8": {"SPIRE_GRID_ATTACK_COST": "0.8"},
    "attack-cost-2.0": {"SPIRE_GRID_ATTACK_COST": "2.0"},
    "attack-flat-5": {"SPIRE_GRID_ATTACK_FLAT": "5"},
    "attack-flat-11": {"SPIRE_GRID_ATTACK_FLAT": "11"},
    "target-weight-0.3": {"SPIRE_GRID_TARGET_WEIGHT": "0.3"},
    "target-weight-0.9": {"SPIRE_GRID_TARGET_WEIGHT": "0.9"},
    "defense-0.4": {
        "SPIRE_GRID_DEFENSE_THRESHOLD": "0.4",
        "SPIRE_GRID_DEFENSE_BONUS": "8",
    },
    "skill-cost-0.8": {"SPIRE_GRID_SKILL_COST": "0.8"},
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", default="meta-val")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument(
        "--out", default="artifacts/llm-eval/grid-sweep-v01"
    )
    parser.add_argument("--only", nargs="*", default=None)
    args = parser.parse_args()
    out_root = Path(args.out)
    out_root.mkdir(parents=True, exist_ok=True)
    summary: list[dict[str, object]] = []
    for name, overrides in VARIANTS.items():
        if args.only and name not in args.only:
            continue
        variant_dir = out_root / name
        env = os.environ.copy()
        env["PYTHONPATH"] = "src"
        env.update(overrides)
        command = [
            sys.executable,
            "scripts/eval_llm_val.py",
            "--split",
            args.split,
            "--limit",
            str(args.limit),
            "--strategy-mode",
            "grid",
            "--workers",
            str(args.workers),
            "--output-dir",
            str(variant_dir),
            "--force",
        ]
        with (out_root / f"{name}.log").open("w", encoding="utf-8") as log:
            completed = subprocess.run(
                command,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
                check=False,
            )
        aggregate_path = variant_dir / "aggregate.json"
        floor = None
        wins = None
        wall = None
        if completed.returncode == 0 and aggregate_path.exists():
            aggregate = json.loads(aggregate_path.read_text(encoding="utf-8"))
            floor = aggregate.get("mean_furthest_floor")
            wins = aggregate.get("wins")
            wall = aggregate.get("mean_episode_wall_seconds")
        row = {
            "name": name,
            "returncode": completed.returncode,
            "mean_furthest_floor": floor,
            "wins": wins,
            "mean_episode_wall_seconds": wall,
            "overrides": overrides,
        }
        summary.append(row)
        print(
            f"{name:20s} rc={completed.returncode} "
            f"floor={floor} wins={wins} wall={wall}",
            flush=True,
        )
    (out_root / "sweep-summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
