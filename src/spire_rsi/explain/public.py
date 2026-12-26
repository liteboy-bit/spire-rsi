"""Strict public projection. The second return value maps LOCAL raw rows to stable action keys."""
from __future__ import annotations

from .act_map import project_map
from .entities import action, code, entity, expand, name, number
from .records import STATES, error, validate


def _group(raw, default="unknown", default_reason="not_recorded"):
    if raw is None:
        return {"status": default, "reason": default_reason, "source": "public_snapshot"}
    if not isinstance(raw, dict):
        error("group", "expected_object")
    state = raw.get("status", "partial")
    if state not in STATES:
        error("group.status", "unknown_state")
    g = {"status": state, "source": "public_snapshot"}
    if state != "complete":
        g["reason"] = code(raw.get("reason") or default_reason, "group.reason", optional=False)
    return g


def _item(raw, resources, locale, prefix):
    ident = entity(raw.get("canonical_id"), prefix, optional=False)
    if not ident.startswith(prefix + ":"):
        error(prefix, "wrong_entity_kind")
    item = {"canonical_id": ident, "label": name(ident, resources, locale)}
    for k in ("quantity", "upgrade", "cost", "slot", "count"):
        if k in raw:
            item[k] = number(raw[k], prefix + "." + k, optional=False)
    for k in ("instance", "unit", "zone"):
        if k in raw:
            item[k] = code(raw[k], prefix + "." + k)
    for k in ("usable", "upgradeable"):
        if k in raw:
            if type(raw[k]) is not bool:
                error(prefix + "." + k, "expected_boolean")
            item[k] = raw[k]
    if "modifiers" in raw:
        item["modifiers"] = sorted(entity(v, "modifiers", optional=False) for v in raw["modifiers"])
    if "modifier_amounts" in raw:
        amounts = raw["modifier_amounts"]
        if not isinstance(amounts, dict) or set(amounts) - set(item.get("modifiers", [])):
            error(prefix + ".modifier_amounts", "unknown_modifier")
        item["modifier_amounts"] = [
            {"canonical_id": k, "amount": number(v, prefix + ".modifier_amounts", optional=False)}
            for k, v in sorted(amounts.items())
        ]
    info = resources.get("entities", {}).get(ident, {})
    if "effect" in info:
        effect = info["effect"].get(locale)
        if isinstance(effect, str):
            item["effect"] = effect
    return item


def _deck(raw, resources, locale):
    g = _group(raw)
    if raw is None:
        return g
    g["total"] = number(raw.get("total"), "deck.total")
    if "cards" not in raw:
        g.update(status="partial", reason="card_identities_not_recorded")
        return g
    cards = [_item(x, resources, locale, "card") for x in raw["cards"]]
    counts = {}
    for c in cards:
        n = c.get("quantity", 1)
        if n <= 0:
            error("deck.cards.quantity", "must_be_positive")
        key = (c["canonical_id"], c.get("upgrade"), tuple(c.get("modifiers", [])),
               tuple((m["canonical_id"], m["amount"]) for m in c.get("modifier_amounts", [])))
        counts[key] = counts.get(key, 0) + n
    g["cards"] = cards
    g["counts"] = [{"canonical_id": k, "upgrade": u, "modifiers": list(m), "quantity": n,
                    **({"modifier_amounts": [{"canonical_id": i, "amount": v} for i, v in amounts]}
                       if amounts else {})}
                   for (k, u, m, amounts), n in counts.items()]
    observed = sum(counts.values())
    if g["total"] is not None and (observed > g["total"] or
                                   (g["status"] == "complete" and observed != g["total"])):
        error("deck.total", "observed_total_mismatch")
    g["observed_total"] = observed
    return g


def _inventory(raw, resources, locale):
    g = _group(raw)
    if raw is None:
        return g
    for plural, kind in (("relics", "relic"), ("potions", "potion")):
        if plural in raw:
            items = [_item(x, resources, locale, kind) for x in raw[plural]]
            slots = [x["slot"] for x in items if "slot" in x]
            if len(set(slots)) != len(slots):
                error("inventory." + plural, "duplicate_slot")
            g[plural] = items
        elif g["status"] == "complete":
            error("inventory." + plural, "missing")
    if "potion_capacity" in raw:
        cap = number(raw["potion_capacity"], "inventory.potion_capacity", optional=False)
        if any(v.get("slot", -1) >= cap for v in g.get("potions", [])):
            error("inventory.potions.slot", "out_of_range")
        g["potion_capacity"] = cap
    return g


def _selection(raw, resources, locale, scene):
    g = _group(raw, "unknown" if scene == "CARD_SELECT" else "not_applicable",
               "not_recorded" if scene == "CARD_SELECT" else "not_selection_screen")
    if raw is None:
        return g
    for k in ("subtype", "pile", "permanence", "intent"):
        if k in raw:
            g[k] = code(raw[k], "selection." + k)
    if "trigger" in raw:
        g["trigger"] = entity(raw["trigger"], "selection.trigger")
    for k in ("energy", "hand_space", "min", "max", "selected", "incoming"):
        if k in raw:
            g[k] = number(raw[k], "selection." + k)
    if (g.get("max") is not None and
            any(g.get(k) is not None and g[k] > g["max"] for k in ("min", "selected"))):
        error("selection.max", "inconsistent_limits")
    if "hand" in raw:
        g["hand"] = [_item(x, resources, locale, "card") for x in raw["hand"]]
    if "upgrade_targets" in raw:
        g["upgrade_targets"] = [_item(x, resources, locale, "card")
                                for x in raw["upgrade_targets"] if x.get("upgradeable") is True]
    if not g.get("permanence") and g["status"] == "complete":
        g.update(status="partial", reason="selection_purpose_unknown")
    return g


def project(snapshot, resources=None, locale="zh"):
    """Input is an already-public intermediate snapshot, never bytes / rendered history."""
    if not isinstance(snapshot, dict):
        error("snapshot", "expected_public_object")
    resources = resources or {}
    if resources:
        if not snapshot.get("game_build") or resources.get("game_build") != snapshot["game_build"]:
            error("resources.game_build", "version_mismatch")
    scene = code(snapshot.get("scene"), "scene", optional=False)
    actions, mapping, used = [], {}, set()
    for i, raw in enumerate(snapshot.get("actions", [])):
        a = action(raw, resources, locale)
        row = number(raw.get("row", i), f"actions[{i}].row", optional=False)
        if row in mapping or a["action_key"] in used:
            error(f"actions[{i}]", "ambiguous_action")
        mapping[row] = a["action_key"]
        used.add(a["action_key"])
        actions.append(a)
    pr = snapshot.get("player")
    player = _group(pr)
    for k in ("hp", "max_hp", "gold", "energy", "block"):
        if pr is not None and k in pr:
            player[k] = number(pr[k], "player." + k)
    deck = _deck(snapshot.get("deck"), resources, locale)
    inv = _inventory(snapshot.get("inventory"), resources, locale)
    roots = {a["source"] for a in actions if a["source"]}
    roots.update(x["canonical_id"] for x in deck.get("cards", []))
    for key in ("potions", "relics"):
        roots.update(x["canonical_id"] for x in inv.get(key, []))
    links = _group(None, "unknown", "same_version_relations_missing")
    if "relations" in resources:
        edges = expand(sorted(roots), resources, locale)
        links = {"status": "partial", "source": "versioned_resources",
                 "reason": "only_known_relations", "edges": edges}
    case = {"schema": "ex.case/1", "scene": scene,
            "role": code(snapshot.get("role"), "role"),
            **{k: number(snapshot.get(k), k) for k in ("act", "floor", "ascension")},
            "game_build": code(snapshot.get("game_build"), "game_build"), "player": player,
            "deck": deck, "inventory": inv, "links": links, "actions": actions,
            "map": project_map(snapshot["map"]) if snapshot.get("map") is not None
            else _group(None, default_reason="map_not_recorded"),
            "selection": _selection(snapshot.get("selection"), resources, locale, scene)}
    # A prevalidated source may supply structured observable facts. Never forward free-form
    # notes, teacher ranks/logits or arbitrary key/value data as purported public facts.
    case["facts"] = []
    observed = {"hp", "max_hp", "energy", "gold", "block", "cost", "upgrade",
                "quantity", "incoming", "hand_space", "remaining", "completed", "total"}
    for i, fact in enumerate(snapshot.get("facts", [])):
        if not isinstance(fact, dict):
            error(f"facts[{i}]", "expected_object")
        metric = fact.get("metric")
        if metric not in observed:
            continue
        case["facts"].append({
            "metric": metric, "value": number(fact.get("value"), f"facts[{i}].value",
                                              optional=False),
            "entity": entity(fact.get("entity"), f"facts[{i}].entity"),
        })
    case["missing"] = [{"field": k, "reason": v["reason"]} for k, v in case.items()
                       if isinstance(v, dict) and v.get("status") in {"partial", "unknown"}]
    # A caller must assign opaque per-record IDs before publishing real cases.
    if "case_id" not in snapshot:
        error("snapshot.case_id", "supply_opaque_id")
    case["case_id"] = code(snapshot["case_id"], "case_id", optional=False)
    return validate("case", case), mapping


def minimal_t4():
    """Self-authored PUBLIC offline fixture. Scores and default choice intentionally absent."""
    snapshot = {"case_id": "c_3cb09ca93a", "game_build": "fixture-1", "scene": "CARD_REWARD",
                "role": "IRONCLAD", "act": 1, "ascension": 10,
                "actions": [{"row": 0, "verb": "PICK_OFFER_CARD", "source": "card:A",
                             "instance": "offer-a", "legal": True},
                            {"row": 1, "verb": "PICK_OFFER_CARD", "source": "card:B",
                             "instance": "offer-b", "legal": True},
                            {"row": 2, "verb": "SKIP", "legal": True}]}
    resources = {"game_build": "fixture-1", "entities": {
        "card:A": {"names": {"zh": "A", "en": "A"}},
        "card:B": {"names": {"zh": "B", "en": "B"}}}}
    return project(snapshot, resources)
