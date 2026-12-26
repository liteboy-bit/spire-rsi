"""Prefix admission with an injected Host adapter; there is no live adapter or launch here.

prefix = {reset: ..., steps: [{digest, allowed_keys, executed_key, row?}, ...],
          fork: {digest, allowed_keys}, tail: [{digest, allowed_keys, executed_key}, ...],
          end: {digest, allowed_keys}}. digest is observation_digest() and ignores row order.

backend.open(reset) allocates an independent session with frame(), new_history(),
infer(history, previous_executed_key), record(history, key), step(row), close().
An optional restore_history(history, executed_keys) rebuilds history without inference.
frame() is {public: JSON state, actions: [{action_key, row, legal}, ...]}.
infer returns {allowed_keys, ordered_keys, top_key, banned, forced_key, scores, guard}.
Only the adapter/research scorer sees these private fields. The caller supplies a match-
checked backend; the Python state machine is not evidence of build or engine equivalence.
"""
from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from time import perf_counter

from .records import digest, error


class Divergence(ValueError):
    """A failed check is an outcome, not a fresh observation or a missing field default."""


def _actions(frame):
    if not isinstance(frame, Mapping) or not isinstance(frame.get("actions"), list):
        raise Divergence("invalid_frame")
    keys, rows = {}, set()
    for a in frame["actions"]:
        if (not isinstance(a, dict) or not isinstance(a.get("action_key"), str)
                or not a["action_key"] or type(a.get("row")) is not int or a["row"] < 0
                or type(a.get("legal")) is not bool or a["row"] in rows
                or a["action_key"] in keys):
            raise Divergence("ambiguous_action_or_row")
        rows.add(a["row"])
        keys[a["action_key"]] = (a["row"], a["legal"])
    return keys


def observation_digest(frame):
    keys = _actions(frame)
    if "public" not in frame:
        raise Divergence("missing_public_state")
    return digest({"public": frame["public"], "actions": sorted(
        [[key, legal] for key, (_, legal) in keys.items()])})


def _check(frame, expected):
    if not isinstance(expected, dict) or not isinstance(expected.get("allowed_keys"), list):
        raise Divergence("missing_expected_allowed")
    actual = _actions(frame)
    allowed = sorted(k for k, (_, legal) in actual.items() if legal)
    if observation_digest(frame) != expected.get("digest"):
        raise Divergence("public_digest_mismatch")
    if allowed != sorted(expected["allowed_keys"]):
        raise Divergence("allowed_keys_mismatch")
    return actual


def _decision(raw, frame):
    required = {"allowed_keys", "ordered_keys", "top_key", "banned", "forced_key",
                "scores", "guard"}
    if not isinstance(raw, dict) or not required.issubset(raw):
        raise Divergence("incomplete_teacher_or_guard")
    actions = _actions(frame)
    ordered, allowed = raw["ordered_keys"], raw["allowed_keys"]
    if (not isinstance(ordered, list) or len(set(ordered)) != len(ordered)
            or not isinstance(allowed, list) or len(set(allowed)) != len(allowed)
            or not allowed or set(ordered) != set(allowed)
            or not set(allowed).issubset(k for k, (_, legal) in actions.items() if legal)
            or raw["top_key"] != ordered[0] or (raw["forced_key"] is not None
                                               and raw["forced_key"] != ordered[0])
            or raw["guard"] is None):
        raise Divergence("inconsistent_or_unknown_teacher")
    return digest({k: sorted(raw[k]) if k == "allowed_keys" else raw[k] for k in required})


def restore(prefix, backend, mode="fast"):
    """Validate replay in disposable sessions, using a separate reference for fast mode.

    mode=reference records a trace only. If history reconstruction is absent, return the
    separate slow reference (no fast-equivalence claim). No real admission for a fixture.
    All opened sessions are released, including on exceptions; inputs are never mutated.
    """
    if mode not in {"reference", "fast"}:
        error("replay.mode", "expected_reference_or_fast")
    required = {"reset", "steps", "fork", "tail", "end"}
    if not isinstance(prefix, dict) or not required <= prefix.keys():
        error("replay.prefix", "missing_prefix_fields")
    if not isinstance(prefix["tail"], list) or not prefix["tail"]:
        error("replay.tail", "nonempty_continuation_required")
    reports, sessions, histories = [], [], []

    def run(method):
        report = {"path": method, "status": "fail", "prefix_forwards": 0,
                  "tail_forwards": 0, "row_changes": 0, "released": False,
                  "failure_step": None, "trace": [], "timing_ms": {
                      k: 0.0 for k in ("reset", "replay", "history", "infer", "release")}}
        reports.append(report)

        def timed(k, fn, *args):
            t = perf_counter()
            try:
                return fn(*args)
            finally:
                report["timing_ms"][k] += (perf_counter() - t) * 1000

        session = None
        loc = "reset"
        try:
            session = timed("reset", backend.open, deepcopy(prefix["reset"]))
            if any(session is s for s in sessions):
                raise Divergence("shared_session")
            sessions.append(session)
            history = timed("history", session.new_history)
            if history is None or any(history is h for h in histories):
                raise Divergence("shared_or_missing_history")
            histories.append(history)
            previous = None
            executed = []
            if method == "fast" and not callable(getattr(session, "restore_history", None)):
                report.update(status="blocked", reason="history_restore_unavailable")
                return report

            def step_expected(expected, actions):
                nonlocal previous
                key = expected.get("executed_key")
                if key not in actions or not actions[key][1]:
                    raise Divergence("missing_or_illegal_executed_key")
                row = actions[key][0]
                if "row" in expected and row != expected["row"]:
                    report["row_changes"] += 1
                timed("replay", session.step, row)
                previous = key
                return key

            for i, expected in enumerate(prefix["steps"]):
                loc = f"prefix:{i}"
                frame = session.frame()
                actions = _check(frame, expected)
                if method == "reference":
                    decision = timed("infer", session.infer, history, previous)
                    report["prefix_forwards"] += 1
                    _decision(decision, frame)
                    if expected.get("executed_key") not in decision["allowed_keys"]:
                        raise Divergence("prefix_key_not_allowed_by_guard")
                key = step_expected(expected, actions)
                executed.append(key)
                if method == "reference":
                    timed("history", session.record, history, key)
            if method == "fast":
                loc = "history_restore"
                success = timed("history", session.restore_history, history, tuple(executed))
                if success is not True:
                    report.update(status="blocked", reason="history_restore_unverified")
                    return report
            loc = "fork"
            _check(session.frame(), prefix["fork"])
            for i, expected in enumerate(prefix["tail"]):
                loc = f"tail:{i}"
                frame = session.frame()
                actions = _check(frame, expected)
                decision = timed("infer", session.infer, history, previous)
                report["tail_forwards"] += 1
                fingerprint = _decision(decision, frame)
                key = expected.get("executed_key")
                if key not in decision["allowed_keys"]:
                    raise Divergence("tail_key_not_allowed_by_guard")
                report["trace"].append([observation_digest(frame), fingerprint, previous, key])
                step_expected(expected, actions)
                timed("history", session.record, history, key)
            loc = "end"
            _check(session.frame(), prefix["end"])
            report["end_digest"] = observation_digest(session.frame())
            report["status"] = "pass"
        except (ValueError, KeyError, IndexError, TypeError, RuntimeError, OSError) as exc:
            report.update(reason=str(exc), failure_step=loc)
        finally:
            if session is not None:
                try:
                    timed("release", session.close)
                    report["released"] = True
                except Exception as exc:
                    report.update(status="fail", reason="release_failed:" + type(exc).__name__,
                                  failure_step="release")
        return report

    slow = run("reference")
    result = {"status": slow["status"], "mode": "reference", "prefix_match": False,
              "source": getattr(backend, "source", "unverified"), "runs": reports,
              "real_admission": False}
    if slow["status"] != "pass" or mode == "reference":
        return result
    fast = run("fast")
    if fast["status"] == "blocked":
        return {**result, "mode": "fallback_reference", "reason": fast["reason"]}
    if fast["status"] != "pass":
        return {**result, "mode": "fast", "status": "fail", "reason": fast["reason"]}
    if slow["trace"] != fast["trace"] or slow["end_digest"] != fast["end_digest"]:
        return {**result, "mode": "fast", "status": "fail",
                "reason": "guard_or_trajectory_mismatch"}
    return {**result, "mode": "fast", "status": "pass", "prefix_match": True}
