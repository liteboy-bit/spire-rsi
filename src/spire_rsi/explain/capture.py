"""Read a bounded, non-executable EX bundle directory; never start a game or collect raw data."""

from __future__ import annotations

import hashlib
import re
import stat
from pathlib import Path

from .profiles import CASE_ID, FLAGS, SHA, Invalid, digest, strict_json, versions
from .teacher import compare_outputs, normalize

_LIMIT = 8 * 1024 * 1024
_BUNDLE_LIMIT = 32 * 1024 * 1024
# Portable interchange uses machine identifiers only. Localized names are resolved on the
# receiver; do not import notes, transcriptions, chat, paths, user-entered descriptions or labels.
_PUBLIC_FIELDS = set(
    """
schema case_id scene role act floor ascension player deck map inventory links selection
actions facts missing status reason hp max_hp gold energy block ascension potions relics cards
nodes edges from to x y kind type id canonical_id instance upgrade slot position target verb source
legal action_key quantity count value cost available restrictions limit min max remaining complete
owner character purpose items hand discard exhaust upgrades flags facts_ids amount
game_build total observed_total counts field entity metric target_instance restriction unit zone
usable upgradeable modifiers potion_capacity subtype pile permanence intent trigger hand_space
selected incoming upgrade_targets relation depth upgrade_delta current col row boss quest completed
count_source reachable witness earliest_row visible_path_bounds questions elites campfires fights
fights_to_first_camp fights_on_paths_without_camp
""".split()
)
_FORBIDDEN_WORDS = {
    "HDRAW",
    "HIDDEN",
    "SEED",
    "PRIVATE",
    "FUTURE",
    "USERNAME",
    "PASSWORD",
    "CHAT",
    "TOKEN",
    "RNG",
    "LOGIT",
    "SCORES",
    "TEACHER",
}
_CODE = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,127}\Z")
_MANIFEST_FIELDS = set(
    """
schema experiment_id source transport game_build advisor_version codec reset_flags table_count
role ascension mode device precision members split_id budget guard resource_digests
""".split()
)


def _public(data, scope=()):
    if isinstance(data, dict):
        if not set(data) <= _PUBLIC_FIELDS:
            raise Invalid("undeclared_public_field")
        for k, v in data.items():
            if k == "schema" and v == "ex.case/1":
                continue
            if k == "row" and scope != ("map", "nodes"):
                raise Invalid("private_row_not_coordinate")
            _public(v, (*scope, k))
    elif isinstance(data, list):
        for v in data:
            _public(v, scope)
    elif isinstance(data, str):
        if not _CODE.fullmatch(data) or any(
            w in re.split(r"[^A-Z0-9]+", data.upper()) for w in _FORBIDDEN_WORDS
        ):
            raise Invalid("private_or_free_text")
    elif data is not None and type(data) not in (int, bool, float):
        raise Invalid("unknown_public_value")


def _shape(p):
    # Recompute action identity from all identity-bearing fields, not the display row or label.
    from .entities import action
    from .records import validate

    try:
        validate("case", p)
        for a in p["actions"]:
            if action(a, {}, "en")["action_key"] != a["action_key"]:
                raise Invalid("action_identity_mismatch")
    except (TypeError, KeyError, ValueError) as exc:
        if isinstance(exc, Invalid):
            raise
        raise Invalid("invalid_public_case_structure") from exc


def portable_case(projected):
    """Source-side conversion of a local W1.project case. Never accept raw OBS here.

    Drop display prose, keep semantic identities, compare/attach teacher by the resulting digest.
    The receiver may localize using its own same-build resources.
    """

    def strip(v):
        if isinstance(v, dict):
            return {k: strip(x) for k, x in v.items() if k not in ("label", "effect")}
        if isinstance(v, list):
            return [strip(x) for x in v]
        return v

    result = strip(projected)
    _public(result)
    _shape(result)
    return result


def _reparse(path):
    st = path.lstat()
    return path.is_symlink() or bool(
        getattr(st, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024)
    )


def _inventory(root):
    """Whitelist before descending, including Windows junctions. No extraction, no executable."""
    if _reparse(root) or not root.is_dir():
        raise Invalid("unsafe_bundle_root")
    found, total = {}, 0
    for child in root.iterdir():
        if _reparse(child):
            raise Invalid("linked_member")
        if child.name == "manifest.json" and child.is_file():
            found["manifest.json"] = child
            continue
        if child.name not in ("public", "restricted") or not child.is_dir():
            raise Invalid("unknown_bundle_directory")
        for p in child.iterdir():
            if (
                len(found) >= 512
                or _reparse(p)
                or not p.is_file()
                or not CASE_ID.fullmatch(p.stem)
                or p.suffix not in ((".json",) if child.name == "public" else (".json", ".frame"))
            ):
                raise Invalid("unknown_or_unsafe_member")
            key = f"{child.name}/{p.name}"
            found[key] = p
            total += p.stat().st_size
            if p.stat().st_size > _LIMIT or total > _BUNDLE_LIMIT:
                raise Invalid("oversized_bundle")
    if "manifest.json" not in found or found["manifest.json"].stat().st_size > 262144:
        raise Invalid("manifest_missing_or_oversized")
    return found


def _read(p, size):
    if _reparse(p) or not p.is_file():
        raise Invalid("linked_member")
    with p.open("rb") as f:
        data = f.read(size + 1)
    if len(data) != size:
        raise Invalid("size_mismatch")
    return data


def _pair(meta, pub, manifest):
    if not isinstance(meta, dict):
        raise Invalid("invalid_teacher")
    required = {
        "schema",
        "case_id",
        "source",
        "source_digest",
        "layer",
        "ordered_keys",
        "allowed_keys",
        "top_key",
        "banned",
        "forced_key",
        "scores",
        "score_type",
        "history_status",
        "observed",
        "stale",
        "peek",
    }
    optional = {
        "same_scale",
        "score_kind",
        "score_origin",
        "score_scale",
        "rounded",
        "guard_changed",
        "guard_rewritten",
    }
    if not set(meta) <= required | optional or not required - {"scores", "forced_key"} <= set(meta):
        raise Invalid("unknown_or_missing_teacher_field")
    if (
        meta["schema"] != "ex.teacher/1"
        or meta["case_id"] != pub["case_id"]
        or meta["source"] != manifest["source"]
        or meta["source_digest"] != digest(pub)
    ):
        raise Invalid("unpaired_teacher")
    if meta["history_status"] not in ("verified", "unavailable", "partial"):
        raise Invalid("unknown_history_status")
    obs = meta["observed"]
    if (
        not isinstance(obs, dict)
        or set(obs) - {"request", "reply", "display"}
        or not {"request", "reply"} <= set(obs)
    ):
        raise Invalid("missing_correlation")
    for e in obs.values():
        if (
            not isinstance(e, dict)
            or set(e) != {"session", "event_id", "tick", "public_digest"}
            or not CASE_ID.fullmatch(str(e["session"]))
            or not CASE_ID.fullmatch(str(e["event_id"]))
            or type(e["tick"]) is not int
            or e["tick"] < 0
            or e["public_digest"] != digest(pub)
        ):
            raise Invalid("invalid_observed_event")
        if (e["session"], e["event_id"]) != (obs["request"]["session"], obs["request"]["event_id"]):
            raise Invalid("wrong_session_or_event")
    ticks = [obs[k]["tick"] for k in ("request", "reply", "display") if k in obs]
    if ticks != sorted(ticks) or meta["stale"] is not False or meta["peek"] is not False:
        raise Invalid("stale_or_peek")
    if meta["layer"] == "client" and "display" not in obs:
        raise Invalid("missing_client_screen")
    if meta["score_type"] not in ("logit", "unavailable", "display_only"):
        raise Invalid("unknown_score_type")
    if meta["score_type"] != "logit" and meta.get("scores") is not None:
        raise Invalid("do_not_reconstruct_scores")
    if not isinstance(meta["banned"], dict) or any(
        not _CODE.fullmatch(str(v)) for v in meta["banned"].values()
    ):
        raise Invalid("invalid_guard_code")
    frame = {
        "case_id": pub["case_id"],
        "source_digest": digest(pub),
        "action_keys": [a["action_key"] for a in pub["actions"]],
    }
    return normalize(frame, meta, layer=meta["layer"], history_status=meta["history_status"])


def _manifest(m):
    if not isinstance(m, dict) or set(m) - _MANIFEST_FIELDS or m.get("schema") != "ex.manifest/1":
        raise Invalid("unknown_manifest_schema_or_field")
    versions(m.get("source"), m.get("game_build"), m.get("advisor_version"))
    if (
        m.get("transport") not in ("local", "import")
        or m.get("role") != "IRONCLAD"
        or m.get("mode") != "standard"
        or m.get("ascension") != 10
        or m.get("codec") != "Calc6r4"
        or m.get("reset_flags") != FLAGS
        or not CASE_ID.fullmatch(str(m.get("experiment_id", "")))
    ):
        raise Invalid("manifest_scope_mismatch")
    if not isinstance(m.get("members"), dict) or not m["members"]:
        raise Invalid("members_missing")
    if m.get("table_count") is not None and (
        type(m["table_count"]) is not int or not 1 <= m["table_count"] <= 128
    ):
        raise Invalid("invalid_table_count")

    for key in ("experiment_id", "split_id"):
        if key in m and not CASE_ID.fullmatch(str(m[key])):
            raise Invalid("invalid_manifest_id")
    for key, accepted in (
        ("guard", {"on", "off", "unknown"}),
        ("device", {"cpu", "unknown"}),
        ("precision", {"float32", "unknown"}),
    ):
        if key in m and (not isinstance(m[key], str) or m[key] not in accepted):
            raise Invalid("invalid_manifest_scalar")
    if "budget" in m and (type(m["budget"]) is not int or m["budget"] < 0):
        raise Invalid("invalid_manifest_budget")
    resources = m.get("resource_digests", {})
    names = {
        "checkpoint",
        "vocab",
        "catalog",
        "decoder",
        "schema",
        "protocol",
        "infer",
        "localization",
        "removal",
        "release",
        "advisor_manifest",
    }
    if (
        not isinstance(resources, dict)
        or set(resources) - names
        or any(not isinstance(v, str) or not SHA.fullmatch(v) for v in resources.values())
    ):
        raise Invalid("invalid_resource_digests")


def read_bundle(path, *, verify_frame=None):
    """Split returned public and restricted maps by opaque ID. Never put raw bytes in output.

    An optional trusted, receiver-owned verifier takes (bytes, manifest, case, teacher) and must
    decode, inspect every table/column, bind action targets and reproduce source output; no
    executable, module path, or callback may be supplied by the bundle. Default rejects frames.
    The verifier returns only a local handle and two normalized output records for parity.
    """
    root = Path(path)
    if not root.exists():
        raise Invalid("missing_bundle")
    files = _inventory(root)
    mp = files.pop("manifest.json")
    m = strict_json(_read(mp, mp.stat().st_size))
    _manifest(m)
    if set(m["members"]) != set(files):
        raise Invalid("member_index_mismatch")
    public, restricted, frame_paths = {}, {}, {}
    for name, f in files.items():
        desc = m["members"][name]
        if (
            not isinstance(desc, dict)
            or set(desc) != {"bytes", "sha256"}
            or type(desc["bytes"]) is not int
            or not 0 <= desc["bytes"] <= _LIMIT
            or not SHA.fullmatch(str(desc["sha256"]))
        ):
            raise Invalid("member_descriptor")
        data = _read(f, desc["bytes"])
        if hashlib.sha256(data).hexdigest() != desc["sha256"]:
            raise Invalid("member_digest_mismatch")
        idx = f.stem
        if name.startswith("public/"):
            p = strict_json(data)
            _public(p)
            if (
                not isinstance(p, dict)
                or p.get("schema") != "ex.case/1"
                or p.get("case_id") != idx
                or p.get("role") != m["role"]
                or p.get("ascension") != m["ascension"]
            ):
                raise Invalid("public_case_mismatch")
            acts = p.get("actions")
            if (
                not isinstance(acts, list)
                or not acts
                or any(
                    not isinstance(a, dict)
                    or not a.get("verb")
                    or not a.get("action_key")
                    or type(a.get("legal")) is not bool
                    or "row" in a
                    for a in acts
                )
            ):
                raise Invalid("invalid_public_actions")
            ks = [a["action_key"] for a in acts]
            if not all(isinstance(k, str) for k in ks) or len(set(ks)) != len(ks):
                raise Invalid("ambiguous_action")
            if p.get("game_build") != m["game_build"]:
                raise Invalid("snapshot_version_mismatch")
            _shape(p)
            public[idx] = p
        elif f.suffix == ".frame":
            if verify_frame is None:
                raise Invalid("unverified_frame_codec")
            frame_paths[idx] = f
        else:
            restricted[idx] = strict_json(data)
    if not public or restricted.keys() - public.keys() or frame_paths.keys() - restricted.keys():
        raise Invalid("orphan_member")
    results, handles = {}, {}
    for k, raw in restricted.items():
        results[k] = _pair(raw, public[k], m)
    for k, f in frame_paths.items():
        desc = m["members"][f"restricted/{f.name}"]
        data = _read(f, desc["bytes"])
        if hashlib.sha256(data).hexdigest() != desc["sha256"]:
            raise Invalid("member_digest_mismatch")
        check = verify_frame(data, m, public[k], results[k])
        if (
            check.get("status") != "pass"
            or check.get("case_id") != k
            or check.get("public_digest") != digest(public[k])
            or check.get("frame_sha256") != desc["sha256"]
            or check.get("table_count") != m.get("table_count")
            or not m.get("table_count")
            or check.get("all_columns_whitelisted") is not True
            or check.get("model_fingerprint") != (m.get("resource_digests") or {}).get("checkpoint")
            or not SHA.fullmatch(str(check.get("model_fingerprint", "")))
            or check.get("handle") is None
        ):
            raise Invalid("unverified_frame_binding")
        if compare_outputs(results[k], check["recomputed"])["status"] != "pass":
            raise Invalid("clean_output_drift")
        handles[k] = check["handle"]
    return {
        "source": m["source"],
        "transport": m["transport"],
        "public": public,
        "restricted": results,
        "frame_handles": handles,
        "capabilities": {k: "replayable" if k in handles else "question_only" for k in public},
        "status": "pass",
    }


def read_reviewed_hud(path, case_id, labels):
    """Import a reviewed legacy *public* HUD transcription, not a wire or inference record.

    labels is the receiver's approved display-label to scene-local reference dictionary.
    References are NOT canonical OBS action keys. Neither logs nor rounded scores are re-encoded.
    """
    path = Path(path)
    if (
        not CASE_ID.fullmatch(case_id)
        or not path.exists()
        or _reparse(path)
        or not path.is_file()
        or path.stat().st_size > 128 * 1024
    ):
        raise Invalid("invalid_public_transcription")
    h = strict_json(_read(path, path.stat().st_size))
    if (
        not isinstance(h, dict)
        or h.get("evidence_type") != "owner_screenshot_visible_hud_transcription"
        or h.get("schema_version") != 1
        or h.get("character") != "IRONCLAD"
        or h.get("kind") not in ("CARD_REWARD", "MAP")
    ):
        raise Invalid("unconfirmed_or_stale_hud")
    rows = h.get("recommendations")
    if (
        not isinstance(rows, list)
        or not rows
        or len(rows) != h.get("legal_action_count_displayed")
        or any(not isinstance(r, dict) or r.get("label") not in labels for r in rows)
        or sorted(r["rank"] for r in rows) != list(range(1, len(rows) + 1))
    ):
        raise Invalid("incomplete_display_mapping")
    order = [labels[row["label"]] for row in sorted(rows, key=lambda row: row["rank"])]
    if len(set(order)) != len(order) or not all(_CODE.fullmatch(k) for k in order):
        raise Invalid("ambiguous_display_mapping")
    if h["kind"] == "MAP":
        request = h.get("matching_request_telemetry", {})
        if (
            request.get("peek") is not False
            or request.get("kind") != "Map"
            or request.get("action_count") != len(rows)
        ):
            raise Invalid("unconfirmed_map_screen")
    for key in ("act", "floor"):
        if type(h.get(key)) is not int or h[key] < 0:
            raise Invalid("invalid_display_state")
    public = {
        "case_id": case_id,
        "scene": h["kind"],
        "role": h["character"],
        "act": h["act"],
        "floor": h["floor"],
        "display_refs": sorted(order),
        "missing": [
            "canonical_action_mapping",
            "ascension",
            "deck",
            "map",
            "frame",
            "history",
            "unrounded_logits",
        ],
    }
    return {
        "status": "pass",
        "capability": "question_only",
        "origin": "reviewed_hud_transcription",
        "public": public,
        "restricted": {
            "case_id": case_id,
            "layer": "client",
            "display_order": order,
            "scores": None,
            "source_digest": digest(public),
        },
        "frame_handle": None,
    }
