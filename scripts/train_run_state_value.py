"""Train a linear value head on run-state embeddings.

The rows come from ``collect_teacher_all.py --execute-teacher
--run-state-log``.  Seeds are split, never rows, so the validation score is
about unseen runs.  The output is intentionally a linear model: each weight
is an inspectable statement about the hashed run-state embedding.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np

from spire_rsi.llm.run_state import (
    RUN_STATE_FEATURE_VERSION,
    run_state_dim,
    run_state_feature_names,
)


def _load_rows(paths: list[Path]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in paths:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))
    return rows


def _matrix(
    rows: list[dict[str, Any]], target: str
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    if not rows:
        raise SystemExit("no run-state rows")
    x = np.asarray([row["vector"] for row in rows], dtype=np.float64)
    if x.ndim != 2 or x.shape[1] != run_state_dim():
        raise SystemExit(
            f"run-state vector width {x.shape} != {run_state_dim()}"
        )
    y = np.asarray([float(row[target]) for row in rows], dtype=np.float64)
    seeds = np.asarray([int(row["seed"]) for row in rows], dtype=np.int64)
    return x, y, seeds


def _fit_ridge(
    x: np.ndarray, y: np.ndarray, alpha: float
) -> tuple[np.ndarray, float]:
    mean = x.mean(axis=0)
    scale = x.std(axis=0)
    scale[scale < 1e-8] = 1.0
    z = (x - mean) / scale
    z = np.concatenate([z, np.ones((len(z), 1), dtype=np.float64)], axis=1)
    reg = np.eye(z.shape[1], dtype=np.float64) * alpha
    reg[-1, -1] = 0.0
    solution = np.linalg.solve(z.T @ z + reg, z.T @ y)
    weights = solution[:-1] / scale
    intercept = float(solution[-1] - np.dot(weights, mean))
    return weights, intercept


def _metrics(y: np.ndarray, pred: np.ndarray) -> dict[str, float]:
    error = pred - y
    if len(y) > 1 and np.std(y) > 0 and np.std(pred) > 0:
        correlation = float(np.corrcoef(y, pred)[0, 1])
    else:
        correlation = 0.0
    return {
        "mse": float(np.mean(error**2)),
        "mae": float(np.mean(np.abs(error))),
        "correlation": correlation,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", nargs="+", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--target", choices=["pwin", "value", "floor"], default="pwin")
    parser.add_argument("--train-seeds", nargs="+", type=int, required=True)
    parser.add_argument("--val-seeds", nargs="+", type=int, required=True)
    parser.add_argument("--alpha", type=float, default=1.0)
    parser.add_argument(
        "--kinds",
        nargs="+",
        default=None,
        help="Optional decision-kind filter, e.g. MAP CARD_REWARD SHOP REST.",
    )
    parser.add_argument(
        "--episodes",
        default=None,
        help="Episode JSONL used with --winning-only to keep winning seeds.",
    )
    parser.add_argument("--winning-only", action="store_true")
    args = parser.parse_args()

    rows = _load_rows([Path(path) for path in args.data])
    rows = [
        row
        for row in rows
        if row.get("feature_version") == RUN_STATE_FEATURE_VERSION
    ]
    if args.winning_only:
        if not args.episodes:
            raise SystemExit("--winning-only requires --episodes")
        winners = {
            int(episode["seed"])
            for line in Path(args.episodes).read_text(
                encoding="utf-8"
            ).splitlines()
            if line.strip()
            for episode in [json.loads(line)]
            if int(episode.get("result", 0)) == 1
        }
        rows = [row for row in rows if int(row["seed"]) in winners]
    if args.kinds:
        allowed = set(args.kinds)
        rows = [row for row in rows if row.get("kind") in allowed]
    x, y, seeds = _matrix(rows, args.target)
    train_mask = np.isin(seeds, np.asarray(args.train_seeds, dtype=np.int64))
    val_mask = np.isin(seeds, np.asarray(args.val_seeds, dtype=np.int64))
    if not train_mask.any() or not val_mask.any():
        raise SystemExit(
            f"empty split: train={int(train_mask.sum())} "
            f"val={int(val_mask.sum())}"
        )
    weights, intercept = _fit_ridge(x[train_mask], y[train_mask], args.alpha)
    train_pred = x[train_mask] @ weights + intercept
    val_pred = x[val_mask] @ weights + intercept

    payload = {
        "version": "run-state-value-v1",
        "feature_version": RUN_STATE_FEATURE_VERSION,
        "feature_dim": run_state_dim(),
        "feature_names": run_state_feature_names(),
        "target": args.target,
        "alpha": args.alpha,
        "weights": weights.tolist(),
        "intercept": intercept,
        "train_seeds": sorted(set(args.train_seeds)),
        "val_seeds": sorted(set(args.val_seeds)),
        "rows": len(rows),
        "train_rows": int(train_mask.sum()),
        "val_rows": int(val_mask.sum()),
        "train_metrics": _metrics(y[train_mask], train_pred),
        "val_metrics": _metrics(y[val_mask], val_pred),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"rows={len(rows)} train={int(train_mask.sum())} val={int(val_mask.sum())} "
        f"val_mse={payload['val_metrics']['mse']:.4f} "
        f"val_corr={payload['val_metrics']['correlation']:.4f}"
    )


if __name__ == "__main__":
    main()
