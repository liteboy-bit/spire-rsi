"""Compare explanation stability across interpretable concept models.

The models should share the same concept feature names but be trained on
different seed resamples/splits.  Reports top-k coefficient overlap, coefficient
correlation, and prediction correlation on a common validation slice.
"""

from __future__ import annotations

import argparse
import json
from itertools import combinations
from pathlib import Path
from typing import Any

import numpy as np

from spire_rsi.baselines.spirenet import resolve_runtime_paths
from spire_rsi.config import load_config
from spire_rsi.llm.run_concepts import concept_names, encode_concepts
from spire_rsi.llm.run_state import run_state_from_summary
from spire_rsi.llm.spire_obs import PublicFrameRenderer


def _sigmoid(values: np.ndarray) -> np.ndarray:
    clipped = np.clip(values, -30.0, 30.0)
    return 1.0 / (1.0 + np.exp(-clipped))


def _top_set(weights: np.ndarray, k: int) -> set[int]:
    return set(np.argsort(np.abs(weights))[::-1][:k].tolist())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", nargs="+", required=True)
    parser.add_argument("--data", required=True)
    parser.add_argument("--val-seeds", nargs="+", type=int, required=True)
    parser.add_argument("--top", type=int, default=10)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    payloads = [
        json.loads(Path(path).read_text(encoding="utf-8"))
        for path in args.models
    ]
    names = payloads[0]["feature_names"]
    for payload in payloads:
        if payload.get("model") != "concepts":
            raise SystemExit("stability script currently supports model=concepts")
        if payload["feature_names"] != names:
            raise SystemExit("models do not share the same concept feature names")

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

    vectors = np.asarray(
        [
            encode_concepts(run_state_from_summary(row["summary"]), renderer)[0]
            for row in rows
        ],
        dtype=np.float64,
    )
    full_names = concept_names()
    predictions: list[np.ndarray] = []
    for payload in payloads:
        selected = [full_names.index(name) for name in payload["feature_names"]]
        model_vectors = vectors[:, selected]
        mean = np.asarray(payload["mean"], dtype=np.float64)
        std = np.asarray(payload["std"], dtype=np.float64)
        weights = np.asarray(payload["weights"], dtype=np.float64)
        intercept = float(payload["intercept"])
        standardized = (model_vectors - mean) / std
        predictions.append(
            _sigmoid(standardized @ weights + intercept)
        )

    pairs: list[dict[str, Any]] = []
    for left, right in combinations(range(len(payloads)), 2):
        left_weights = np.asarray(payloads[left]["weights"], dtype=np.float64)
        right_weights = np.asarray(payloads[right]["weights"], dtype=np.float64)
        left_top = _top_set(left_weights, args.top)
        right_top = _top_set(right_weights, args.top)
        union = left_top | right_top
        jaccard = len(left_top & right_top) / len(union) if union else 1.0
        weight_corr = (
            float(np.corrcoef(left_weights, right_weights)[0, 1])
            if left_weights.std() > 1e-8 and right_weights.std() > 1e-8
            else None
        )
        pred_corr = (
            float(np.corrcoef(predictions[left], predictions[right])[0, 1])
            if predictions[left].std() > 1e-8
            and predictions[right].std() > 1e-8
            else None
        )
        pairs.append(
            {
                "left": args.models[left],
                "right": args.models[right],
                "top_k_jaccard": jaccard,
                "weight_pearson": weight_corr,
                "prediction_pearson": pred_corr,
            }
        )

    result = {
        "models": args.models,
        "val_rows": len(rows),
        "top_k": args.top,
        "pairs": pairs,
        "note": (
            "Models trained on overlapping seed splits are a stability proxy, "
            "not independent replication."
        ),
    }
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
