"""Bounded experience notes for the frozen-LLM baseline C.

The notes block is the only thing that may change between episodes.  It is
updated by appending short lessons, and by deterministic or model-assisted
compression when it exceeds its hard character budget.  No tools, skills,
control flow, or extra game-time calls are introduced by this module.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .client import LLMUsage, OpenAIChatClient

NOTES_SCHEMA_VERSION = "spire-bounded-notes-v1"
DEFAULT_MAX_NOTES_CHARS = 4000
MAX_REFLECTION_RECORDS = 24

REFLECTION_SYSTEM_PROMPT = (
    "You are updating a bounded experience-notes file for a frozen LLM playing "
    "Slay the Spire 2. You do not control the game or the harness. You may only "
    "add short, general, reusable lessons drawn from the episode below. Do not "
    "add tools, skills, prompts, code, or procedural control flow. Do not restate "
    "existing notes. If no new lesson is justified, reply exactly NO_NEW_NOTES. "
    "Otherwise output at most 3 bullet lines, each starting with '- '. Output no "
    "preamble, explanation, or markdown fences."
)

COMPRESS_SYSTEM_PROMPT = (
    "Compress the following bounded experience notes to at most {max_chars} "
    "characters. Preserve only general, reusable lessons, merge duplicates, and "
    "do not invent facts. Do not add tools, skills, prompts, or control flow. "
    "Output only the compressed notes text, with no preamble or markdown fences."
)


@dataclass
class NotesState:
    """Persistent state for one bounded-notes baseline arm."""

    schema_version: str = NOTES_SCHEMA_VERSION
    text: str = ""
    max_chars: int = DEFAULT_MAX_NOTES_CHARS
    updates: int = 0
    train_seeds: list[int] = field(default_factory=list)
    history: list[dict[str, Any]] = field(default_factory=list)


def notes_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def notes_metadata(text: str | None) -> dict[str, Any] | None:
    """Describe the notes block stored in an episode summary."""

    if not text:
        return None
    return {
        "chars": len(text),
        "sha256": notes_sha256(text),
        "schema_version": NOTES_SCHEMA_VERSION,
    }


def compose_system_prompt(base_prompt: str, notes: str | None) -> str:
    """Append the bounded notes block without changing the action contract."""

    if not notes or not notes.strip():
        return base_prompt
    return (
        base_prompt.rstrip()
        + "\n\nPRIOR EXPERIENCE NOTES (bounded and possibly incomplete; use only "
        "when consistent with the current public state):\n"
        + notes.strip()
    )


def load_notes_state(
    path: Path | str,
    *,
    default_max_chars: int = DEFAULT_MAX_NOTES_CHARS,
) -> NotesState:
    path = Path(path)
    if not path.is_file():
        return NotesState(max_chars=int(default_max_chars))
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return NotesState(max_chars=int(default_max_chars))
    if not isinstance(raw, dict):
        return NotesState(max_chars=int(default_max_chars))
    max_chars = raw.get("max_chars", default_max_chars)
    if isinstance(max_chars, bool) or not isinstance(max_chars, int) or max_chars <= 0:
        max_chars = int(default_max_chars)
    text = raw.get("text")
    if not isinstance(text, str):
        text = ""
    train_seeds = raw.get("train_seeds")
    if not isinstance(train_seeds, list):
        train_seeds = []
    train_seeds = [
        int(seed)
        for seed in train_seeds
        if isinstance(seed, int) and not isinstance(seed, bool)
    ]
    updates = raw.get("updates", 0)
    if isinstance(updates, bool) or not isinstance(updates, int) or updates < 0:
        updates = 0
    history = raw.get("history")
    if not isinstance(history, list):
        history = []
    return NotesState(
        schema_version=str(raw.get("schema_version") or NOTES_SCHEMA_VERSION),
        text=text,
        max_chars=max_chars,
        updates=updates,
        train_seeds=train_seeds,
        history=[item for item in history if isinstance(item, dict)],
    )


def save_notes_state(path: Path | str, state: NotesState) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(asdict(state), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def _read_decisions(path: Path | None) -> list[dict[str, Any]]:
    if path is None or not path.is_file():
        return []
    records: list[dict[str, Any]] = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                records.append(value)
    except OSError:
        return []
    return records


def _evenly_spaced(records: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    if limit <= 0:
        return []
    if len(records) <= limit:
        return records
    if limit == 1:
        return [records[-1]]
    indices = sorted(
        {round(index * (len(records) - 1) / (limit - 1)) for index in range(limit)}
    )
    return [records[index] for index in indices]


def build_episode_digest(
    summary: dict[str, Any],
    decision_log: Path | str | None,
    *,
    max_records: int = MAX_REFLECTION_RECORDS,
) -> str:
    """Build a compact, public-state-free trace for note reflection."""

    records = _evenly_spaced(
        _read_decisions(Path(decision_log) if decision_log else None),
        max_records,
    )
    lines = [
        f"Result: {summary.get('result_name')}",
        f"Character: {summary.get('character')}",
        f"Seed: {summary.get('seed')}",
        f"Ascension: {summary.get('ascension')}",
        f"Decisions: {summary.get('decisions')}",
        f"Furthest cumulative floor: {summary.get('furthest_floor')}",
        f"Final cumulative floor: {summary.get('final_floor')}",
        f"Invalid replies: {summary.get('invalid_replies')}",
        f"Fallbacks: {summary.get('fallbacks')}",
        f"Terminal reason: {summary.get('terminal_reason')}",
        "",
        "Sampled decisions (step | kind | act | floor | action index | label):",
    ]
    if not records:
        lines.append("(decision log unavailable)")
    for record in records:
        label = str(record.get("label") or "")[:220]
        lines.append(
            " | ".join(
                [
                    str(record.get("step")),
                    str(record.get("kind")),
                    str(record.get("act")),
                    str(record.get("total_floor")),
                    str(record.get("action")),
                    label,
                ]
            )
        )
    return "\n".join(lines)


def _clean_notes(text: str) -> str:
    value = (text or "").strip()
    if value.startswith("```"):
        lines = value.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        value = "\n".join(lines).strip()
    return value


def _truncate_from_end(text: str, max_chars: int) -> str:
    """Keep complete trailing lines within the hard budget."""

    if len(text) <= max_chars:
        return text
    kept: list[str] = []
    used = 0
    for line in reversed(text.splitlines()):
        extra = len(line) + (1 if kept else 0)
        if used + extra > max_chars:
            break
        kept.append(line)
        used += extra
    if kept:
        return "\n".join(reversed(kept))
    return text[-max_chars:]


@dataclass
class NotesUpdate:
    state: NotesState
    added_chars: int
    compressed: bool
    usage: list[dict[str, Any]]
    models: list[str]
    error: str | None = None


def _usage_dict(usage: LLMUsage) -> dict[str, int]:
    return {
        "prompt_tokens": usage.prompt_tokens,
        "completion_tokens": usage.completion_tokens,
        "reasoning_tokens": usage.reasoning_tokens,
        "total_tokens": usage.total_tokens,
    }


def _request(
    client: OpenAIChatClient,
    messages: list[dict[str, str]],
    *,
    max_tokens: int,
) -> Any:
    return client.chat(messages, max_tokens=max_tokens, temperature=0.0)


def reflect_notes(
    client: OpenAIChatClient,
    state: NotesState,
    summary: dict[str, Any],
    digest: str,
    *,
    seed: int,
    max_tokens: int = 8192,
) -> NotesUpdate:
    """Append lessons from one training episode, then compress if needed.

    The default leaves room for xhigh reasoning tokens; a 2048-token cap can
    return an empty completion when the reasoning phase consumes the budget.
    """

    additions = ""
    usage: list[dict[str, Any]] = []
    models: list[str] = []
    error: str | None = None
    try:
        response = _request(
            client,
            [
                {"role": "system", "content": REFLECTION_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": (
                        "Existing notes:\n"
                        + (state.text or "(empty)")
                        + "\n\nEpisode digest:\n"
                        + digest
                    ),
                },
            ],
            max_tokens=max_tokens,
        )
    except Exception as exc:  # noqa: BLE001 - reflection failure must not hide the episode
        response = None
        error = f"{type(exc).__name__}: {exc}"
    if response is not None:
        usage.append(_usage_dict(response.usage))
        if response.model:
            models.append(response.model)
        candidate = _clean_notes(response.text)
        if response.finish_reason == "length":
            error = "reflection reply truncated by token limit"
        elif not candidate:
            error = "empty reflection reply"
        elif candidate != "NO_NEW_NOTES":
            additions = candidate

    if error is not None:
        # Do not mark the seed as reflected: a later resume can reuse the
        # already-written episode summary and retry only the reflection call.
        state.history.append(
            {
                "seed": int(seed),
                "added_chars": 0,
                "compressed": False,
                "chars_before": len(state.text),
                "chars_after": len(state.text),
                "usage": usage,
                "models": models,
                "error": error,
            }
        )
        state.history = state.history[-200:]
        return NotesUpdate(
            state=state,
            added_chars=0,
            compressed=False,
            usage=usage,
            models=models,
            error=error,
        )

    before = state.text.strip()
    combined = before
    if additions:
        combined = f"{before}\n{additions}".strip() if before else additions
    compressed = False
    if len(combined) > state.max_chars:
        compressed_text = ""
        try:
            compress_response = _request(
                client,
                [
                    {
                        "role": "system",
                        "content": COMPRESS_SYSTEM_PROMPT.format(
                            max_chars=state.max_chars
                        ),
                    },
                    {"role": "user", "content": combined},
                ],
                max_tokens=max_tokens,
            )
        except Exception:  # noqa: BLE001 - deterministic fallback below
            compress_response = None
        if compress_response is not None:
            usage.append(_usage_dict(compress_response.usage))
            if compress_response.model:
                models.append(compress_response.model)
            if compress_response.finish_reason != "length":
                compressed_text = _clean_notes(compress_response.text)
        if compressed_text and len(compressed_text) <= state.max_chars:
            combined = compressed_text
            compressed = True
        else:
            combined = _truncate_from_end(combined, state.max_chars)
            compressed = True

    added_chars = len(additions)
    if additions or compressed:
        state.updates += 1
    if int(seed) not in state.train_seeds:
        state.train_seeds.append(int(seed))
    state.history.append(
        {
            "seed": int(seed),
            "added_chars": added_chars,
            "compressed": compressed,
            "chars_before": len(before),
            "chars_after": len(combined),
            "usage": usage,
            "models": models,
            "error": error,
        }
    )
    state.history = state.history[-200:]
    state.text = combined.strip()
    return NotesUpdate(
        state=state,
        added_chars=added_chars,
        compressed=compressed,
        usage=usage,
        models=models,
        error=error,
    )
