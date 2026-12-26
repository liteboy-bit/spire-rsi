"""Version-bound, read-only validation of normalized EX research frames.

The layout describes the admitted codec's table offsets/strides, not Python
object sizes. Real profiles must come from an independently verified decoder;
the fixture profile in tests is deliberately not a Calc5/6 declaration.
No vendor module, model, host, or network is loaded here.
"""

from __future__ import annotations

import hashlib
import json
import math
from copy import deepcopy
from typing import Any

SCHEMA = "ex.frame/1"
PROFILE_SCHEMA = "ex.frame-profile/1"
SOURCES = {"fixture", "host_v0114", "live_capture_v0115"}
_TYPES = {"int", "number", "str", "bool"}
_REF_KINDS = {"row", "instance", "vocab"}
_FORBIDDEN = {
    "hdraw", "hiddendraw", "hidden", "hiddenfields", "hiddencolumns",
    "rng", "rngseed", "rngstate", "seed", "gameseed", "future",
    "futureevents", "futurecards", "draworder", "unknowndraworder",
    "private", "privatefields", "credentials", "apikey", "password",
    "rawpayload", "rawframe",
}


class ValidationError(ValueError):
    """A categorized path-specific validation error."""

    def __init__(self, path: str, code: str, message: str):
        super().__init__(f"{path}: {code}: {message}")
        self.issue = {"path": path, "code": code, "message": message}


def _fail(path: str, code: str, message: str) -> None:
    raise ValidationError(path, code, message)


def _require(condition: bool, path: str, code: str, message: str) -> None:
    if not condition:
        _fail(path, code, message)


def canonical(frame: Any) -> bytes:
    """Preserve ordered lists; canonicalize mapping key order only."""
    return json.dumps(
        frame, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def digest(frame: Any) -> str:
    return hashlib.sha256(canonical(frame)).hexdigest()


def strict_loads(payload: str | bytes) -> Any:
    """A reference JSON decoder for normalized fixtures, rejecting ambiguous input."""
    def pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
        obj: dict[str, Any] = {}
        for name, value in items:
            if name in obj:
                _fail(name, "duplicate_key", "duplicate JSON member")
            obj[name] = value
        return obj

    def invalid_constant(value: str) -> Any:
        _fail("$", "non_finite", value)

    result = json.loads(payload, object_pairs_hook=pairs, parse_constant=invalid_constant)
    _walk(result)
    return result


def _hidden(name: str) -> bool:
    return "".join(c for c in name.lower() if c.isalnum()) in _FORBIDDEN


def _walk(value: Any, path: str = "$") -> None:
    """Reject hidden field names and non-JSON/invalid values recursively."""
    if isinstance(value, dict):
        for k, v in value.items():
            _require(isinstance(k, str), path, "invalid_key", "keys must be strings")
            _require(not _hidden(k), f"{path}.{k}", "hidden_field", "not public")
            _walk(v, f"{path}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            _walk(v, f"{path}[{i}]")
    elif isinstance(value, float):
        _require(math.isfinite(value), path, "non_finite", "non-finite value")
    elif value is not None and not isinstance(value, (str, int, bool)):
        _fail(path, "non_json", "unsupported value type")


def _integer(value: Any) -> bool:
    return type(value) is int


def _number(value: Any) -> bool:
    if type(value) is int:
        return True
    return type(value) is float and math.isfinite(value)


def _type_ok(value: Any, kind: str) -> bool:
    return {
        "int": lambda: _integer(value),
        "number": lambda: _number(value),
        "bool": lambda: type(value) is bool,
        "str": lambda: isinstance(value, str),
    }[kind]()


def tables_by_name(profile: dict) -> dict[str, dict]:
    return {table["name"]: table for table in profile["tables"]}


def _validate_profile(profile: Any) -> None:
    p = "$profile"
    _require(isinstance(profile, dict), p, "profile_type", "profile must be an object")
    _require(profile.get("schema") == PROFILE_SCHEMA, p, "unknown_profile", PROFILE_SCHEMA)
    _require(
        isinstance(profile.get("profile_id"), str) and bool(profile["profile_id"]),
        p, "profile_id", "missing profile identifier",
    )
    _require(profile.get("source") in SOURCES, p, "unknown_source", "undeclared frame source")
    _require(isinstance(profile.get("version"), dict), p, "version", "version binding required")
    _walk(profile["version"], "$profile.version")
    _require(
        _integer(profile.get("header_bytes")) and profile["header_bytes"] >= 0,
        p, "directory", "invalid header length",
    )
    table_list = profile.get("tables")
    _require(isinstance(table_list, list) and bool(table_list), p, "directory", "empty tables")
    _require(
        _integer(profile.get("table_count")) and profile["table_count"] == len(table_list),
        p, "directory", "table_count mismatch",
    )
    names: set[str] = set()
    for i, t in enumerate(table_list):
        path = f"{p}.tables[{i}]"
        _require(isinstance(t, dict), path, "directory", "table is not an object")
        name = t.get("name")
        _require(isinstance(name, str) and bool(name), path, "directory", "unnamed table")
        _require(not _hidden(name), path, "hidden_field", "hidden table")
        _require(name not in names, path, "duplicate_table", name)
        names.add(name)
        _require(
            _integer(t.get("stride")) and t["stride"] > 0,
            path, "directory", "invalid row stride",
        )
        _require(
            _integer(t.get("max_rows")) and t["max_rows"] >= 0,
            path, "directory", "missing row bound",
        )
        cols = t.get("columns")
        _require(isinstance(cols, dict) and bool(cols), path, "directory", "empty column list")
        for col, rule in cols.items():
            field = f"{path}.columns.{col}"
            _require(isinstance(col, str) and not _hidden(col), field, "hidden_field", "column")
            _require(
                isinstance(rule, dict) and rule.get("type") in _TYPES,
                field, "unknown_column_type", "declare a supported JSON type",
            )
            _require(
                isinstance(rule.get("sentinels", []), list),
                field, "column_profile", "sentinels must be an explicit list",
            )
            for sentinel in rule.get("sentinels", []):
                _require(
                    sentinel is None or _type_ok(sentinel, rule["type"]),
                    field, "column_profile", "sentinel type mismatch",
                )
            if "choices" in rule:
                _require(
                    isinstance(rule["choices"], list)
                    and all(_type_ok(v, rule["type"]) for v in rule["choices"]),
                    field, "column_profile", "choices type mismatch",
                )
            for bound in ("min", "max"):
                if bound in rule:
                    _require(
                        rule["type"] in {"number", "int"} and _number(rule[bound]),
                        field, "column_profile", "invalid numerical bound",
                    )
            if "min" in rule and "max" in rule:
                _require(rule["min"] <= rule["max"], field, "column_profile", "reversed bounds")
        identity = t.get("identity", [])
        _require(
            isinstance(identity, list) and all(k in cols for k in identity),
            path, "identity_profile", "unknown identity column",
        )

    by_name = tables_by_name(profile)
    vocab = profile.get("vocab", {})
    _require(isinstance(vocab, dict), p, "vocab_profile", "vocabulary mapping required")
    for t in table_list:
        for col, rule in t["columns"].items():
            if "ref" not in rule:
                continue
            ref = rule["ref"]
            path = f"{p}.tables.{t['name']}.{col}.ref"
            _require(
                isinstance(ref, dict) and ref.get("kind") in _REF_KINDS,
                path, "unknown_reference_type", "declare row, instance, or vocab",
            )
            if ref["kind"] == "vocab":
                _require(
                    isinstance(vocab.get(ref.get("target")), list),
                    path, "reference_profile", "unknown vocabulary",
                )
                continue
            target = by_name.get(ref.get("target"))
            _require(target is not None, path, "reference_profile", "unknown target table")
            id_field = ref.get("identity_field")
            _require(
                id_field in target["columns"] and target.get("identity") == [id_field],
                path, "reference_profile", "target identity must be independently unique",
            )
            if ref["kind"] == "row":
                _require(
                    rule["type"] == "int" and ref.get("identity_column") in t["columns"],
                    path, "reference_profile", "row reference needs a companion identity",
                )
            semantic = ref.get("semantic_fields", [id_field])
            _require(
                isinstance(semantic, list) and id_field in semantic
                and all(k in target["columns"] for k in semantic),
                path, "reference_profile", "unknown semantic field",
            )

    action = profile.get("action")
    _require(isinstance(action, dict), p, "action_profile", "missing action semantics")
    table = by_name.get(action.get("table"))
    _require(table is not None, p, "action_profile", "unknown action table")
    action_cols = table["columns"]
    for field in ("key", "legal"):
        _require(action.get(field) in action_cols, p, "action_profile", f"unknown {field}")
    fields = action.get("semantic_fields")
    _require(
        isinstance(fields, list) and action["key"] in fields and action["legal"] in fields
        and all(k in action_cols for k in fields),
        p, "action_profile", "invalid action semantic fields",
    )
    _require(
        action_cols[action["key"]]["type"] == "str"
        and action_cols[action["legal"]]["type"] == "bool",
        p, "action_profile", "action key / legality types",
    )
    _require(
        all(k in fields for k in action_cols if action_cols[k].get("ref")),
        p, "action_profile", "action semantics must include every reference",
    )


def _layout(frame: dict, profile: dict) -> tuple[list[dict], int]:
    offset = profile["header_bytes"]
    result: list[dict] = []
    for spec in profile["tables"]:
        count = len(frame["tables"][spec["name"]])
        length = spec["stride"] * count
        result.append({"name": spec["name"], "offset": offset, "length": length, "rows": count})
        offset += length
    return result, offset


def refresh_layout(frame: dict, profile: dict) -> None:
    """Recompute the declared contiguous logical directory after a row edit."""
    frame["layout"], frame["byte_length"] = _layout(frame, profile)


def _cell(value: Any, spec: dict, path: str) -> None:
    sentinels = spec.get("sentinels", [])
    if any(type(value) is type(s) and value == s for s in sentinels):
        return
    _require(_type_ok(value, spec["type"]), path, "column_type", f"expected {spec['type']}")
    if "choices" in spec:
        _require(value in spec["choices"], path, "column_value", "value outside declared enum")
    if "min" in spec:
        _require(value >= spec["min"], path, "column_range", f"minimum {spec['min']}")
    if "max" in spec:
        _require(value <= spec["max"], path, "column_range", f"maximum {spec['max']}")


def _is_sentinel(value: Any, rule: dict) -> bool:
    return any(type(value) is type(s) and value == s for s in rule.get("sentinels", []))


def _ref_value(frame: dict, profile: dict, row: dict, col: str, rule: dict, path: str) -> Any:
    value = row[col]
    ref = rule["ref"]
    if _is_sentinel(value, rule):
        if ref["kind"] == "row":
            companion = row[ref["identity_column"]]
            companion_rule = ref.get("identity_sentinels", [None])
            _require(
                any(type(companion) is type(s) and companion == s for s in companion_rule),
                path, "reference_identity", "sentinel has non-empty semantic identity",
            )
        return value
    if ref["kind"] == "vocab":
        _require(
            value in profile["vocab"][ref["target"]],
            path, "vocab_reference", "unknown vocabulary key",
        )
        return value
    rows = frame["tables"][ref["target"]]
    ident = ref["identity_field"]
    if ref["kind"] == "row":
        _require(
            _integer(value) and 0 <= value < len(rows), path, "foreign_key", "row out of range",
        )
        target = rows[value]
        _require(
            target[ident] == row[ref["identity_column"]],
            path, "reference_identity", "row points at a different instance",
        )
    else:
        matches = [r for r in rows if r[ident] == value]
        _require(len(matches) == 1, path, "foreign_key", "instance missing or ambiguous")
        target = matches[0]
    return {k: target[k] for k in ref.get("semantic_fields", [ident])}


def references(frame: dict, profile: dict):
    """Iterate declared semantic pointers; never guess references from column names."""
    for table in profile["tables"]:
        name = table["name"]
        for row_index, row in enumerate(frame["tables"][name]):
            for col, rule in table["columns"].items():
                if "ref" in rule:
                    yield name, row_index, row, col, rule


def _derive(frame: dict, profile: dict, rule: dict, row: dict, path: str) -> Any:
    kind = rule["kind"]
    column = rule["column"]
    if kind == "lookup":
        key = [row[k] for k in rule["keys"]]
        entries = profile["catalogs"][rule["catalog"]]
        matches = [entry for entry in entries if entry["key"] == key]
        _require(
            len(matches) == 1 and column in matches[0]["values"],
            path, "missing_recalculator", "no unique catalog row for exact conditions",
        )
        return deepcopy(matches[0]["values"][column])
    if kind in {"count", "sum"}:
        items = [
            item for item in frame["tables"][rule["from"]]
            if all(item[k] == row[v] for k, v in rule.get("match", {}).items())
            and all(item[k] in values for k, values in rule.get("where", {}).items())
        ]
        if kind == "count":
            return len(items)
        vals = [item[rule["value"]] for item in items]
        _require(
            all(_number(v) for v in vals), path, "missing_recalculator", "sum has unknown value",
        )
        return sum(vals)
    _fail(path, "unknown_rule", "recomputation rule is not supported")


def apply_rules(frame: dict, profile: dict, *, recompute: bool = False) -> None:
    """Apply trusted, declarative catalog/aggregate rules; no guessed recomputation."""
    rules = profile.get("rules", [])
    _require(isinstance(rules, list), "$profile.rules", "rules_profile", "expected list")
    for ix, rule in enumerate(rules):
        p = f"$profile.rules[{ix}]"
        _require(isinstance(rule, dict), p, "rules_profile", "rule must be an object")
        table = rule.get("table")
        column = rule.get("column")
        _require(
            table in frame["tables"] and column in tables_by_name(profile)[table]["columns"],
            p, "rules_profile", "unknown output table or column",
        )
        for i, row in enumerate(frame["tables"][table]):
            path = f"$.tables.{table}[{i}].{column}"
            if rule.get("kind") == "range":
                value, maximum = row[column], row[rule["max_column"]]
                _require(
                    _number(value) and _number(maximum) and 0 <= value <= maximum,
                    path, "cross_range", "value outside current maximum",
                )
                continue
            value = _derive(frame, profile, rule, row, path)
            if recompute:
                row[column] = value
            else:
                _require(
                    row[column] == value and type(row[column]) is type(value),
                    path, "stale_derived", f"expected {value!r}, observed {row[column]!r}",
                )


def _check(frame: Any, profile: dict) -> dict[str, Any]:
    _validate_profile(profile)
    _require(isinstance(frame, dict), "$", "frame_type", "expected frame object")
    _walk(frame)
    expected = {
        "schema", "profile_id", "source", "version", "case_id", "source_digest",
        "layout", "byte_length", "tables",
    }
    _require(set(frame) == expected, "$", "unknown_fields", "frame fields must match schema")
    _require(frame["schema"] == SCHEMA, "$.schema", "unknown_frame_schema", SCHEMA)
    for field in ("profile_id", "source", "version"):
        _require(
            frame[field] == profile[field],
            f"$.{field}", "profile_mismatch", "does not correspond to admitted profile",
        )
    for field in ("case_id", "source_digest"):
        _require(
            isinstance(frame[field], str) and bool(frame[field]),
            f"$.{field}", "identity", "missing lineage value",
        )
    by_name = tables_by_name(profile)
    _require(
        isinstance(frame["tables"], dict) and set(frame["tables"]) == set(by_name),
        "$.tables", "unknown_layout", "table names do not match exact directory",
    )
    for name, spec in by_name.items():
        rows = frame["tables"][name]
        path = f"$.tables.{name}"
        _require(
            isinstance(rows, list) and len(rows) <= spec["max_rows"],
            path, "row_count", "invalid or oversized row list",
        )
        identities: set[bytes] = set()
        for i, row in enumerate(rows):
            rp = f"{path}[{i}]"
            _require(
                isinstance(row, dict) and set(row) == set(spec["columns"]),
                rp, "unknown_columns", "row must have every declared column and no extras",
            )
            for col, rule in spec["columns"].items():
                _cell(row[col], rule, f"{rp}.{col}")
            if spec.get("identity"):
                key = canonical([row[k] for k in spec["identity"]])
                _require(key not in identities, rp, "duplicate_instance", "ambiguous identity")
                identities.add(key)
    directory, byte_length = _layout(frame, profile)
    _require(
        isinstance(frame["layout"], list) and len(frame["layout"]) == len(directory),
        "$.layout", "unknown_layout", "directory table count mismatch",
    )
    for i, (actual, expected_entry) in enumerate(zip(frame["layout"], directory, strict=True)):
        path = f"$.layout[{i}]"
        _require(
            isinstance(actual, dict) and set(actual) == set(expected_entry)
            and all(_integer(actual[k]) for k in ("offset", "length", "rows")),
            path, "directory", "invalid directory entry",
        )
        for key in expected_entry:
            _require(
                actual[key] == expected_entry[key],
                f"{path}.{key}", "directory", "order, offset, length or count mismatch",
            )
    _require(
        _integer(frame["byte_length"]) and frame["byte_length"] == byte_length,
        "$.byte_length", "directory", "payload length mismatch",
    )
    for name, i, row, col, rule in references(frame, profile):
        _ref_value(frame, profile, row, col, rule, f"$.tables.{name}[{i}].{col}")
    apply_rules(frame, profile)

    action = profile["action"]
    columns = by_name[action["table"]]["columns"]
    keys: list[str] = []
    allowed: list[str] = []
    semantics: dict[str, dict] = {}
    for i, row in enumerate(frame["tables"][action["table"]]):
        key = row[action["key"]]
        path = f"$.tables.{action['table']}[{i}]"
        _require(
            bool(key) and key not in semantics, path, "ambiguous_action", "duplicate action key",
        )
        keys.append(key)
        if row[action["legal"]]:
            allowed.append(key)
        semantics[key] = {
            col: (
                _ref_value(frame, profile, row, col, columns[col], f"{path}.{col}")
                if "ref" in columns[col] else row[col]
            )
            for col in action["semantic_fields"]
        }
    return {
        "status": "pass", "valid": True, "issues": [],
        "frame_digest": digest(frame), "action_keys": keys, "allowed_keys": allowed,
        "action_semantics": semantics,
        "reachability": "unknown",  # structural validity does not prove a game state is reachable
    }


def check(frame: Any, profile: dict) -> dict[str, Any]:
    """Return the first categorized failure; never return a fabricated valid default."""
    try:
        return _check(frame, profile)
    except ValidationError as exc:
        issue = exc.issue
    except (KeyError, IndexError, TypeError, ValueError, OverflowError) as exc:
        issue = {
            "path": "$profile", "code": "malformed_profile_or_frame",
            "message": type(exc).__name__,
        }
    return {
        "status": "fail", "valid": False, "issues": [issue], "frame_digest": None,
        "action_keys": [], "allowed_keys": [], "action_semantics": {},
        "reachability": "unknown",
    }
