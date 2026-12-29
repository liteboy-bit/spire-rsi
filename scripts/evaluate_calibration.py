"""Calibration and reliability report for interpretable concept models."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np

from spire_rsi.baselines.spirenet import resolve_runtime_paths
from spire_rsi.config import load_config
from spire_rsi.llm.run_concepts import encode_concepts
from spire_rsi.llm.run_state import run_state_from_summary
from spire_rsi.llm.spire_obs import PublicFrameRenderer


def _sigmoid(values: np.ndarray) -> np.ndarray:
    clipped = np.clip(values, -30.0, 30.0)
    return 1.0 / (1.0 + np.exp(-clipped))


def _auc(labels: np.ndarray, scores: np.ndarray) -> float | None:
    positives = scores[labels == 1]
    negatives = scores[labels == 0]
    if len(positives) == 0 or len(negatives) == 0:
        return None
    greater = (positives[:, None] > negatives[None, :]).sum()
    ties = (positives[:, None] == negatives[None, :]).sum()
    return float((greater + 0.5 * ties) / (len(positives) * len(negatives)))


def _report(labels: np.ndarray, scores: np.ndarray) -> dict[str, Any]:
    probabilities = np.clip(scores, 1e-6, 1 - 1e-6)
    bins = []
    ece = 0.0
    for index in range(10):
        low = index / 10
        high = (index + 1) / 10
        mask = (
            (scores >= low) & (scores <= high)
            if index == 9
            else (scores >= low) & (scores < high)
        )
        if not np.any(mask):
            continue
        mean_pred = float(scores[mask].mean())
        mean_label = float(labels[mask].mean())
        fraction = float(mask.mean())
        ece += fraction * abs(mean_label - mean_pred)
        bins.append(
            {
                "bin": f"{low:.1f}-{high:.1f}",
                "count": int(mask.sum()),
                "mean_prediction": mean_pred,
                "mean_label": mean_label,
            }
        )
    return {
        "rows": int(len(labels)),
        "positives": int(labels.sum()),
        "brier": float(np.mean((scores - labels) ** 2)),
        "log_loss": -float(
            np.mean(
                labels * np.log(probabilities)
                + (1 - labels) * np.log(1 - probabilities)
            )
        ),
        "auc": _auc(labels, scores),
        "ece": ece,
        "reliability": bins,
    }


def _encode(
    row: dict[str, Any],
    payload: dict[str, Any],
    renderer: PublicFrameRenderer,
) -> np.ndarray:
    state = run_state_from_summary(row["summary"])
    concepts = encode_concepts(state, renderer)[0]
    if payload["model"] == "concepts":
        return concepts
    if payload["model"] == "concept_bins":
        edges_list = payload.get("bin_edges", [])
        values: list[float] = []
        for index, value in enumerate(concepts):
            edges = edges_list[index] if index < len(edges_list) else []
            bucket = int(np.digitize(value, edges))
            for bin_index in range(len(edges) + 1):
                values.append(1.0 if bucket == bin_index else 0.0)
        return np.asarray(values, dtype=np.float64)
    raise SystemExit("calibration script supports concepts/concept_bins")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--data", required=True)
    parser.add_argument("--val-seeds", nargs="+", type=int, required=True)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    payload = json.loads(Path(args.model).read_text(encoding="utf-8"))
    if payload.get("version") != "interpretable-run-value-v1":
        raise SystemExit("unsupported model version")
    paths = resolve_runtime_paths(load_config())
    renderer = PublicFrameRenderer(paths)
    rows = []
    with Path(args.data).open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            if int(row["seed"]) in set(args.val_seeds):
                rows.append(row)
    features = np.asarray(
        [_encode(row, payload, renderer) for row in rows],
        dtype=np.float64,
    )
    mean = np.asarray(payload["mean"], dtype=np.float64)
    std = np.asarray(payload["std"], dtype=np.float64)
    weights = np.asarray(payload["weights"], dtype=np.float64)
    intercept = float(payload["intercept"])
    scores = _sigmoid(((features - mean) / std) @ weights + intercept)
    labels = np.asarray([float(row["win"]) for row in rows], dtype=np.float64)

    by_act: dict[str, Any] = {}
    acts = np.asarray([int(row["summary"]["act_index"]) for row in rows])
    for act in sorted(set(acts.tolist())):
        mask = acts == act
        by_act[str(act)] = _report(labels[mask], scores[mask])

    result = {
        "model": payload.get("model"),
        "val_rows": len(rows),
        "overall": _report(labels, scores),
        "by_act": by_act,
    }
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
