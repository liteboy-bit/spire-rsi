"""Identity and display are separate; only public resources from the same build are used."""
from __future__ import annotations

import re

from .records import digest, error

_CODE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}")
_ENTITY = re.compile(r"(card|relic|potion|power|monster|enemy|character|quest|option|event|"
                     r"node|room|player|skill|reward|item|status|intent|modifier|act|ability)"
                     r":[A-Za-z0-9_][A-Za-z0-9_.-]{0,95}")


def code(value, path, *, optional=True):
    if value is None and optional:
        return None
    if not isinstance(value, str) or not _CODE.fullmatch(value):
        error(path, "expected_public_identifier")
    return value


def entity(value, path, *, optional=True):
    if value is None and optional:
        return None
    if not isinstance(value, str) or not _ENTITY.fullmatch(value):
        error(path, "expected_typed_canonical_id")
    return value


def number(value, path, *, optional=True):
    if value is None and optional:
        return None
    if type(value) is not int or value < 0:
        error(path, "expected_nonnegative_integer")
    return value


def position(value, path):
    if value is None:
        return None
    if isinstance(value, dict):
        value = [value.get("row"), value.get("col")]
    if not isinstance(value, list) or len(value) != 2:
        error(path, "expected_row_column")
    return [number(n, path, optional=False) for n in value]


def name(ref, resources, locale):
    info = resources.get("entities", {}).get(ref, {})
    label = info.get("names", {}).get(locale)
    return label if isinstance(label, str) and label else ref


def action(raw, resources, locale):
    if not isinstance(raw, dict):
        error("actions[]", "expected_object")
    verb = code(raw.get("verb"), "action.verb", optional=False)
    target = raw.get("target")
    if isinstance(target, dict):
        target = {"canonical_id": entity(target.get("canonical_id"), "action.target.id",
                                         optional=False),
                  "instance": code(target.get("instance"), "action.target.instance")}
    else:
        target = entity(target, "action.target")
    identity = {
        "verb": verb, "source": entity(raw.get("source"), "action.source"),
        "target": target, "instance": code(raw.get("instance"), "action.instance"),
        "target_instance": code(raw.get("target_instance"), "action.target_instance"),
        "upgrade": number(raw.get("upgrade"), "action.upgrade"),
        "slot": number(raw.get("slot"), "action.slot"),
        "position": position(raw.get("position"), "action.position"),
    }
    if identity["target_instance"] is not None and target is None:
        error("action.target_instance", "target_missing")
    if verb in {"SELECT_CARD", "PICK_OFFER_CARD", "PLAY_CARD"} and (
        not identity["source"] or not identity["source"].startswith("card:")
    ):
        error("action.source", "card_required")
    legal = raw.get("legal")
    if type(legal) is not bool:
        error("action.legal", "expected_explicit_boolean")
    label = name(identity["source"], resources, locale) if identity["source"] else (
        {"zh": "跳过", "en": "Skip"}.get(locale, "SKIP") if verb == "SKIP" else verb
    )
    out = {**identity, "action_key": "ak_" + digest(identity)[:32], "legal": legal,
           "label": label, "restriction": code(raw.get("restriction"), "action.restriction")}
    if "cost" in raw:
        out["cost"] = number(raw["cost"], "action.cost", optional=False)
    return out


def expand(roots, resources, locale):
    """At most two relations from each observed root; suppress cycles on the current path."""
    outgoing = resources.get("relations", {})
    queue = [(root, (root,)) for root in roots]
    seen = set()
    edges = []
    for origin, path in queue:
        if len(path) > 2:
            continue
        for rel in outgoing.get(origin, []):
            dst = entity(rel["target"], "links.target", optional=False)
            kind = code(rel["relation"], "links.relation", optional=False)
            if dst in path:
                continue
            key = (origin, kind, dst)
            if key not in seen:
                edge = {"source": origin, "target": dst, "relation": kind,
                        "label": name(dst, resources, locale), "depth": len(path)}
                for k in ("cost", "upgrade_delta"):
                    if k in rel:
                        if type(rel[k]) is not int:
                            error("links." + k, "expected_integer")
                        edge[k] = rel[k]
                if "trigger" in rel:
                    edge["trigger"] = code(rel["trigger"], "links.trigger")
                seen.add(key)
                edges.append(edge)
            queue.append((dst, (*path, dst)))
    return edges
