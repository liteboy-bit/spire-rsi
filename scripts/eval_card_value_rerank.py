"""Evaluate the run-state value head as a CARD_REWARD counterfactual ranker.

The value head is trained on teacher ``pwin`` labels.  This script asks a
narrower question: if we add one offered card to the recorded deck and re-encode
the run state, does the predicted value rank the teacher's chosen card above
the other offers and Skip?  It is an offline diagnostic only; it never changes
the default policy.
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
from spire_rsi.llm.run_state import (
    RunEntity,
    RunState,
    RunStateValueModel,
    encode_run_state,
)
from spire_rsi.llm.spire_obs import PublicFrameRenderer


def _state_from_summary(summary: dict[str, Any]) -> RunState:
    cards = tuple(
        RunEntity(
            "card",
            int(item["id"]),
            str(item.get("name", "")),
            int(item.get("count", 1)),
            int(item.get("upgrade", 0)),
        )
        for item in summary.get("cards", [])
    )
    relics = tuple(
        RunEntity("relic", int(item["id"]), str(item.get("name", "")), 1)
        for item in summary.get("relics", [])
    )
    potions = tuple(
        RunEntity("potion", int(item["id"]), str(item.get("name", "")), 1)
        for item in summary.get("potions", [])
    )
    return RunState(
        hp=int(summary["hp"]),
        max_hp=int(summary["max_hp"]),
        gold=int(summary["gold"]),
        act_index=int(summary["act_index"]),
        act_floor=int(summary["act_floor"]),
        total_floor=int(summary["total_floor"]),
        ascension=int(summary["ascension"]),
        deck_count=int(summary["deck_count"]),
        cards=cards,
        relics=relics,
        potions=potions,
    )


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


def _normalize_name(name: str) -> str:
    return " ".join(name.lower().split())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--runstate", required=True)
    parser.add_argument("--decisions", required=True)
    parser.add_argument("--out", default=None)
    parser.add_argument("--top", type=int, default=5)
    args = parser.parse_args()

    paths = resolve_runtime_paths(load_config())
    renderer = PublicFrameRenderer(paths)
    name_to_id: dict[str, int] = {}
    for card_id in range(int(renderer.vocab.sizes()["card"])):
        name = renderer.name("card", card_id)
        name_to_id.setdefault(_normalize_name(name), card_id)

    model = RunStateValueModel.load(args.model)
    decisions: dict[tuple[int, int], dict[str, Any]] = {}
    with Path(args.decisions).open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            decisions[(int(row["seed"]), int(row["step"]))] = row

    total = 0
    teacher_agree = 0
    actual_agree = 0
    missing = 0
    chosen_delta: list[float] = []
    examples: list[dict[str, Any]] = []
    with Path(args.runstate).open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("kind") != "CARD_REWARD":
                continue
            decision = decisions.get((int(row["seed"]), int(row["step"])))
            if decision is None:
                continue
            total += 1
            state = _state_from_summary(row["summary"])
            base_vector, base_tokens = encode_run_state(state, renderer)
            base_value = float(model.predict(base_vector))
            labels = list(decision.get("labels") or [])
            values: list[tuple[int, float, float, str]] = []
            for index, label in enumerate(labels):
                name = _card_name(label)
                if name is None:
                    values.append((index, base_value, 0.0, "SKIP"))
                    continue
                upgrade = 1 if name.endswith("+") else 0
                base_name = name[:-1].strip() if upgrade else name
                card_id = name_to_id.get(_normalize_name(base_name))
                if card_id is None:
                    missing += 1
                    values.append((index, base_value, 0.0, f"unknown:{name}"))
                    continue
                next_state = _add_card(state, card_id, base_name, upgrade)
                vector, _ = encode_run_state(next_state, renderer)
                value = float(model.predict(vector))
                values.append((index, value, value - base_value, name))
            best_index = max(values, key=lambda item: item[1])[0] if values else -1
            chosen_index = int(decision.get("chosen", -1))
            teacher_label = str(decision.get("teacher_label", ""))
            teacher_index = (
                labels.index(teacher_label) if teacher_label in labels else -1
            )
            if teacher_index == best_index:
                teacher_agree += 1
            if chosen_index == best_index:
                actual_agree += 1
            for index, _value, delta, _name in values:
                if index == chosen_index:
                    chosen_delta.append(delta)
                    break
            if len(examples) < args.top:
                ranked = sorted(
                    values, key=lambda item: item[1], reverse=True
                )[:3]
                examples.append(
                    {
                        "seed": int(row["seed"]),
                        "step": int(row["step"]),
                        "base_pwin": base_value,
                        "chosen": decision.get("teacher_label"),
                        "ranked": [
                            {"label": labels[i], "value": v, "delta": d}
                            for i, v, d, _ in ranked
                        ],
                    }
                )

    result = {
        "total": total,
        "teacher_top1_agreement": (
            teacher_agree / total if total else None
        ),
        "actual_top1_agreement": actual_agree / total if total else None,
        "missing_cards": missing,
        "mean_chosen_delta": (
            float(np.mean(chosen_delta)) if chosen_delta else None
        ),
        "examples": examples,
    }
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
