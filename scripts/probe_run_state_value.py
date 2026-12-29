"""Probe a trained run-state value head with counterfactual card/potion edits.

This is an offline diagnostic: it reads a recorded row, reconstructs the public
run state, and asks how the predicted win probability moves when one card or
potion is added/removed.  It does not execute actions or change the policy.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from spire_rsi.baselines.spirenet import resolve_runtime_paths
from spire_rsi.config import load_config
from spire_rsi.llm.run_state import (
    RunEntity,
    RunState,
    RunStateValueModel,
    encode_run_state,
)
from spire_rsi.llm.spire_obs import PublicFrameRenderer


def _row(path: str, seed: int, step: int | None) -> dict:
    rows = [
        json.loads(line)
        for line in Path(path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    matches = [row for row in rows if int(row["seed"]) == seed]
    if step is not None:
        matches = [row for row in matches if int(row["step"]) == step]
    if not matches:
        raise SystemExit(f"no row for seed={seed} step={step}")
    return matches[-1]


def _state_from_row(row: dict) -> RunState:
    summary = row["summary"]
    return RunState(
        hp=int(summary["hp"]),
        max_hp=int(summary["max_hp"]),
        gold=int(summary["gold"]),
        act_index=int(summary["act_index"]),
        act_floor=int(summary["act_floor"]),
        total_floor=int(summary["total_floor"]),
        ascension=int(summary["ascension"]),
        deck_count=int(summary["deck_count"]),
        cards=tuple(
            RunEntity(
                "card",
                int(card["id"]),
                str(card["name"]),
                int(card["count"]),
                int(card["upgrade"]),
            )
            for card in summary["cards"]
        ),
        relics=tuple(
            RunEntity("relic", int(relic["id"]), str(relic["name"]))
            for relic in summary["relics"]
        ),
        potions=tuple(
            RunEntity("potion", int(potion["id"]), str(potion["name"]))
            for potion in summary["potions"]
        ),
    )


def _replace_card(state: RunState, card_id: int, delta: int) -> RunState:
    cards = []
    found = False
    for card in state.cards:
        if card.entity_id == card_id and not found:
            found = True
            count = card.count + delta
            if count > 0:
                cards.append(
                    RunEntity(
                        card.kind,
                        card.entity_id,
                        card.name,
                        count,
                        card.upgrade,
                    )
                )
            continue
        cards.append(card)
    if not found and delta > 0:
        cards.append(RunEntity("card", card_id, f"card-{card_id}", delta, 0))
    deck_count = state.deck_count + delta
    return RunState(
        hp=state.hp,
        max_hp=state.max_hp,
        gold=state.gold,
        act_index=state.act_index,
        act_floor=state.act_floor,
        total_floor=state.total_floor,
        ascension=state.ascension,
        deck_count=max(0, deck_count),
        cards=tuple(cards),
        relics=state.relics,
        potions=state.potions,
    )


def _replace_potion(state: RunState, potion_id: int, delta: int) -> RunState:
    potions = list(state.potions)
    if delta < 0:
        for index, potion in enumerate(potions):
            if potion.entity_id == potion_id:
                potions.pop(index)
                break
    elif delta > 0:
        potions.append(RunEntity("potion", potion_id, f"potion-{potion_id}"))
    return RunState(
        hp=state.hp,
        max_hp=state.max_hp,
        gold=state.gold,
        act_index=state.act_index,
        act_floor=state.act_floor,
        total_floor=state.total_floor,
        ascension=state.ascension,
        deck_count=state.deck_count,
        cards=state.cards,
        relics=state.relics,
        potions=tuple(potions),
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--data", required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--step", type=int, default=None)
    parser.add_argument("--add-card-id", type=int, default=None)
    parser.add_argument("--remove-card-id", type=int, default=None)
    parser.add_argument("--add-potion-id", type=int, default=None)
    parser.add_argument("--remove-potion-id", type=int, default=None)
    parser.add_argument("--top", type=int, default=8)
    args = parser.parse_args()

    model = RunStateValueModel.load(args.model)
    row = _row(args.data, args.seed, args.step)
    paths = resolve_runtime_paths(load_config())
    renderer = PublicFrameRenderer(paths)
    state = _state_from_row(row)
    vector, tokens = encode_run_state(state, renderer)
    base = model.predict(vector)
    print(f"seed={args.seed} step={row['step']} kind={row['kind']}")
    print(
        f"floor={state.total_floor} hp={state.hp}/{state.max_hp} "
        f"gold={state.gold} deck={state.deck_count} "
        f"relics={len(state.relics)} potions={len(state.potions)}"
    )
    print(f"pwin={base:.4f}")
    print("top contributions:")
    for item in model.explain(vector, tokens, top_k=args.top):
        print(
            f"  {item['feature']} value={item['value']:.3f} "
            f"weight={item['weight']:.3f} "
            f"contribution={item['contribution']:+.4f} "
            f"{','.join(item['tokens'][:2])}"
        )
    edits = [
        ("add_card", _replace_card(state, args.add_card_id, 1))
        if args.add_card_id is not None
        else None,
        ("remove_card", _replace_card(state, args.remove_card_id, -1))
        if args.remove_card_id is not None
        else None,
        ("add_potion", _replace_potion(state, args.add_potion_id, 1))
        if args.add_potion_id is not None
        else None,
        ("remove_potion", _replace_potion(state, args.remove_potion_id, -1))
        if args.remove_potion_id is not None
        else None,
    ]
    for edit in edits:
        if edit is None:
            continue
        label, new_state = edit
        new_vector, _ = encode_run_state(new_state, renderer)
        value = model.predict(new_vector)
        print(f"{label}: pwin={value:.4f} delta={value - base:+.4f}")


if __name__ == "__main__":
    main()
