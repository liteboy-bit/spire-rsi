"""Versioned LLM action protocol and episode-log schemas (M1-02).

The LLM is asked for one strict JSON object.  Parsing deliberately rejects
extra fields, wrong versions, non-integer indices and out-of-range actions so
the episode runner can count them as invalid replies instead of guessing.
Legacy plain-text ``ACTION <index>`` replies remain available only when a
caller explicitly selects the legacy protocol for reproducing M0 artifacts.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

ACTION_SCHEMA_VERSION = "spire-action-v1"
DECISION_LOG_SCHEMA_VERSION = "spire-decision-log-v2"
EPISODE_LOG_SCHEMA_VERSION = "spire-episode-log-v1"

ACTION_JSON_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": ACTION_SCHEMA_VERSION,
    "title": "Spire RSI action",
    "type": "object",
    "additionalProperties": False,
    "required": ["schema_version", "action_index"],
    "properties": {
        "schema_version": {"const": ACTION_SCHEMA_VERSION},
        "action_index": {
            "type": "integer",
            "minimum": 0,
            "description": "Zero-based index from the current ACTIONS list.",
        },
    },
}

ACTION_FIELDS = frozenset(ACTION_JSON_SCHEMA["required"])
DECISION_LOG_REQUIRED = frozenset(
    {
        "schema_version",
        "action_protocol",
        "step",
        "step_id",
        "kind",
        "act",
        "act_floor",
        "total_floor",
        "action",
        "label",
        "public_observation",
        "legal_actions",
        "response",
        "invalid_attempts",
        "invalid_texts",
        "first_finish_reason",
        "fallback",
        "ledger",
        "render_seconds",
    }
)
DECISION_LEDGER_REQUIRED = frozenset(
    {
        "prompt_tokens",
        "completion_tokens",
        "reasoning_tokens",
        "total_tokens",
        "latency_seconds",
    }
)
EPISODE_LOG_REQUIRED = frozenset(
    {
        "schema_version",
        "schema",
        "action_protocol",
        "policy",
        "character",
        "character_id",
        "seed",
        "ascension",
        "max_decisions",
        "reset_flags",
        "host_dist",
        "game_dir",
        "decision_log",
        "host_log",
        "decisions",
        "first_action",
        "terminal",
        "completed",
        "truncated",
        "result",
        "result_name",
        "terminal_reason",
        "policy_decisions",
        "invalid_replies",
        "repair_requests",
        "fallbacks",
        "error",
        "model_seen",
        "furthest_floor",
        "final_floor",
        "usage",
        "timing",
    }
)


class ActionFormatError(ValueError):
    """A model reply did not match the versioned JSON action schema."""


def parse_json_action(text: str, action_count: int) -> int:
    """Parse one strict JSON action object; raise on any contract violation."""

    if action_count <= 0:
        raise ActionFormatError("no legal actions")
    try:
        payload = json.loads((text or "").strip())
    except json.JSONDecodeError as exc:
        raise ActionFormatError(f"invalid JSON: {exc.msg}") from exc
    if not isinstance(payload, dict):
        raise ActionFormatError("reply must be a JSON object")
    fields = set(payload)
    if fields != ACTION_FIELDS:
        missing = sorted(ACTION_FIELDS - fields)
        extra = sorted(fields - ACTION_FIELDS)
        raise ActionFormatError(
            f"action object fields mismatch (missing={missing}, extra={extra})"
        )
    if payload["schema_version"] != ACTION_SCHEMA_VERSION:
        raise ActionFormatError(
            f"schema_version must be {ACTION_SCHEMA_VERSION!r}"
        )
    index = payload["action_index"]
    if isinstance(index, bool) or not isinstance(index, int):
        raise ActionFormatError("action_index must be an integer")
    if not 0 <= index < action_count:
        raise ActionFormatError(
            f"action_index {index} outside legal range 0..{action_count - 1}"
        )
    return index


def validate_decision_record(record: Mapping[str, Any]) -> None:
    """Validate one JSONL decision row produced by the episode runner."""

    missing = sorted(DECISION_LOG_REQUIRED - set(record))
    if missing:
        raise ValueError(f"decision log missing fields: {missing}")
    if record["schema_version"] != DECISION_LOG_SCHEMA_VERSION:
        raise ValueError("decision log schema_version mismatch")
    if record["action_protocol"] not in {"json", "legacy_text"}:
        raise ValueError("unknown action_protocol")
    if not isinstance(record["step"], int) or record["step"] < 1:
        raise ValueError("decision step must be a positive integer")
    for field in ("act", "act_floor", "total_floor"):
        value = record[field]
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"decision {field} must be a non-negative integer")
    if not isinstance(record["action"], int) or record["action"] < 0:
        raise ValueError("decision action must be a non-negative integer")
    if not isinstance(record["invalid_texts"], list):
        raise ValueError("decision invalid_texts must be a list")
    public_observation = record["public_observation"]
    if not isinstance(public_observation, str) or not public_observation.strip():
        raise ValueError("decision public_observation must be a non-empty string")
    legal_actions = record["legal_actions"]
    if (
        not isinstance(legal_actions, list)
        or not legal_actions
        or any(not isinstance(item, str) for item in legal_actions)
    ):
        raise ValueError("decision legal_actions must be a non-empty list of strings")
    ledger = record["ledger"]
    if not isinstance(ledger, Mapping):
        raise ValueError("decision ledger must be an object")
    ledger_missing = sorted(DECISION_LEDGER_REQUIRED - set(ledger))
    if ledger_missing:
        raise ValueError(f"decision ledger missing fields: {ledger_missing}")


def validate_episode_summary(summary: Mapping[str, Any]) -> None:
    """Validate the terminal (including error/truncated) episode summary."""

    missing = sorted(EPISODE_LOG_REQUIRED - set(summary))
    if missing:
        raise ValueError(f"episode summary missing fields: {missing}")
    if summary["schema_version"] != EPISODE_LOG_SCHEMA_VERSION:
        raise ValueError("episode summary schema_version mismatch")
    if summary["action_protocol"] not in {"json", "legacy_text"}:
        raise ValueError("unknown action_protocol")
    for field in ("furthest_floor", "final_floor"):
        value = summary[field]
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"episode {field} must be a non-negative integer")
    if summary["furthest_floor"] < summary["final_floor"]:
        raise ValueError("furthest_floor must be >= final_floor")
    if not summary["terminal"] and summary["result"] is not None:
        raise ValueError("non-terminal summary must not carry a result")
    if summary["terminal"] and summary["result"] is None:
        raise ValueError("terminal summary must carry a result")
