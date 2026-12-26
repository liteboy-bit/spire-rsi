import json
from types import SimpleNamespace

from spire_rsi.llm.client import LLMUsage
from spire_rsi.llm.notes import (
    NotesState,
    build_episode_digest,
    compose_system_prompt,
    notes_metadata,
    notes_sha256,
    reflect_notes,
)


class _FakeClient:
    def __init__(self, replies, finish_reason="stop"):
        self.replies = list(replies)
        self.calls = []
        self.call_kwargs = []
        self.finish_reason = finish_reason

    def chat(self, messages, **kwargs):
        self.calls.append(messages)
        self.call_kwargs.append(kwargs)
        text = self.replies.pop(0)
        return SimpleNamespace(
            text=text,
            model="fake-model",
            usage=LLMUsage(prompt_tokens=10, completion_tokens=5, total_tokens=15),
            reasoning="",
            finish_reason=self.finish_reason,
            latency_seconds=0.01,
        )


def _digest_log(tmp_path):
    log = tmp_path / "seed-1.jsonl"
    rows = [
        {
            "step": 1,
            "kind": 6,
            "act": 1,
            "total_floor": 1,
            "action": 2,
            "label": "CHOOSE_OPTION",
        },
        {
            "step": 2,
            "kind": 2,
            "act": 1,
            "total_floor": 2,
            "action": 0,
            "label": "PLAY_CARD Strike",
        },
    ]
    log.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
    return log


def test_notes_prompt_and_metadata_keep_the_action_contract() -> None:
    base = "BASE ACTION CONTRACT"
    assert compose_system_prompt(base, None) == base
    assert compose_system_prompt(base, "  ") == base
    combined = compose_system_prompt(base, "- Prefer block.")
    assert combined.startswith(base)
    assert "PRIOR EXPERIENCE NOTES" in combined
    assert combined.endswith("- Prefer block.")
    assert notes_metadata("notes")["chars"] == 5
    assert notes_metadata("notes")["sha256"] == notes_sha256("notes")


def test_episode_digest_contains_floor_and_sampled_labels(tmp_path) -> None:
    log = _digest_log(tmp_path)
    digest = build_episode_digest(
        {
            "result_name": "LOSS",
            "character": "IRONCLAD",
            "seed": 1,
            "ascension": 10,
            "decisions": 2,
            "furthest_floor": 2,
            "final_floor": 2,
            "invalid_replies": 1,
            "fallbacks": 0,
            "terminal_reason": 2,
        },
        log,
    )
    assert "Result: LOSS" in digest
    assert "Furthest cumulative floor: 2" in digest
    assert "PLAY_CARD Strike" in digest


def test_reflect_notes_appends_and_compresses_within_budget() -> None:
    client = _FakeClient(["- Prefer block.", "short note"])
    state = NotesState(text="existing", max_chars=20)
    update = reflect_notes(
        client,
        state,
        {"result_name": "LOSS", "seed": 7},
        "episode digest",
        seed=7,
    )
    assert update.state.text == "short note"
    assert update.compressed is True
    assert len(client.calls) == 2
    assert client.call_kwargs[0]["max_tokens"] == 8192
    assert client.call_kwargs[1]["max_tokens"] == 8192
    assert 7 in state.train_seeds
    assert state.updates == 1
    assert len(state.history) == 1


def test_reflect_notes_honors_no_new_notes_without_compression() -> None:
    client = _FakeClient(["NO_NEW_NOTES"])
    state = NotesState(text="existing", max_chars=20)
    update = reflect_notes(
        client,
        state,
        {"result_name": "LOSS", "seed": 8},
        "episode digest",
        seed=8,
    )
    assert update.state.text == "existing"
    assert update.compressed is False
    assert len(client.calls) == 1
    assert 8 in state.train_seeds
    assert state.updates == 0


def test_reflect_notes_deterministic_fallback_when_compression_is_too_long() -> None:
    client = _FakeClient(["- " + "x" * 30, "y" * 50])
    state = NotesState(text="", max_chars=12)
    update = reflect_notes(
        client,
        state,
        {"result_name": "LOSS", "seed": 9},
        "episode digest",
        seed=9,
    )
    assert update.compressed is True
    assert len(state.text) <= 12


def test_reflect_notes_empty_reply_is_retryable() -> None:
    client = _FakeClient([""])
    state = NotesState(text="existing", max_chars=100)
    update = reflect_notes(
        client,
        state,
        {"result_name": "LOSS", "seed": 10},
        "episode digest",
        seed=10,
    )
    assert update.error == "empty reflection reply"
    assert state.text == "existing"
    assert 10 not in state.train_seeds
    assert state.history[-1]["error"] == "empty reflection reply"


def test_reflect_notes_rejects_length_truncated_reply() -> None:
    client = _FakeClient(["- partial lesson"], finish_reason="length")
    state = NotesState(text="existing", max_chars=100)
    update = reflect_notes(
        client,
        state,
        {"result_name": "LOSS", "seed": 11},
        "episode digest",
        seed=11,
    )
    assert update.error == "reflection reply truncated by token limit"
    assert state.text == "existing"
    assert 11 not in state.train_seeds
