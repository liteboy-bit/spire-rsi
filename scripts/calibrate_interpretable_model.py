"""Fit and evaluate probability calibrators for interpretable concept models.

Fit Platt scaling, temperature scaling, and isotonic regression on a held-out
seed range, then evaluate on a separate seed range.  AUC is invariant under
monotone calibration; Brier, log loss, and ECE are the useful comparisons.
"""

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


def _metrics(labels: np.ndarray, scores: np.ndarray) -> dict[str, Any]:
    probabilities = np.clip(scores, 1e-6, 1 - 1e-6)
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
        ece += float(mask.mean()) * abs(
            float(labels[mask].mean()) - float(scores[mask].mean())
        )
    return {
        "rows": int(len(labels)),
        "brier": float(np.mean((scores - labels) ** 2)),
        "log_loss": -float(
            np.mean(
                labels * np.log(probabilities)
                + (1 - labels) * np.log(1 - probabilities)
            )
        ),
        "auc": _auc(labels, scores),
        "ece": ece,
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
    raise SystemExit("calibrator supports concepts/concept_bins")


def _load_scores(
    rows: list[dict[str, Any]],
    payload: dict[str, Any],
    renderer: PublicFrameRenderer,
) -> tuple[np.ndarray, np.ndarray]:
    features = np.asarray(
        [_encode(row, payload, renderer) for row in rows],
        dtype=np.float64,
    )
    mean = np.asarray(payload["mean"], dtype=np.float64)
    std = np.asarray(payload["std"], dtype=np.float64)
    weights = np.asarray(payload["weights"], dtype=np.float64)
    intercept = float(payload["intercept"])
    logits = ((features - mean) / std) @ weights + intercept
    labels = np.asarray([float(row["win"]) for row in rows], dtype=np.float64)
    return logits, labels


def _fit_platt(
    logits: np.ndarray,
    labels: np.ndarray,
    *,
    epochs: int = 1000,
    learning_rate: float = 0.1,
    l2: float = 0.001,
) -> tuple[float, float]:
    a, b = 1.0, 0.0
    for _ in range(epochs):
        error = _sigmoid(a * logits + b) - labels
        a -= learning_rate * (
            float(np.mean(error * logits)) + l2 * (a - 1.0)
        )
        b -= learning_rate * float(np.mean(error))
    return float(a), float(b)


def _fit_temperature(
    logits: np.ndarray, labels: np.ndarray
) -> float:
    best_t = 1.0
    best_loss = float("inf")
    for temperature in np.linspace(0.2, 5.0, 97):
        probabilities = np.clip(
            _sigmoid(logits / temperature), 1e-6, 1 - 1e-6
        )
        loss = -float(
            np.mean(
                labels * np.log(probabilities)
                + (1 - labels) * np.log(1 - probabilities)
            )
        )
        if loss < best_loss:
            best_loss = loss
            best_t = float(temperature)
    return best_t


def _fit_isotonic(
    scores: np.ndarray, labels: np.ndarray
) -> tuple[list[float], list[float]]:
    order = np.argsort(scores)
    sorted_scores = scores[order]
    sorted_labels = labels[order]
    blocks: list[list[float]] = []
    for score, label in zip(sorted_scores, sorted_labels, strict=True):
        blocks.append([float(label), 1.0, float(score), float(score)])
        while len(blocks) >= 2:
            left = blocks[-2]
            right = blocks[-1]
            if left[0] / left[1] <= right[0] / right[1]:
                break
            merged = [
                left[0] + right[0],
                left[1] + right[1],
                left[2],
                right[3],
            ]
            blocks[-2:] = [merged]
    thresholds = [block[3] for block in blocks]
    values = [block[0] / block[1] for block in blocks]
    return thresholds, values


def _apply_isotonic(
    scores: np.ndarray, thresholds: list[float], values: list[float]
) -> np.ndarray:
    indices = np.searchsorted(
        np.asarray(thresholds, dtype=np.float64), scores, side="left"
    )
    indices = np.clip(indices, 0, len(values) - 1)
    return np.asarray([values[index] for index in indices], dtype=np.float64)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--data", required=True)
    parser.add_argument("--fit-seeds", nargs="+", type=int, required=True)
    parser.add_argument("--eval-seeds", nargs="+", type=int, required=True)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    payload = json.loads(Path(args.model).read_text(encoding="utf-8"))
    if payload.get("version") != "interpretable-run-value-v1":
        raise SystemExit("unsupported model version")
    paths = resolve_runtime_paths(load_config())
    renderer = PublicFrameRenderer(paths)
    fit_rows = []
    eval_rows = []
    with Path(args.data).open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            seed = int(row["seed"])
            if seed in set(args.fit_seeds):
                fit_rows.append(row)
            if seed in set(args.eval_seeds):
                eval_rows.append(row)

    fit_logits, fit_labels = _load_scores(fit_rows, payload, renderer)
    eval_logits, eval_labels = _load_scores(eval_rows, payload, renderer)
    raw_scores = _sigmoid(eval_logits)

    platt_a, platt_b = _fit_platt(fit_logits, fit_labels)
    temperature = _fit_temperature(fit_logits, fit_labels)
    thresholds, values = _fit_isotonic(
        _sigmoid(fit_logits), fit_labels
    )

    calibrated = {
        "raw": raw_scores,
        "platt": _sigmoid(platt_a * eval_logits + platt_b),
        "temperature": _sigmoid(eval_logits / temperature),
        "isotonic": _apply_isotonic(raw_scores, thresholds, values),
    }
    result = {
        "model": payload.get("model"),
        "fit_rows": len(fit_rows),
        "eval_rows": len(eval_rows),
        "platt": {"a": platt_a, "b": platt_b},
        "temperature": temperature,
        "isotonic": {
            "thresholds": thresholds,
            "values": values,
        },
        "metrics": {
            name: _metrics(eval_labels, scores)
            for name, scores in calibrated.items()
        },
        "note": (
            "Calibrators are fit on fit-seeds and evaluated on eval-seeds; "
            "AUC is invariant under monotone calibration."
        ),
    }
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
