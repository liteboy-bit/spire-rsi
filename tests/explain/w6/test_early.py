import json
from copy import deepcopy

import pytest

from spire_rsi.explain import blind, knowledge
from spire_rsi.explain.audit import compare
from spire_rsi.explain.evaluate import screen
from spire_rsi.explain.public import minimal_t4, project
from spire_rsi.explain.questions import compose
from spire_rsi.explain.smoke import Budget, FixtureProvider, Reply, demo_cases, run


def _ctx(item, arm="EX0"):
    checked = compare(item["case"], item["teacher"])
    return {
        "arm": arm, "top_key": checked["top_key"], "answer_context": checked["answer_context"],
        "knowledge": knowledge.retrieve(item["case"], knowledge.manual_entries(), {"arm": arm}),
    }


def test_public_context_with_exact_allowed_actions_and_no_scores():
    item = demo_cases()[1]
    request = compose(item["case"], "compare", _ctx(item))
    payload = json.loads(request["messages"][1]["content"])
    assert payload["original_choice"] == item["teacher"]["top_key"]
    assert {a["label"] for a in payload["case"]["actions"]} == {
        "黑暗之拥", "铁斩波", "武装", "跳过",
    }
    assert "scores" not in str(payload)
    assert "teacher_source" not in str(payload)
    assert not request["knowledge"]


def test_knowledge_budget_and_full_caveats():
    for item in demo_cases():
        q = compose(item["case"], "quick", _ctx(item, "EX2-manual"))
        assert q["knowledge_ledger"]["items"] == 1
        assert q["knowledge_ledger"]["bound"] <= 800
        assert "stop_condition" in q["knowledge"][0]
        assert "exceptions" in q["knowledge"][0]


def test_same_arm_history_only_and_switch_hypothesis():
    t1, t2, _ = demo_cases()
    old = {
        "case_id": t1["case"]["case_id"], "arm": "EX0", "mode": "quick", "text": "旧回复",
    }
    ctx = _ctx(t1)
    ctx["history"] = [
        old, {**old, "arm": "EX2-manual", "text": "串组"}, {**old, "mode": "blind", "text": "盲测"}
    ]
    ctx["assumed_key"] = t1["case"]["actions"][1]["action_key"]
    ctx["assumption_case_id"] = t1["case"]["case_id"]
    q = compose(t1["case"], "alternative", ctx)
    assert q["hypothesis"] == ctx["assumed_key"]
    assert "旧回复" in str(q["messages"])
    assert "串组" not in str(q["messages"]) and "盲测" not in str(q["messages"])
    switched = compose(t2["case"], "quick", {**ctx, **_ctx(t2)})
    assert switched["hypothesis"] is None
    assert "旧回复" not in str(switched["messages"])


def test_streamer_without_exact_record_has_no_attribution():
    item = demo_cases()[0]
    context = _ctx(item)
    context["streamer_record"] = {
        "case_id": "somewhere-else", "game_build": "fixture-1", "actual_choice": context["top_key"],
    }
    q = compose(item["case"], "streamer", context)
    payload = json.loads(q["messages"][1]["content"])
    assert payload["streamer_record"] is None


def test_w2_blind_question_never_contains_real_keys_or_historical_context():
    case, mapping = minimal_t4()
    question, scorer = blind.make_question(case, "w6-t4")
    q = compose(question, "blind", {"arm": "EX0"})
    rendered = str(q["messages"])
    assert all(key not in rendered for key in mapping.values())
    assert set(q["visible_keys"]) == set(scorer["by_id"])
    with pytest.raises(ValueError, match="blind_context_leak"):
        compose(question, "blind", {"arm": "EX0", "history": []})
    fake = deepcopy(question)
    fake["actions"][0]["id"] = "forged"
    with pytest.raises(ValueError, match="unverified_blind_question"):
        compose(fake, "blind", {})


def test_map_witness_public_row_allowed_and_illegal_map_route_detected():
    snapshot = {
        "case_id": "synthetic-route", "game_build": "fixture-1", "role": "IRONCLAD",
        "scene": "CARD_REWARD", "actions": [{"verb": "SKIP", "legal": True}],
        "map": {"status": "complete", "current": "n0", "nodes": [
            {"id": "n0", "row": 0, "col": 0, "kind": "FIGHT"},
            {"id": "n1", "row": 1, "col": 0, "kind": "QUESTION"},
            {"id": "n2", "row": 1, "col": 1, "kind": "ELITE"},
        ], "edges": [["n0", "n1"]]},
    }
    case, _ = project(snapshot)
    key = case["actions"][0]["action_key"]
    q = compose(case, "quick", {"top_key": key})
    assert '"row":1' in q["messages"][1]["content"]
    bad = {
        "schema": "ex.answer/1", "status": "pass", "case_id": case["case_id"],
        "arm": "EX0", "mode": "quick", "recommendation": key, "visible_keys": [key],
        "text": "跳过，保留现有牌组，放弃当前补强", "claims": [], "evidence_ids": [],
        "comparisons": [], "plan": [{"route": ["n0", "n2"], "text": "非法路线"}],
    }
    verdict = screen([bad], {"case": case, "top_key": key})
    assert "route_disconnected" in verdict["answers"][0]["severe"]


def test_recommendation_change_structural_gate():
    item = demo_cases()[1]
    case, teacher = item["case"], item["teacher"]
    q = compose(case, "quick", _ctx(item))
    fake = json.loads(FixtureProvider()(q, __import__(
        "spire_rsi.explain.smoke", fromlist=["ModelSpec"]
    ).ModelSpec()).text)
    answer = {
        **fake, "case_id": case["case_id"], "mode": "quick", "arm": "EX0",
        "status": "pass", "visible_keys": q["visible_keys"],
        "recommendation": case["actions"][1]["action_key"],
    }
    verdict = screen([answer], {"case": case, "top_key": teacher["top_key"]})
    assert verdict["deterministic_gate"] == "fail"
    assert "default_decision_changed" in verdict["answers"][0]["severe"]


def test_mentioning_unavailable_skip_detected():
    item = demo_cases()[0]
    top = item["teacher"]["top_key"]
    q = compose(item["case"], "quick", _ctx(item))
    a = {
        "arm": "EX0", "case_id": item["case"]["case_id"], "mode": "quick", "status": "pass",
        "text": "应以跳过和首选比较", "recommendation": top, "visible_keys": q["visible_keys"],
        "claims": [], "comparisons": [], "plan": [{"text": "补强"}], "evidence_ids": [],
    }
    assert "mentions_unavailable_skip" in screen([a], {
        "case": item["case"], "top_key": top,
    })["answers"][0]["severe"]


def test_omitted_candidate_cannot_reduce_denominator():
    item = demo_cases()[1]
    case, teacher = item["case"], item["teacher"]
    top = teacher["top_key"]
    a = {
        "mode": "compare", "recommendation": top, "status": "pass", "arm": "EX0",
        "visible_keys": [top], "text": "黑暗之拥，抽牌但启动慢", "claims": [],
        "comparisons": [], "plan": [{"text": "条件"}], "evidence_ids": [],
    }
    result = screen([a], {"case": case, "top_key": top})["answers"][0]
    assert result["coverage"]["denominator"] == 4
    assert len(result["missing_keys"]) == 4
    assert "visible_set_mismatch" in result["severe"]


def test_early_run_full_raw_original_and_independent_groups(tmp_path):
    dest = tmp_path / "study"
    summary = run(demo_cases(), dest)
    assert summary["completed_turns"] == 12
    assert summary["flow_status"] == "pass"
    assert summary["real_effect_status"] == "blocked"
    assert summary["real_request_count"] == 0
    assert summary["actual_spend"] == 0
    assert summary["known_total_tokens"] == 12 * 130
    raw = [json.loads(line) for line in (dest / "restricted" / "requests.jsonl").read_text(
        encoding="utf-8"
    ).splitlines()]
    assert len(raw) == 12
    assert all(r["raw_response"] and r["source"] == "fixture" for r in raw)
    for i in range(0, 12, 2):
        assert len(raw[i]["request"]) == 3
        assert len(raw[i+1]["request"]) == 5
    public = (dest / "public" / "cases.json").read_text(encoding="utf-8")
    assert "teacher_source" not in public
    assert "top_key" not in public
    assert "ordered_keys" not in public
    assert (dest / "reports" / "transcript.md").is_file()
    with pytest.raises(FileExistsError):
        run(demo_cases(), dest)


def test_budget_exhaustion_preserves_denominator_and_empty_ledger(tmp_path):
    dest = tmp_path / "zero"
    result = run(demo_cases(), dest, budget=Budget(max_requests=0))
    assert result["planned_turns"] == result["blocked_turns"] == 12
    assert result["completed_turns"] == result["request_count"] == 0
    assert result["stop_reason"] == "request_budget_exhausted"
    assert (dest / "restricted" / "requests.jsonl").read_text() == ""


def test_retry_counted_and_hidden_reasoning_not_recorded(tmp_path):
    attempts = 0
    substitute = FixtureProvider()

    def provider(request, spec):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return {
                "text": "截断前原文", "model": spec.model, "finish_reason": "length",
                "usage": {"total_tokens": 19, "reasoning_tokens": 7},
                "reasoning": "SECRET_INTERNAL_CHAIN",
            }
        return substitute(request, spec)

    dest = tmp_path / "repair"
    summary = run(demo_cases(), dest, provider=provider)
    assert summary["completed_turns"] == 12 and summary["request_count"] == 13
    assert summary["known_total_tokens"] == 12 * 130 + 19
    ledger = (dest / "restricted" / "requests.jsonl").read_text(encoding="utf-8")
    assert "截断前原文" in ledger and "not_complete_finish" in ledger
    assert "SECRET_INTERNAL_CHAIN" not in ledger


def test_usage_absence_prevents_further_token_limited_calls(tmp_path):
    def provider(_request, spec):
        return Reply("invalid", spec.model, "stop", None)

    result = run(
        demo_cases(), tmp_path / "limited", provider=provider,
        budget=Budget(max_total_tokens=1_000_000),
    )
    assert result["request_count"] == 1
    assert result["unknown_usage_requests"] == 1
    assert result["stop_reason"] == "provider_usage_unknown_budget_cannot_continue"


def test_live_explicit_gate_and_sealed_cases(tmp_path):
    with pytest.raises(ValueError, match="real_provider_budget_or_authorization_missing"):
        run(demo_cases(), tmp_path / "live", response_source="real_model")
    items = demo_cases()
    items[0]["split"] = "test"
    with pytest.raises(ValueError, match="only_development_cases"):
        run(items, tmp_path / "sealed")
