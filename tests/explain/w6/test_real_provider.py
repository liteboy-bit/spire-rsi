"""Offline wire and gateway contract tests; no credentials, external requests or quality scores."""

import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from spire_rsi.config import LLMConfig
from spire_rsi.explain import real_study
from spire_rsi.explain.real_study import build_plan, digest, execute, materialize, save_plan
from spire_rsi.explain.smoke import demo_cases


def inputs(count=3):
    # Hand-authored contract shape, never historical observations or real study samples.
    original = demo_cases()[1]
    inputs_ = []
    for ix in range(count):
        case = deepcopy(original["case"])
        case["case_id"] = f"test-local-{ix}"
        teacher = dict(
            original["teacher"],
            case_id=case["case_id"],
            layer="advisor",
            source="historical_decision_v2",
            top_confirmed=True,
        )
        ref = {
            "applicability": "conditional",
            "catalog_build": "test-build",
            "reason": "historical_game_build_unverified",
            "entries": [
                {
                    "canonical_id": "card:STOKE",
                    "level": 0,
                    "rule": "Test mechanics",
                    "status": "reference_text",
                }
            ],
        }
        kb = {
            "comparison_status": "ready_public_conditions",
            "entries": [
                {
                    "scope": "mechanism",
                    "evidence_id": "test-rule",
                    "conditions": "Only if available",
                    "facts": "A cost must be paid",
                    "exceptions": "Unless reduced",
                    "next_step": "Check",
                    "stop_condition": "Stop if unavailable",
                }
            ],
        }
        inputs_.append(
            {
                "case": case,
                "teacher": teacher,
                "group_id": f"group-test-{ix}",
                "reference": ref,
                "knowledge": kb,
                "split": "dev",
            }
        )
    return inputs_


def plan(retries=0):
    return build_plan(
        inputs(),
        model="spy-model",
        endpoint="https://example.invalid/v1",
        reasoning_effort="high",
        expected_model="spy-model-build-1",
        max_output_tokens=400,
        timeout_seconds=3,
        retries=retries,
    )


def cfg(**overrides):
    data = {
        "model": "spy-model",
        "reasoning_effort": "high",
        "max_tokens": 400,
        "temperature": 0.0,
        "timeout_seconds": 3,
        "base_url": "https://example.invalid/v1",
    }
    return LLMConfig(**(data | overrides))


def authorization(p, out):
    return {
        "plan_digest": p["plan_digest"],
        "approved": True,
        "authorize_public_transfer": True,
        "prices_verified": True,
        "input_bound_verified": True,
        "endpoint": "https://example.invalid/v1/chat/completions",
        "output_dir": str(out),
        "expected_response_model": p["provider"]["expected_response_model"],
        "expires_at": (datetime.now(UTC) + timedelta(minutes=30)).isoformat(),
        "input_per_million": 1,
        "output_per_million": 2,
        "currency": "test-unit",
        "max_requests": p["budget"]["max_requests"],
        "max_cost": 1000,
        "max_total_tokens": p["budget"]["total_token_envelope"],
    }


def responder(
    calls, *, model="spy-model-build-1", finish="stop", usage=True, code=200, corrupt=False
):
    def handler(request):
        payload = json.loads(request.content)
        calls.append(payload)
        facts = json.loads(payload["messages"][1]["content"])
        answer = {
            "text": "Test visible content",
            "recommendation": facts["original_choice"],
            "claims": [],
            "comparisons": [
                {
                    "action_key": a["action_key"],
                    "benefit": "benefit",
                    "cost": "cost",
                    "conditions": "condition",
                    "stability": "stability",
                    "risk": "risk",
                }
                for a in facts["case"]["actions"]
            ],
            "evidence_ids": [],
            "plan": [],
        }
        raw = {
            "choices": [
                {
                    "message": {
                        "content": "{}" if corrupt else json.dumps(answer),
                        "reasoning_content": "NO_PRIVATE_REASONING_IN_LEDGER",
                    },
                    "finish_reason": finish,
                }
            ]
        }
        if model is not None:
            raw["model"] = model
        if usage:
            raw["usage"] = {
                "prompt_tokens": 150,
                "completion_tokens": 50,
                "total_tokens": 200,
                "completion_tokens_details": {"reasoning_tokens": 20},
            }
        return httpx.Response(code, json=raw)

    return httpx.MockTransport(handler)


def test_example_ids_without_display_language():
    cases = demo_cases()
    a = cases[0]["case"]["actions"][0]
    assert a["source"] == "relic:NEOWS_TORMENT" and a["verb"] == "CHOOSE_OPTION"
    assert cases[1]["case"]["deck"]["cards"][0]["canonical_id"] == "card:STOKE"
    for item in cases:
        for action in item["case"]["actions"]:
            action.pop("label", None)
    assert a["source"] == "relic:NEOWS_TORMENT"


def test_preflight_complete_bodies_and_bounded_dynamic_placeholder(tmp_path):
    p = plan(retries=1)
    assert len(p["requests"]) == 12 and p["budget"]["max_requests"] == 24
    assert p["budget"]["max_output_cap"] == 24 * 400 and p["budget"]["cost_envelope"] is None
    assert p["real_requests"] == 0 and p["real_answers"] == 0
    assert len(p["arm_diffs"]) == 6 and all(d["audit"]["status"] == "pass" for d in p["arm_diffs"])
    assert p["requests"][0]["status"] == "ready_not_sent"
    row = p["requests"][1]
    assert row["body"]["messages"][-2]["content"] == real_study.SLOT
    assert row["status"] == "template_pending_real_quick"
    assert all("ak_" not in json.dumps(r["body"]) for r in p["requests"])
    with pytest.raises(ValueError, match="same_arm"):
        materialize(row, {"request_id": "other-arm", "text": "wrong history"})
    with pytest.raises(ValueError, match="history_exceeds"):
        materialize(row, {"request_id": row["depends_on"], "text": "x" * (row["history_wire_cap"])})
    correct = materialize(row, {"request_id": row["depends_on"], "text": "visible"})
    assert correct["messages"][-2]["content"] == "visible"
    assert row["body"]["messages"][-2]["content"] == real_study.SLOT
    saved = save_plan(p, tmp_path / "plan")
    assert saved["plan_digest"] == p["plan_digest"]
    assert (tmp_path / "plan/restricted/requests-before-send.jsonl").is_file()
    with pytest.raises(FileExistsError):
        save_plan(p, tmp_path / "plan")


@pytest.mark.parametrize("bad", ["duplicate", "unknown_top", "wrong_source", "fake_build"])
def test_reject_unusable_trial_design(bad):
    ins = inputs()
    if bad == "duplicate":
        ins[1]["group_id"] = ins[0]["group_id"]
    elif bad == "unknown_top":
        ins[0]["teacher"]["top_confirmed"] = False
    elif bad == "wrong_source":
        ins[0]["teacher"]["source"] = "scripted_fixture"
    else:
        ins[0]["case"]["game_build"] = None
        ins[0]["reference"]["applicability"] = "matched"
    with pytest.raises(ValueError):
        build_plan(ins, model="test")


def test_exact_wire_matches_frozen_request_and_ledger(tmp_path):
    p = plan()
    out = tmp_path / "once"
    approval = authorization(p, out)
    calls = []
    result = execute(p, approval, cfg(), out, transport=responder(calls))
    assert result["status"] == "complete" and result["attempts"] == result["completed_turns"] == 12
    assert result["real_requests"] == result["real_answers"] == 0
    assert result["known_tokens"] == 2400 and result["total_cost_known"]
    ledger_text = (out / "restricted/attempts.jsonl").read_text(encoding="utf8")
    assert "NO_PRIVATE_REASONING_IN_LEDGER" not in ledger_text and "mock-only" not in ledger_text
    log = [json.loads(line) for line in ledger_text.splitlines()]
    for row, wire, expected in zip(log, calls, p["requests"], strict=True):
        assert row["body"] == wire and row["wire_digest"] == digest(wire)
        if expected["mode"] == "quick":
            assert wire == expected["body"]
        else:
            assert wire["messages"][-2]["content"] == "Test visible content"
    with pytest.raises(FileExistsError):
        execute(p, approval, cfg(), out, transport=responder(calls))
    assert len(calls) == 12


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"approved": False}, "approval_required"),
        ({"authorize_public_transfer": False}, "approval"),
        ({"prices_verified": False}, "approval"),
        ({"input_bound_verified": False}, "approval"),
        ({"plan_digest": "other"}, "plan_mismatch"),
        ({"max_requests": 1}, "below_plan"),
        ({"max_cost": 0.000001}, "below_plan"),
        ({"max_total_tokens": 2}, "below_plan"),
        ({"input_per_million": None}, "invalid_amount"),
        ({"endpoint": "https://another.invalid"}, "gateway_or_model"),
        ({"expires_at": "2000-01-01T00:00:00+00:00"}, "expired"),
    ],
)
def test_approval_gate_is_before_any_transport_or_credential_lookup(tmp_path, change, reason):
    p, calls = plan(), []
    out = tmp_path / "denied"
    with pytest.raises(ValueError, match=reason):
        execute(p, authorization(p, out) | change, cfg(), out, transport=responder(calls))
    assert not calls and not out.exists()


@pytest.mark.parametrize(
    "change",
    [
        {"temperature": 0.5},
        {"model": "model2"},
        {"reasoning_effort": "low"},
        {"max_tokens": 500},
        {"timeout_seconds": 5},
    ],
)
def test_frozen_config_is_enforced(tmp_path, change):
    p, calls = plan(), []
    out = tmp_path / "denied"
    with pytest.raises(ValueError, match="gateway_or_model"):
        execute(p, authorization(p, out), cfg(**change), out, transport=responder(calls))
    assert not calls


@pytest.mark.parametrize(
    ("kwargs", "reason", "n", "known"),
    [
        ({"model": "other"}, "model_version_mismatch", 1, True),
        ({"model": None}, "model_version_mismatch", 1, True),
        ({"usage": False}, "usage_unknown_stop", 1, False),
        ({"finish": "length"}, "truncated_or_unfinished", 2, True),
        ({"corrupt": True}, "invalid_visible_reply", 2, True),
        ({"code": 429}, "gateway_quota_or_throttle_usage_unknown", 1, False),
    ],
)
def test_failures_billed_or_unknown_are_never_silent(tmp_path, kwargs, reason, n, known):
    p, calls = plan(retries=1), []
    out = tmp_path / "invalid"
    result = execute(p, authorization(p, out), cfg(), out, transport=responder(calls, **kwargs))
    assert result["stop_reason"] == reason and result["attempts"] == n
    assert result["completed_turns"] == 0 and result["total_cost_known"] is known
    assert len((out / "restricted/attempts.jsonl").read_text(encoding="utf8").splitlines()) == n


def test_knowledge_diff_gate_fails_closed_even_when_digest_approved(tmp_path):
    p, calls = plan(), []
    p["arm_diffs"][0]["audit"]["status"] = "fail"
    p["plan_digest"] = digest({k: v for k, v in p.items() if k != "plan_digest"})
    out = tmp_path / "denied"
    with pytest.raises(ValueError, match="arm_wire_difference"):
        execute(p, authorization(p, out), cfg(), out, transport=responder(calls))
    assert not calls


def test_approval_cannot_retarget_frozen_plan_to_a_different_gateway(tmp_path):
    p, calls = plan(), []
    out = tmp_path / "retargeted"
    other = "https://another.invalid/v1"
    approval = authorization(p, out) | {"endpoint": other + "/chat/completions"}
    with pytest.raises(ValueError, match="gateway_or_model_mismatch"):
        execute(p, approval, cfg(base_url=other), out, transport=responder(calls))
    assert not calls


def test_preflight_cannot_embed_credentials_in_gateway_destination():
    with pytest.raises(ValueError, match="explicit_https_gateway_required"):
        build_plan(inputs(), model="test", endpoint="https://user:test@example.invalid/v1")
