"""Explicit local adapter for reviewed decision/v2 historical development records.

No network, gameplay, inference, future-screen lookup or model calls. Only the source
identity envelope and requested step are used to bind each record. The output case
has neutral ordering and contains neither the original choice nor row numbers.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from .records import digest, loads, validate

_SUPPORTED = {"state/v2", "state/v3"}
_SCENES = {"EVENT", "REST", "CARD_REWARD"}
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}")
_PREFIX = re.compile(r"[0-9a-f]{4,64}")
_FILE = re.compile(r"run_([0-9a-fA-F-]+)\.jsonl")
_UNAVAILABLE = [
    "game_build_not_recorded",
    "advisor_version_not_recorded",
    "no_verified_guard_history",
    "no_matched_reencodable_frame",
    "no_confirmed_raw_logit_scale",
    "map_edges_not_recorded",
]


def _require(condition, code):
    if not condition:
        raise ValueError("history:" + code)


def _uint(value):
    return type(value) is int and value >= 0


def _identifier(value):
    return isinstance(value, str) and bool(_ID.fullmatch(value))


def _object(value, code):
    _require(isinstance(value, dict), code)
    return value


def _rows(rows):
    _require(isinstance(rows, list) and 0 < len(rows) <= 4096, "missing_action_set")
    out = {}
    for row in rows:
        _object(row, "invalid_action")
        key = row.get("row")
        _require(_uint(key) and key not in out, "duplicate_or_invalid_row")
        out[key] = row
    # A pair of equally truncated arrays is not a complete screen if a row is missing.
    _require(set(out) == set(range(len(out))), "noncontiguous_rows")
    return out


def _bound(snapshot_action, recorded_action, scene):
    raw, outer = snapshot_action, recorded_action
    verb = raw.get("verb")
    src = _object(raw.get("source"), "source_missing")
    families = {
        "EVENT": {("CHOOSE_OPTION", "EVENT_OPTION")},
        "REST": {("CHOOSE_OPTION", "REST_OPTION")},
        "CARD_REWARD": {("PICK_OFFER_CARD", "card"), ("SKIP", "CARD_REWARD_ALT")},
    }
    _require((verb, src.get("kind")) in families[scene], "screen_action_mismatch")
    if verb == "CHOOSE_OPTION" and src.get("kind") == "EVENT_OPTION":
        _require(src.get("id") == "RELIC_OPTION", "unsupported_event_option")
        leaf = _object(src.get("item"), "event_item_missing")
        _require(leaf.get("kind") == "relic", "unsupported_event_item")
    elif verb == "CHOOSE_OPTION" and src.get("kind") == "REST_OPTION":
        leaf = src
    elif verb == "PICK_OFFER_CARD" and src.get("kind") == "card":
        leaf = src
    elif verb == "SKIP" and src.get("id") == "SKIP":
        leaf = src
    else:
        raise ValueError("history:unsupported_action")
    _require(_identifier(leaf.get("id")), "bad_source_id")
    expected = verb if verb == "SKIP" else f"{verb}:{leaf['id']}"
    _require(raw.get("policy_key") == outer.get("policy_key") == expected, "action_id_mismatch")
    # These three reviewed scene/verb families have no target or map coordinates.
    # Do not silently discard a target supplied by a different screen convention.
    _require("target" in raw and raw["target"] is None, "unexpected_or_unrecorded_target")
    _require(raw.get("route") is None, "unexpected_route")
    _require(type(raw.get("banned")) is bool and type(outer.get("banned")) is bool, "unknown_ban")
    reasons = raw.get("guard_reasons")
    _require(isinstance(reasons, list), "unknown_guard_reasons")
    excluded = raw["banned"] or bool(reasons)
    _require(excluded == outer["banned"], "ban_conflict")
    _require(src.get("locked") is not True or excluded, "locked_but_selectable")
    return not excluded


def adapt_decision(record, *, case_id, catalog=None, locale="zh"):
    """Build a public case, separate historical teacher, reference and local audit.

    Intended for the three reviewed historical screen types, not a generic decoder.
    A null, unconfirmed version is never replaced with the personal policy revision.
    """
    from .history_resources import project_history, state_action, state_groups

    _object(record, "decision_not_object")
    _require(_identifier(case_id), "bad_case_id")
    _require(record.get("schema") == "decision/v2", "unknown_decision_schema")
    state = _object(record.get("snapshot"), "missing_snapshot")
    _require(state.get("schema") in _SUPPORTED, "unknown_snapshot_schema")
    _require(_uint(record.get("step")) and _uint(record.get("floor")), "invalid_step_or_floor")
    _require(_uint(state.get("step")) and _uint(state.get("floor")), "invalid_state_step_or_floor")
    for outer, inner in (("run_id", "run"), ("role", "role"), ("step", "step"),
                         ("floor", "floor"), ("kind", "kind")):
        _require(record.get(outer) == state.get(inner), "envelope_state_mismatch:" + outer)
    _require(_identifier(state.get("run")) and _identifier(state.get("session")), "source_unbound")
    _require(record["kind"] in _SCENES, "unsupported_scene")
    _require(state.get("role") == "IRONCLAD" and state.get("mode") == "Standard"
             and type(state.get("ascension")) is int and state["ascension"] == 10, "outside_study")
    _require(not any(record.get(k) or state.get(k) for k in ("stale", "peek")), "stale_or_peek")
    outer = _rows(record.get("actions"))
    inner = _rows(state.get("actions"))
    order = list(outer)
    _require(order == list(inner), "action_lists_do_not_align")
    original = record.get("original_row")
    _require(_uint(original) and original in inner, "original_row_unavailable")
    legal = {i: _bound(inner[i], outer[i], state["kind"]) for i in order}
    _require(legal[original], "banned_original")
    _require(original == next(i for i in order if legal[i]), "original_order_conflict")

    snap = state_groups(state)
    _require("actions" not in snap and "case_id" not in snap, "untrusted_snapshot_shape")
    snap["case_id"] = case_id
    # Accepted teacher order stays on the restricted side. Row number is only for
    # the adapter's private join, not a public semantic tie breaker or model field.
    snap["actions"] = [state_action(inner[i], legal=legal[i]) for i in sorted(inner)]
    case, row_to_key, ref = project_history(snap, catalog=catalog, locale=locale)
    _require(set(row_to_key) == set(order), "projected_action_set_mismatch")
    case["actions"].sort(key=lambda action: action["action_key"])
    keys = [row_to_key[i] for i in order]
    _require(len(keys) == len(set(keys)), "ambiguous_semantic_identity")
    teacher = {
        "schema": "ex.teacher/1", "case_id": case_id, "source": "historical_decision_v2",
        "layer": "advisor", "history_status": "unavailable", "ordered_keys": keys,
        "allowed_keys": [row_to_key[i] for i in order if legal[i]],
        "banned": {row_to_key[i]: "excluded_in_record" for i in order if not legal[i]},
        "forced_key": None, "top_key": row_to_key[original], "scores": None,
        "same_scale": False, "score_type": "unavailable", "top_confirmed": True,
        "source_digest": digest({"case": case, "original": original, "ordered_keys": keys}),
        "evidence_grade": "recorded_original_only_not_client_or_reinference",
    }
    validate("teacher", teacher)
    local = {
        "case_id": case_id, "run_token": digest(["run", state["run"]]),
        "session_token": digest(["session", state["session"]]), "step": state["step"],
        "decision_schema": record["schema"], "state_schema": state["schema"],
        "original_row": original, "row_to_key": {str(i): row_to_key[i] for i in order},
        "checked_action_count": len(keys), "allowed_count": sum(legal.values()),
        "capability": "question_only", "replayable": False, "game_build": None,
        "advisor_version": None, "missing": list(_UNAVAILABLE),
    }
    return {"case": case, "teacher": teacher, "reference": ref, "local": local}


def _selection(rows):
    _require(isinstance(rows, list) and 0 < len(rows) <= 64, "invalid_selection")
    unique = {"case_id": set(), "alias": set(), "locator": set()}
    for row in rows:
        _object(row, "selector_not_object")
        _require(_identifier(row.get("case_id")) and _identifier(row.get("alias")), "bad_selector")
        _require(isinstance(row.get("prefix"), str) and _PREFIX.fullmatch(row["prefix"]),
                 "bad_prefix")
        _require(_uint(row.get("step")) and _uint(row.get("priority")), "bad_step_or_priority")
        _require(row.get("purpose") in {"primary", "diagnostic", "alternate"}, "bad_purpose")
        for key, value in (("case_id", row["case_id"]), ("alias", row["alias"]),
                           ("locator", (row["prefix"], row["step"]))):
            _require(value not in unique[key], "duplicate_selector:" + key)
            unique[key].add(value)
    return rows


def _write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as file:
        json.dump(value, file, ensure_ascii=False, indent=2, allow_nan=False)
        file.write("\n")


def import_history(runs_dir, selections, output_dir, *, catalog=None, locale="zh"):
    """Scan exactly named run files, aggregate inventory, and project only selected rows."""
    source, out = Path(runs_dir).resolve(strict=True), Path(output_dir)
    selections = _selection(selections)
    _require(source.is_dir(), "invalid_source_directory")
    _require(not out.resolve().is_relative_to(source), "output_inside_read_only_source")
    _require(not out.exists() or out.is_dir() and not any(out.iterdir()), "output_not_empty")
    paths = sorted(p for p in source.glob("run_*.jsonl") if _FILE.fullmatch(p.name))
    _require(all(p.is_file() and p.resolve().parent == source for p in paths), "invalid_source")
    matches, wanted = {}, {}
    for sel in selections:
        opts = [p for p in paths if p.stem[4:].lower().startswith(sel["prefix"])]
        _require(len(opts) == 1, "nonunique_source_file:" + sel["alias"])
        key = (opts[0], sel["step"])
        _require(key not in wanted, "duplicate_resolved_locator")
        wanted[key] = sel
    n = 0
    kinds, schema_pairs = Counter(), Counter()
    for p in paths:
        with p.open(encoding="utf-8-sig") as file:
            for line in file:
                if not line.strip():
                    continue
                obj = _object(loads(line), "invalid_record")
                state = obj.get("snapshot")
                kind = obj.get("kind") if obj.get("kind") in _SCENES else "other"
                kinds[kind] += 1
                schema_pairs[(str(obj.get("schema")), str(state.get("schema"))
                              if isinstance(state, dict) else "missing")] += 1
                n += 1
                key = (p, obj.get("step"))
                if key not in wanted:
                    continue
                _require(key not in matches, "nonunique_source_step:" + wanted[key]["alias"])
                _require(obj.get("run_id") == p.stem[4:], "filename_record_run_mismatch")
                matches[key] = obj
    cases, teachers, index, references = [], [], [], {}
    ordered = sorted(wanted.items(), key=lambda item: item[1]["priority"])
    for key, sel in ordered:
        _require(key in matches, "missing_selected_step:" + sel["alias"])
        result = adapt_decision(
            matches[key], case_id=sel["case_id"], catalog=catalog, locale=locale,
        )
        cases.append(result["case"])
        teachers.append(result["teacher"])
        references[sel["case_id"]] = result["reference"]
        index.append({**result["local"], **{k: sel[k] for k in ("alias", "purpose", "priority")},
                      "source_filename": key[0].name})
    report = {
        "schema": "ex.history_import/1", "status": "pass",
        "source_files": len(paths), "source_records": n, "scene_inventory": dict(kinds),
        "schema_inventory": {f"{a} + {b}": v for (a, b), v in schema_pairs.items()},
        "selected_state_schemas": dict(Counter(i["state_schema"] for i in index)),
        "selected_records": len(cases), "admitted_history_cases": len(cases),
        "historical_labels": len(teachers), "replayable_frames": 0, "host_runs": 0,
        "model_requests": 0, "paid_calls": 0, "missing": list(_UNAVAILABLE),
    }
    _write(out / "public/cases.json", cases)
    _write(out / "public/reference.json", references)
    _write(out / "restricted/teachers.json", teachers)
    _write(out / "restricted/index.json", index)
    _write(out / "reports/import.json", report)
    _write(out / "manifest.json", {"schema": "ex.manifest/1", "source": "historical_decision_v2",
                                   "experiment_id": out.name, "scope": "development_only",
                                   "transport": "local", "game_build": None,
                                   "advisor_version": None, "capability": "question_only"})
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", required=True, type=Path)
    parser.add_argument("--selections", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--catalog", type=Path)
    args = parser.parse_args(argv)
    result = import_history(args.runs, loads(args.selections.read_bytes()), args.output,
                            catalog=args.catalog)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
