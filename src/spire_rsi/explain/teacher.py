"""Teacher records stay in the restricted partition. No inference on import."""

from __future__ import annotations

import math

from .profiles import SHA, Invalid


def _unique(keys, field):
    if not isinstance(keys, list) or not all(isinstance(k, str) and k for k in keys):
        raise Invalid("invalid_" + field)
    if len(keys) != len(set(keys)):
        raise Invalid("duplicate_" + field)
    return set(keys)


def normalize(frame, reply, *, history_status, layer):
    """Normalize already paired semantic actions; never derive scores from UI text/probability."""
    keys = _unique(frame.get("action_keys"), "frame_action_keys")
    if not keys or layer not in ("policy", "advisor", "client"):
        raise Invalid("invalid_layer_or_empty_actions")
    h = frame.get("source_digest")
    if not isinstance(h, str) or not SHA.fullmatch(h):
        raise Invalid("invalid_source_digest")
    if (
        reply.get("case_id") != frame.get("case_id")
        or reply.get("source_digest") != h
        or reply.get("layer") != layer
    ):
        raise Invalid("frame_reply_mismatch")
    if reply.get("stale") is True or reply.get("peek") is True:
        raise Invalid("stale_or_peek")
    ordered = reply.get("ordered_keys")
    if _unique(ordered, "ordered_keys") != keys:
        raise Invalid("action_set_mismatch")
    allowed = reply.get("allowed_keys")
    allow = _unique(allowed, "allowed_keys")
    banned = reply.get("banned")
    if not isinstance(banned, dict) or set(banned) != keys - allow or not allow <= keys:
        raise Invalid("guard_set_mismatch")
    top, forced = reply.get("top_key"), reply.get("forced_key")
    if (
        not allow
        or top not in allow
        or (forced is not None and forced != top)
        or next(k for k in ordered if k in allow) != top
    ):
        raise Invalid("invalid_top_or_force")
    supplied = reply.get("scores")
    if supplied is not None and (not isinstance(supplied, dict) or not set(supplied) <= keys):
        raise Invalid("invalid_scores")
    declared = reply.get("score_type")
    score_type = declared if declared in ("logit", "display_only", "unavailable") else "unavailable"
    # normalize receives one correlated reply (case/digest, action identities and layer checked
    # above). Its one explicit, unrounded, complete raw logit vector is comparable within this
    # reply only. A display-only observation is not a native vector; nor are mixed declarations.
    origin = reply.get("score_origin")
    same_scale = (
        score_type == "logit"
        and reply.get("score_kind", "logit") == "logit"
        and reply.get("same_scale", True) is True
        and (reply.get("score_scale") is None or isinstance(reply["score_scale"], str))
        and reply.get("rounded", False) is False
        and (origin in ("native_reply", "paired_reply") or (origin is None and layer != "client"))
        and isinstance(supplied, dict)
        and all(supplied.get(k) is not None for k in allow)
    )
    guard_fields = {k: reply[k] for k in ("guard_changed", "guard_rewritten") if k in reply}
    if any(type(v) is not bool for v in guard_fields.values()):
        raise Invalid("invalid_guard_rewrite_indicator")
    scores = {}
    for key in ordered:
        v = (supplied or {}).get(key)
        if v is not None and (type(v) not in (int, float) or not math.isfinite(v)):
            raise Invalid("nonfinite_score")
        scores[key] = v if same_scale else None
    reason, margin = None, None
    if forced is not None:
        reason = "guard_forced"
    elif any(guard_fields.values()):
        reason = "guard_rewritten"
    elif len(allow) < 2:
        reason = "single_legal_action"
    elif score_type != "logit" or any(scores[k] is None for k in allow):
        reason = "missing_comparable_logits"
    else:
        best, second = sorted((scores[k] for k in allow), reverse=True)[:2]
        if scores[top] != best:
            reason = "top_argmax_mismatch"
        else:
            margin = best - second
    return {
        "schema": "ex.teacher/1",
        "case_id": frame["case_id"],
        "source_digest": h,
        "layer": layer,
        "history_status": history_status,
        "ordered_keys": list(ordered),
        "allowed_keys": list(allowed),
        "banned": dict(banned),
        "forced_key": forced,
        "top_key": top,
        "scores": scores,
        "score_type": score_type,
        "same_scale": same_scale,
        **guard_fields,
        "margin": margin,
        "margin_reason": reason,
        "status": "pass",
    }


def infer(frame, history, profile):
    """Run a local trusted adapter. Missing history selects a true policy path, never relabels UX.

    Profile keys: status, source, model_fingerprint, backend. Backend's infer(frame, history,
    layer) returns normalize()'s reply. Submit only locally validated, sanitized frame handles.
    """
    if profile.get("status") != "pass" or profile.get("backend") is None:
        return {"status": "blocked", "reason": "matched_inference_backend_missing"}
    if not isinstance(frame, dict) or frame.get("clean_status") != "pass":
        return {"status": "blocked", "reason": "verified_reencoded_frame_missing"}
    if (
        frame.get("source") != profile.get("source")
        or not SHA.fullmatch(str(profile.get("model_fingerprint", "")))
        or frame.get("model_fingerprint") != profile["model_fingerprint"]
    ):
        raise Invalid("frame_profile_mismatch")
    if history and (
        history.get("case_id") != frame.get("case_id")
        or history.get("source_digest") != frame.get("source_digest")
    ):
        raise Invalid("wrong_history")
    complete = bool(history and history.get("status") == "verified")
    layer = "advisor" if complete else "policy"
    raw = profile["backend"].infer(frame, history if complete else None, layer)
    out = normalize(
        frame, raw, history_status="verified" if complete else "unavailable", layer=layer
    )
    out["model_fingerprint"] = profile["model_fingerprint"]
    return out


def compare_outputs(before, after):
    """Clean/reconstructed parity: identity, targets encoded in keys, guards, order AND logits."""
    fields = (
        "layer",
        "history_status",
        "ordered_keys",
        "allowed_keys",
        "banned",
        "forced_key",
        "top_key",
        "scores",
        "score_type",
        "same_scale",
        "guard_rewritten",
        "guard_changed",
    )
    mismatch = [k for k in fields if before.get(k) != after.get(k)]
    if any(
        r.get("scores") is None
        or r.get("score_type") != "logit"
        or any(r["scores"].get(k) is None for k in r["allowed_keys"])
        for r in (before, after)
    ):
        mismatch.append("complete_logits_unavailable")
    return {"status": "fail" if mismatch else "pass", "differences": mismatch}
