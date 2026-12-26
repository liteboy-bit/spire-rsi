"""Self-authored examples. Never read independent trials, models, services or game data."""
import copy
import json

import pytest

from spire_rsi.explain import blind, metrics, splits, statistics


def case():
    return {"schema": "ex.case/1", "case_id": "case-private", "scene": "reward",
            "player": {"hp": 12}, "facts": [],
            "actions": [{"action_key": key, "verb": "pick", "label": label, "legal": True,
                         "row": idx} for idx, (key, label) in enumerate(
                             (("pick-a", "A"), ("pick-b", "B"), ("skip", "跳过")))]}


def setup_case(scores=None, top="skip", **extra):
    q, m = blind.make_question(case(), "first")
    short = {key: i for i, key in m["by_id"].items()}
    t = {"case_id": "case-private", "allowed_keys": ["pick-a", "skip", "pick-b"],
         "top_key": top, "scores": scores, **extra}
    return q, m, short, t


def ranked(order=("pick-a", "skip", "pick-b"), ties=(), **extras):
    q, m, ids, t = setup_case(**extras)
    p = blind.seal_prediction(q, {"ordered_prediction": [ids[k] for k in order],
                                  "tie_keys": [ids[k] for k in ties], "abstain": not order})
    return metrics.score(p, t, m)


def test_legality_and_group_ties_hand_calc():
    result = ranked(scores={"skip": 2, "pick-a": 1.8, "pick-b": 0}, ties=["skip", "pick-a"])
    assert result["strict_hit"] == 0 and result["tie_hit"] == 1
    assert result["regret"] == pytest.approx(.2)
    assert result["tie_f1"] == result["top2"] == 1
    assert result["pair_correct"] == result["pair_total"] == 2


@pytest.mark.parametrize(("m", "bucket"), [(0, "near_tie"), (.299, "near_tie"),
                                           (.3, "medium"), (.999, "medium"), (1., "strong")])
def test_exact_bucket(m, bucket):
    r = ranked(scores={"skip": m, "pick-a": 0, "pick-b": -10})
    assert (r["margin"], r["stratum"]) == (m, bucket)
    assert r["tie_hit"] == int(m < .3)


def test_t4_regret_is_not_preference_or_win_probability():
    r = ranked(scores={"skip": 0, "pick-a": -1.2, "pick-b": -2.7})
    assert (r["margin"], r["regret"], r["strict_hit"]) == (1.2, 1.2, 0)
    r2 = ranked(scores={"skip": 0, "pick-a": -.2, "pick-b": -2.7})
    assert r2["margin"] == .2
    d = metrics.direction_record({"skip": 0, "a": -1.2}, {"skip": 0, "a": -.2}, ["a", "skip"],
                                 {"independent": True, "fingerprint": "p", "error_band": 0}, "p")
    assert d["delta_gap"] == 1.0 and d["direction"] == "up"


def test_partial_order_counts_omissions():
    r = ranked(("pick-a", "pick-b"), scores={"skip": 0, "pick-a": -1.2, "pick-b": -2.7})
    assert (r["top2"], r["pair_correct"], r["pair_compared"], r["pair_total"]) == (0, 1, 1, 3)
    a = metrics.aggregate([r])
    assert a["pair_coverage"] == a["pair_agreement"] == pytest.approx(1/3)


def test_three_way_tie():
    r = ranked(ties=["skip", "pick-a"], scores={"skip": 1, "pick-a": .9, "pick-b": .71})
    assert len(r["true_ties"]) == 3 and r["tie_f1"] == pytest.approx(.8)
    assert r["pair_total"] == 0


@pytest.mark.parametrize(("kwargs", "expected"), [
    ({}, "missing_scores"), ({"forced_key": "skip"}, "forced"),
    ({"guard_rewritten": True}, "guard_rewrite"),
    ({"scores": {"skip": 0, "pick-b": 1, "pick-a": 2}}, "top_argmax_conflict"),
    ({"scores": {"skip": 0, "pick-b": 1, "pick-a": 2}, "same_scale": False},
     "incomparable_scale"),
    ({"top_confirmed": False}, "unconfirmed_top"),
])
def test_no_fabricated_logit_metrics(kwargs, expected):
    r = ranked(**kwargs)
    assert r["stratum"] == expected and r["regret"] is None


def test_single_legal_forced_banned():
    q, m, ids, t = setup_case()
    t["banned"] = {"pick-a": "blocked", "pick-b": "blocked"}
    t["allowed_keys"] = ["skip"]
    p = blind.seal_prediction(q, {"ordered_prediction": [ids["pick-a"]]})
    r = metrics.score(p, t, m)
    assert r["stratum"] == "single_legal" and r["strict_hit"] is None
    assert r["prediction_valid"] is False and r["regret"] is None
    t["top_key"] = "pick-b"
    with pytest.raises(ValueError, match="invalid_teacher_top"):
        metrics.score(p, t, m)


@pytest.mark.parametrize("pred", [{"abstain": True}, {"ordered_prediction": ["invented"]},
                                  {"abstain": "True"}, {"ordered_prediction": "not-a-list"}])
def test_bad_responses_and_abstain_do_not_improve_accuracy_or_regret(pred):
    q, m, _, t = setup_case({"skip": 2, "pick-b": 0, "pick-a": 1})
    r = metrics.score(blind.seal_prediction(q, pred), t, m, {"skip_keys": ["skip"]})
    a = metrics.aggregate([r])
    assert a["strict_acc1"] == a["skip_recall"] == {"n": 1, "value": 0}
    assert a["regret_coverage"] == 0 and a["regret"]["mean"] is None
    assert a["top2"] == {"n": 1, "value": 0}


def test_common_regret_exposes_coverage_gaming():
    a = [{"case_id": "x", "regret": 2}, {"case_id": "y", "regret": 99}]
    b = [{"case_id": "x", "regret": 1}, {"case_id": "y", "regret": None}]
    comp = metrics.common_regret(a, b)
    assert comp["common_n"] == 1 and comp["union_n"] == 2
    assert comp["candidate_missing_parent_eligible"] == ["y"]
    assert comp["parent"]["mean"] == 2 and comp["candidate"]["mean"] == 1


def test_visible_question_and_stable_permutation():
    c = case()
    q, m = blind.make_question(c, "test")
    assert blind.make_question({**c, "actions": c["actions"][::-1]}, "test") == (q, m)
    assert blind.make_question(c, "different")[0]["question_id"] != q["question_id"]
    assert set(m["by_id"]) == {a["id"] for a in q["actions"]}
    text = json.dumps(q)
    for x in ("pick-a", "action_key", "row", "case-private", "test", "scores", "by_id"):
        assert x not in text


@pytest.mark.parametrize("update", [
    {"title": "best choice: A"}, {"filename": "top_a.json"}, {"cache": "private"},
    {"map": {"status": "partial", "note": {"teacher": {"best": 3}}}},
    {"facts": [{"text": "原版首选：A"}]}, {"facts": [{"answer": "A"}]},
    {"deck": {"cards": [{"label": "D:\\private\\answers.json"}]}},
    {"facts": [{"unreviewed": {"covert": 1}}]}, {"examples": [{"text": "logit 3.0"}]},
])
def test_nested_text_filenames_and_metadata_rejected(update):
    with pytest.raises(ValueError):
        blind.make_question({**case(), **update}, "n")


def test_duplicate_and_nonfinite():
    c = case()
    c["actions"].append(c["actions"][0])
    with pytest.raises(ValueError, match="ambiguous"):
        blind.make_question(c, "n")
    with pytest.raises(ValueError, match="non_finite"):
        blind.make_question({**case(), "player": {"hp": float("nan")}}, "n")


def test_seal_once_and_do_not_open_teacher_before_verification(tmp_path):
    q, m, ids, t = setup_case()
    path = tmp_path / "receipt.json"
    p = blind.seal_prediction(q, {"ordered_prediction": [ids["skip"]]}, path)
    with pytest.raises(FileExistsError):
        blind.seal_prediction(q, {"ordered_prediction": [ids["pick-b"]]}, path)
    loaded = []

    def loader(cid):
        loaded.append(cid)
        return t

    with pytest.raises(ValueError):
        blind.reveal(path, "wrong-receipt", m, loader)
    assert not loaded
    assert blind.reveal(path, p["prediction_digest"], m, loader)["strict_hit"] == 1
    p["abstain"] = True
    with pytest.raises(ValueError, match="changed"):
        metrics.score(p, t, m)
    m2 = copy.deepcopy(m)
    m2["by_id"][ids["skip"]] = "pick-b"
    with pytest.raises(ValueError, match="mapping_changed"):
        blind.reveal(path, p["prediction_digest"], m2, loader)
    assert loaded == ["case-private"]


def test_direction_gate_and_missing_class():
    for calib in [{"independent": False, "fingerprint": "x"}, {"independent": True,
                   "fingerprint": "other"}]:
        with pytest.raises(ValueError):
            metrics.direction_record({}, {}, ["a", "b"], calib, "x")
    result = metrics.direction_scores([{"actual": "up", "predicted": "up",
                                        "actual_flip": False, "predicted_flip": True}])
    assert result["macro_f1"] is None and set(result["missing_classes"]) == {"same", "down"}
    assert result["unflipped_false_positive"]["value"] == 1


def groups():
    return [
        {"case_id": "a", "seed_group": "alpha", "role": "iron", "kind": "independent"},
        {"case_id": "b", "seed_group": "alpha", "role": "silent", "template_group": "beta",
         "kind": "independent"},
        {"case_id": "c", "run_group": "new-name", "template_group": "beta", "kind": "fixture"},
        {"case_id": "d", "run_group": "delta", "kind": "independent"},
        {"case_id": "g", "run_group": "judge", "kind": "gold"},
    ]


def test_transitive_grouping_before_split_and_no_padding():
    ids = groups()
    m = splits.partition(ids, {"targets": {"dev": 1, "validation": 0, "test": 1}})
    assert m == splits.partition(ids[::-1], {"targets": {"dev": 1, "validation": 0, "test": 1}})
    assert m["case_to_split"] == {"a": "dev", "b": "dev", "c": "dev", "d": "test", "g": "gold"}
    assert set(m["retrieval_exclusions"]["b"]) == {"a", "b", "c"}
    assert m["group_counts"]["dev"] == 1
    assert sum(splits.partition(ids)["deficits"].values()) == 94


def test_near_duplicate_features_and_prototypes():
    rows = [{"case_id": i, "run_group": i, "kind": "independent",
             "public_features": ["a", "b", "c", "d"] + ([i] if i == "new" else [])}
            for i in ["T1", "new"]]
    m = splits.partition(rows, {"near_threshold": .8})
    assert m["case_to_group"]["T1"] == m["case_to_group"]["new"]
    assert set(m["case_to_split"].values()) == {"dev"}


@pytest.mark.parametrize("extra", [{"seed": 11}, {"main_sealed": True}, {"arm": "C"}])
def test_sealed_registry_refused(extra):
    with pytest.raises(ValueError):
        splits.partition([{**groups()[0], **extra}])


def test_retrieval_rejects_same_group_wrong_split_or_wrong_arm():
    m = splits.partition(groups(), {"targets": {"dev": 1, "validation": 0, "test": 1}})
    sample = {"arm": "EX", "view": "blind", "source_cases": ["a"], "text": "card costs one"}
    assert blind.check_materials([sample], "d", m)
    for bad in [{**sample, "view": "answer"}, {**sample, "arm": "B"},
                {**sample, "cache": "c"}, {**sample, "source_cases": ["g"]},
                {**sample, "text": "teacher order: A > B"}]:
        with pytest.raises(ValueError):
            blind.check_materials([bad], "d", m)
    with pytest.raises(ValueError):
        blind.check_materials([sample], "b", m)
    with pytest.raises(ValueError):
        blind.check_materials([sample], "d", m, "EX0")


def test_w1_public_projections_match_short_ids():
    from spire_rsi.explain.public import minimal_t4, project

    c, row_map = minimal_t4()
    q, m = blind.make_question(c, "t4")
    assert sorted(row_map.values()) == sorted(m["by_id"].values())
    ids = {k: i for i, k in m["by_id"].items()}
    p = blind.seal_prediction(q, {"ordered_prediction": [ids[row_map[0]]]})
    t = {"case_id": c["case_id"], "allowed_keys": list(row_map.values()), "top_key": row_map[2],
         "scores": {row_map[0]: -1.2, row_map[1]: -2.7, row_map[2]: 0}}
    assert metrics.score(p, t, m)["regret"] == 1.2
    s = {"case_id": "z", "scene": "CARD_SELECT", "actions": [{"verb": "SKIP", "legal": True}],
         "deck": {"total": 1, "cards": [{"canonical_id": "card:A", "quantity": 1}]},
         "map": {"current": "n0", "nodes": [{"id": "n0", "row": 0, "col": 0, "kind": "REST"},
                                            {"id": "n1", "row": 1, "col": 0, "kind": "ELITE"}],
                 "edges": [["n0", "n1"]]},
         "selection": {"hand_space": 1, "selected": 0, "permanence": "temporary"}}
    q2, _ = blind.make_question(project(s)[0], "w1")
    assert q2["deck"]["observed_total"] == 1
    assert q2["map"]["visible_path_bounds"]["elites"] == [1, 1]


def test_paired_stats_count_groups_not_paraphrases_and_failures():
    rows = [{"group_id": "g1", "pair_id": f"q{i}", "parent": 2., "candidate": 4.}
            for i in range(10)]
    rows += [{"group_id": "g2", "pair_id": "q0", "parent": 4., "candidate": 2.},
             {"group_id": "g3", "pair_id": "q_missing", "parent": 4., "candidate": None}]
    s = statistics.paired(rows, repetitions=100)
    assert s["eligible_groups"] == 2 and s["pairs_complete"] == 11
    assert s["total_groups"] == 3 and s["primary_paired_difference"] == 0
    assert len(s["failures"]) == 1 and s["paired_95ci"] == [-2, 2]
    assert s == statistics.paired(rows[::-1], repetitions=100)
    assert statistics.paired(rows[:1], repetitions=100)["paired_95ci"] is None


def test_freeze_before_independent_test_and_retests():
    manifest = splits.partition(groups(), {"targets": {"dev": 1, "validation": 0, "test": 1}})
    cand = {"artifact_id": "trial", "parent": "p", "single_change": "one rule"}
    reg = {"primary_metric": "paired_rubric", "sample_size_basis": "design pilot", "min_groups": 24,
           "noninferiority_margin": -.5, "exclusion_rules": [], "multiplicity": "single candidate",
           "seed": 1, "repetitions": 100, "model_version": "m", "game_build": "v", "role": "iron",
           "test_split_digest": manifest["split_digest"]}
    f = statistics.freeze(cand, reg)
    pin = f["registration_digest"]
    row = {"case_id": "d", "group_id": manifest["case_to_group"]["d"], "pair_id": "p1",
           "parent": 0, "candidate": 10, "source": "fixture"}
    sim = statistics.independent(f, cand, [row], manifest, receipt=pin)
    assert sim["decision"] == "simulation_only" and not sim["release_authorized"]
    with pytest.raises(ValueError, match="simulation_is_not_independent"):
        statistics.independent(f, cand, [row], manifest, receipt=pin, mode="independent")
    score = statistics.independent(f, cand, [{**row, "source": "independent"}], manifest,
                                   receipt=pin, mode="independent")
    assert score["decision"] == "insufficient_evidence"
    with pytest.raises(ValueError, match="candidate_changed"):
        statistics.independent(f, {**cand, "parent": "p2"}, [row], manifest, receipt=pin)
    with pytest.raises(ValueError, match="not_registered"):
        statistics.independent(f, cand, [{**row, "case_id": "a"}], manifest, receipt=pin)
    kwargs = {"game_build": "v", "role": "iron", "model_version": "m", "previous": {"g": 1},
              "current": {"g": 2}}
    assert statistics.retest_status(f, round_index=1, **kwargs)["state"] == "not_run"
    for n in (2, 5):
        assert statistics.retest_status(f, round_index=n, **kwargs)["kind"] == "retention_only"
    changed = statistics.retest_status(f, round_index=2, **{**kwargs, "role": "other"})
    assert changed["state"] == "blocked"
