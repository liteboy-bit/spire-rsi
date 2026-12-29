"""Train interpretable run-state value models on outcome-labelled rows.

Models are deliberately simple and inspectable:
- ``explicit``: numeric state + one column per card/relic/potion ID (no hash);
- ``concepts``: the public concept vector from ``run_concepts``;
- ``concept_explicit``: concepts + explicit entity columns.

The target is the real game outcome (``win``), not teacher ``pwin``.  With the
current 10-game sample this is only a pipeline/smoke run; it is not enough data
for a reliable win-rate model.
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
    concept_names,
    encode_concepts,
)
from spire_rsi.llm.run_state import (
    RUN_STATE_NUMERIC_FEATURES,
    encode_run_state,
    run_state_from_summary,
)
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


def _ece(labels: np.ndarray, scores: np.ndarray, bins: int = 10) -> float:
    total = 0.0
    for index in range(bins):
        low = index / bins
        high = (index + 1) / bins
        if index == bins - 1:
            mask = (scores >= low) & (scores <= high)
        else:
            mask = (scores >= low) & (scores < high)
        if not np.any(mask):
            continue
        total += float(np.mean(mask)) * abs(
            float(np.mean(labels[mask])) - float(np.mean(scores[mask]))
        )
    return total


def _fit_logistic(
    features: np.ndarray,
    labels: np.ndarray,
    *,
    epochs: int,
    learning_rate: float,
    l2: float,
) -> tuple[np.ndarray, float]:
    weights = np.zeros(features.shape[1], dtype=np.float64)
    intercept = 0.0
    for _ in range(epochs):
        logits = features @ weights + intercept
        probabilities = _sigmoid(logits)
        error = probabilities - labels
        weights -= learning_rate * (
            features.T @ error / len(labels) + l2 * weights
        )
        intercept -= learning_rate * float(np.mean(error))
    return weights, intercept


def _standardize(
    train: np.ndarray, val: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    mean = train.mean(axis=0)
    std = train.std(axis=0)
    std = np.where(std < 1e-8, 1.0, std)
    return (
        (train - mean) / std,
        (val - mean) / std,
        mean,
        std,
    )


def _metrics(labels: np.ndarray, scores: np.ndarray) -> dict[str, Any]:
    probabilities = np.clip(scores, 1e-6, 1 - 1e-6)
    log_loss = -float(
        np.mean(
            labels * np.log(probabilities)
            + (1 - labels) * np.log(1 - probabilities)
        )
    )
    return {
        "rows": int(len(labels)),
        "wins": int(labels.sum()),
        "accuracy": float(np.mean((scores >= 0.5) == labels)),
        "brier": float(np.mean((scores - labels) ** 2)),
        "log_loss": log_loss,
        "auc": _auc(labels, scores),
        "ece": _ece(labels, scores),
    }


def _regression_metrics(labels: np.ndarray, scores: np.ndarray) -> dict[str, Any]:
    correlation = None
    if labels.std() > 1e-8 and scores.std() > 1e-8:
        correlation = float(np.corrcoef(labels, scores)[0, 1])
    return {
        "rows": int(len(labels)),
        "mean_target": float(labels.mean()),
        "mean_prediction": float(scores.mean()),
        "mse": float(np.mean((scores - labels) ** 2)),
        "mae": float(np.mean(np.abs(scores - labels))),
        "pearson": correlation,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument(
        "--model",
        choices=(
            "explicit",
            "concepts",
            "concept_explicit",
            "concept_pairs",
            "concept_bins",
        ),
        default="concepts",
    )
    parser.add_argument("--train-seeds", nargs="+", type=int, required=True)
    parser.add_argument("--val-seeds", nargs="+", type=int, required=True)
    parser.add_argument("--kinds", nargs="+", default=None)
    parser.add_argument("--target", choices=("win", "pwin"), default="win")
    parser.add_argument("--bins", type=int, default=5)
    parser.add_argument(
        "--concept-subset",
        nargs="+",
        default=None,
        help="Optional concept names to keep (model=concepts only).",
    )
    parser.add_argument("--epochs", type=int, default=500)
    parser.add_argument("--learning-rate", type=float, default=0.1)
    parser.add_argument("--l2", type=float, default=0.01)
    parser.add_argument("--top", type=int, default=20)
    args = parser.parse_args()

    paths = resolve_runtime_paths(load_config())
    renderer = PublicFrameRenderer(paths)
    rows: list[dict[str, Any]] = []
    with Path(args.data).open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                row = json.loads(line)
                if args.kinds and row.get("kind") not in set(args.kinds):
                    continue
                rows.append(row)

    train_rows = [
        row for row in rows if int(row["seed"]) in set(args.train_seeds)
    ]
    val_rows = [row for row in rows if int(row["seed"]) in set(args.val_seeds)]
    if not train_rows or not val_rows:
        raise SystemExit("empty train or validation split")

    train_states = [run_state_from_summary(row["summary"]) for row in train_rows]
    val_states = [run_state_from_summary(row["summary"]) for row in val_rows]
    vocabulary = ExplicitRunVocabulary.from_states(train_states)

    bin_edges: list[list[float]] = []
    if args.model == "concept_bins":
        train_concepts = np.asarray(
            [encode_concepts(state, renderer)[0] for state in train_states],
            dtype=np.float64,
        )
        for index in range(train_concepts.shape[1]):
            quantiles = np.quantile(
                train_concepts[:, index],
                np.linspace(0.0, 1.0, args.bins + 1)[1:-1],
            )
            bin_edges.append(
                sorted({float(value) for value in quantiles})
            )

    def encode(
        state: Any,
    ) -> tuple[np.ndarray, list[str], list[str]]:
        if args.model == "concepts":
            vector, tokens = encode_concepts(state, renderer)
            names = concept_names()
            if args.concept_subset:
                selected = [
                    names.index(name)
                    for name in args.concept_subset
                    if name in names
                ]
                vector = vector[selected]
                tokens = [tokens[index] for index in selected]
                names = [names[index] for index in selected]
            return vector, tokens, names
        if args.model == "concept_bins":
            concepts = encode_concepts(state, renderer)[0]
            names = concept_names()
            values: list[float] = []
            bins: list[str] = []
            for index, value in enumerate(concepts):
                edges = bin_edges[index]
                bucket = int(np.digitize(value, edges))
                for bin_index in range(len(edges) + 1):
                    values.append(1.0 if bucket == bin_index else 0.0)
                    bins.append(f"{names[index]}_bin{bin_index}")
            return (
                np.asarray(values, dtype=np.float64),
                [f"{name}={value:.0f}" for name, value in zip(bins, values, strict=True)],
                bins,
            )
        if args.model == "concept_pairs":
            concepts, concept_tokens = encode_concepts(state, renderer)
            names = concept_names()
            pair_values: list[float] = []
            pair_names: list[str] = []
            for left in range(len(concepts)):
                for right in range(left + 1, len(concepts)):
                    pair_values.append(
                        float(concepts[left] * concepts[right])
                    )
                    pair_names.append(
                        f"{names[left]}*{names[right]}"
                    )
            return (
                np.concatenate([concepts, np.asarray(pair_values)]),
                concept_tokens
                + [
                    f"{name}={value:.3f}"
                    for name, value in zip(
                        pair_names, pair_values, strict=True
                    )
                ],
                names + pair_names,
            )
        numeric, numeric_tokens = encode_run_state(state, renderer)
        explicit, explicit_tokens = vocabulary.encode(state)
        numeric_names = list(RUN_STATE_NUMERIC_FEATURES[:16])
        if args.model == "explicit":
            return (
                np.concatenate([numeric[:16], explicit]),
                numeric_tokens[:16] + explicit_tokens,
                numeric_names + vocabulary.feature_names(),
            )
        concepts, concept_tokens = encode_concepts(state, renderer)
        return (
            np.concatenate([concepts, explicit]),
            concept_tokens + explicit_tokens,
            concept_names() + vocabulary.feature_names(),
        )

    train_features = []
    val_features = []
    feature_names: list[str] = []
    for state in train_states:
        vector, _tokens, names = encode(state)
        train_features.append(vector)
        feature_names = names
    for state in val_states:
        vector, _tokens, _names = encode(state)
        val_features.append(vector)

    train_x = np.asarray(train_features, dtype=np.float64)
    val_x = np.asarray(val_features, dtype=np.float64)
    train_y = np.asarray(
        [
            float(row["win"])
            if args.target == "win"
            else float(row["decision_pwin"])
            for row in train_rows
        ],
        dtype=np.float64,
    )
    val_y = np.asarray(
        [
            float(row["win"])
            if args.target == "win"
            else float(row["decision_pwin"])
            for row in val_rows
        ],
        dtype=np.float64,
    )
    train_x, val_x, mean, std = _standardize(train_x, val_x)
    weights, intercept = _fit_logistic(
        train_x,
        train_y,
        epochs=args.epochs,
        learning_rate=args.learning_rate,
        l2=args.l2,
    )
    train_scores = _sigmoid(train_x @ weights + intercept)
    val_scores = _sigmoid(val_x @ weights + intercept)

    payload = {
        "version": "interpretable-run-value-v1",
        "model": args.model,
        "target": args.target,
        "feature_names": feature_names,
        "weights": weights.tolist(),
        "intercept": float(intercept),
        "mean": mean.tolist(),
        "std": std.tolist(),
        "vocabulary": vocabulary.to_dict(),
        "bin_edges": bin_edges,
        "metrics": {
            "train": (
                _metrics(train_y, train_scores)
                if args.target == "win"
                else _regression_metrics(train_y, train_scores)
            ),
            "val": (
                _metrics(val_y, val_scores)
                if args.target == "win"
                else _regression_metrics(val_y, val_scores)
            ),
        },
        "top_coefficients": [
            {
                "feature": feature_names[index],
                "weight": float(weights[index]),
            }
            for index in np.argsort(np.abs(weights))[::-1][: args.top]
        ],
        "note": (
            "With target=win, labels are seed-level outcomes and rows within a "
            "seed are correlated. Current sample is for pipeline validation only. "
            "With target=pwin, labels are teacher estimates, not actual outcomes."
        ),
    }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "model": args.model,
                "train": payload["metrics"]["train"],
                "val": payload["metrics"]["val"],
                "top": payload["top_coefficients"][:5],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
