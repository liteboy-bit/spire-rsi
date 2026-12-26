"""Reversible local edits for explicitly declared operators.

Only trusted profile operators can be used. The inverse is an edit plan
applied to the mutated frame (patches + deleted row), not a saved original.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from .invariants import (
    ValidationError,
    _fail,
    _is_sentinel,
    _require,
    apply_rules,
    canonical,
    check,
    digest,
    references,
    refresh_layout,
    tables_by_name,
)


def _same(left: Any, right: Any) -> bool:
    return canonical(left) == canonical(right)


def _checked(frame: dict, profile: dict) -> dict:
    result = check(frame, profile)
    if not result["valid"]:
        issue = result["issues"][0]
        _fail(issue["path"], issue["code"], issue["message"])
    return result


def _operator(profile: dict, op: str, table: str) -> dict:
    spec = profile.get("operators", {}).get(op, {}).get(table)
    _require(
        isinstance(spec, dict) and spec.get("recompute_complete") is True,
        "$spec.operation", "disabled_operator", "no admitted, complete recomputation contract",
    )
    return spec


def _position(
    base: dict, profile: dict, spec: dict, op: str
) -> tuple[str, int, dict, dict]:
    table, index = spec.get("table"), spec.get("row")
    _require(table in base["tables"], "$spec.table", "unknown_table", "no such table")
    _require(
        type(index) is int and 0 <= index < len(base["tables"][table]),
        "$spec.row", "row_range", "row index out of range",
    )
    operator = _operator(profile, op, table)
    row = base["tables"][table][index]
    identity_fields = tables_by_name(profile)[table].get("identity", [])
    expected = spec.get("expected_identity")
    _require(
        bool(identity_fields) and isinstance(expected, dict)
        and set(expected) == set(identity_fields)
        and _same(expected, {k: row[k] for k in identity_fields}),
        "$spec.expected_identity", "reference_identity", "target row identity mismatch",
    )
    zone = operator.get("zone_column")
    if zone is not None:
        _require(
            row[zone] in operator.get("zones", []),
            "$spec.row", "wrong_zone", "operator not available in this zone",
        )
    return table, index, row, operator


def _incoming_references(base: dict, profile: dict, table: str, index: int, op: str) -> None:
    """A surviving pointer into an edited row is not silently redirected."""
    victim = base["tables"][table][index]
    for name, ri, row, col, rule in references(base, profile):
        ref = rule["ref"]
        if ref["target"] != table or ref["kind"] == "vocab" or _is_sentinel(row[col], rule):
            continue
        if op == "delete" and (name, ri) == (table, index):
            continue
        target = index if ref["kind"] == "row" else victim[ref["identity_field"]]
        _require(
            row[col] != target,
            f"$.tables.{name}[{ri}].{col}", "edited_reference_target",
            "cannot preserve the referenced object's semantics",
        )


def _remap_references(frame: dict, profile: dict, maps: dict[str, list[int | None]]) -> None:
    for name, ri, row, col, rule in references(frame, profile):
        ref = rule["ref"]
        if ref["kind"] != "row" or _is_sentinel(row[col], rule):
            continue
        mapped = maps[ref["target"]][row[col]]
        _require(
            mapped is not None, f"$.tables.{name}[{ri}].{col}",
            "deleted_reference_target", "reference would point at deleted row",
        )
        row[col] = mapped


def _changes(
    base: dict, variant: dict, profile: dict, maps: dict[str, list[int | None]],
    requested: tuple[str, int, set[str]] | None, operator: dict,
) -> tuple[list[dict], list[dict]]:
    """Match survivors using known old/new row mapping, retain a literal inverse."""
    columns = tables_by_name(profile)
    derived = {
        (r["table"], r["column"])
        for r in profile.get("rules", []) if r.get("kind") != "range"
    }
    permitted_derived = set(operator.get("derived_fields", []))
    permitted_remap = set(operator.get("remap_fields", []))
    changes: list[dict] = []
    patches: list[dict] = []
    for name, old_rows in base["tables"].items():
        for old_index, old_row in enumerate(old_rows):
            new_index = maps[name][old_index]
            if new_index is None:
                changes.append({
                    "path": f"$.tables.{name}[{old_index}]", "kind": "delete",
                    "old_row": old_index, "new_row": None, "before": deepcopy(old_row),
                    "after": None, "reason": "requested",
                })
                continue
            new_row = variant["tables"][name][new_index]
            for key, old_value in old_row.items():
                new_value = new_row[key]
                if _same(old_value, new_value):
                    continue
                if requested is not None and (
                    name == requested[0] and old_index == requested[1] and key in requested[2]
                ):
                    reason = "requested"
                elif (
                    columns[name]["columns"][key].get("ref", {}).get("kind") == "row"
                    and f"{name}.{key}" in permitted_remap
                ):
                    reason = "reference_remap"
                elif (name, key) in derived and f"{name}.{key}" in permitted_derived:
                    reason = "recomputed"
                else:
                    _fail(
                        f"$.tables.{name}[{old_index}].{key}", "unexpected_change",
                        "field not allowed by edit plan",
                    )
                changes.append({
                    "path": f"$.tables.{name}[{old_index}].{key}",
                    "kind": "field", "old_row": old_index, "new_row": new_index,
                    "before": deepcopy(old_value), "after": deepcopy(new_value),
                    "reason": reason,
                })
                patches.append({
                    "table": name, "row": new_index, "column": key,
                    "expect": deepcopy(new_value), "restore": deepcopy(old_value),
                })
    for key in ("layout", "byte_length"):
        if not _same(base[key], variant[key]):
            changes.append({
                "path": f"$.{key}", "kind": "directory",
                "before": deepcopy(base[key]), "after": deepcopy(variant[key]),
                "reason": "recomputed",
            })
    return changes, patches


def _apply(base: dict, spec: dict, profile: dict) -> dict:
    before_report = _checked(base, profile)
    _require(isinstance(spec, dict), "$spec", "mutation_spec", "expected mutation object")
    op = spec.get("op")
    _require(
        op in {"noop", "delete", "replace"}, "$spec.op", "disabled_operator", "unknown operator",
    )
    variant = deepcopy(base)
    maps: dict[str, list[int | None]] = {
        name: list(range(len(rows))) for name, rows in base["tables"].items()
    }
    removed = None
    requested = None
    operator = {}
    if op != "noop":
        table, index, row, operator = _position(base, profile, spec, op)
        _incoming_references(base, profile, table, index, op)
        if op == "delete":
            removed = {"table": table, "row": index, "value": deepcopy(row)}
            del variant["tables"][table][index]
            maps[table] = [
                i if i < index else None if i == index else i - 1
                for i in range(len(base["tables"][table]))
            ]
            _remap_references(variant, profile, maps)
        else:
            fields = spec.get("changes")
            _require(
                isinstance(fields, dict) and bool(fields),
                "$spec.changes", "mutation_spec", "replacement values required",
            )
            cols = tables_by_name(profile)[table]["columns"]
            safe = operator.get("fields", [])
            identities = tables_by_name(profile)[table].get("identity", [])
            derived = {
                r["column"] for r in profile.get("rules", [])
                if r.get("table") == table and r.get("kind") != "range"
            }
            _require(
                all(
                    k in cols and k in safe and k not in identities and k not in derived
                    and cols[k].get("ref", {}).get("kind") not in {"row", "instance"}
                    for k in fields
                ),
                "$spec.changes", "unexpected_change", "replacement includes undeclared field",
            )
            _require(
                any(not _same(row[k], value) for k, value in fields.items()),
                "$spec.changes", "no_change", "replacement did not change any requested field",
            )
            variant["tables"][table][index].update(deepcopy(fields))
            requested = (table, index, set(fields))
        # No stale-value fallback if a required catalog or recomputation rule is missing.
        apply_rules(variant, profile, recompute=True)
        refresh_layout(variant, profile)
    after_report = _checked(variant, profile)
    for key in ("action_keys", "allowed_keys", "action_semantics"):
        _require(
            _same(before_report[key], after_report[key]),
            "$.actions", "action_semantics_changed",
            "action order, eligibility or target semantics changed",
        )
    changes, patches = _changes(base, variant, profile, maps, requested, operator)
    inverse = {
        "schema": "ex.inverse/1", "expect_digest": digest(variant),
        "restore_digest": digest(base), "patches": patches, "insert": removed,
    }
    return {
        "status": "pass", "valid": True, "issues": [],
        "frame": variant, "inverse": inverse, "changes": changes,
        "old_to_new": maps, "before": before_report, "after": after_report,
        "reachability": "unknown",
    }


def apply(base: dict, spec: dict, profile: dict) -> dict:
    """Apply a single edit without mutating the caller's frame."""
    try:
        return _apply(base, spec, profile)
    except ValidationError as exc:
        issue = exc.issue
    except (KeyError, IndexError, TypeError, ValueError, OverflowError) as exc:
        issue = {"path": "$spec", "code": "malformed_mutation", "message": type(exc).__name__}
    return {"status": "fail", "valid": False, "issues": [issue], "frame": None, "inverse": None}


def _undo(variant: dict, inverse: dict, profile: dict) -> dict:
    _checked(variant, profile)
    _require(
        inverse.get("schema") == "ex.inverse/1",
        "$inverse.schema", "unknown_inverse", "wrong inverse schema",
    )
    _require(
        digest(variant) == inverse["expect_digest"],
        "$inverse.expect_digest", "inverse_mismatch", "not the expected mutated frame",
    )
    restored = deepcopy(variant)
    # Patch survivors in mutated coordinates, then insert the removed row in its
    # original location. This uses the actual variant values as preconditions.
    for patch in inverse["patches"]:
        table, ri, col = patch["table"], patch["row"], patch["column"]
        row = restored["tables"][table][ri]
        _require(
            _same(row[col], patch["expect"]),
            f"$.tables.{table}[{ri}].{col}", "inverse_mismatch",
            "post-edit value differs from inverse plan",
        )
        row[col] = deepcopy(patch["restore"])
    insert = inverse["insert"]
    if insert is not None:
        rows = restored["tables"][insert["table"]]
        index = insert["row"]
        _require(
            type(index) is int and 0 <= index <= len(rows),
            "$inverse.insert.row", "inverse_mismatch", "invalid restoration position",
        )
        rows.insert(index, deepcopy(insert["value"]))
    refresh_layout(restored, profile)
    report = _checked(restored, profile)
    _require(
        digest(restored) == inverse["restore_digest"],
        "$inverse.restore_digest", "inverse_mismatch", "inverse did not restore original digest",
    )
    return {"status": "pass", "valid": True, "frame": restored, "report": report, "issues": []}


def undo(variant: dict, inverse: dict, profile: dict) -> dict:
    """Execute the inverse against the actual edited frame and verify exact restoration."""
    try:
        return _undo(variant, inverse, profile)
    except ValidationError as exc:
        issue = exc.issue
    except (KeyError, IndexError, TypeError, ValueError, OverflowError, AttributeError) as exc:
        issue = {"path": "$inverse", "code": "malformed_inverse", "message": type(exc).__name__}
    return {"status": "fail", "valid": False, "frame": None, "issues": [issue]}
