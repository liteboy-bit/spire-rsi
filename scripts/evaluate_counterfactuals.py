"""Counterfactual checks for the interpretable concept value model.

For recorded CARD_REWARD decisions, simulate adding each offered card to the
public deck, re-encode the concept vector, and compare the predicted value with
the teacher/executed choice.  Also checks a basic monotonicity sanity condition:
increasing HP should not reduce predicted win probability.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np

from spire_rsi.baselines.spirenet import resolve_runtime_paths
from spire_rsi.config import load_config
from spire_rsi.llm.run_concepts import encode_concepts
from spire_rsi.llm.run_state import RunEntity, RunState, run_state_from_summary
from spire_rsi.llm.spire_obs import PublicFrameRenderer


def _sigmoid(values: np.ndarray) -> np.ndarray:
    clipped = np.clip(values, -30.0, 30.0)
    return 1.0 / (1.0 + np.exp(-clipped))


def _card_name(label: str) -> str | None:
    if not label.startswith("PICK_OFFER_CARD "):
        return None
    rest = label[len("PICK_OFFER_CARD ") :]
    return rest.split(" [", 1)[0].strip()


def _add_card(state: RunState, card_id: int, name: str, upgrade: int) -> RunState:
    cards = list(state.cards)
    for index, card in enumerate(cards):
        if card.entity_id == card_id and card.upgrade == upgrade:
            cards[index] = replace(card, count=card.count + 1)
            break
    else:
        cards.append(RunEntity("card", card_id, name, 1, upgrade))
    return replace(state, deck_count=state.deck_count + 1, cards=tuple(cards))


def _predict(
    state: RunState,
    renderer: PublicFrameRenderer,
    weights: np.ndarray,
    mean: np.ndarray,
    std: np.ndarray,
    intercept: float,
) -> float:
    vector = encode_concepts(state, renderer)[0]
    standardized = (vector - mean) / std
    return float(_sigmoid(np.asarray([standardized @ weights + intercept]))[0])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--data", required=True)
    parser.add_argument("--out", default=None)
    parser.add_argument("--top", type=int, default=5)
    args = parser.parse_args()

    payload = json.loads(Path(args.model).read_text(encoding="utf-8"))
    if payload.get("version") != "interpretable-run-value-v1":
        raise SystemExit("unsupported model version")
    if payload.get("model") != "concepts":
        raise SystemExit("counterfactual script currently supports model=concepts")
    weights = np.asarray(payload["weights"], dtype=np.float64)
    mean = np.asarray(payload["mean"], dtype=np.float64)
    std = np.asarray(payload["std"], dtype=np.float64)
    intercept = float(payload["intercept"])

    paths = resolve_runtime_paths(load_config())
    renderer = PublicFrameRenderer(paths)
    name_to_id: dict[str, int] = {}
    for card_id in range(int(renderer.vocab.sizes()["card"])):
        name = renderer.name("card", card_id)
        name_to_id.setdefault(" ".join(name.lower().split()), card_id)

    total = 0
    teacher_agree = 0
    chosen_agree = 0
    missing = 0
    chosen_delta: list[float] = []
    hp_monotonic = 0
    examples: list[dict[str, Any]] = []
    with Path(args.data).open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("kind") != "CARD_REWARD":
                continue
            labels = list(row.get("candidate_labels") or [])
            if not labels:
                continue
            total += 1
            state = run_state_from_summary(row["summary"])
            base = _predict(
                state, renderer, weights, mean, std, intercept
            )
            values: list[tuple[int, float, float, str]] = []
            for index, label in enumerate(labels):
                name = _card_name(label)
                if name is None:
                    values.append((index, base, 0.0, "SKIP"))
                    continue
                upgrade = 1 if name.endswith("+") else 0
                base_name = name[:-1].strip() if upgrade else name
                card_id = name_to_id.get(" ".join(base_name.lower().split()))
                if card_id is None:
                    missing += 1
                    values.append((index, base, 0.0, f"unknown:{name}"))
                    continue
                next_state = _add_card(
                    state, card_id, base_name, upgrade
                )
                value = _predict(
                    next_state, renderer, weights, mean, std, intercept
                )
                values.append((index, value, value - base, name))
            best = max(values, key=lambda item: item[1])[0]
            teacher_label = str(row.get("teacher_label") or "")
            chosen_label = str(row.get("chosen_label") or "")
            teacher_index = (
                labels.index(teacher_label) if teacher_label in labels else -1
            )
            chosen_index = (
                labels.index(chosen_label) if chosen_label in labels else -1
            )
            teacher_agree += int(best == teacher_index)
            chosen_agree += int(best == chosen_index)
            for index, _value, delta, _name in values:
                if index == chosen_index:
                    chosen_delta.append(delta)
                    break
            hp_state = replace(state, hp=min(state.max_hp, state.hp + 10))
            hp_value = _predict(
                hp_state, renderer, weights, mean, std, intercept
            )
            hp_monotonic += int(hp_value >= base - 1e-12)
            if len(examples) < args.top:
                ranked = sorted(
                    values, key=lambda item: item[1], reverse=True
                )[:3]
                examples.append(
                    {
                        "seed": int(row["seed"]),
                        "step": int(row["step"]),
                        "base_win": base,
                        "chosen": chosen_label,
                        "teacher": teacher_label,
                        "ranked": [
                            {
                                "label": labels[i],
                                "value": value,
                                "delta": delta,
                            }
                            for i, value, delta, _ in ranked
                        ],
                    }
                )

    result = {
        "rows": total,
        "teacher_top1_agreement": teacher_agree / total if total else None,
        "chosen_top1_agreement": chosen_agree / total if total else None,
        "missing_cards": missing,
        "mean_chosen_delta": (
            float(np.mean(chosen_delta)) if chosen_delta else None
        ),
        "hp_monotonic_rate": hp_monotonic / total if total else None,
        "examples": examples,
        "note": (
            "Counterfactual predictions are model simulations, not causal "
            "effects. Teacher/chosen agreement is a consistency check only."
        ),
    }
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
