from __future__ import annotations

from copy import deepcopy

import pytest

from spire_rsi.explain.export import create_package, verify
from spire_rsi.explain.knowledge import manual_entries


def version():
    return {
        "game_build": "fixture-1", "advisor_version": "fixture-advisor",
        "codec": "fixture-codec", "resource_digest": "fixture-resources",
    }


def package(**overrides):
    data = {
        "artifact_id": "candidate", "entries": [manual_entries()[0]],
        "version": version(), "parent": "old", "expiry": "2030-01-01T00:00:00Z",
        "approval": {"status": "approved", "human_review": True},
        # Purely artificial gate records: not an actual evaluation or approval.
        "evaluation": {
            "source": "real_independent_eval", "frozen_candidate": True,
            "holdout_sealed_until_frozen": True, "independent_groups": 24,
            "severe_errors": 0, "quality_ci_lower": -0.2, "display_time_actual": True,
            "display_p50_seconds": 2.4, "display_p95_seconds": 5.0,
        },
        "rollback": {"previous_id": "old", "fallback": "no_knowledge"},
    }
    data.update(overrides)
    return create_package(**data)


def consumer():
    # Purely artificial shadow records, testing gate structure only.
    state = {
        "top_key": "S", "ordered_keys": ["S", "A", "B"], "allowed_keys": ["A", "B", "S"],
        "target": None, "followup_branch": "A", "selection_effect": None,
    }
    return {
        "as_of": "2026-12-26T00:00:00Z", "version": version(),
        "approval_verified": True, "load_status": "pass",
        "shadow_comparisons": [{
            "source": "real_consumer", "same_screen_version": True,
            "expected": state, "observed": deepcopy(state),
        }],
        "rollback_check": {
            "source": "real_consumer", "status": "pass", "previous_id": "old",
            "default_unchanged": True, "knowledge_disabled_on_failure": True,
        },
    }


def test_candidate_blocked_without_actual_consumer_evidence():
    p = create_package("candidate", [manual_entries()[0]], version())
    result = verify(p, None)
    assert result["research_status"] == "pass" and result["consumer_status"] == "blocked"
    assert not result["approved"]
    assert result["action"] == "disable_knowledge_keep_original"
    assert result["default_decision_authority"] == "SpireAdvisor"
    assert "same_version_shadow_missing" in result["reasons"]


def test_fixture_complete_gate_pass_never_real_deployment():
    p, c = package(), consumer()
    saved = deepcopy((p, c))
    result = verify(p, c)
    assert result["status"] == "pass"
    assert result["action"] == "admit_explanation_only"
    assert result["default_decision_authority"] == "SpireAdvisor"
    assert (p, c) == saved


def test_missing_corrupt_and_resealed_private_package():
    result = verify(None, None)
    assert result["reasons"] == ["missing_package"]
    p = package()
    p["entries"][0]["facts"] = "tampered text"
    assert "digest_mismatch" in verify(p, consumer())["reasons"]
    item = manual_entries()[0]
    item["facts"] = "api_key: fake-secret"
    assert "private_material" in verify(package(entries=[item]), consumer())["reasons"]
    item = manual_entries()[0]
    item["source_split"] = "test"
    assert "sealed_material" in verify(package(entries=[item]), consumer())["reasons"]
    item = manual_entries()[0]
    item["action_bias"] = {"A": 1}
    result = verify(package(entries=[item]), consumer())
    assert "entry_schema" in result["reasons"] and "decision_control_field" in result["reasons"]


@pytest.mark.parametrize(
    "change,reason",
    [
        ({"load_status": "timeout"}, "consumer_load_failed"),
        ({"version": {"game_build": "old"}}, "consumer_version_missing_or_mismatched"),
        ({"shadow_comparisons": []}, "same_version_shadow_missing"),
        ({"approval_verified": False}, "human_approval_unverified"),
        ({"rollback_check": {"status": "fail"}}, "rollback_failed"),
        ({"as_of": "2030-01-01T00:00:00Z"}, "expired"),
    ],
)
def test_consumer_blocks_and_fallback(change, reason):
    c = consumer()
    c.update(change)
    result = verify(package(), c)
    assert result["status"] != "pass" and not result["approved"]
    assert reason in result["reasons"]
    assert result["action"] == "disable_knowledge_keep_original"


def test_actual_shadow_mismatch_even_when_same_top():
    c = consumer()
    c["shadow_comparisons"][0]["observed"]["ordered_keys"] = ["S", "B", "A"]
    result = verify(package(), c)
    assert "shadow_mismatch" in result["reasons"]
    assert result["status"] == "fail"


@pytest.mark.parametrize(
    "evaluation,reason",
    [
        ({"display_time_actual": False}, "actual_display_time_missing"),
        ({"quality_ci_lower": -0.51}, "quality_noninferiority_failed"),
        ({"severe_errors": 1}, "severe_errors"),
        ({"independent_groups": 23}, "independent_evaluation_unverified"),
        ({"display_p50_seconds": 3.1}, "display_latency_failed"),
        ({"source": "fixture"}, "independent_evaluation_unverified"),
    ],
)
def test_proofs_required_for_admission(evaluation, reason):
    ev = package()["evaluation"]
    ev.update(evaluation)
    p = package(evaluation=ev)
    result = verify(p, consumer())
    assert not result["approved"]
    assert reason in result["reasons"]


def test_missing_branch_proof_and_old_evidence_version():
    item = manual_entries()[0]
    item["scope"] = "branch"
    assert "unverified_branch" in verify(package(entries=[item]), consumer())["reasons"]
    item = manual_entries()[0]
    item["version"] = {"game_build": "old"}
    assert "evidence_version_mismatch" in verify(package(entries=[item]), consumer())["reasons"]
