"""Human-readable run-state concepts and an explicit entity vocabulary.

This is the first layer of the interpretability mainline (ADAPT-030).  Unlike
``run-state-hash-v1`` it never hashes entity identities: every card/relic/potion
ID gets its own column, and every concept has a readable definition plus a
source attribution back to the cards that contributed to it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

import numpy as np

from spire_rsi.llm.run_state import RunEntity, RunState

RUN_CONCEPT_VERSION = "run-concept-v1"

CONCEPT_NAMES = (
    "hp_fraction",
    "max_hp",
    "gold_scaled",
    "act_index",
    "total_floor",
    "act_floor",
    "deck_size",
    "relic_count",
    "potion_count",
    "upgrade_fraction",
    "attack_count",
    "skill_count",
    "power_count",
    "curse_count",
    "block_count",
    "draw_count",
    "energy_count",
    "strength_count",
    "vulnerable_count",
    "weak_count",
    "multi_hit_count",
    "aoe_count",
    "exhaust_count",
    "self_damage_count",
    "zero_cost_count",
    "high_cost_count",
    "strength_x_multihit",
    "vulnerable_x_attack",
    "exhaust_x_draw",
    "block_x_low_hp",
)


def concept_names() -> list[str]:
    return list(CONCEPT_NAMES)


def concept_dim() -> int:
    return len(CONCEPT_NAMES)


def _card_meta(renderer: Any, card: RunEntity) -> dict[str, Any]:
    try:
        return renderer._card_meta(card.entity_id, card.upgrade) or {}
    except Exception:  # noqa: BLE001 - missing metadata is a valid public state
        return {}


def _has(text: str, *words: str) -> bool:
    return any(word in text for word in words)


def card_concepts(card: RunEntity, renderer: Any) -> dict[str, int]:
    """Return the binary concept memberships of one card instance."""
    meta = _card_meta(renderer, card)
    text = str(meta.get("text") or "").lower()
    card_type = str(meta.get("type") or "").lower()
    keywords = {str(item).lower() for item in meta.get("keywords") or []}
    tags = {str(item).lower() for item in meta.get("tags") or []}
    vars_dict = meta.get("vars") or {}

    def var(name: str) -> bool:
        return any(str(key).lower() == name for key in vars_dict)

    result = {
        "attack": int(card_type == "attack"),
        "skill": int(card_type == "skill"),
        "power": int(card_type == "power"),
        "curse": int(card_type == "curse"),
        "block": int(
            bool(meta.get("gains_block")) or _has(text, "block")
        ),
        "draw": int(_has(text, "draw") or var("draw")),
        "energy": int(_has(text, "energy") or var("energy")),
        "strength": int(_has(text, "strength") or var("strengthpower")),
        "vulnerable": int(
            _has(text, "vulnerable") or var("vulnerablepower")
        ),
        "weak": int(_has(text, "weak") or var("weakpower")),
        "multi_hit": int(
            bool(re.search(r"\b\d+\s+times\b", text))
            or _has(text, "hitcount")
        ),
        "aoe": int(_has(text, "all enemies", "all enemy")),
        "exhaust": int(
            "exhaust" in keywords or _has(text, "exhaust")
        ),
        "self_damage": int(
            _has(text, "lose") and _has(text, "hp")
            or _has(text, "damage to yourself")
        ),
        "zero_cost": int(meta.get("energy_cost") == 0),
        "high_cost": int(
            isinstance(meta.get("energy_cost"), (int, float))
            and meta.get("energy_cost") >= 2
        ),
    }
    # Tags are public metadata and useful for a few named archetypes.
    if "strike" in tags:
        result["attack"] = 1
    return result


def extract_concepts(state: RunState, renderer: Any) -> dict[str, float]:
    """Extract the fixed concept vector from public state only."""
    totals = {
        key: 0
        for key in (
            "attack",
            "skill",
            "power",
            "curse",
            "block",
            "draw",
            "energy",
            "strength",
            "vulnerable",
            "weak",
            "multi_hit",
            "aoe",
            "exhaust",
            "self_damage",
            "zero_cost",
            "high_cost",
        )
    }
    upgraded = 0
    total_cards = max(1, sum(card.count for card in state.cards))
    for card in state.cards:
        upgraded += card.count if card.upgrade > 0 else 0
        memberships = card_concepts(card, renderer)
        for key in totals:
            totals[key] += memberships.get(key, 0) * card.count

    hp_fraction = state.hp_fraction
    values = {
        "hp_fraction": hp_fraction,
        "max_hp": min(200.0, float(state.max_hp)) / 100.0,
        "gold_scaled": min(1000.0, float(state.gold)) / 300.0,
        "act_index": min(3.0, float(state.act_index)) / 3.0,
        "total_floor": min(60.0, float(state.total_floor)) / 20.0,
        "act_floor": min(20.0, float(state.act_floor)) / 10.0,
        "deck_size": min(40.0, float(state.deck_count)) / 30.0,
        "relic_count": min(20.0, float(len(state.relics))) / 10.0,
        "potion_count": min(5.0, float(len(state.potions))) / 3.0,
        "upgrade_fraction": upgraded / total_cards,
        "attack_count": totals["attack"] / total_cards,
        "skill_count": totals["skill"] / total_cards,
        "power_count": totals["power"] / total_cards,
        "curse_count": totals["curse"] / total_cards,
        "block_count": totals["block"] / total_cards,
        "draw_count": totals["draw"] / total_cards,
        "energy_count": totals["energy"] / total_cards,
        "strength_count": totals["strength"] / total_cards,
        "vulnerable_count": totals["vulnerable"] / total_cards,
        "weak_count": totals["weak"] / total_cards,
        "multi_hit_count": totals["multi_hit"] / total_cards,
        "aoe_count": totals["aoe"] / total_cards,
        "exhaust_count": totals["exhaust"] / total_cards,
        "self_damage_count": totals["self_damage"] / total_cards,
        "zero_cost_count": totals["zero_cost"] / total_cards,
        "high_cost_count": totals["high_cost"] / total_cards,
        "strength_x_multihit": (
            totals["strength"] * totals["multi_hit"]
        )
        / (total_cards * total_cards),
        "vulnerable_x_attack": (
            totals["vulnerable"] * totals["attack"]
        )
        / (total_cards * total_cards),
        "exhaust_x_draw": (
            totals["exhaust"] * totals["draw"]
        )
        / (total_cards * total_cards),
        "block_x_low_hp": (totals["block"] / total_cards)
        * max(0.0, 1.0 - hp_fraction),
    }
    return {name: float(values[name]) for name in CONCEPT_NAMES}


def encode_concepts(
    state: RunState, renderer: Any
) -> tuple[np.ndarray, list[str]]:
    values = extract_concepts(state, renderer)
    vector = np.asarray(
        [values[name] for name in CONCEPT_NAMES], dtype=np.float64
    )
    tokens = [f"{name}={values[name]:.3f}" for name in CONCEPT_NAMES]
    return vector, tokens


def concept_sources(
    state: RunState, renderer: Any, concept: str
) -> list[dict[str, Any]]:
    """Return cards contributing to one concept, for explanation UIs."""
    if concept not in CONCEPT_NAMES:
        raise ValueError(f"unknown concept: {concept}")
    membership_key = {
        "attack_count": "attack",
        "skill_count": "skill",
        "power_count": "power",
        "curse_count": "curse",
        "block_count": "block",
        "draw_count": "draw",
        "energy_count": "energy",
        "strength_count": "strength",
        "vulnerable_count": "vulnerable",
        "weak_count": "weak",
        "multi_hit_count": "multi_hit",
        "aoe_count": "aoe",
        "exhaust_count": "exhaust",
        "self_damage_count": "self_damage",
        "zero_cost_count": "zero_cost",
        "high_cost_count": "high_cost",
    }.get(concept)
    if membership_key is None:
        return []
    sources: list[dict[str, Any]] = []
    for card in state.cards:
        memberships = card_concepts(card, renderer)
        if memberships.get(membership_key, 0):
            sources.append(
                {
                    "card_id": card.entity_id,
                    "name": card.name,
                    "count": card.count,
                    "upgrade": card.upgrade,
                }
            )
    return sources


@dataclass(frozen=True)
class ExplicitRunVocabulary:
    """Explicit per-entity vocabulary; no hash buckets and no collisions."""

    card_ids: tuple[int, ...]
    relic_ids: tuple[int, ...]
    potion_ids: tuple[int, ...]
    version: str = "run-explicit-vocab-v1"

    @classmethod
    def from_states(cls, states: list[RunState]) -> ExplicitRunVocabulary:
        cards = sorted(
            {
                card.entity_id
                for state in states
                for card in state.cards
            }
        )
        relics = sorted(
            {
                relic.entity_id
                for state in states
                for relic in state.relics
            }
        )
        potions = sorted(
            {
                potion.entity_id
                for state in states
                for potion in state.potions
            }
        )
        return cls(tuple(cards), tuple(relics), tuple(potions))

    def feature_names(self) -> list[str]:
        return (
            [f"card:{item}" for item in self.card_ids]
            + [f"relic:{item}" for item in self.relic_ids]
            + [f"potion:{item}" for item in self.potion_ids]
        )

    def encode(self, state: RunState) -> tuple[np.ndarray, list[str]]:
        card_index = {item: i for i, item in enumerate(self.card_ids)}
        relic_index = {
            item: i for i, item in enumerate(self.relic_ids)
        }
        potion_index = {
            item: i for i, item in enumerate(self.potion_ids)
        }
        vector = np.zeros(
            len(self.card_ids) + len(self.relic_ids) + len(self.potion_ids),
            dtype=np.float64,
        )
        tokens: list[str] = []
        total_cards = max(1, sum(card.count for card in state.cards))
        for card in state.cards:
            index = card_index.get(card.entity_id)
            if index is not None:
                vector[index] += card.count / total_cards
                tokens.append(
                    f"card:{card.entity_id}={card.count / total_cards:.3f}"
                )
        offset = len(self.card_ids)
        for relic in state.relics:
            index = relic_index.get(relic.entity_id)
            if index is not None:
                vector[offset + index] += 1.0
                tokens.append(f"relic:{relic.entity_id}=1.000")
        offset += len(self.relic_ids)
        for potion in state.potions:
            index = potion_index.get(potion.entity_id)
            if index is not None:
                vector[offset + index] += 1.0
                tokens.append(f"potion:{potion.entity_id}=1.000")
        return vector, tokens

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "card_ids": list(self.card_ids),
            "relic_ids": list(self.relic_ids),
            "potion_ids": list(self.potion_ids),
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> ExplicitRunVocabulary:
        if payload.get("version") != "run-explicit-vocab-v1":
            raise ValueError(
                f"unsupported explicit vocabulary: {payload.get('version')}"
            )
        return cls(
            tuple(int(item) for item in payload.get("card_ids", [])),
            tuple(int(item) for item in payload.get("relic_ids", [])),
            tuple(int(item) for item in payload.get("potion_ids", [])),
        )
