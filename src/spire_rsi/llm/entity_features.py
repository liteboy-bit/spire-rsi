"""Entity-identity features for public SpireHost frames.

The current combat grid's numeric features describe *what* an action does but
not *which* card, relic, enemy, or power is involved.  This encoder adds a
fixed-width, deterministic hashed identity vector.  It is a feature interface,
not a learned embedding; a future model can replace the hash buckets with
trainable entity embeddings while keeping the same contract.
"""

from __future__ import annotations

import hashlib
import math
from typing import Any

ENTITY_FEATURE_COUNT = 64
ENTITY_FEATURE_VERSION = "entity-hash-v1"


def entity_feature_names() -> list[str]:
    return [f"entity_hash_{index}" for index in range(ENTITY_FEATURE_COUNT)]


def _table_rows(frame: Any, table: Any) -> list[list[int]]:
    try:
        raw = frame.tables[int(table)]
        return raw.tolist() if hasattr(raw, "tolist") else list(raw)
    except Exception:  # noqa: BLE001 - missing table means neutral features
        return []


def _add_hash(vector: list[float], key: str, weight: float) -> None:
    digest = hashlib.blake2b(key.encode("utf-8"), digest_size=8).digest()
    value = int.from_bytes(digest, "little")
    bucket = value % len(vector)
    sign = 1.0 if (value >> 63) & 1 else -1.0
    vector[bucket] += sign * weight


def entity_features(
    frame: Any,
    renderer: Any,
    *,
    dim: int = ENTITY_FEATURE_COUNT,
) -> list[float]:
    """Return a deterministic, L2-normalized identity vector.

    Only public tables are read.  Unknown or malformed rows are ignored so a
    feature failure cannot terminate an episode.
    """
    if dim <= 0:
        raise ValueError("entity feature dimension must be positive")
    vector = [0.0] * int(dim)
    S = getattr(renderer, "S", None)
    if S is None:
        return vector

    card_zones = {
        int(S.Zone.HAND): 1.0,
        int(S.Zone.DRAW): 0.25,
        int(S.Zone.DISCARD): 0.25,
        int(S.Zone.EXHAUST): 0.1,
        int(S.Zone.PLAY): 0.5,
        int(S.Zone.DECK): 0.35,
        int(S.Zone.CHOICE): 1.5,
        int(S.Zone.OFFER): 1.5,
        int(S.Zone.PREVIEW): 0.2,
    }
    for row in _table_rows(frame, S.Table.CARDS):
        try:
            zone = int(row[int(S.CardCol.ZONE)])
            card_id = int(row[int(S.CardCol.CARD_ID)])
            count = max(1, int(row[int(S.CardCol.COUNT)]))
            upgrade = int(row[int(S.CardCol.UPGRADE_LEVEL)])
        except (IndexError, TypeError, ValueError):
            continue
        weight = card_zones.get(zone, 0.2) * min(count, 5)
        _add_hash(vector, f"card:{card_id}", weight)
        if upgrade > 0:
            _add_hash(vector, f"card_up:{card_id}", 0.5 * weight)

    for row in _table_rows(frame, S.Table.RELICS):
        try:
            relic_id = int(row[int(S.RelicCol.RELIC_ID)])
        except (IndexError, TypeError, ValueError):
            continue
        _add_hash(vector, f"relic:{relic_id}", 1.0)

    for row in _table_rows(frame, S.Table.CREATURES):
        try:
            if int(row[int(S.CreatureCol.ALIVE)]) == 0:
                continue
            model_id = int(row[int(S.CreatureCol.MODEL_ID)])
        except (IndexError, TypeError, ValueError):
            continue
        _add_hash(vector, f"creature:{model_id}", 1.0)

    for row in _table_rows(frame, S.Table.POWERS):
        try:
            power_id = int(row[int(S.PowerCol.POWER_ID)])
            amount = abs(int(row[int(S.PowerCol.AMOUNT)]))
        except (IndexError, TypeError, ValueError):
            continue
        _add_hash(vector, f"power:{power_id}", 0.5 + min(amount, 10) * 0.05)

    for row in _table_rows(frame, S.Table.POTIONS):
        try:
            potion_id = int(row[int(S.PotionCol.POTION_ID)])
        except (IndexError, TypeError, ValueError):
            continue
        _add_hash(vector, f"potion:{potion_id}", 0.5)

    norm = math.sqrt(sum(value * value for value in vector))
    if norm > 0.0:
        vector = [value / norm for value in vector]
    return vector


def entity_feature_metadata() -> dict[str, Any]:
    return {
        "version": ENTITY_FEATURE_VERSION,
        "dim": ENTITY_FEATURE_COUNT,
        "names": entity_feature_names(),
    }
