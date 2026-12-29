"""Teacher-free features for non-combat decision kinds.

The combat and card-reward grids already have their own feature builders.  The
remaining kinds (MAP, SHOP, REST, EVENT, CARD_SELECT, ...) mostly present a
small set of labelled options, so this module uses one deterministic vector
that works for every kind:

* the action verb one-hot;
* coarse semantic flags parsed from the public label;
* a small set of card/state/price numerics;
* a hashed card-id bucket (same 128 buckets as the reward grid);
* deterministic token-hash buckets for option text.

No grid score, static card rating or teacher probability is used here.  A
downstream model therefore learns from observable choice content rather than
from the heuristic it is meant to replace.
"""

from __future__ import annotations

import hashlib
import math
import re
from typing import Any

from .policy_grid import (
    CANCEL,
    CHOOSE_OPTION,
    CONFIRM_SELECTION,
    CRYSTAL_CLICK,
    DISCARD_POTION,
    END_TURN,
    OPEN_CHEST,
    PICK_OFFER_CARD,
    PLAY_CARD,
    PROCEED,
    SELECT_CARD,
    SKIP,
    TRAVEL,
    USE_POTION,
    _price_from_label,
)

GENERIC_FEATURE_VERSION = "decision-text-v1"
GENERIC_CARD_BUCKETS = 128
GENERIC_LEXICAL_BUCKETS = 64

_GENERIC_VERBS = (
    END_TURN,
    PLAY_CARD,
    USE_POTION,
    DISCARD_POTION,
    TRAVEL,
    SELECT_CARD,
    CONFIRM_SELECTION,
    CANCEL,
    SKIP,
    CHOOSE_OPTION,
    PICK_OFFER_CARD,
    PROCEED,
    OPEN_CHEST,
    CRYSTAL_CLICK,
)
_GENERIC_VERB_SLOTS = 16

_GENERIC_CATEGORIES = (
    "skip",
    "proceed",
    "confirm",
    "cancel",
    "heal",
    "rest",
    "smith",
    "upgrade",
    "remove",
    "travel",
    "monster",
    "elite",
    "shop",
    "treasure",
    "event",
    "boss",
    "unknown",
    "potion",
    "relic",
    "card",
    "gold",
    "attack",
    "skill",
    "power",
)

_GENERIC_NUMERIC = (
    "action_index",
    "action_count",
    "cost",
    "damage",
    "block",
    "price",
    "hp_fraction",
    "gold",
    "deck_count",
    "act_index",
    "total_floor",
    "enemy_count",
    "incoming",
    "energy",
    "hand_count",
    "combat_round",
    "is_card",
    "is_attack",
    "is_skill",
    "is_power",
    "rarity_common",
    "rarity_uncommon",
    "rarity_rare",
    "bias",
)

GENERIC_ACTION_FEATURE_COUNT = (
    _GENERIC_VERB_SLOTS
    + len(_GENERIC_CATEGORIES)
    + len(_GENERIC_NUMERIC)
    + GENERIC_CARD_BUCKETS
    + GENERIC_LEXICAL_BUCKETS
)


def generic_action_feature_names() -> list[str]:
    names = [f"verb_{verb}" for verb in _GENERIC_VERBS]
    names.extend(f"verb_slot_{index}" for index in range(len(_GENERIC_VERBS), _GENERIC_VERB_SLOTS))
    names.extend(f"category_{name}" for name in _GENERIC_CATEGORIES)
    names.extend(_GENERIC_NUMERIC)
    names.extend(f"card_bucket_{index}" for index in range(GENERIC_CARD_BUCKETS))
    names.extend(f"lex_bucket_{index}" for index in range(GENERIC_LEXICAL_BUCKETS))
    return names


def _card_var(meta: dict[str, Any], name: str) -> float:
    value = (meta.get("vars") or {}).get(name)
    if not isinstance(value, dict):
        return 0.0
    try:
        return float(value.get("base") or 0)
    except (TypeError, ValueError):
        return 0.0


def _label_tokens(label: str) -> list[str]:
    return re.findall(r"[a-z0-9_+]+", label.lower())


def _lexical_hash(tokens: list[str]) -> list[float]:
    buckets = [0.0] * GENERIC_LEXICAL_BUCKETS
    for token in tokens:
        digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
        value = int.from_bytes(digest, "big")
        index = value % GENERIC_LEXICAL_BUCKETS
        sign = 1.0 if (value >> 63) == 0 else -1.0
        buckets[index] += sign
    scale = 1.0 / math.sqrt(max(1, len(tokens)))
    return [value * scale for value in buckets]


def generic_action_features(
    grid: Any,
    frame: Any,
    state: dict[str, Any],
    context: Any,
) -> list[float]:
    """Return the generic feature vector for one legal action.

    ``grid`` is a :class:`PolicyGrid`; it is only used for its renderer and
    card-metadata lookup.  The vector contains no teacher or grid score.
    """
    S = grid.renderer.S
    tables = frame.tables
    cards = tables[int(S.Table.CARDS)].tolist()
    card = None
    if (
        context.verb in (PLAY_CARD, SELECT_CARD, PICK_OFFER_CARD)
        and 0 <= int(context.source_row) < len(cards)
    ):
        card = cards[int(context.source_row)]
    meta = grid._card_meta(card) if card is not None else None
    meta = meta or {}
    label = str(context.label or "").lower()
    tokens = _label_tokens(label)
    token_set = set(tokens)

    card_id = int(card[int(S.CardCol.CARD_ID)]) if card is not None else -1
    card_type = str(meta.get("type") or "").lower()
    rarity = str(meta.get("rarity") or "").lower()
    cost = 0.0
    if card is not None:
        cost = float(card[int(S.CardCol.ENERGY_COST)])
    if cost < 0:
        cost = 0.0

    categories = {
        "skip": context.verb == SKIP or "skip" in token_set,
        "proceed": context.verb == PROCEED or "proceed" in token_set,
        "confirm": context.verb == CONFIRM_SELECTION or "confirm" in token_set,
        "cancel": context.verb == CANCEL or "cancel" in token_set,
        "heal": "heal" in token_set or "healing" in token_set,
        "rest": "rest" in token_set,
        "smith": "smith" in token_set or "forge" in token_set,
        "upgrade": "upgrade" in token_set,
        "remove": "remove" in token_set or "purge" in token_set,
        "travel": context.verb == TRAVEL or "travel" in token_set,
        "monster": "monster" in token_set,
        "elite": "elite" in token_set,
        "shop": "shop" in token_set or "merchant" in token_set,
        "treasure": "treasure" in token_set or "chest" in token_set,
        "event": "event" in token_set,
        "boss": "boss" in token_set,
        "unknown": "unknown" in token_set or "?" in label,
        "potion": "potion" in token_set,
        "relic": "relic" in token_set,
        "card": meta is not None or "card" in token_set,
        "gold": "gold" in token_set,
        "attack": card_type == "attack" or "attack" in token_set,
        "skill": card_type == "skill" or "skill" in token_set,
        "power": card_type == "power" or "power" in token_set,
    }

    action_count = len(tables[int(S.Table.ACTIONS)])
    price = _price_from_label(label)
    numeric = {
        "action_index": min(20, int(context.index)) / 20.0,
        "action_count": min(20, action_count) / 20.0,
        "cost": min(5.0, max(0.0, cost)) / 3.0,
        "damage": min(60.0, _card_var(meta, "Damage")) / 20.0,
        "block": min(60.0, _card_var(meta, "Block")) / 20.0,
        "price": min(400.0, float(price or 0)) / 200.0,
        "hp_fraction": float(state.get("hp_fraction", 0.0)),
        "gold": min(1000, int(state.get("gold", 0))) / 300.0,
        "deck_count": min(40, int(state.get("deck_count", 0))) / 30.0,
        "act_index": min(3, int(state.get("act_index", 0))) / 3.0,
        "total_floor": min(60, int(state.get("total_floor", 0))) / 20.0,
        "enemy_count": min(5, len(state.get("enemy_hp_fraction", []))) / 5.0,
        "incoming": min(60, int(state.get("incoming", 0))) / 30.0,
        "energy": min(3, int(state.get("energy", 0))) / 3.0,
        "hand_count": min(10, int(state.get("hand_count", 0))) / 10.0,
        "combat_round": min(20, int(state.get("combat_round", 0))) / 20.0,
        "is_card": 1.0 if card is not None else 0.0,
        "is_attack": 1.0 if card_type == "attack" else 0.0,
        "is_skill": 1.0 if card_type == "skill" else 0.0,
        "is_power": 1.0 if card_type == "power" else 0.0,
        "rarity_common": 1.0 if rarity == "common" else 0.0,
        "rarity_uncommon": 1.0 if rarity == "uncommon" else 0.0,
        "rarity_rare": 1.0 if rarity == "rare" else 0.0,
        "bias": 1.0,
    }

    vector = [
        1.0 if context.verb == verb else 0.0 for verb in _GENERIC_VERBS
    ]
    vector.extend(0.0 for _ in range(_GENERIC_VERB_SLOTS - len(_GENERIC_VERBS)))
    vector.extend(1.0 if categories[name] else 0.0 for name in _GENERIC_CATEGORIES)
    vector.extend(float(numeric[name]) for name in _GENERIC_NUMERIC)
    vector.extend(
        1.0 if card_id >= 0 and card_id % GENERIC_CARD_BUCKETS == index else 0.0
        for index in range(GENERIC_CARD_BUCKETS)
    )
    vector.extend(_lexical_hash(tokens))
    if len(vector) != GENERIC_ACTION_FEATURE_COUNT:
        raise RuntimeError(
            f"generic action feature width {len(vector)} != "
            f"{GENERIC_ACTION_FEATURE_COUNT}"
        )
    return vector
