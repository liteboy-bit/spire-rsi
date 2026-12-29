"""Evaluate explanation faithfulness for the interpretable run-value models.

For a linear/additive model, the model's own contribution ranking is exact; this
script still runs deletion and random-deletion curves so the explanation
interface is tested end-to-end and can be compared with later black-box models.
It also reports calibration for win targets and top global coefficients.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np

from spire_rsi.baselines.spirenet import resolve_runtime_paths
from spire_rsi.config import load_config
from spire_rsi.llm.run_concepts import (
    ExplicitRunVocabulary,
    encode_concepts,
)
from spire_rsi.llm.run_state import (
    encode_run_state,
    run_state_from_summary,
)
from spire_rsi.llm.spire_obs import PublicFrameRenderer


def _sigmoid(values: np.ndarray) -> np.ndarray:
    clipped = np.clip(values, -30.0, 30.0)
    return 1.0 / (1.0 + np.exp(-clipped))


def _encode(
    row: dict[str, Any],
    payload: dict[str, Any],
    renderer: PublicFrameRenderer,
    vocabulary: ExplicitRunVocabulary,
) -> np.ndarray:
    state = run_state_from_summary(row["summary"])
    model = payload["model"]
    if model == "concepts":
        return encode_concepts(state, renderer)[0]
    if model == "concept_bins":
        concepts = encode_concepts(state, renderer)[0]
        edges_list = payload.get("bin_edges", [])
        values: list[float] = []
        for index, value in enumerate(concepts):
            edges = edges_list[index] if index < len(edges_list) else []
            bucket = int(np.digitize(value, edges))
            for bin_index in range(len(edges) + 1):
                values.append(1.0 if bucket == bin_index else 0.0)
        return np.asarray(values, dtype=np.float64)
    if model == "concept_pairs":
        concepts = encode_concepts(state, renderer)[0]
        pairs = [
            float(concepts[left] * concepts[right])
            for left in range(len(concepts))
            for right in range(left + 1, len(concepts))
        ]
        return np.concatenate([concepts, np.asarray(pairs)])
    numeric = encode_run_state(state, renderer)[0]
    explicit = vocabulary.encode(state)[0]
    if model == "explicit":
        return np.concatenate([numeric[:16], explicit])
    concepts = encode_concepts(state, renderer)[0]
    return np.concatenate([concepts, explicit])


def _top_indices(contributions: np.ndarray, k: int) -> list[int]:
    return list(np.argsort(np.abs(contributions))[::-1][:k])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--data", required=True)
    parser.add_argument("--val-seeds", nargs="+", type=int, required=True)
    parser.add_argument("--top", type=int, default=10)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    payload = json.loads(Path(args.model).read_text(encoding="utf-8"))
    if payload.get("version") != "interpretable-run-value-v1":
        raise SystemExit("unsupported model version")
    paths = resolve_runtime_paths(load_config())
    renderer = PublicFrameRenderer(paths)
    vocabulary = ExplicitRunVocabulary.from_dict(payload["vocabulary"])
    feature_names = list(payload["feature_names"])
    weights = np.asarray(payload["weights"], dtype=np.float64)
    intercept = float(payload["intercept"])
    mean = np.asarray(payload["mean"], dtype=np.float64)
    std = np.asarray(payload["std"], dtype=np.float64)

    rows: list[dict[str, Any]] = []
    with Path(args.data).open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            if int(row["seed"]) in set(args.val_seeds):
                rows.append(row)

    matrix = []
    labels = []
    for row in rows:
        raw = _encode(row, payload, renderer, vocabulary)
        matrix.append((raw - mean) / std)
        labels.append(
            float(row["win"])
            if payload.get("target") == "win"
            else float(row["decision_pwin"])
        )
    features = np.asarray(matrix, dtype=np.float64)
    target = np.asarray(labels, dtype=np.float64)
    full_scores = _sigmoid(features @ weights + intercept)
    contributions = features * weights

    curves: dict[str, dict[str, float]] = {}
    for k in (1, 3, 5, 10):
        if k > features.shape[1]:
            continue
        drops = []
        random_drops = []
        for index in range(features.shape[0]):
            top = _top_indices(contributions[index], k)
            altered = features[index].copy()
            altered[top] = 0.0
            drops.append(
                abs(
                    float(full_scores[index])
                    - float(_sigmoid(altered @ weights + intercept))
                )
            )
            rng = np.random.default_rng(index + k)
            random_indices = rng.choice(
                features.shape[1], size=k, replace=False
            )
            altered = features[index].copy()
            altered[random_indices] = 0.0
            random_drops.append(
                abs(
                    float(full_scores[index])
                    - float(_sigmoid(altered @ weights + intercept))
                )
            )
        curves[str(k)] = {
            "top_deletion": float(np.mean(drops)),
            "random_deletion": float(np.mean(random_drops)),
        }

    # Global coefficients are already standardized, so they are comparable.
    order = np.argsort(np.abs(weights))[::-1][: args.top]
    global_top = [
        {
            "feature": feature_names[index],
            "weight": float(weights[index]),
        }
        for index in order
    ]

    # Per-row examples: largest |contribution| for the first few validation rows.
    examples = []
    for index in range(min(5, len(rows))):
        top = _top_indices(contributions[index], 5)
        examples.append(
            {
                "seed": int(rows[index]["seed"]),
                "step": int(rows[index]["step"]),
                "kind": rows[index].get("kind"),
                "prediction": float(full_scores[index]),
                "target": float(target[index]),
                "top": [
                    {
                        "feature": feature_names[j],
                        "value": float(features[index, j]),
                        "contribution": float(contributions[index, j]),
                    }
                    for j in top
                ],
            }
        )

    result = {
        "model": payload.get("model"),
        "target": payload.get("target"),
        "rows": len(rows),
        "global_top": global_top,
        "deletion_curves": curves,
        "examples": examples,
        "note": (
            "For additive models deletion is a faithfulness sanity check, not "
            "a substitute for testing a black-box model. Calibration on actual "
            "wins requires a sample with both wins and losses."
        ),
    }
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
