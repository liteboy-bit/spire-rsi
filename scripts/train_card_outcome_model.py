"""Train a candidate-level card-quality model from final run outcomes.

Unlike the CARD_REWARD ranker (which imitates teacher choices), each legal
CARD_REWARD candidate is labelled with the win/loss of the game it occurred in.
The model therefore estimates which candidate/card signals are associated with
winning, not which card the teacher tended to pick.  It is deliberately simple
(logistic regression) and reports both validation prediction metrics and
per-card average scores for correlation with external card statistics.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np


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


def _norm(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", name.upper()).strip("_")


def _card_name(label: str) -> str | None:
    if not label.startswith("PICK_OFFER_CARD "):
        return None
    rest = label[len("PICK_OFFER_CARD ") :]
    name = rest.split(" [", 1)[0].strip()
    return name[:-1].strip() if name.endswith("+") else name


def _read_labels(paths: list[str]) -> dict[tuple[int, int], list[str]]:
    labels: dict[tuple[int, int], list[str]] = {}
    for path in paths:
        with Path(path).open(encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                row = json.loads(line)
                if row.get("kind") == "CARD_REWARD":
                    labels[(int(row["seed"]), int(row["step"]))] = list(
                        row.get("labels") or []
                    )
    return labels


def _read_wins(path: str) -> dict[int, int]:
    wins: dict[int, int] = {}
    with Path(path).open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            wins[int(row["seed"])] = int(row.get("win", 0))
    return wins


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True)
    parser.add_argument("--decisions", nargs="+", required=True)
    parser.add_argument("--outcomes", required=True)
    parser.add_argument("--out-model", required=True)
    parser.add_argument("--out-card-scores", required=True)
    parser.add_argument("--train-seeds", nargs="+", type=int, required=True)
    parser.add_argument("--val-seeds", nargs="+", type=int, required=True)
    parser.add_argument("--l2", type=float, default=0.5)
    parser.add_argument("--epochs", type=int, default=500)
    parser.add_argument("--learning-rate", type=float, default=0.05)
    args = parser.parse_args()

    data = np.load(args.data, allow_pickle=True)
    features = data["feature"]
    states = data["state"]
    entities = data["entity"]
    masks = data["mask"]
    seeds = data["seeds"]
    steps = data["steps"]
    labels_by_step = _read_labels(args.decisions)
    wins = _read_wins(args.outcomes)

    train_x: list[np.ndarray] = []
    train_y: list[float] = []
    val_x: list[np.ndarray] = []
    val_y: list[float] = []
    val_card_labels: list[tuple[str, str] | None] = []
    for index in range(len(features)):
        seed = int(seeds[index])
        step = int(steps[index])
        labels = labels_by_step.get((seed, step))
        if labels is None:
            continue
        win = float(wins.get(seed, 0))
        matrix = np.concatenate(
            [
                features[index],
                np.repeat(
                    states[index][None, :], len(features[index]), axis=0
                ),
                np.repeat(
                    entities[index][None, :], len(features[index]), axis=0
                ),
            ],
            axis=1,
        )
        for position, label in enumerate(labels):
            if position >= len(matrix) or not masks[index, position]:
                continue
            if seed in set(args.train_seeds):
                train_x.append(matrix[position])
                train_y.append(win)
            elif seed in set(args.val_seeds):
                val_x.append(matrix[position])
                val_y.append(win)
                name = _card_name(label)
                val_card_labels.append(
                    (_norm(name), name) if name is not None else None
                )

    train_matrix = np.asarray(train_x, dtype=np.float64)
    val_matrix = np.asarray(val_x, dtype=np.float64)
    train_labels = np.asarray(train_y, dtype=np.float64)
    val_labels = np.asarray(val_y, dtype=np.float64)
    mean = train_matrix.mean(axis=0)
    std = train_matrix.std(axis=0)
    std = np.where(std < 1e-8, 1.0, std)
    train_matrix = (train_matrix - mean) / std
    val_matrix = (val_matrix - mean) / std

    weights = np.zeros(train_matrix.shape[1], dtype=np.float64)
    intercept = 0.0
    for _ in range(args.epochs):
        probabilities = _sigmoid(train_matrix @ weights + intercept)
        error = probabilities - train_labels
        weights -= args.learning_rate * (
            train_matrix.T @ error / len(train_labels) + args.l2 * weights
        )
        intercept -= args.learning_rate * float(np.mean(error))

    val_scores = _sigmoid(val_matrix @ weights + intercept)
    payload = {
        "version": "card-outcome-model-v1",
        "model": "logistic",
        "target": "win",
        "input_dim": int(train_matrix.shape[1]),
        "weights": weights.tolist(),
        "intercept": float(intercept),
        "mean": mean.tolist(),
        "std": std.tolist(),
        "train_rows": len(train_labels),
        "val_rows": len(val_labels),
        "metrics": {
            "train": _metrics(train_labels, _sigmoid(train_matrix @ weights + intercept)),
            "val": _metrics(val_labels, val_scores),
        },
        "note": "Candidate rows share the game outcome; use as an association model, not causal.",
    }
    Path(args.out_model).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    scores_by_card: dict[str, list[float]] = defaultdict(list)
    names_by_card: dict[str, str] = {}
    for score, card in zip(val_scores, val_card_labels, strict=True):
        if card is None:
            continue
        norm, name = card
        names_by_card[norm] = name
        scores_by_card[norm].append(float(score))

    cards = [
        {
            "norm": norm,
            "name": names_by_card[norm],
            "offered": len(values),
            "model_mean_win_probability": float(np.mean(values)),
        }
        for norm, values in sorted(scores_by_card.items())
    ]
    Path(args.out_card_scores).write_text(
        json.dumps({"cards": cards, "card_count": len(cards)}, ensure_ascii=False, indent=2)
        + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "train_rows": len(train_labels),
                "val_rows": len(val_labels),
                "metrics": payload["metrics"],
                "cards": len(cards),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
