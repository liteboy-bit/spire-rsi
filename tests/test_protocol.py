import json

import pytest

from spire_rsi.llm.spire_episode import JSON_REPAIR_PROMPT, REPAIR_PROMPT
from spire_rsi.llm.spire_obs import parse_action_response
from spire_rsi.protocol import (
    ACTION_SCHEMA_VERSION,
    DECISION_LOG_SCHEMA_VERSION,
    EPISODE_LOG_SCHEMA_VERSION,
    ActionFormatError,
    parse_json_action,
    validate_decision_record,
    validate_episode_summary,
)


def _action(index: int) -> str:
    return json.dumps(
        {"schema_version": ACTION_SCHEMA_VERSION, "action_index": index}
    )


def _decision() -> dict:
    return {
        "schema_version": DECISION_LOG_SCHEMA_VERSION,
        "action_protocol": "json",
        "step": 1,
        "step_id": 1,
        "kind": 2,
        "act": 1,
        "act_floor": 3,
        "total_floor": 3,
        "action": 0,
        "label": "END_TURN",
        "public_observation": "ACTIONS\n[0] END_TURN",
        "legal_actions": ["END_TURN"],
        "response": _action(0),
        "invalid_attempts": 0,
        "invalid_texts": [],
        "first_finish_reason": "stop",
        "fallback": False,
        "ledger": {
            "prompt_tokens": 10,
            "completion_tokens": 2,
            "reasoning_tokens": 0,
            "total_tokens": 12,
            "latency_seconds": 0.1,
        },
        "render_seconds": 0.01,
    }


def _summary() -> dict:
    return {
        "schema": "llm-episode-v1",
        "schema_version": EPISODE_LOG_SCHEMA_VERSION,
        "action_protocol": "json",
        "policy": {},
        "character": "IRONCLAD",
        "character_id": 1,
        "seed": 11,
        "ascension": 10,
        "max_decisions": 10,
        "reset_flags": 134216475,
        "host_dist": "host",
        "game_dir": "game",
        "decision_log": None,
        "host_log": "host.log",
        "decisions": 1,
        "first_action": 0,
        "terminal": True,
        "completed": True,
        "truncated": False,
        "result": 1,
        "result_name": "WIN",
        "terminal_reason": 0,
        "policy_decisions": 1,
        "invalid_replies": 0,
        "repair_requests": 0,
        "fallbacks": 0,
        "error": None,
        "model_seen": "test-model",
        "furthest_floor": 3,
        "final_floor": 3,
        "usage": {},
        "timing": {},
    }


def test_json_action_accepts_exact_schema_and_legal_index() -> None:
    assert parse_json_action(_action(0), 3) == 0
    assert parse_json_action("  " + _action(2) + "\n", 3) == 2


@pytest.mark.parametrize(
    "text",
    [
        "",
        "ACTION 0",
        "```json\n" + _action(0) + "\n```",
        '{"schema_version":"wrong","action_index":0}',
        '{"action_index":0}',
        '{"schema_version":"spire-action-v1","action_index":0,"reason":"x"}',
        '{"schema_version":"spire-action-v1","action_index":true}',
        '{"schema_version":"spire-action-v1","action_index":"0"}',
        '{"schema_version":"spire-action-v1","action_index":3}',
        '{"schema_version":"spire-action-v1","action_index":-1}',
        "[]",
    ],
)
def test_json_action_rejects_schema_and_legality_violations(text: str) -> None:
    with pytest.raises(ActionFormatError):
        parse_json_action(text, 3)


def test_legacy_text_parser_remains_available_for_old_runs() -> None:
    assert parse_action_response("ACTION 2", 3) == 2
    assert parse_action_response("ACTION 3", 3) is None


def test_decision_and_summary_schemas_validate_fixed_fields() -> None:
    decision = _decision()
    validate_decision_record(decision)
    summary = _summary()
    validate_episode_summary(summary)

    bad_decision = dict(decision)
    del bad_decision["schema_version"]
    with pytest.raises(ValueError, match="missing fields"):
        validate_decision_record(bad_decision)

    bad_decision = dict(decision)
    del bad_decision["public_observation"]
    with pytest.raises(ValueError, match="missing fields"):
        validate_decision_record(bad_decision)

    bad_decision = dict(decision)
    bad_decision["legal_actions"] = []
    with pytest.raises(ValueError, match="legal_actions"):
        validate_decision_record(bad_decision)

    bad_summary = dict(summary)
    bad_summary["terminal"] = False
    with pytest.raises(ValueError, match="non-terminal"):
        validate_episode_summary(bad_summary)

    bad_floor_summary = dict(summary)
    bad_floor_summary["furthest_floor"] = 2
    with pytest.raises(ValueError, match="furthest_floor"):
        validate_episode_summary(bad_floor_summary)

    bad_decision_floor = dict(decision)
    del bad_decision_floor["total_floor"]
    with pytest.raises(ValueError, match="missing fields"):
        validate_decision_record(bad_decision_floor)


def test_repair_prompts_format_without_breaking_json_example() -> None:
    rendered = JSON_REPAIR_PROMPT.format(last=7)
    assert (
        '{"schema_version":"spire-action-v1","action_index":<index>}'
        in rendered
    )
    assert "0 through 7" in rendered
    assert "ACTION <index>" in REPAIR_PROMPT.format(last=7)
