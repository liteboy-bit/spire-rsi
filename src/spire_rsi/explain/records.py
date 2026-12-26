"""EX JSON interchange: reject silent coercions, duplicate keys and non-finite values."""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any

GROUPS = ("player", "deck", "map", "inventory", "links", "selection")
STATES = {"complete", "partial", "unknown", "not_applicable"}
FIELDS = {
    "case": ("case_id", "scene", "role", "act", "floor", "ascension", *GROUPS,
             "actions", "facts", "missing"),
    "action": ("action_key", "verb", "source", "target", "instance", "upgrade",
               "slot", "position", "legal"),
    "manifest": ("experiment_id", "source", "transport", "game_build", "advisor_version"),
    "teacher": ("case_id", "layer", "ordered_keys", "allowed_keys", "banned",
                "forced_key", "top_key", "scores", "history_status", "source_digest"),
    "intervention": ("case_id", "pair_id", "status"),
    "prediction": ("case_id", "ordered_prediction", "tie_keys", "direction", "flip",
                   "abstain", "prediction_digest"),
    "evidence": ("evidence_id", "case_id", "scope", "status", "version"),
    "answer": ("case_id", "arm", "mode", "visible_keys", "claims", "evidence_ids", "plan", "text"),
    "artifact": ("artifact_id", "parent", "single_change", "scope", "evidence_ids",
                 "evaluation", "cost", "approval", "expiry", "rollback"),
    "branch": ("pair_id", "window", "executed_key", "history_mode", "prefix_match"),
}


def error(path: str, reason: str) -> None:
    raise ValueError(f"{path}: {reason}")


def _json(value: Any, path: str) -> None:
    if isinstance(value, dict):
        for k, v in value.items():
            if not isinstance(k, str):
                error(path, "non_string_key")
            _json(v, f"{path}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            _json(v, f"{path}[{i}]")
    elif isinstance(value, float) and not math.isfinite(value):
        error(path, "non_finite")
    elif value is not None and not isinstance(value, str | int | float | bool):
        error(path, "non_json_value")


def loads(text: str | bytes) -> Any:
    def pairs(items):
        obj = {}
        for k, v in items:
            if k in obj:
                error(k, "duplicate_key")
            obj[k] = v
        return obj

    data = json.loads(text, object_pairs_hook=pairs)
    _json(data, "$")
    return data


def digest(value: Any) -> str:
    _json(value, "$")
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def _required(value: Any, keys, path: str) -> None:
    if not isinstance(value, dict):
        error(path, "expected_object")
    for k in keys:
        if k not in value:
            error(f"{path}.{k}", "missing")


def _action(action, path):
    _required(action, FIELDS["action"], path)
    if not isinstance(action["action_key"], str) or not action["action_key"]:
        error(f"{path}.action_key", "invalid_key")
    if not isinstance(action["legal"], bool):
        error(f"{path}.legal", "expected_boolean")
    for name in ("slot", "upgrade"):
        v = action[name]
        if v is not None and (type(v) is not int or v < 0):
            error(f"{path}.{name}", "expected_nonnegative_integer")


def validate(kind: str, record: dict) -> dict:
    if kind not in FIELDS:
        error("kind", "unknown_record_type")
    _required(record, ("schema", *FIELDS[kind]), kind)
    _json(record, kind)
    if record["schema"] != f"ex.{kind}/1":
        error(f"{kind}.schema", "version_mismatch")
    if kind == "action":
        _action(record, kind)
    if kind == "case":
        for name in GROUPS:
            group = record[name]
            _required(group, ("status", "source"), f"case.{name}")
            if group["status"] not in STATES:
                error(f"case.{name}.status", "unknown_state")
            if group["status"] != "complete" and not group.get("reason"):
                error(f"case.{name}.reason", "missing_reason")
        if not isinstance(record["actions"], list) or not record["actions"]:
            error("case.actions", "empty_or_not_array")
        keys = set()
        for i, a in enumerate(record["actions"]):
            _action(a, f"case.actions[{i}]")
            if a["action_key"] in keys:
                error(f"case.actions[{i}]", "ambiguous_action")
            keys.add(a["action_key"])
    if kind == "teacher" and record["layer"] not in {"policy", "advisor", "client"}:
        error("teacher.layer", "invalid_layer")
    return record
