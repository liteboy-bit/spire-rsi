"""Model-visible question, scorer-only map, and an exclusive prediction receipt.

Use separate processes/stores for the views. A hash detects mismatch; it is not an
access-control boundary. The trusted evaluator owns (and pins) the receipt.
"""
import json
import math
import re
from datetime import UTC, datetime
from pathlib import Path

from .splits import digest

_PUBLIC = {
    "scene", "role", "act", "floor", "ascension", "player", "deck", "map",
    "inventory", "links", "selection", "facts", "missing", "game_build", "scene_context",
}
_ACTION = {
    "verb", "source", "target", "instance", "target_instance", "upgrade",
    "slot", "position", "legal", "label", "restriction", "cost",
}
_SAFE = set("""
status source reason data value values available kind canonical_id instance target_instance
count id label name names zh en hp max_hp current_hp health energy max_energy gold block
cards items entries quantity copies upgrade upgraded cost type base_cost rarity tags role
boss boss_id start current current_node nodes edges paths from to row col column x y position
relics potions slots relic_slots potion_slots capacity inventory required progress remaining
quest quests relation target source depth trigger upgrade_delta links relations selection
purpose context trigger_source min_count max_count min max zone pile facts fact_id text unit
missing field fields description state complete partial unknown not_applicable local_id
legal restriction verb action_type candidates actions allowed min_picks max_picks min_select
max_select source_zone target_zone hand discard draw exhaust potions_used upgrades damage
strength effect destination current_room node_id room_type neighbors children floors hand_size
instance_id next from_id to_id fact_ids status_id equipped amount source_entity source_instance
deck_size total size known_full known_count unique_count aggregate aggregates energy_now
usable upgradeable modifiers counts observed_total potion_capacity permanence subtype intent
hand_space selected incoming upgrade_targets visible_path_bounds fights_to_first_camp
fights_on_paths_without_camp count_source completed reachable witness earliest_row
questions elites campfires fights game_build incoming_damage copies_known node_type edges_known
floor type_id map_id card_id relic_id
potion_id enemies entity entity_id visible top known remaining_energy
scene_context map_edges_status mode room boss second_boss event ancient_event act_floor
map_position modifier_amounts metric
""".split()) | _PUBLIC | _ACTION
# Fail closed for unrecognized fields in projected nested material. This is a
# structural/provenance guard, not an oracle for maliciously encoded free text.
_KEY_LEAK = re.compile(
    r"(?:^|_)(?:teacher|scores?|logits?|rank(?:ing)?|prediction|answer|top_key|best|forced_key|"
    r"ordered_keys|allowed_keys|banned|seed|rng|private|restricted|api_key|filename|"
    r"cache|prompt|baseline_score|winner|example_answer|payload|raw_row|prior)(?:_|$)", re.I
)
_TEXT_LEAK = re.compile(
    r"logits?|teacher[_\s-]*(?:order|rank|answer|top)|(?:top_key|ordered_keys|action_key)|"
    r"(?:recommended|correct|best|teacher)\s+(?:choice|action|answer)|"
    r"(?:answer|rank|winner|seed|api[_ -]?key|score|recommendation)\s*[:=#]|"
    r"(?:首选|推荐(?:顺序)?|首推|答案|排名|得分|分数|第一名)[：:=为是]|"
    r"(?:正确答案|教师排序|模型首选|原版首选|建议首选)|(?:[a-z]:[\\/]|\\\\|/home/|/Users/)|"
    r"(?:https?://|(?:^|[\s/\\])[\w.-]+\.(?:jsonl?|csv|log|ya?ml|txt)\b)|"
    r"\b(?:winner|answer)\s+is\s+|\bseed\s+\d+\b|"
    r"\b(?:ak_[0-9a-f]{12,}|sk-[A-Za-z0-9]{12,})", re.I
)


def _scan(x):
    if isinstance(x, str):
        if _TEXT_LEAK.search(x):
            raise ValueError("restricted_text")
    elif isinstance(x, dict):
        for k, v in x.items():
            if not isinstance(k, str) or _KEY_LEAK.search(k):
                raise ValueError("restricted_field")
            _scan(v)
    elif isinstance(x, list):
        for item in x:
            _scan(item)
    elif isinstance(x, float) and not math.isfinite(x):
        raise ValueError("non_finite")
    elif x is not None and not isinstance(x, int | float | bool):
        raise ValueError("not_json")


_SCENE_FIELDS = {
    "map_edges_status", "mode", "room", "boss", "second_boss", "event", "ancient_event",
    "act_floor", "map_position",
}


def _validate_modifiers(value):
    if not isinstance(value, list) or any(
        not isinstance(v, dict) or set(v) != {"canonical_id", "amount"}
        or not isinstance(v["canonical_id"], str) or not v["canonical_id"].startswith("modifier:")
        or type(v["amount"]) is not int for v in value
    ):
        raise ValueError("invalid_public_modifier_amounts")


def _public_copy(x):
    if isinstance(x, dict):
        if "modifier_amounts" in x:
            _validate_modifiers(x["modifier_amounts"])
        if not x.keys() <= _SAFE:
            raise ValueError("unregistered_public_field")
        return {k: _public_copy(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_public_copy(a) for a in x]
    return x


def make_question(case, nonce):
    """Return (model-visible JSON, restricted short-ID map). Supply a fresh nonce."""
    if not isinstance(nonce, str) or not nonce or not isinstance(case.get("case_id"), str):
        raise ValueError("invalid_nonce_or_case")
    cid = case["case_id"]
    question = {}
    for k, v in case.items():
        if k in _PUBLIC:
            if k == "scene_context" and (not isinstance(v, dict) or not v.keys() <= _SCENE_FIELDS):
                raise ValueError("unregistered_public_scene_context")
            _scan(v)
            question[k] = _public_copy(v)
        elif k not in {"schema", "case_id", "actions"}:
            _scan({k: v})
            # Extra top-level public metadata isn't implicitly promoted to the model.
    opaque = digest(["case", nonce, cid])[:24]
    entries = []
    seen = set()
    for a in case["actions"]:
        ak = a["action_key"]
        if not isinstance(ak, str) or not ak or ak in seen or type(a.get("legal")) is not bool:
            raise ValueError("ambiguous_or_invalid_action")
        seen.add(ak)
        rest = {k: v for k, v in a.items() if k not in {"action_key", "row", "row_index"}}
        _scan(rest)
        if not a["legal"]:
            continue
        view = {k: _public_copy(v) for k, v in rest.items() if k in _ACTION}
        entries.append((digest([nonce, opaque, ak]), ak, view))
    if not entries:
        raise ValueError("no_public_legal_action")
    entries.sort()
    by_id, actions = {}, []
    for order_hash, key, view in entries:
        sid = "q" + digest(["short", order_hash])[:10]
        if sid in by_id:
            raise ValueError("short_id_collision")
        by_id[sid] = key
        actions.append({"id": sid, **view})
    question.update(schema="ex.blind_question/1", case_id=opaque, actions=actions)
    question["question_id"] = digest(question)
    mapping = {"schema": "ex.scorer_map/1", "case_id": cid, "public_case_id": opaque,
               "question_id": question["question_id"], "by_id": by_id, "all_keys": sorted(seen),
               "skip_keys": sorted(k for _, k, a in entries if a["verb"].upper() == "SKIP")}
    mapping["mapping_digest"] = digest(mapping)
    return question, mapping


def check_materials(materials, case_id, manifest, arm="EX"):
    """Vetted registry projections only; do not load answer-session cache in blind mode."""
    if manifest.get("split_digest") != digest({k: v for k, v in manifest.items()
                                               if k != "split_digest"}):
        raise ValueError("split_changed")
    groups, splits = manifest["case_to_group"], manifest["case_to_split"]
    if arm not in {"EX", "EX0", "EX1", "EX2", "EX3", "EX2-manual"} or case_id not in groups:
        raise ValueError("wrong_arm_or_case")
    if arm == "EX0" and materials:
        raise ValueError("ex0_has_no_materials")
    for m in materials:
        if m.get("arm") != "EX" or m.get("view") != "blind":
            raise ValueError("cross_arm_or_answer_context")
        origins = m.get("source_cases")
        if not isinstance(origins, list) or not origins or any(
            i not in groups or groups[i] == groups[case_id] or splits[i] != "dev" for i in origins
        ):
            raise ValueError("same_group_or_unapproved_source")
        if m.keys() - {"arm", "view", "source_cases", "text", "title", "material_id"}:
            raise ValueError("unregistered_material_field")
        _scan(m.get("text"))
        _scan(m.get("title"))
        _scan(m.get("material_id"))
    return True


def seal_prediction(question, prediction, path=None):
    """Lock even malformed answers; they cannot disappear from the strict denominator."""
    if digest({k: v for k, v in question.items() if k != "question_id"}) != question["question_id"]:
        raise ValueError("question_changed")
    valid_ids = {a["id"] for a in question["actions"]}
    keys = {"case_id", "question_id", "schema", "ordered_prediction", "tie_keys",
            "compared_ids", "direction", "flip", "abstain"}
    submitted_digest = digest(prediction)
    if not isinstance(prediction, dict):
        prediction = {}
    ranks = prediction.get("ordered_prediction", [])
    ties = prediction.get("tie_keys", [])
    pair = prediction.get("compared_ids", [])
    abstain = prediction.get("abstain", False)
    direction, flip = prediction.get("direction"), prediction.get("flip")

    def id_list(x):
        return (isinstance(x, list) and all(isinstance(v, str) and v in valid_ids for v in x)
                and len(set(x)) == len(x))

    valid = (
        not (prediction.keys() - keys) and id_list(ranks) and id_list(ties) and id_list(pair)
        and len(pair) in (0, 2) and direction in (None, "up", "same", "down")
        and (flip is None or type(flip) is bool) and type(abstain) is bool
        and ((not abstain and bool(ranks)) or (abstain and not ranks and not ties))
        and prediction.get("question_id", question["question_id"]) == question["question_id"]
        and prediction.get("case_id", question["case_id"]) == question["case_id"]
    )
    locked = {
        "schema": "ex.prediction/1", "case_id": question["case_id"],
        "question_id": question["question_id"], "ordered_prediction": ranks if valid else [],
        "tie_keys": ties if valid else [], "compared_ids": pair if valid else [],
        "direction": direction if valid else None, "flip": flip if valid else None,
        "abstain": abstain if valid else False, "valid": valid,
        "locked_at": datetime.now(UTC).isoformat(), "reason": None if valid else "invalid_reply",
        "submitted_digest": submitted_digest,
    }
    locked["prediction_digest"] = digest(locked)
    if path is not None:
        with Path(path).open("x", encoding="utf-8") as f:
            json.dump(locked, f, allow_nan=False, ensure_ascii=False, sort_keys=True)
            f.write("\n")
    return locked


def verify_lock(p, mapping, pinned_digest=None):
    if (p.get("schema") != "ex.prediction/1" or not p.get("locked_at")
            or mapping.get("schema") != "ex.scorer_map/1"):
        raise ValueError("unsealed_prediction_or_mapping")
    actual = digest({k: v for k, v in p.items() if k != "prediction_digest"})
    if actual != p["prediction_digest"] or (pinned_digest is not None and pinned_digest != actual):
        raise ValueError("prediction_changed")
    if digest({k: v for k, v in mapping.items() if k != "mapping_digest"}) != mapping.get(
        "mapping_digest"
    ):
        raise ValueError("mapping_changed")
    ids = mapping["by_id"]
    if (p["question_id"] != mapping["question_id"] or p["case_id"] != mapping["public_case_id"]
            or len(ids) != len(set(ids.values()))):
        raise ValueError("wrong_question_or_mapping")


def reveal(path, pinned_digest, mapping, load_teacher, policy=None):
    """Scorer process entry: loader is never invoked before receipt verification."""
    from .metrics import score

    if not isinstance(pinned_digest, str) or not pinned_digest:
        raise ValueError("missing_receipt")
    from .records import loads

    p = loads(Path(path).read_text(encoding="utf-8"))
    verify_lock(p, mapping, pinned_digest)
    return score(p, load_teacher(mapping["case_id"]), mapping, policy)
