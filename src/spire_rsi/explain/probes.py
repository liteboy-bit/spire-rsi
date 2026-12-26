"""Gated EX intervention comparisons using an injected local backend.

A backend supplies profile, encode/decode, and infer(frame). No default
inference engine is created. Real weight comparisons require an admitted
CPU backend and a version-bound, specifically admitted normalized frame.
"""

from __future__ import annotations

import time
from copy import deepcopy
from typing import Any

from . import mutations
from .invariants import ValidationError, _number, _require, canonical, check

# Only these teacher fields are retained in the restricted record. Never copy
# backend traces, frame payloads, hidden fields, or generated reasoning.
_PRED_FIELDS = (
    "scores", "ordered_keys", "allowed_keys", "banned", "forced_key",
    "top_key", "layer", "score_scale", "model_fingerprint",
)


def _same(left: Any, right: Any) -> bool:
    return canonical(left) == canonical(right)


def _codec(frame: dict, backend: Any, profile: dict, stage: str) -> dict:
    payload = backend.encode(deepcopy(frame))
    if profile["source"] != "fixture":
        _require(
            isinstance(payload, (bytes, bytearray)) and len(payload) == frame["byte_length"],
            f"$codec.{stage}", "encoded_length_mismatch", "encoded frame length differs",
        )
    result = backend.decode(payload)
    report = check(result, profile)
    _require(
        report["valid"], f"$codec.{stage}", "codec_invalid",
        f"decoded result failed invariants: {report['issues']}",
    )
    _require(
        _same(frame, result), f"$codec.{stage}", "codec_semantics_changed",
        "normalized fields or ordered rows changed",
    )
    return report


def _prediction(raw: Any, validation: dict, stage: str) -> dict:
    p = f"$inference.{stage}"
    _require(isinstance(raw, dict), p, "invalid_prediction", "expected teacher record")
    _require(raw.get("status", "pass") == "pass", p, "inference_failed", "backend did not pass")
    _require(all(k in raw for k in _PRED_FIELDS), p, "missing_teacher_field", "incomplete scores")
    pred = {key: deepcopy(raw[key]) for key in _PRED_FIELDS}
    keys = validation["action_keys"]
    legal = validation["allowed_keys"]
    scores = pred["scores"]
    _require(
        isinstance(scores, dict) and set(scores) == set(keys)
        and all(_number(v) for v in scores.values()),
        p, "invalid_scores", "finite raw logit required for every action",
    )
    _require(pred["score_scale"] == "logit", p, "score_scale", "probabilities are not logits")
    _require(
        isinstance(pred["model_fingerprint"], str) and bool(pred["model_fingerprint"]),
        p, "model_fingerprint", "required fingerprint for repeated scoring",
    )
    _require(pred["layer"] in {"policy", "advisor", "client"}, p, "teacher_layer", "unknown layer")
    order = pred["ordered_keys"]
    _require(
        isinstance(order, list) and len(order) == len(keys) and set(order) == set(keys),
        p, "action_coverage", "full ranking must be a permutation of action keys",
    )
    allowed = pred["allowed_keys"]
    _require(
        isinstance(allowed, list) and bool(allowed) and len(set(allowed)) == len(allowed)
        and set(allowed) <= set(legal),
        p, "allowed_set", "teacher eligibility does not match frame legality",
    )
    banned = pred["banned"]
    _require(
        isinstance(banned, (dict, list)) and set(banned) <= set(keys)
        and not (set(banned) & set(allowed))
        and set(legal) - set(allowed) <= set(banned),
        p, "allowed_set", "unexplained eligibility or ban",
    )
    _require(
        pred["top_key"] in allowed
        and next(key for key in order if key in allowed) == pred["top_key"],
        p, "top_key", "teacher recommendation does not match the first allowed ranked action",
    )
    _require(
        pred["forced_key"] is None or pred["forced_key"] == pred["top_key"],
        p, "forced_key", "forced action inconsistent with top action",
    )
    sorted_scores = sorted((scores[k] for k in allowed), reverse=True)
    argmax_ok = scores[pred["top_key"]] == sorted_scores[0]
    pred["margin"] = (
        sorted_scores[0] - sorted_scores[1]
        if len(sorted_scores) >= 2 and argmax_ok and pred["forced_key"] is None else None
    )
    pred["argmax_ok"] = argmax_ok
    _require(
        pred["margin"] is None or _number(pred["margin"]),
        p, "non_finite_margin", "score difference is not finite",
    )
    return pred


def _result(base: Any, spec: Any, source: str | None) -> dict[str, Any]:
    base = base if isinstance(base, dict) else {}
    spec = spec if isinstance(spec, dict) else {}
    return {
        "schema": "ex.intervention/1", "case_id": base.get("case_id"),
        "pair_id": spec.get("pair_id"), "source": source,
        "pre_registered": deepcopy(spec), "reference_pair": spec.get("reference_pair"),
        "status": "not_run", "validity": "unknown", "issues": [],
        "verification": {}, "changes": [], "old_to_new": {},
        "before": None, "after": None, "delta_g": None, "direction": None,
        "flip": None, "calls": [], "cost": {"external_requests": 0, "currency": None},
        "reachability": "unknown",
    }


def _infer(
    frame: dict, backend: Any, validation: dict, stage: str, result: dict,
) -> dict:
    started = time.perf_counter()
    call = {"stage": stage, "status": "fail", "seconds": None}
    result["calls"].append(call)
    try:
        raw = backend.infer(deepcopy(frame))
        pred = _prediction(raw, validation, stage)
        call["status"] = "pass"
        return pred
    finally:
        call["seconds"] = time.perf_counter() - started


def _gate(condition: bool, report: dict, path: str, message: str) -> None:
    _require(condition, path, "validation_failed", f"{message}: {report.get('issues', [])}")


def _run(base: dict, spec: dict, backend: Any, profile: dict, result: dict) -> None:
    """All structural gates run before any forward, all baseline gates before the edited forward."""
    verification = result["verification"]
    base_report = check(base, profile)
    verification["base"] = base_report
    _gate(base_report["valid"], base_report, "$.base", "baseline rejected")
    edit = mutations.apply(base, spec, profile)
    verification["mutation"] = {
        "status": edit["status"], "valid": edit["valid"], "issues": edit["issues"],
    }
    _gate(edit["valid"], edit, "$.mutation", "mutation rejected")
    variant = edit["frame"]
    result["changes"], result["old_to_new"] = edit["changes"], edit["old_to_new"]
    verification["variant"] = edit["after"]
    verification["base_codec"] = _codec(base, backend, profile, "base")
    verification["variant_codec"] = _codec(variant, backend, profile, "variant")
    restored = mutations.undo(variant, edit["inverse"], profile)
    verification["inverse"] = {
        "status": restored["status"], "valid": restored["valid"], "issues": restored["issues"],
    }
    _gate(restored["valid"], restored, "$.inverse", "inverse rejected")
    inverse = restored["frame"]
    _require(_same(inverse, base), "$.inverse", "inverse_mismatch", "not an exact round trip")
    verification["restored_codec"] = _codec(inverse, backend, profile, "restored")
    verification["structure_exact"] = True

    before = _infer(base, backend, base_report, "base", result)
    result["before"] = before
    repeat = _infer(base, backend, base_report, "base_repeat", result)
    repeated = max(abs(before["scores"][k] - repeat["scores"][k]) for k in before["scores"])
    verification["repeat_max_abs_error"] = repeated
    _require(
        repeated == 0 and _same(before, repeat),
        "$inference.base_repeat", "baseline_non_deterministic", "repeat not exactly equal",
    )
    after_inverse = _infer(inverse, backend, restored["report"], "restored", result)
    inverse_error = max(
        abs(before["scores"][k] - after_inverse["scores"][k]) for k in before["scores"]
    )
    verification["inverse_max_abs_error"] = inverse_error
    _require(
        inverse_error == 0 and _same(before, after_inverse),
        "$inference.restored", "inverse_score_mismatch", "inverse scores not exactly restored",
    )
    after = _infer(variant, backend, edit["after"], "variant", result)
    result["after"] = after
    _require(
        before["model_fingerprint"] == after["model_fingerprint"]
        and before["layer"] == after["layer"] and before["score_scale"] == after["score_scale"],
        "$inference.variant", "teacher_mismatch", "version/layer/scale changed",
    )
    _require(
        set(before["allowed_keys"]) == set(after["allowed_keys"])
        and _same(before["banned"], after["banned"])
        and before["forced_key"] is None and after["forced_key"] is None
        and before["argmax_ok"] and after["argmax_ok"],
        "$inference.variant", "guard_or_legality_changed",
        "changed guard/eligibility or override is not a comparable preference",
    )
    if spec["op"] == "noop":
        _require(
            _same(before, after),
            "$inference.variant", "noop_score_mismatch", "no-op forward changed output",
        )
    pair = spec.get("reference_pair")
    _require(
        isinstance(pair, (list, tuple)) and len(pair) == 2 and pair[0] != pair[1]
        and set(pair) <= set(before["allowed_keys"]),
        "$spec.reference_pair", "invalid_reference_pair",
        "two distinct comparable actions required",
    )
    a, b = pair
    delta = (after["scores"][a] - after["scores"][b]) - (before["scores"][a] - before["scores"][b])
    _require(_number(delta), "$metrics.delta_g", "non_finite_delta", "invalid score change")
    result["delta_g"], result["flip"] = delta, before["top_key"] != after["top_key"]
    band = spec.get("error_band")
    if profile["source"] != "fixture":
        calibration = getattr(backend, "calibration", {})
        if (
            not isinstance(calibration, dict) or calibration.get("independent") is not True
            or calibration.get("model_fingerprint") != before["model_fingerprint"]
            or calibration.get("error_band") != band
        ):
            result["status"], result["validity"] = "blocked", "unknown"
            result["issues"] = [{
                "path": "$metrics.error_band", "code": "missing_calibration",
                "message": "need independent, matching calibration for direction scoring",
            }]
            return
    _require(
        _number(band) and band >= 0, "$spec.error_band", "missing_calibration",
        "declare a calibrated nonnegative error band",
    )
    result["error_band"] = band
    result["direction"] = "unchanged" if abs(delta) <= band else "up" if delta > 0 else "down"
    result["status"], result["validity"] = "pass", "valid"


def compare(base: dict, spec: dict, backend: Any) -> dict:
    """Return a restricted intervention record; failures retain partial audit data."""
    profile = getattr(backend, "profile", None)
    source = profile.get("source") if isinstance(profile, dict) else None
    result = _result(base, spec, source)
    started = time.perf_counter()
    try:
        if not isinstance(profile, dict):
            result["status"] = "blocked"
            result["issues"] = [{
                "path": "$backend.profile", "code": "missing_backend",
                "message": "no admitted version profile or backend",
            }]
            return result
        if source != "fixture" and (
            getattr(backend, "admitted", False) is not True
            or getattr(backend, "deterministic", False) is not True
            or profile.get("version", {}).get("device") != "cpu"
            or not profile.get("version", {}).get("precision")
        ):
            result["status"] = "blocked"
            result["issues"] = [{
                "path": "$backend", "code": "missing_real_admission",
                "message": "need matching W3 package and deterministic local CPU precision",
            }]
            return result
        _run(base, spec, backend, profile, result)
    except ValidationError as exc:
        result["status"], result["validity"] = "fail", "invalid"
        result["issues"] = [exc.issue]
    except Exception as exc:  # defensive adapter boundary; never mark failed probes as success
        result["status"], result["validity"] = "fail", "invalid"
        result["issues"] = [{
            "path": "$backend", "code": "backend_error", "message": type(exc).__name__,
        }]
    finally:
        result["wall_seconds"] = time.perf_counter() - started
    return result


def align_batch(request_ids: list[str], responses: list[dict]) -> dict:
    """Align by explicit request IDs, preserving failures and never guessing arrival order."""
    if (
        any(not isinstance(k, str) or not k for k in request_ids)
        or len(request_ids) != len(set(request_ids))
    ):
        raise ValueError("request IDs must be unique non-empty strings")
    expected = set(request_ids)
    seen: dict[str, dict] = {}
    duplicates: set[str] = set()
    unexpected: list[str] = []
    malformed = 0
    for answer in responses:
        rid = answer.get("request_id") if isinstance(answer, dict) else None
        if not isinstance(rid, str):
            malformed += 1
        elif rid not in expected:
            unexpected.append(rid)
        elif rid in seen:
            duplicates.add(rid)
        else:
            seen[rid] = answer
    aligned: list[dict] = []
    for rid in request_ids:
        if rid in duplicates:
            item = {"request_id": rid, "status": "fail", "reason": "duplicate_reply"}
        elif rid not in seen:
            item = {"request_id": rid, "status": "fail", "reason": "missing_reply"}
        elif seen[rid].get("status") != "pass":
            item = {"request_id": rid, "status": "fail", "reason": "backend_failure"}
        else:
            item = deepcopy(seen[rid])
        aligned.append(item)
    passed = sum(item["status"] == "pass" for item in aligned)
    return {
        "status": (
            "pass" if passed == len(request_ids) and not unexpected and not malformed else "fail"
        ),
        "requested": len(request_ids), "passed": passed, "failed": len(request_ids) - passed,
        "unexpected_ids": unexpected, "malformed": malformed, "aligned": aligned,
    }
