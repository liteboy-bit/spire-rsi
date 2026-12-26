"""Summarise pre-grouped paired branch observations; never promote partial runs to victories."""
from __future__ import annotations

from copy import deepcopy
from statistics import mean

from .records import digest, error
from .replay import _check, _decision, restore

WINDOWS = ("first_three_fights", "before_first_elite", "act1_boss_before_recovery")
FINISH = {"act1_complete", "death", "truncated", "error", "cancelled", "in_progress",
          "win", "loss"}


def _arm(raw, window):
    finish = raw.get("finish", "in_progress")
    if finish not in FINISH:
        error("branch.finish", "unknown_outcome")
    win = raw.get("windows", {}).get(window)
    if not isinstance(win, dict):
        return {"status": "not_observed", "reason": "missing_window", "pass_value": None}
    status = win.get("status")
    if status not in {"alive", "death", "bypassed", "truncated", "error", "cancelled", "missing"}:
        error("branch.window.status", "unknown_outcome")
    if status == "alive" and window == "act1_boss_before_recovery" and (
        win.get("timing") != "post_boss_pre_recovery" or win.get("act1_complete") is not True
    ):
        return {"status": "not_observed", "reason": "wrong_or_unknown_boss_boundary",
                "pass_value": None}
    result = {"status": status, "reason": win.get("reason"), "pass_value": None,
              "task": win.get("task", "unknown"), "finish": finish}
    if result["task"] not in {"unfinished", "completed_unused", "realized", "unknown",
                              "not_applicable"}:
        error("branch.task", "unknown_outcome")
    if status == "alive":
        for k in ("hp", "max_hp", "gold", "potions_used", "potions_obtained", "forced_rests"):
            v = win.get(k)
            if v is not None and (type(v) is not int or v < 0):
                error("branch." + k, "invalid_resource")
            result[k] = v
    if window == "act1_boss_before_recovery" and status in {"alive", "death"}:
        result["pass_value"] = int(status == "alive")
    return result


def summarize(pairs, windows=WINDOWS):
    """pair={group_id,pair_id,kind,source,prefix_match,left,right}; all groups preassigned by W2.

    For each homogeneous source/kind use at most one matched comparison per independent
    group. Reject repeated starts rather than inflating n. Survivors only contribute to
    resource means; interrupted or bypassed windows never enter the pass-rate denominator.
    """
    windows = list(windows)
    if not windows or len(windows) != len(set(windows)) or any(w not in WINDOWS for w in windows):
        error("branch.windows", "invalid_window")
    pairs = list(pairs)
    groups, seen, exclusions = {}, set(), []
    for pair in pairs:
        for field in ("group_id", "pair_id", "source", "kind"):
            if not isinstance(pair.get(field), str) or not pair[field]:
                error("branch." + field, "missing")
        tag = (pair["source"], pair["kind"])
        key = (*tag, pair["group_id"])
        if key in seen:
            exclusions.append({"pair_id": pair["pair_id"], "reason": "repeated_base_group"})
            continue
        seen.add(key)
        if pair.get("prefix_match") is not True:
            exclusions.append({"pair_id": pair["pair_id"], "reason": "unverified_prefix"})
            continue
        if not isinstance(pair.get("left"), dict) or not isinstance(pair.get("right"), dict):
            exclusions.append({"pair_id": pair["pair_id"], "reason": "missing_arm"})
            continue
        groups.setdefault(tag, []).append(pair)
    strata = []
    for (source, kind), cohort in groups.items():
        slices = {}
        for w in windows:
            counts, rows, diffs = {"left": {}, "right": {}}, [], []
            for p in cohort:
                obs = {side: _arm(p[side], w) for side in counts}
                for side, arm in obs.items():
                    label = arm["status"]
                    counts[side][label] = counts[side].get(label, 0) + 1
                a, b = obs["left"]["pass_value"], obs["right"]["pass_value"]
                if a is not None and b is not None:
                    diffs.append(b - a)
                rows.append({"group_id": p["group_id"], "pair_id": p["pair_id"], **obs})
            resources = {}
            for side in counts:
                resources[side] = {}
                for k in ("hp", "max_hp", "gold", "potions_used", "potions_obtained",
                          "forced_rests"):
                    values = [r[side][k] for r in rows
                              if r[side]["status"] == "alive" and r[side].get(k) is not None]
                    resources[side][k] = {"n": len(values),
                                          "mean": mean(values) if values else None}
            slices[w] = {"base_groups": len(cohort), "status_counts": counts, "rows": rows,
                         "survivor_resources": resources, "paired_boss_n": len(diffs),
                         "right_minus_left_pass": mean(diffs) if diffs else None}
        strata.append({"source": source, "kind": kind, "windows": slices})
    return {"submitted_pairs": len(pairs), "excluded": exclusions, "strata": strata,
            "independent_groups": len({p["group_id"] for group in groups.values() for p in group})}


def _route_key(public, allowed, top, policy):
    # Small declarative rule; no callbacks, private trajectories or generated code.
    if not policy or public.get("scene") != "MAP":
        return top
    if set(policy) - {"prefer", "min_hp", "max_hard_fights"}:
        error("branch.route", "unknown_route_policy_field")
    if policy.get("prefer") != "quest_progress":
        error("branch.route.prefer", "unknown_route_policy")
    hp = public.get("hp")
    floor_hp = policy.get("min_hp")
    fights = policy.get("max_hard_fights")
    if (not isinstance(public.get("route_options"), list) or type(hp) is not int
            or type(floor_hp) is not int or floor_hp < 0 or type(fights) is not int or fights < 0
            or hp < floor_hp):
        return top
    options = {}
    for entry in public["route_options"]:
        k = entry["action_key"]
        if k in options:
            error("branch.route", "duplicate_route_key")
        if (k in allowed and entry.get("quest_reachable") is True
                and type(entry.get("hard_fights")) is int and 0 <= entry["hard_fights"] <= fights
                and type(entry.get("remaining_steps")) is int and entry["remaining_steps"] >= 0):
            options[k] = entry["remaining_steps"]
    if not options:
        return top
    # Equal opportunity uses the already supplied teacher order, not raw option rows.
    return min((k for k in allowed if k in options), key=lambda k: options[k])


def _capture_windows(public, windows):
    for event in public.get("window_events", []):
        w = event.get("window")
        if w not in WINDOWS or w in windows:
            error("branch.window", "invalid_or_duplicate_boundary")
        if ((w == WINDOWS[0] and (event.get("fight_number") != 3 or
                                  event.get("timing") != "post_combat"))
                or (w == WINDOWS[1] and event.get("timing") != "pre_elite")
                or (w == WINDOWS[2] and (event.get("timing") != "post_boss_pre_recovery" or
                                         event.get("act1_complete") is not True))):
            windows[w] = {"status": "missing", "reason": "wrong_or_unknown_boundary"}
            continue
        keys = ("status", "timing", "act1_complete", "hp", "max_hp", "gold", "potions_used",
                "potions_obtained", "forced_rests", "task", "reason", "net_combat_loss",
                "completion_floor", "first_realization_floor")
        windows[w] = {k: event[k] for k in keys if k in event}
        # Reuse aggregation-time validation; do not store negative/ill-typed resource values.
        _arm({"windows": {w: windows[w]}}, w)


def run_fixture_pair(prefix, backend, plan, *, max_steps=100):
    """Exercise branch scheduling on a memory adapter ONLY. This is not real Host admission.

    First prove equality on an unchanged prefix and continuation. Then reopen two entirely
    independent sessions, replaying history from actual executed actions. For first-step and
    upgrade comparisons alter only that fork action. For route comparison hold it fixed and
    choose from legal *map* actions under the predeclared public rule. Stop at the first-act
    boundary, death or budget; never treat the step limit as a loss or a full-game result.
    """
    if getattr(backend, "source", None) != "fixture":
        return {"status": "blocked", "reason": "requires_separate_real_host_admission"}
    if type(max_steps) is not int or max_steps <= 0:
        error("branch.max_steps", "expected_positive_integer")
    kind = plan.get("kind")
    if kind not in {"first_step", "route", "upgrade"}:
        error("branch.kind", "unknown_intervention")
    for k in ("group_id", "pair_id", "left_key", "right_key"):
        if not isinstance(plan.get(k), str) or not plan[k]:
            error("branch." + k, "required")
    if kind == "route":
        if plan["left_key"] != plan["right_key"]:
            error("branch.route", "first_choice_must_be_fixed")
    elif (plan["left_key"] == plan["right_key"] or plan.get("right_policy")
          or plan.get("left_policy")):
        error("branch.plan", "first_step_only_one_change")
    admission = restore(prefix, backend, "fast")
    if not admission["prefix_match"]:
        return {"status": "blocked", "reason": "prefix_not_verified", "admission": admission}
    pair = {"group_id": plan["group_id"], "pair_id": plan["pair_id"], "source": "fixture",
            "kind": kind, "policy_digest": digest(plan), "prefix_match": True}
    prior_sessions, prior_histories = [], []
    for side in ("left", "right"):
        arm = {"finish": "error", "windows": {}, "executed": [], "released": False}
        pair[side] = arm
        session = None
        try:
            session = backend.open(deepcopy(prefix["reset"]))
            history = session.new_history()
            if (history is None or any(session is x for x in prior_sessions)
                    or any(history is x for x in prior_histories)):
                error("branch", "shared_session_or_history")
            prior_sessions.append(session)
            prior_histories.append(history)
            previous = None
            for expected in prefix["steps"]:
                frame = session.frame()
                rows = _check(frame, expected)
                raw = session.infer(history, previous)
                _decision(raw, frame)
                key = expected["executed_key"]
                if key not in raw["allowed_keys"]:
                    error("branch.prefix", "guard_rejected_key")
                session.step(rows[key][0])
                session.record(history, key)
                previous = key
            _check(session.frame(), prefix["fork"])
            for n in range(max_steps + 1):
                frame = session.frame()
                pub = frame["public"]
                _capture_windows(pub, arm["windows"])
                finish = pub.get("finish", "in_progress")
                if finish not in FINISH:
                    error("branch.finish", "unknown_outcome")
                if finish != "in_progress" or WINDOWS[2] in arm["windows"]:
                    if finish != "in_progress":
                        arm["finish"] = finish
                    elif arm["windows"][WINDOWS[2]].get("status") == "alive":
                        arm["finish"] = "act1_complete"
                    else:
                        arm.update(finish="truncated", reason="unverified_act_boundary")
                    break
                if n == max_steps:
                    arm.update(finish="truncated", reason="step_limit")
                    break
                raw = session.infer(history, previous)
                _decision(raw, frame)
                if n == 0:
                    if kind == "upgrade" and (pub.get("scene") != "CARD_SELECT"
                                              or pub.get("subtype") != "upgrade"):
                        error("branch.upgrade", "not_on_upgrade_screen")
                    key = plan[side + "_key"]
                else:
                    key = _route_key(pub, raw["ordered_keys"], raw["top_key"],
                                     plan.get(side + "_policy") if kind == "route" else None)
                if key not in raw["allowed_keys"]:
                    error("branch.execute", "key_not_allowed")
                rows = {r["action_key"]: r["row"] for r in frame["actions"] if r["legal"]}
                session.step(rows[key])
                session.record(history, key)
                arm["executed"].append(key)
                previous = key
            for w in WINDOWS:
                if w not in arm["windows"]:
                    if arm["finish"] in {"death", "loss"} and pub.get("act") == 1:
                        arm["windows"][w] = {"status": "death", "reason": "died_before_window"}
                    elif (w == WINDOWS[1] and arm["finish"] == "act1_complete"
                          and pub.get("encountered_elite") is False):
                        arm["windows"][w] = {"status": "bypassed", "reason": "no_elite_on_route"}
                    else:
                        arm["windows"][w] = {"status": "missing", "reason": "window_not_recorded"}
        except (ValueError, KeyError, IndexError, TypeError, OSError, RuntimeError) as exc:
            arm.update(finish="error", reason=str(exc))
        finally:
            if session is not None:
                try:
                    session.close()
                    arm["released"] = True
                except Exception as exc:
                    arm.update(finish="error", reason="release_failed:" + type(exc).__name__)
    return {"status": "fail" if any(pair[s]["finish"] == "error" for s in ("left", "right"))
            else "pass", "source": "fixture", "real_starts": 0, "admission": admission,
            "pair": pair}
