"""Stricter card-quality diagnostics for CARD_REWARD decisions.

Three estimates are produced for each card:
- explicit: logistic regression with card one-hot main effects + context, strong
  card L2;
- matched: win-rate difference between picked and not-picked offers matched on
  act/floor/HP/deck buckets;
- ipw: inverse-propensity weighted picked-vs-not-picked win-rate difference,
  with propensity estimated from card + context.

All inputs are public; outcomes are game-level and the estimates are
observational, not causal.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

from spire_rsi.llm.run_state import run_state_from_summary


def _sigmoid(values: np.ndarray) -> np.ndarray:
    clipped = np.clip(values, -30.0, 30.0)
    return 1.0 / (1.0 + np.exp(-clipped))


def _norm(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", name.upper()).strip("_")


def _card_name(label: str) -> str | None:
    if not label.startswith("PICK_OFFER_CARD "):
        return None
    rest = label[len("PICK_OFFER_CARD ") :]
    name = rest.split(" [", 1)[0].strip()
    return name[:-1].strip() if name.endswith("+") else name


def _context(row: dict[str, Any]) -> list[float]:
    state = run_state_from_summary(row["summary"])
    total_cards = max(1, sum(card.count for card in state.cards))
    upgraded = sum(card.count for card in state.cards if card.upgrade > 0)
    return [
        state.hp_fraction,
        min(3.0, float(state.act_index)) / 3.0,
        min(60.0, float(state.total_floor)) / 50.0,
        min(40.0, float(state.deck_count)) / 30.0,
        min(20.0, float(len(state.relics))) / 10.0,
        min(5.0, float(len(state.potions))) / 3.0,
        min(1000.0, float(state.gold)) / 300.0,
        upgraded / total_cards,
    ]


def _bucket_context(row: dict[str, Any]) -> tuple[int, int, int, int]:
    state = run_state_from_summary(row["summary"])
    hp_bucket = int(min(4, max(0, state.hp_fraction * 5)))
    return (
        int(state.act_index),
        int(state.total_floor // 5),
        hp_bucket,
        int(min(5, state.deck_count // 10)),
    )


def _fit_logistic(
    matrix: np.ndarray,
    labels: np.ndarray,
    weights: np.ndarray,
    *,
    l2_card: float,
    l2_context: float,
    card_count: int,
    epochs: int = 500,
    learning_rate: float = 0.05,
) -> tuple[np.ndarray, np.ndarray, float]:
    card_weights = np.zeros(card_count, dtype=np.float64)
    context_weights = np.zeros(matrix.shape[1] - card_count, dtype=np.float64)
    intercept = 0.0
    for _ in range(epochs):
        logits = (
            matrix[:, :card_count] @ card_weights
            + matrix[:, card_count:] @ context_weights
            + intercept
        )
        error = (_sigmoid(logits) - labels) * weights
        total = max(1e-9, float(np.sum(weights)))
        card_weights -= learning_rate * (
            matrix[:, :card_count].T @ error / total
            + l2_card * card_weights
        )
        context_weights -= learning_rate * (
            matrix[:, card_count:].T @ error / total
            + l2_context * context_weights
        )
        intercept -= learning_rate * float(np.sum(error) / total)
    return card_weights, context_weights, intercept


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--epochs", type=int, default=500)
    parser.add_argument("--l2-card", type=float, default=5.0)
    parser.add_argument("--l2-context", type=float, default=0.1)
    args = parser.parse_args()

    rows = []
    with Path(args.data).open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("kind") == "CARD_REWARD":
                rows.append(row)

    card_names = sorted(
        {
            _norm(name)
            for row in rows
            for label in row.get("candidate_labels", [])
            for name in [_card_name(label)]
            if name is not None
        }
    )
    card_index = {name: index for index, name in enumerate(card_names)}
    card_count = len(card_names)

    matrix_rows: list[np.ndarray] = []
    outcome_labels: list[float] = []
    pick_labels: list[float] = []
    sample_weights: list[float] = []
    card_rows: list[tuple[int, str, int, bool, float, tuple[int, int, int, int]]] = []

    for row in rows:
        labels = list(row.get("candidate_labels") or [])
        candidates = [
            (label, _card_name(label))
            for label in labels
            if _card_name(label) is not None
        ]
        if not candidates:
            continue
        context = _context(row)
        win = float(row.get("win", 0))
        teacher = str(row.get("teacher_label") or "")
        bucket = _bucket_context(row)
        weight = 1.0 / len(candidates)
        for label, name in candidates:
            norm = _norm(name)
            vector = np.zeros(card_count + len(context), dtype=np.float64)
            vector[card_index[norm]] = 1.0
            vector[card_count:] = context
            matrix_rows.append(vector)
            outcome_labels.append(win)
            picked = 1.0 if label == teacher else 0.0
            pick_labels.append(picked)
            sample_weights.append(weight)
            card_rows.append(
                (card_index[norm], norm, int(row["seed"]), bool(picked), win, bucket)
            )

    matrix = np.asarray(matrix_rows, dtype=np.float64)
    outcome = np.asarray(outcome_labels, dtype=np.float64)
    picked = np.asarray(pick_labels, dtype=np.float64)
    weights = np.asarray(sample_weights, dtype=np.float64)
    card_weights, _context_weights, _intercept = _fit_logistic(
        matrix,
        outcome,
        weights,
        l2_card=args.l2_card,
        l2_context=args.l2_context,
        card_count=card_count,
        epochs=args.epochs,
    )
    propensity, _context_propensity, _intercept_propensity = _fit_logistic(
        matrix,
        picked,
        weights,
        l2_card=args.l2_card,
        l2_context=args.l2_context,
        card_count=card_count,
        epochs=args.epochs,
    )
    propensity_scores = _sigmoid(
        matrix[:, :card_count] @ propensity
        + matrix[:, card_count:] @ _context_propensity
        + _intercept_propensity
    )

    by_card: dict[str, dict[str, Any]] = {}
    for _card_id, norm, _seed, was_picked, win, bucket in card_rows:
        entry = by_card.setdefault(
            norm,
            {
                "offered": 0,
                "picked": 0,
                "picked_wins": 0,
                "not_picked": 0,
                "not_picked_wins": 0,
                "ipw_picked_weight": 0.0,
                "ipw_picked_win_weight": 0.0,
                "ipw_not_picked_weight": 0.0,
                "ipw_not_picked_win_weight": 0.0,
                "matched": defaultdict(lambda: [0, 0, 0, 0]),
            },
        )
        entry["offered"] += 1
        if was_picked:
            entry["picked"] += 1
            entry["picked_wins"] += int(win)
        else:
            entry["not_picked"] += 1
            entry["not_picked_wins"] += int(win)
        # propensity is not aligned to card_rows; filled in the second pass.
        entry["matched"][bucket][0 if was_picked else 2] += 1
        entry["matched"][bucket][1 if was_picked else 3] += int(win)

    for row_index, (_card_id, norm, _seed, was_picked, win, _bucket) in enumerate(card_rows):
        p = float(np.clip(propensity_scores[row_index], 0.05, 0.95))
        entry = by_card[norm]
        if was_picked:
            entry["ipw_picked_weight"] += 1.0 / p
            entry["ipw_picked_win_weight"] += win / p
        else:
            entry["ipw_not_picked_weight"] += 1.0 / (1.0 - p)
            entry["ipw_not_picked_win_weight"] += win / (1.0 - p)

    cards = []
    for norm, entry in sorted(by_card.items()):
        picked_wr = (
            entry["picked_wins"] / entry["picked"] if entry["picked"] else None
        )
        not_picked_wr = (
            entry["not_picked_wins"] / entry["not_picked"]
            if entry["not_picked"]
            else None
        )
        matched_num = 0.0
        matched_den = 0.0
        for _bucket, (p_n, p_w, n_n, n_w) in entry["matched"].items():
            if p_n and n_n:
                matched_num += min(p_n, n_n) * (
                    p_w / p_n - n_w / n_n
                )
                matched_den += min(p_n, n_n)
        ipw_picked_wr = (
            entry["ipw_picked_win_weight"] / entry["ipw_picked_weight"]
            if entry["ipw_picked_weight"]
            else None
        )
        ipw_not_picked_wr = (
            entry["ipw_not_picked_win_weight"] / entry["ipw_not_picked_weight"]
            if entry["ipw_not_picked_weight"]
            else None
        )
        cards.append(
            {
                "norm": norm,
                "offered": entry["offered"],
                "picked": entry["picked"],
                "pick_rate": entry["picked"] / entry["offered"],
                "raw_lift": (
                    picked_wr - not_picked_wr
                    if picked_wr is not None and not_picked_wr is not None
                    else None
                ),
                "matched_lift": matched_num / matched_den if matched_den else None,
                "matched_weight": matched_den,
                "ipw_lift": (
                    ipw_picked_wr - ipw_not_picked_wr
                    if ipw_picked_wr is not None and ipw_not_picked_wr is not None
                    else None
                ),
                "explicit_card_logit": float(card_weights[card_index[norm]]),
            }
        )
    result = {
        "schema": "card-quality-analysis-v1",
        "rows": len(rows),
        "candidate_rows": len(card_rows),
        "cards": cards,
        "note": (
            "Outcome labels are game-level. Explicit/matched/IPW estimates are "
            "observational diagnostics, not causal card effects."
        ),
    }
    Path(args.out).write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "rows": len(rows),
                "candidate_rows": len(card_rows),
                "cards": len(cards),
                "top_offered": cards[:5],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
