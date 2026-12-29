"""Paired floor comparison for grid-only arms (zero LLM requests).

The frozen-LLM promotion gate requires a positive request denominator, which
grid-only arms do not have.  This script applies the same paired mean diff,
bootstrap 95% CI and sign-flip randomization test to furthest_floor only, and
reports the cost/guardrail fields separately so grid arms are not compared
through a mismatched LLM-request denominator.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from spire_rsi.gate import BOOTSTRAP_REPETITIONS, BOOTSTRAP_SEED, SIGN_FLIP_SEED
from spire_rsi.gate import _bootstrap_ci, _sign_flip_p


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    baseline = _load(Path(args.baseline))
    candidate = _load(Path(args.candidate))
    base_map = {int(k): float(v) for k, v in baseline["furthest_floor_by_seed"].items()}
    cand_map = {int(k): float(v) for k, v in candidate["furthest_floor_by_seed"].items()}
    if set(base_map) != set(cand_map):
        raise SystemExit("seed sets differ")
    seeds = sorted(base_map)
    diffs = np.asarray([cand_map[s] - base_map[s] for s in seeds], dtype=np.float64)
    report = {
        "n_seeds": len(seeds),
        "baseline_mean_floor": float(np.mean([base_map[s] for s in seeds])),
        "candidate_mean_floor": float(np.mean([cand_map[s] for s in seeds])),
        "paired_mean_diff": float(diffs.mean()),
        "paired_ci95": _bootstrap_ci(
            diffs.tolist(), repetitions=BOOTSTRAP_REPETITIONS, seed=BOOTSTRAP_SEED
        ),
        "raw_p": _sign_flip_p(
            diffs.tolist(), repetitions=BOOTSTRAP_REPETITIONS, seed=SIGN_FLIP_SEED
        ),
        "baseline_wins": int(baseline.get("wins", 0)),
        "candidate_wins": int(candidate.get("wins", 0)),
        "baseline_invalid_rate": float(baseline.get("invalid_reply_rate") or 0.0),
        "candidate_invalid_rate": float(candidate.get("invalid_reply_rate") or 0.0),
        "baseline_fallback_rate": float(baseline.get("fallback_rate") or 0.0),
        "candidate_fallback_rate": float(candidate.get("fallback_rate") or 0.0),
        "baseline_tokens_per_game": float(baseline.get("tokens_per_game") or 0.0),
        "candidate_tokens_per_game": float(candidate.get("tokens_per_game") or 0.0),
        "baseline_wall_seconds_per_game": float(
            baseline.get("mean_episode_wall_seconds") or 0.0
        ),
        "candidate_wall_seconds_per_game": float(
            candidate.get("mean_episode_wall_seconds") or 0.0
        ),
        "per_seed_diff": {str(s): float(cand_map[s] - base_map[s]) for s in seeds},
    }
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
