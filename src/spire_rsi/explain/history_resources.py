"""Local historical-state projection and separately qualified catalog reference facts.

The historical policy revision is not a game build. Public observations never acquire a build
from the filename of a catalog. No file is read on module import.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path

from .entities import code, entity, number, position
from .public import project
from .records import error, loads

_KINDS = {"card": "cards", "relic": "relics", "potion": "potions"}
_REST = {"SMITH": ("升级", "Smith"), "HEAL": ("休息", "Rest")}
# Known ID-to-ID references; only emit an edge when the source catalog text actually names
# the destination. Labels are used to verify the reference, never to identify an action.
_LINKS = {
    "relic:NEOWS_TORMENT": (("adds_card", "card:NEOWS_FURY"),),
    "relic:DOWSING_ROD": (("adds_card", "card:DOWSING"),),
    "card:DOWSING": (("transforms_into", "card:ABUNDANCE"),),
}
_TAG = re.compile(r"\[/?(?:gold|blue|green|red|orange|purple|white|gray|grey)\]", re.I)
_VAR = re.compile(r"\{([A-Za-z_]\w*)(?::diff\(\))?\}")
_ENERGY = re.compile(r"\{([A-Za-z_]\w*):energyIcons\(\)\}")
_PLURAL = re.compile(r"\{([A-Za-z_]\w*):plural:([^{}|]*)\|([^{}|]*)\}")
# A branch may contain a nested value placeholder. Drop the whole combat preview on
# known noncombat screens before attempting to fill a dynamic value it does not need.
_IN_COMBAT = re.compile(r"\{InCombat:((?:[^{}|]|\{[^{}]*\})*)\|((?:[^{}|]|\{[^{}]*\})*)\}")
_NONCOMBAT = {"CARD_REWARD", "BUNDLE", "REST", "EVENT", "MAP", "SHOP"}
_UP = re.compile(r"\{IfUpgraded:show:([^{}|]*)\|([^{}|]*)\}")
_CHOOSE = re.compile(r"\{([A-Za-z_]\w*):choose\((-?\d+)\):([^{}|]*)\|([^{}|]*)\}")


def _obj(value, path):
    if not isinstance(value, Mapping):
        error(path, "expected_object")
    return value


def _rows(value, path):
    if not isinstance(value, list):
        error(path, "expected_array")
    return value


def _id(kind, value):
    return entity(f"{kind}:{code(value, 'history.entity_id', optional=False)}", "history.entity")


def _inst(value):
    if value is None:
        return None
    if type(value) is int:
        return "i" + str(number(value, "history.instance", optional=False))
    return code(value, "history.instance", optional=False)


def _deck_item(raw):
    raw = _obj(raw, "history.deck[]")
    item = {"canonical_id": _id("card", raw.get("id")),
            "quantity": number(raw.get("count"), "history.deck.count", optional=False)}
    if item["quantity"] < 1:
        error("history.deck.count", "must_be_positive")
    if raw.get("upgraded") is not None:
        item["upgrade"] = number(raw["upgraded"], "history.deck.upgraded", optional=False)
    if raw.get("enchantment") is not None:
        ref = _id("modifier", raw["enchantment"])
        item["modifiers"] = [ref]
        amount = raw.get("enchant_amount")
        if amount not in (None, -1):
            item["modifier_amounts"] = {ref: number(amount, "history.deck.enchant_amount")}
    return item


def state_groups(state):
    """Project a state/v2 or state/v3 header, deck, inventory and observed scene; no actions."""
    s = _obj(state, "history.state")
    if s.get("schema") not in {"state/v2", "state/v3"}:
        error("history.schema", "unsupported_state_version")
    pl = _obj(s.get("player"), "history.player")
    player = {"status": "partial", "reason": "only_recorded_player_fields"}
    for field in ("hp", "max_hp", "gold", "energy", "block"):
        if pl.get(field) is not None:
            player[field] = number(pl[field], "player." + field)
    if player.get("hp", 0) > player.get("max_hp", player.get("hp", 0)):
        error("history.player.hp", "exceeds_maximum")
    deck = {"status": "partial", "reason": "record_not_declared_complete",
            "total": number(pl.get("deck_count"), "history.player.deck_count")}
    complete = s.get("deck_complete")
    if complete is not None and type(complete) is not bool:
        error("history.deck_complete", "expected_boolean")
    if s.get("deck") is not None:
        deck["cards"] = [_deck_item(r) for r in _rows(s["deck"], "history.deck")]
        observed = sum(i["quantity"] for i in deck["cards"])
        if deck["total"] is not None and (
            observed > deck["total"] or (complete and observed != deck["total"])
        ):
            error("history.deck", "observed_total_mismatch")
        if complete and observed == deck["total"]:
            deck.update(status="complete")
            del deck["reason"]
    elif complete:
        error("history.deck", "declared_complete_without_cards")
    inv = {"status": "partial", "reason": "capacity_or_availability_not_recorded"}
    for plural in ("relics", "potions"):
        if s.get(plural) is None:
            continue
        items = []
        for raw in _rows(s[plural], "history." + plural):
            raw = _obj(raw, "history." + plural)
            it = {"canonical_id": _id("relic" if plural == "relics" else "potion", raw.get("id"))}
            if raw.get("slot") is not None:
                it["slot"] = number(raw["slot"], plural + ".slot")
            items.append(it)
        inv[plural] = items
    act_ix = number(s.get("act_index"), "history.act_index")
    ctx = {"map_edges_status": "unknown"}
    for field, kind in (("boss", "encounter"), ("second_boss", "encounter"),
                        ("event", "event"), ("ancient_event", "event")):
        if s.get(field) is not None:
            ctx[field] = f"{kind}:{code(s[field], 'history.' + field, optional=False)}"
    for field in ("room", "mode"):
        if s.get(field) is not None:
            ctx[field] = code(s[field], "history." + field)
    if s.get("map_pos") is not None:
        ctx["map_position"] = position(s["map_pos"], "history.map_pos")
    if s.get("act_floor") is not None:
        ctx["act_floor"] = number(s["act_floor"], "history.act_floor")
    return {"scene": code(s.get("kind"), "history.kind", optional=False),
            "role": code(s.get("role"), "history.role", optional=False),
            "act": act_ix + 1 if act_ix is not None else None,
            "floor": number(s.get("floor"), "history.floor"),
            "ascension": number(s.get("ascension"), "history.ascension"),
            "player": player, "deck": deck, "inventory": inv, "scene_context": ctx}


def state_action(raw, *, legal):
    """Decode only visible entity identity. No logits, observed choice, row-based key or text ID."""
    raw = _obj(raw, "history.action")
    if type(legal) is not bool:
        error("history.action.legal", "expected_explicit_boolean")
    verb = code(raw.get("verb"), "history.action.verb", optional=False)
    out = {"row": number(raw.get("row"), "history.action.row", optional=False),
           "verb": verb, "legal": legal}
    src = _obj(raw.get("source") or {}, "history.action.source")
    if src.get("locked") is True and legal:
        error("history.action.source", "locked_legal_conflict")
    kind = src.get("kind")
    inst = _inst(src.get("instance"))
    if verb == "SKIP":
        if src and (src.get("id"), kind) != ("SKIP", "CARD_REWARD_ALT"):
            error("history.action.source", "skip_identity_mismatch")
    elif kind == "EVENT_OPTION" and src.get("item") is not None:
        if verb != "CHOOSE_OPTION":
            error("history.action.verb", "event_item_requires_option_verb")
        item = _obj(src["item"], "history.action.source.item")
        if item.get("kind") not in _KINDS:
            error("history.action.source.item", "unsupported_item_kind")
        out["source"] = _id(item["kind"], item.get("id"))
        item_inst = _inst(item.get("instance"))
        if item_inst is not None:
            inst = (inst + "-" if inst else "") + "item-" + item_inst
    elif kind in {"REST_OPTION", "EVENT_OPTION", "CARD_REWARD_ALT"}:
        out["source"] = _id("option", src.get("id"))
    elif kind in _KINDS:
        out["source"] = _id(kind, src.get("id"))
    elif src:
        error("history.action.source", "unknown_source_kind")
    if inst is not None:
        out["instance"] = inst
    if src.get("upgraded") is not None:
        out["upgrade"] = number(src["upgraded"], "history.action.upgraded")
    if src.get("cost") is not None and src["cost"] != -1:
        out["cost"] = number(src["cost"], "history.action.cost")
    if raw.get("target") is not None:
        target = _obj(raw["target"], "history.action.target")
        if target.get("kind") not in {"enemy", "monster", "card", "player"}:
            error("history.action.target", "unknown_target_kind")
        out["target"] = {"canonical_id": _id(target["kind"], target.get("id")),
                         "instance": _inst(target.get("instance"))}
    return out


def _row(catalog, ref):
    kind, ident = ref.split(":", 1)
    row = catalog.get(_KINDS.get(kind), {}).get(ident)
    if row is not None:
        _obj(row, "catalog.row")
        if row.get("id") != ident:
            error("catalog.row.id", "canonical_id_mismatch")
    return row


def _text(row, data, level, locale, scene):
    template = row.get("text_" + locale)
    if not isinstance(template, str):
        return None
    text = _TAG.sub("", template)
    values = {k: v["base"] for k, v in (data.get("vars") or {}).items()
              if isinstance(v, Mapping) and type(v.get("base")) in {int, float}}
    if scene in _NONCOMBAT:
        text = _IN_COMBAT.sub(lambda m: m[2], text)
    text = text.replace("{energyPrefix:energyIcons(1)}", "点能量" if locale == "zh" else "energy")
    unit = "点能量" if locale == "zh" else " energy"
    text = _ENERGY.sub(lambda m: f"{values[m[1]]}{unit}" if m[1] in values else m[0], text)
    text = _VAR.sub(lambda m: str(values.get(m[1], m[0])), text)
    text = _PLURAL.sub(lambda m: (m[2] if values[m[1]] == 1 else m[3])
                       if m[1] in values else m[0], text)
    text = _UP.sub(lambda m: m[1] if level > 0 else m[2], text)
    text = _CHOOSE.sub(lambda m: (m[3] if values[m[1]] == int(m[2]) else m[4])
                       if m[1] in values else m[0], text)
    return " ".join(text.splitlines())


def _mechanism(catalog, ref, level, locale, scene):
    ident = ref.split(":", 1)[1]
    if ref.startswith("option:") and ident in _REST:
        label = _REST[ident][locale == "en"]
        return {"canonical_id": ref, "label": label, "level": None,
                "rule": None, "status": "option_identity_only"}
    row = _row(catalog, ref)
    if not row:
        return {"canonical_id": ref, "level": level, "label": ref,
                "rule": None, "status": "catalog_entry_missing"}
    label = row.get("name_" + locale) or ref
    if level is None and ref.startswith("card:"):
        return {"canonical_id": ref, "label": label, "level": None,
                "rule": None, "status": "observed_upgrade_unknown"}
    wanted = level if level is not None else 0
    data = next((d for d in row.get("levels", []) if d and d.get("level") == wanted), None)
    if data is None and wanted in (0, 1):
        data = row.get("base" if wanted == 0 else "upgraded")
    if not data:
        return {"canonical_id": ref, "label": label, "level": level, "rule": None,
                "status": "catalog_level_missing"}
    rule = _text(row, data, wanted, locale, scene)
    out = {"canonical_id": ref, "label": label, "level": level, "rule": rule,
           "status": "reference_text" if rule and "{" not in rule else "unresolved_template"}
    energy = data.get("energy_cost")
    if type(energy) is int and energy >= 0:
        out["reference_cost"] = energy
    return out


def _scene_context(raw):
    raw = _obj(raw or {}, "history.scene_context")
    out = {"map_edges_status": "unknown"}
    for k, kind in (("boss", "encounter"), ("second_boss", "encounter"),
                    ("event", "event"), ("ancient_event", "event")):
        if k in raw:
            val = raw[k]
            if not isinstance(val, str) or not val.startswith(kind + ":"):
                error("history.scene_context." + k, "typed_context_required")
            out[k] = kind + ":" + code(val.split(":", 1)[1], "history." + k, optional=False)
    for field in ("room", "mode"):
        if field in raw:
            out[field] = code(raw[field], "history." + field)
    if "map_position" in raw:
        out["map_position"] = position(raw["map_position"], "history.map_position")
    if "act_floor" in raw:
        out["act_floor"] = number(raw["act_floor"], "history.act_floor")
    return out


def roots_of_case(case):
    return {a.get("source") for a in case["actions"]}


def project_history(snapshot, catalog=None, locale="zh"):
    """Return (public case, restricted row map, objective reference) with separate provenance."""
    if locale not in {"en", "zh"}:
        error("catalog.locale", "unsupported_locale")
    if isinstance(catalog, (str, Path)):
        catalog = loads(Path(catalog).read_bytes())
    if catalog is None:
        catalog = {}
    elif catalog.get("schema") != "knowledge/v2":
        error("catalog.schema", "unsupported_catalog_version")
    build = code((catalog.get("meta") or {}).get("game"), "catalog.meta.game")
    case, mapping = project(snapshot, locale=locale)
    ctx = case["scene_context"] = _scene_context(snapshot.get("scene_context"))
    if case["scene"] == "CARD_REWARD" and ctx.get("room") == "Boss":
        ctx["reward_stage"] = "post_boss_reward"
        if case["act"] in (1, 2):
            ctx["reward_transition"] = (
                "本幕 Boss 已击败，选牌后进入过幕回复并前往下一幕。" if locale == "zh" else
                "The act boss is defeated. Inter-act recovery follows this reward."
            )
    refs = set()
    roots = set()
    for key, rows in (("actions", case["actions"]), ("cards", case["deck"].get("cards", [])),
                      ("relics", case["inventory"].get("relics", [])),
                      ("potions", case["inventory"].get("potions", []))):
        for item in rows:
            ref = item.get("source") if key == "actions" else item["canonical_id"]
            if not ref:
                continue
            lv = item.get("upgrade") if ref.startswith("card:") else None
            entry = _mechanism(catalog, ref, lv, locale, case["scene"])
            item["label"] = entry["label"]
            refs.add((ref, lv))
            if key == "actions":
                roots.add(ref)
    links = []
    for _ in range(2):
        targets = set()
        for ref in sorted(roots):
            row = _row(catalog, ref) or {}
            for relation, target in _LINKS.get(ref, []):
                dest = _row(catalog, target) or {}
                if not any(dest.get("name_" + lang) and
                           dest["name_" + lang] in (row.get("text_" + lang) or "")
                           for lang in ("en", "zh")):
                    continue
                links.append({"source": ref, "relation": relation, "target": target})
                refs.add((target, 0))
                targets.add(target)
        roots = targets
    previews = []
    if case["scene"] == "REST" and "option:SMITH" in roots_of_case(case):
        for card in case["deck"].get("counts", []):
            ref, lv = card["canonical_id"], card["upgrade"]
            row = _row(catalog, ref)
            if row and type(lv) is int:
                old = _mechanism(catalog, ref, lv, locale, case["scene"])
                nxt = _mechanism(catalog, ref, lv + 1, locale, case["scene"])
                if old["status"] == nxt["status"] == "reference_text":
                    previews.append({"canonical_id": ref, "from_level": lv,
                                     "to_level": lv + 1, "after_rule": nxt["rule"],
                                     "after_reference_cost": nxt.get("reference_cost"),
                                     "status": "catalog_preview_not_observed_target"})
    verified = bool(build and snapshot.get("game_build") == build)
    reference = {"schema": "ex.catalog_reference/1", "catalog_build": build,
                 "applicability": "matched" if verified else "conditional" if build else "unknown",
                 "reason": ("exact_game_build" if verified else
                            "catalog_game_build_mismatch" if build and case["game_build"] else
                            "historical_game_build_unverified" if build else "catalog_missing"),
                 "entries": [_mechanism(catalog, ref, lv, locale, case["scene"])
                             for ref, lv in sorted(refs, key=lambda p: (p[0], -1 if p[1] is None
                                                                       else p[1]))],
                 "links": links, "upgrade_previews": previews}
    return case, mapping, reference
