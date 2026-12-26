from __future__ import annotations

from copy import deepcopy

import pytest

from spire_rsi.explain.knowledge import grade_anomaly, manual_entries, retrieve


def case():
    return {
        "case_id": "c", "role": "IRONCLAD", "game_build": "v1",
        "scene": "reward", "group_id": "g",
        "deck": {"status": "partial"},
        "player": {"energy": 3},
        "actions": [
            {"action_key": "a", "source": "card:A", "label": "A", "legal": True},
            {"action_key": "b", "source": "card:B", "label": "B", "legal": True},
        ],
    }


def entry(identifier, **extra):
    base = {
        "schema": "ex.evidence/1", "evidence_id": identifier,
        "version": {"game_build": "v1"}, "role": "IRONCLAD",
        "scope": "mechanism", "status": "valid", "source_split": "development",
        "conditions": "condition", "facts": identifier, "exceptions": "except",
        "limitations": "limit", "next_step": "next", "stop_condition": "stop",
        "source_case_ids": ["other-" + identifier], "source_group_ids": ["other"],
    }
    base.update(extra)
    return base


def test_five_entries_four_cap_and_stable_order():
    pool = [entry(str(i)) for i in range(5)]
    # Injected fixture meter tests exact wrapping and item boundaries only.
    budget = {"count_tokens": lambda text: len(text.split()), "meter": "fixture"}
    saved = deepcopy(pool)
    result = retrieve(case(), pool, budget)
    assert len(result["entries"]) == 4
    assert sum(d["reason"] == "item_budget" for d in result["decisions"]) == 1
    assert result["text"] == retrieve(case(), list(reversed(pool)), budget)["text"]
    assert pool == saved
    assert result["token_count"] == len(result["text"].split())


def test_exact_800_and_801_whole_entry_dropped():
    short = entry("a", facts="")
    budget = {"count_tokens": len, "meter": "fixture-char-count"}
    original = retrieve(case(), [short], budget)
    overhead = original["token_count"]
    assert overhead < 800
    accepted = entry("a", facts="x" * (800 - overhead))
    rejected = entry("a", facts="x" * (801 - overhead))
    result = retrieve(case(), [accepted], budget)
    assert result["token_count"] == 800
    assert len(result["entries"]) == 1
    assert result["entries"][0]["exceptions"] == "except"
    result = retrieve(case(), [rejected], budget)
    assert result["token_count"] == 0
    assert result["entries"] == []
    assert result["decisions"][0]["reason"] == "token_budget"


def test_ex0_no_knowledge_even_with_pool():
    result = retrieve(case(), [entry("a")], {"arm": "EX0"})
    assert result["entries"] == [] and result["text"] == ""
    assert result["token_count"] == 0
    assert result["decisions"][0]["reason"] == "EX0"


@pytest.mark.parametrize(
    "extra,reason",
    [
        ({"version": {"game_build": "v0"}}, "version_unknown_or_mismatch"),
        ({"source_case_ids": ["c"]}, "same_origin_case"),
        ({"source_group_ids": ["g"]}, "same_origin_group"),
        ({"source_split": "test"}, "sealed_or_evaluation_material"),
        ({"source": "teacher_answer"}, "forbidden_source"),
        ({"facts": "api_key: fake-token"}, "restricted_material"),
        ({"expired": True}, "expired_or_unverifiable"),
        ({"expiry": "2025-01-01T00:00:00Z"}, "expired_or_unverifiable"),
        ({"holdout_gain": 0}, "no_holdout_gain"),
        ({"competitors": ["card:C"]}, "competitor_mismatch"),
        ({"requires_complete_deck": True}, "deck_unknown"),
        ({"resource_limits": {"player.hp": {"min": 20}}}, "资源条件未知"),
        ({"resource_limits": {"player.energy": {"min": 4}}}, "资源条件不适用"),
        ({"scope": "same_screen"}, "other_screen"),
    ],
)
def test_filter_exclusions(extra, reason):
    result = retrieve(case(), [entry("a", **extra)], {"as_of": "2026-01-01T00:00:00Z"})
    assert result["entries"] == []
    assert result["decisions"][0]["reason"] == reason


def test_w2_same_group_exclusion_and_degraded_mechanism():
    item = entry("e", source_case_ids=["variant"])
    result = retrieve(
        case(), {"entries": [item], "retrieval_exclusions": {"c": ["variant"]}}, 800,
    )
    assert result["decisions"][0]["reason"] == "same_origin_case"
    item = entry(
        "e", scope="cross_run", competitors=["card:A", "card:Z"],
        facts="unverified current ranking", delta=99, mechanism_summary="conditional mechanic",
        mechanism_exception="other target",
    )
    result = retrieve(case(), [item], 800)
    assert "conditional mechanic" in result["text"]
    assert "unverified current ranking" not in result["text"]
    assert "99" not in result["text"]
    assert result["entries"][0]["scope"] == "mechanism"


def test_conflicts_are_both_or_neither():
    pool = [
        entry("a", conflict_key="H", direction="up", facts="up", exceptions="condition A"),
        entry("b", conflict_key="H", direction="down", facts="down", exceptions="condition B"),
    ]
    budget = {"count_tokens": len, "max_tokens": 800, "meter": "fixture"}
    result = retrieve(case(), pool, budget)
    assert len(result["entries"]) == 2
    assert "condition A" in result["text"] and "condition B" in result["text"]
    budget["max_items"] = 1
    result = retrieve(case(), pool, budget)
    assert result["entries"] == []


def test_merge_same_condition_direction_keeps_all_caveats():
    pool = [
        entry("a", direction="up", facts="same", exceptions="one"),
        entry("b", direction="up", facts="same", exceptions="two"),
    ]
    result = retrieve(case(), pool, 800)
    assert len(result["entries"]) == 1
    assert "one" in result["text"] and "two" in result["text"]
    assert result["entries"][0]["evidence_ids"] == ["a", "b"]
    assert any(row["decision"] == "merged" for row in result["decisions"])


def test_anomaly_one_failure_not_blindspot():
    assert grade_anomaly({"one_failure": True}) == "suspected_anomaly"
    assert grade_anomaly({"same_start_reproducible_alternative": True}) == "verified_anomaly"
    assert grade_anomaly({
        "deterministic_rule_proof": True, "independent_holdout_replication": True,
        "versions_match": True, "guards_match": True, "human_review": True,
    }) == "known_teacher_blindspot"


@pytest.mark.parametrize(
    "names,phrases",
    [
        (["涅奥的苦痛", "寻龙尺", "橙型香盒"], ["回收", "相连路径", "升级按差值"]),
        (["黑暗之拥", "铁斩波", "武装"], ["启动费用", "消耗", "反"]),
        (["耸肩无视", "巨像", "燃烧契约"], ["稳定格挡", "敌人状态", "跳过"]),
    ],
)
def test_manual_knowledge_bounded_no_case_answer(names, phrases):
    c = {
        "case_id": "fixture", "role": "IRONCLAD", "game_build": "fixture-1",
        "actions": [{"label": name, "legal": True} for name in names],
    }
    result = retrieve(c, manual_entries(), {"arm": "EX2-manual"})
    assert 0 < result["token_count"] <= 800
    assert len(result["entries"]) == 1
    assert result["token_count"] == len(result["text"].encode("utf-8"))
    assert result["equal_budget_comparable"] is False
    for phrase in phrases:
        # T2's negative control is the concrete "等张替换" caveat.
        if phrase == "反":
            phrase = "等张替换"
        assert phrase in result["text"]
    assert "teacher_answer" not in result["text"]
    assert "top_key" not in result["text"]
