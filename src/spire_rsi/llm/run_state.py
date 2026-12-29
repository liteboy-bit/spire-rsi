"""Public run-state representation and a high-dimensional hashed embedding.

The low-level combat model sees one combat frame.  Strategic decisions need a
slower view: HP, gold, deck composition, relics, potions, act and floor.  This
module turns that public run state into a fixed-width dense vector so a value
head can score "where am I in this run" and explain which card/relic/potion
tokens moved the score.  It never reads hidden draw order or private host state.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

RUN_STATE_FEATURE_VERSION = "run-state-hash-v1"
RUN_STATE_BUCKETS = {"card": 64, "relic": 32, "potion": 16}
RUN_STATE_NUMERIC_FEATURES = (
    "hp_fraction",
    "hp",
    "gold",
    "act_index",
    "total_floor",
    "act_floor",
    "deck_count",
    "relic_count",
    "potion_count",
    "ascension",
    "upgrade_fraction",
    "curse_fraction",
    "attack_fraction",
    "skill_fraction",
    "power_fraction",
    "average_cost",
)


@dataclass(frozen=True)
class RunEntity:
    kind: str
    entity_id: int
    name: str
    count: int = 1
    upgrade: int = 0


@dataclass(frozen=True)
class RunState:
    hp: int
    max_hp: int
    gold: int
    act_index: int
    act_floor: int
    total_floor: int
    ascension: int
    deck_count: int
    cards: tuple[RunEntity, ...] = field(default_factory=tuple)
    relics: tuple[RunEntity, ...] = field(default_factory=tuple)
    potions: tuple[RunEntity, ...] = field(default_factory=tuple)

    @property
    def hp_fraction(self) -> float:
        return self.hp / max(1, self.max_hp)


def _rows(frame: Any, table: Any, column: Any) -> list[list[int]]:
    rows = frame.tables[int(table)]
    return [list(row) for row in rows.tolist()]


def extract_run_state(frame: Any, renderer: Any, seat_index: int = 0) -> RunState:
    """Extract public run state from a host frame.

    Only public tables are read.  Cards are counted from the DECK zone and
    their public COUNT column; relics/potions exclude the NONE zone.
    """
    S = renderer.S
    seats = frame.tables[int(S.Table.SEATS)]
    if len(seats) <= seat_index:
        raise ValueError(f"seat index {seat_index} is out of range")
    seat = seats[seat_index]
    hp = int(seat[int(S.SeatCol.HP)])
    max_hp = int(seat[int(S.SeatCol.MAX_HP)])
    gold = int(seat[int(S.SeatCol.GOLD)])
    deck_count = int(seat[int(S.SeatCol.DECK_COUNT)])
    ascension = int(frame.gvals[int(S.G.ASCENSION)])
    act_index = int(frame.gvals[int(S.G.ACT_INDEX)])
    act_floor = int(frame.gvals[int(S.G.ACT_FLOOR)])
    total_floor = int(frame.gvals[int(S.G.TOTAL_FLOOR)])

    cards: list[RunEntity] = []
    for row in frame.tables[int(S.Table.CARDS)].tolist():
        if int(row[int(S.CardCol.ZONE)]) != int(S.Zone.DECK):
            continue
        card_id = int(row[int(S.CardCol.CARD_ID)])
        count = int(row[int(S.CardCol.COUNT)])
        upgrade = int(row[int(S.CardCol.UPGRADE_LEVEL)])
        if count <= 0:
            continue
        cards.append(
            RunEntity(
                "card",
                card_id,
                renderer.name("card", card_id),
                count,
                upgrade,
            )
        )

    relics: list[RunEntity] = []
    for row in frame.tables[int(S.Table.RELICS)].tolist():
        if int(row[int(S.RelicCol.ZONE)]) == int(S.Zone.NONE):
            continue
        relic_id = int(row[int(S.RelicCol.RELIC_ID)])
        relics.append(
            RunEntity("relic", relic_id, renderer.name("relic", relic_id), 1)
        )

    potions: list[RunEntity] = []
    for row in frame.tables[int(S.Table.POTIONS)].tolist():
        if int(row[int(S.PotionCol.ZONE)]) == int(S.Zone.NONE):
            continue
        potion_id = int(row[int(S.PotionCol.POTION_ID)])
        potions.append(
            RunEntity("potion", potion_id, renderer.name("potion", potion_id), 1)
        )

    return RunState(
        hp=hp,
        max_hp=max_hp,
        gold=gold,
        act_index=act_index,
        act_floor=act_floor,
        total_floor=total_floor,
        ascension=ascension,
        deck_count=deck_count,
        cards=tuple(cards),
        relics=tuple(relics),
        potions=tuple(potions),
    )


def _bucket(token: str, buckets: int) -> int:
    digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, "little") % buckets


def run_state_feature_names() -> list[str]:
    names = list(RUN_STATE_NUMERIC_FEATURES)
    for kind, buckets in RUN_STATE_BUCKETS.items():
        names.extend(f"{kind}_hash_{index}" for index in range(buckets))
    return names


def run_state_dim() -> int:
    return len(RUN_STATE_NUMERIC_FEATURES) + sum(RUN_STATE_BUCKETS.values())


def _card_meta(renderer: Any, card: RunEntity) -> dict[str, Any]:
    try:
        return renderer._card_meta(card.entity_id, card.upgrade) or {}
    except Exception:  # noqa: BLE001 - missing metadata is a valid public state
        return {}


def encode_run_state(state: RunState, renderer: Any) -> tuple[np.ndarray, list[str]]:
    """Return ``(vector, tokens)``; tokens document which hashes were written."""
    total_cards = max(1, sum(card.count for card in state.cards))
    upgraded = sum(card.count for card in state.cards if card.upgrade > 0)
    curses = 0
    attacks = 0
    skills = 0
    powers = 0
    cost_sum = 0.0
    cost_count = 0
    for card in state.cards:
        meta = _card_meta(renderer, card)
        card_type = str(meta.get("type") or "").lower()
        if card_type == "curse":
            curses += card.count
        elif card_type == "attack":
            attacks += card.count
        elif card_type == "skill":
            skills += card.count
        elif card_type == "power":
            powers += card.count
        cost = meta.get("energy_cost")
        if isinstance(cost, (int, float)) and cost >= 0:
            cost_sum += float(cost) * card.count
            cost_count += card.count

    numeric = {
        "hp_fraction": state.hp_fraction,
        "hp": min(120.0, float(state.hp)) / 120.0,
        "gold": min(1000.0, float(state.gold)) / 300.0,
        "act_index": min(3.0, float(state.act_index)) / 3.0,
        "total_floor": min(60.0, float(state.total_floor)) / 20.0,
        "act_floor": min(20.0, float(state.act_floor)) / 10.0,
        "deck_count": min(40.0, float(state.deck_count)) / 30.0,
        "relic_count": min(20.0, float(len(state.relics))) / 10.0,
        "potion_count": min(5.0, float(len(state.potions))) / 3.0,
        "ascension": min(20.0, float(state.ascension)) / 20.0,
        "upgrade_fraction": upgraded / total_cards,
        "curse_fraction": curses / total_cards,
        "attack_fraction": attacks / total_cards,
        "skill_fraction": skills / total_cards,
        "power_fraction": powers / total_cards,
        "average_cost": cost_sum / max(1, cost_count) / 3.0,
    }

    vector = np.zeros(run_state_dim(), dtype=np.float64)
    for index, name in enumerate(RUN_STATE_NUMERIC_FEATURES):
        vector[index] = float(numeric[name])

    tokens: list[str] = []
    offset = len(RUN_STATE_NUMERIC_FEATURES)
    for card in state.cards:
        token = f"card:{card.entity_id}:u{card.upgrade}"
        bucket = _bucket(token, RUN_STATE_BUCKETS["card"])
        vector[offset + bucket] += card.count / total_cards
        tokens.append(
            f"{token}@hash_{offset + bucket}={card.count / total_cards:.3f}"
        )
        if card.upgrade > 0:
            upgrade_token = f"card:{card.entity_id}:upgraded"
            upgrade_bucket = _bucket(
                upgrade_token, RUN_STATE_BUCKETS["card"]
            )
            vector[offset + upgrade_bucket] += card.count / total_cards
            tokens.append(
                f"{upgrade_token}@hash_{offset + upgrade_bucket}="
                f"{card.count / total_cards:.3f}"
            )
    offset += RUN_STATE_BUCKETS["card"]
    relic_total = max(1, len(state.relics))
    for relic in state.relics:
        token = f"relic:{relic.entity_id}"
        bucket = _bucket(token, RUN_STATE_BUCKETS["relic"])
        vector[offset + bucket] += 1.0 / relic_total
        tokens.append(
            f"{token}@hash_{offset + bucket}={1.0 / relic_total:.3f}"
        )
    offset += RUN_STATE_BUCKETS["relic"]
    potion_total = max(1, len(state.potions))
    for potion in state.potions:
        token = f"potion:{potion.entity_id}"
        bucket = _bucket(token, RUN_STATE_BUCKETS["potion"])
        vector[offset + bucket] += 1.0 / potion_total
        tokens.append(
            f"{token}@hash_{offset + bucket}={1.0 / potion_total:.3f}"
        )
    return vector, tokens


def run_state_from_summary(summary: dict[str, Any]) -> RunState:
    """Rebuild a RunState from the JSON summary written by the collector."""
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


def run_state_summary(state: RunState) -> dict[str, Any]:    return {
        "hp": state.hp,
        "max_hp": state.max_hp,
        "gold": state.gold,
        "act_index": state.act_index,
        "act_floor": state.act_floor,
        "total_floor": state.total_floor,
        "ascension": state.ascension,
        "deck_count": state.deck_count,
        "cards": [
            {
                "id": card.entity_id,
                "name": card.name,
                "count": card.count,
                "upgrade": card.upgrade,
            }
            for card in state.cards
        ],
        "relics": [
            {"id": relic.entity_id, "name": relic.name}
            for relic in state.relics
        ],
        "potions": [
            {"id": potion.entity_id, "name": potion.name}
            for potion in state.potions
        ],
    }


@dataclass(frozen=True)
class RunStateValueModel:
    """Linear value head over the hashed run-state embedding."""

    weights: tuple[float, ...]
    intercept: float
    feature_version: str = RUN_STATE_FEATURE_VERSION
    feature_names: tuple[str, ...] = field(default_factory=tuple)
    target: str = "pwin"

    @classmethod
    def load(cls, path: str) -> RunStateValueModel:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        if payload.get("version") != "run-state-value-v1":
            raise ValueError(
                f"unsupported run-state value version: {payload.get('version')}"
            )
        if payload.get("feature_version") != RUN_STATE_FEATURE_VERSION:
            raise ValueError(
                "run-state value feature version mismatch: "
                f"{payload.get('feature_version')} != {RUN_STATE_FEATURE_VERSION}"
            )
        weights = tuple(float(item) for item in payload["weights"])
        if len(weights) != run_state_dim():
            raise ValueError(
                f"run-state value width {len(weights)} != {run_state_dim()}"
            )
        return cls(
            weights=weights,
            intercept=float(payload.get("intercept", 0.0)),
            feature_names=tuple(
                payload.get("feature_names", run_state_feature_names())
            ),
            target=str(payload.get("target", "pwin")),
        )

    def predict(self, vector: Iterable[float]) -> float:
        values = np.asarray(list(vector), dtype=np.float64)
        if values.shape != (len(self.weights),):
            raise ValueError(
                f"run-state vector shape {values.shape} != {(len(self.weights),)}"
            )
        return float(np.dot(values, np.asarray(self.weights)) + self.intercept)

    def explain(
        self,
        vector: Iterable[float],
        tokens: Iterable[str] | None = None,
        top_k: int = 8,
    ) -> list[dict[str, Any]]:
        values = np.asarray(list(vector), dtype=np.float64)
        weights = np.asarray(self.weights, dtype=np.float64)
        contributions = values * weights
        order = np.argsort(np.abs(contributions))[::-1][:top_k]
        token_list = list(tokens or [])
        rows: list[dict[str, Any]] = []
        for index in order:
            name = (
                self.feature_names[index]
                if index < len(self.feature_names)
                else f"feature_{index}"
            )
            rows.append(
                {
                    "feature": name,
                    "value": float(values[index]),
                    "weight": float(weights[index]),
                    "contribution": float(contributions[index]),
                    "tokens": [
                        token
                        for token in token_list
                        if f"@hash_{index}=" in token
                    ],
                }
            )
        return rows
