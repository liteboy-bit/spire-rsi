"""Memory-Host contract tests only. No game binary, weights, player state or network."""
from copy import deepcopy

import pytest

from spire_rsi.explain.branches import WINDOWS, run_fixture_pair, summarize
from spire_rsi.explain.replay import observation_digest, restore


def frame(n, swap=False):
    return {"public": {"floor": n, "hp": 70 - n}, "actions": [
        {"action_key": k, "legal": True, "row": (1 - i) if swap else i}
        for i, k in enumerate(("A", "B"))]}


def expected(n, *, key=None):
    result = {"digest": observation_digest(frame(n)), "allowed_keys": ["A", "B"]}
    if key:
        result.update(executed_key=key, row={"A": 0, "B": 1}[key])
    return result


def prefix():
    return {"reset": {"scenario": "synthetic"}, "steps": [expected(0, key="B")],
            "fork": expected(2), "tail": [expected(2, key="A")], "end": expected(3)}


class Session:
    def __init__(self, owner, swap):
        self.owner = owner
        self.swap = swap
        self.n = 0
        self.closed = False
        self.calls = []

    def frame(self):
        return frame(self.n, self.swap)

    def new_history(self):
        if self.owner.shared_history:
            return self.owner.h
        return []

    def infer(self, history, previous):
        self.calls.append((self.n, previous, tuple(history)))
        return {"allowed_keys": ["A", "B"], "ordered_keys": ["A", "B"], "top_key": "A",
                "banned": [], "forced_key": None, "scores": {"A": 2.0, "B": 1.0},
                "guard": {"seen": list(history), "previous": previous}}

    def step(self, row):
        key = {a["row"]: a["action_key"] for a in self.frame()["actions"]}[row]
        self.n += {"A": 1, "B": 2}[key]

    def record(self, history, key):
        history.append(key)

    def restore_history(self, history, keys):
        history.extend(keys if not self.owner.drop_last else keys[:-1])
        return not self.owner.unrestorable

    def close(self):
        self.closed = True


class MemoryHost:
    source = "fixture"

    def __init__(self, *, shared_history=False, drop_last=False, unrestorable=False):
        self.shared_history = shared_history
        self.drop_last = drop_last
        self.unrestorable = unrestorable
        self.h = []
        self.opened = []

    def open(self, reset):
        assert reset == {"scenario": "synthetic"}
        s = Session(self, swap=bool(self.opened))
        self.opened.append(s)
        return s


def test_replay_reorders_rows_without_reusing_old_row_or_rank():
    p, h = prefix(), MemoryHost()
    before = deepcopy(p)
    result = restore(p, h, "fast")
    assert result["status"] == "pass" and result["prefix_match"] is True
    assert result["real_admission"] is False and result["source"] == "fixture"
    slow, fast = result["runs"]
    assert [slow["prefix_forwards"], fast["prefix_forwards"]] == [1, 0]
    assert [slow["row_changes"], fast["row_changes"]] == [0, 2]
    assert len(fast["trace"]) == 1 and fast["trace"] == slow["trace"]
    assert all(s.closed for s in h.opened) and all(r["released"] for r in result["runs"])
    # Executed B, despite top A. After the branch BOTH teachers see B, not A.
    assert h.opened[0].calls == [(0, None, ()), (2, "B", ("B",))]
    assert h.opened[1].calls == [(2, "B", ("B",))]
    assert p == before


@pytest.mark.parametrize("loc,name,to,reason", [
    ("steps", "digest", "bad", "public_digest_mismatch"),
    ("tail", "allowed_keys", ["A"], "allowed_keys_mismatch"),
    ("steps", "executed_key", "C", "missing_or_illegal_executed_key"),
    ("tail", "executed_key", "C", "tail_key_not_allowed_by_guard"),
    ("end", "digest", None, "public_digest_mismatch"),
])
def test_first_divergence_stops_and_releases(loc, name, to, reason):
    p, h = prefix(), MemoryHost()
    if loc == "steps" and name == "executed_key":
        reason = "prefix_key_not_allowed_by_guard"
    if loc == "end":
        p[loc][name] = to
    else:
        p[loc][0][name] = to
    result = restore(p, h, "fast")
    assert result["status"] == "fail" and result["prefix_match"] is False
    assert result["runs"][0]["reason"] == reason
    assert len(h.opened) == 1 and h.opened[0].closed


def test_shared_or_corrupted_history_never_admitted():
    shared = restore(prefix(), MemoryHost(shared_history=True))
    assert shared["reason"] == "shared_or_missing_history"
    assert restore(prefix(), MemoryHost(drop_last=True))["reason"] == "guard_or_trajectory_mismatch"


def test_unverifiable_restore_falls_back_without_claiming_equivalence():
    h = MemoryHost(unrestorable=True)
    report = restore(prefix(), h)
    assert report["status"] == "pass" and not report["prefix_match"]
    assert report["mode"] == "fallback_reference" and report["runs"][1]["status"] == "blocked"
    assert all(s.closed for s in h.opened)


def test_empty_tail_not_verification():
    p = {**prefix(), "tail": []}
    with pytest.raises(ValueError, match="nonempty_continuation"):
        restore(p, MemoryHost())


def pair():
    return {"pair_id": "pair1", "group_id": "base1", "kind": "first_step",
            "source": "fixture", "prefix_match": True,
            "left": {"finish": "death", "windows": {w: {"status": "death"} for w in WINDOWS}},
            "right": {"finish": "act1_complete", "windows": {
                WINDOWS[0]: {"status": "alive", "hp": 53, "task": "unfinished"},
                WINDOWS[1]: {"status": "bypassed", "reason": "no_elite_on_route"},
                WINDOWS[2]: {"status": "alive", "timing": "post_boss_pre_recovery",
                             "act1_complete": True, "hp": 18, "task": "completed_unused"}}}}


def test_paired_grouping_prevents_duplicate_seed_inflation_and_respects_windows():
    original = pair()
    duplicate = {**original, "pair_id": "replicated-run"}
    report = summarize([original, duplicate])
    assert report["submitted_pairs"] == 2 and report["independent_groups"] == 1
    assert report["excluded"] == [{"pair_id": "replicated-run", "reason": "repeated_base_group"}]
    win = report["strata"][0]["windows"]
    assert win[WINDOWS[0]]["status_counts"]["left"] == {"death": 1}
    assert win[WINDOWS[1]]["status_counts"]["right"] == {"bypassed": 1}
    boss = win[WINDOWS[2]]
    assert boss["right_minus_left_pass"] == 1 and boss["paired_boss_n"] == 1
    assert boss["rows"][0]["right"]["task"] == "completed_unused"
    assert boss["survivor_resources"]["left"]["hp"] == {"n": 0, "mean": None}
    assert boss["survivor_resources"]["right"]["hp"] == {"n": 1, "mean": 18}


@pytest.mark.parametrize("mod", ["missing", "post_act_heal", "unknown", "cancelled", "error"])
def test_no_wins_or_losses_imputed_from_wrong_boundary_or_failures(mod):
    p = pair()
    w = WINDOWS[2]
    if mod == "missing":
        p["right"]["windows"].pop(w)
    elif mod in {"post_act_heal", "unknown"}:
        p["right"]["windows"][w]["timing"] = mod
    else:
        p["right"]["windows"][w]["status"] = mod
    result = summarize([p], [w])["strata"][0]["windows"][w]
    assert result["paired_boss_n"] == 0 and result["right_minus_left_pass"] is None
    assert result["survivor_resources"]["right"]["hp"]["n"] == 0


def test_unverified_prefix_excluded_and_two_interventions_not_pooled():
    a = pair()
    b = {**a, "pair_id": "p2", "kind": "route"}
    c = {**a, "pair_id": "p3", "group_id": "base2", "prefix_match": False}
    result = summarize([a, b, c])
    assert len(result["strata"]) == 2 and result["independent_groups"] == 1
    assert result["excluded"][0]["reason"] == "unverified_prefix"


class TrialSession(Session):
    def frame(self):
        f = super().frame()
        pub = f["public"]
        pub.update(act=1, scene="MAP" if self.n == 3 else "EVENT", finish="in_progress")
        if self.n == 3:
            pub["route_options"] = [
                {"action_key": "A", "quest_reachable": True, "hard_fights": 0,
                 "remaining_steps": 1},
                {"action_key": "B", "quest_reachable": False, "hard_fights": 0,
                 "remaining_steps": 2}]
        elif self.n == 4:
            pub["finish"] = "death"
        elif self.n >= 5:
            pub.update(finish="act1_complete", encountered_elite=False)
            pub["window_events"] = [
                {"window": WINDOWS[2], "status": "alive", "timing": "post_boss_pre_recovery",
                 "act1_complete": True, "hp": 21, "gold": 50, "task": "completed_unused"}]
        return f

    def infer(self, history, previous):
        r = super().infer(history, previous)
        if self.n == 3:
            r.update(top_key="B", ordered_keys=["B", "A"])
        return r


class TrialHost(MemoryHost):
    def open(self, reset):
        s = TrialSession(self, swap=bool(self.opened))
        self.opened.append(s)
        return s


def trial_prefix():
    demo = TrialSession(TrialHost(), False)

    def snap(n, key=None):
        demo.n = n
        out = expected(n, key=key)
        out["digest"] = observation_digest(demo.frame())
        return out

    return {"reset": {"scenario": "synthetic"}, "steps": [snap(0, "B")], "fork": snap(2),
            "tail": [snap(2, "A")], "end": snap(3)}


def trial_plan():
    return {"pair_id": "p", "group_id": "g", "kind": "first_step", "left_key": "A",
            "right_key": "B"}


def test_fixture_trial_full_prefix_to_realized_windows_and_midrun_death():
    h = TrialHost()
    result = run_fixture_pair(trial_prefix(), h, trial_plan())
    assert result["source"] == "fixture" and result["real_starts"] == 0
    p = result["pair"]
    assert result["status"] == "pass" and all(s.closed for s in h.opened)
    assert p["left"]["executed"] == ["A", "B"] and p["right"]["executed"] == ["B"]
    assert h.opened[-2].calls[-1] == (3, "A", ("B", "A"))
    assert p["left"]["windows"][WINDOWS[1]]["status"] == "bypassed"
    assert p["right"]["windows"][WINDOWS[0]]["status"] == "death"
    summary = summarize([p])["strata"][0]["windows"][WINDOWS[2]]
    assert summary["right_minus_left_pass"] == -1 and summary["paired_boss_n"] == 1


def test_route_trial_only_route_mutates_stop_loss_respected():
    p = {**trial_plan(), "kind": "route", "right_key": "A",
         "right_policy": {"prefer": "quest_progress", "min_hp": 10, "max_hard_fights": 2}}
    result = run_fixture_pair(trial_prefix(), TrialHost(), p)["pair"]
    assert result["left"]["executed"] == ["A", "B"] and result["right"]["executed"] == ["A", "A"]
    p["right_policy"]["min_hp"] = 80
    result = run_fixture_pair(trial_prefix(), TrialHost(), p)["pair"]
    assert result["left"]["executed"] == result["right"]["executed"]
    p["right_key"] = "B"
    with pytest.raises(ValueError, match="first_choice_must_be_fixed"):
        run_fixture_pair(trial_prefix(), TrialHost(), p)


def test_step_limit_is_not_loss_and_upgrade_branch_requires_upgrade_screen():
    result = run_fixture_pair(trial_prefix(), TrialHost(), trial_plan(), max_steps=1)
    assert result["pair"]["left"]["finish"] == "truncated"
    summary = summarize([result["pair"]])["strata"][0]["windows"][WINDOWS[2]]
    assert summary["paired_boss_n"] == 0
    result = run_fixture_pair(trial_prefix(), TrialHost(), {**trial_plan(), "kind": "upgrade"})
    assert result["status"] == "fail"
    assert "not_on_upgrade_screen" in result["pair"]["left"]["reason"]


def test_trial_real_backend_does_not_open_without_separate_admission():
    h = TrialHost()
    h.source = "real_host"
    assert run_fixture_pair(trial_prefix(), h, trial_plan())["status"] == "blocked"
    assert not h.opened
