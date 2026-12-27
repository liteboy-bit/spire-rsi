"""Compile versioned harness artifacts into public prompt additions (M2-05).

The D arm may change language-side harness sections (prompt, skills, memory and
retrieval).  The E arm may additionally select deterministic tools, observation
serialization and the (currently single-decision) control-flow contract.  All
derived content is computed from the same public observation already shown to
the model: no hidden draw, RNG state, split/seed identity, SpireNet output or
future result enters the runtime.

This module owns only the semantic contract and deterministic parsing.  Host
lifecycle, model calls, persistence, gate statistics and lineage remain in
their existing layers.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..interfaces import HarnessArtifact
from .edits import harness_version
from .rules import HarnessRuleError, RuleDecision, RuleSet, parse_rules
from .schema import validate_artifact

HARNESS_ARMS = frozenset({"D", "E"})
LANGUAGE_SECTIONS = frozenset({"prompt", "skills", "memory", "retrieval"})
FULL_SECTIONS = LANGUAGE_SECTIONS | {
    "tool_policy",
    "control_flow",
    "serializer",
    "inference",
}
OBSERVATION_MODES = frozenset({"default", "full_public_cards"})
KNOWN_TOOLS = frozenset({"combat_budget", "action_inventory"})
KNOWN_INFERENCE_KINDS = frozenset(
    {
        "MAP",
        "COMBAT",
        "CARD_SELECT",
        "REWARD",
        "CARD_REWARD",
        "EVENT",
        "SHOP",
        "REST",
        "TREASURE",
        "CONFIRM",
        "BUNDLE",
        "CRYSTAL",
    }
)
REASONING_EFFORTS = frozenset({"none", "low", "medium", "high", "xhigh"})
MAX_PROMPT_CHARS = 4000
MAX_GUIDANCE_CHARS = 4000
MAX_TOOL_CHARS = 2000
MAX_TOOL_LABELS = 200
MAX_SKILLS = 64
MAX_MEMORY_NOTES = 64


class HarnessRuntimeError(ValueError):
    """An artifact cannot be compiled into an admissible runtime policy."""


@dataclass(frozen=True)
class _Skill:
    skill_id: str
    text: str
    when: str


@dataclass(frozen=True)
class InferenceBudget:
    """Per-decision inference overrides consumed by the LLM episode runner.

    ``None`` means "keep the model/default config value".  The harness only
    lowers or redistributes inference work; it never supplies hidden state to
    the model.
    """

    reasoning_effort: str | None = None
    max_tokens: int | None = None
    timeout_seconds: float | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "reasoning_effort": self.reasoning_effort,
            "max_tokens": self.max_tokens,
            "timeout_seconds": self.timeout_seconds,
        }


_EMPTY_INFERENCE = InferenceBudget()


@dataclass(frozen=True)
class HarnessRuntime:
    """Public, inspectable runtime additions compiled from one artifact."""

    artifact_version: str
    parent: str | None
    artifact_kind: str
    arm: str
    observation_mode: str
    system_prompt: str
    prompt_chars: int
    guidance_blocks: dict[str, str]
    retrieval_mode: str
    tools: tuple[str, ...]
    tool_max_chars: int
    bypass_forced_actions: bool
    inference_default: InferenceBudget
    inference_by_kind: dict[str, InferenceBudget]
    rules: RuleSet

    def metadata(self) -> dict[str, Any]:
        """Small metadata block safe to place in episode summaries/aggregates."""

        return {
            "version": self.artifact_version,
            "parent": self.parent,
            "kind": self.artifact_kind,
            "arm": self.arm,
            "observation_mode": self.observation_mode,
            "prompt_chars": self.prompt_chars,
            "guidance_chars": max(
                (len(value) for value in self.guidance_blocks.values()), default=0
            ),
            "retrieval_mode": self.retrieval_mode,
            "tools": list(self.tools),
            "tool_max_chars": self.tool_max_chars,
            "bypass_forced_actions": self.bypass_forced_actions,
            "rule_count": len(self.rules.rules),
            "rule_ids": list(self.rules.rule_ids()),
            "inference_default": self.inference_default.as_dict(),
            "inference_by_kind": {
                kind: budget.as_dict()
                for kind, budget in sorted(self.inference_by_kind.items())
            },
        }

    def inference_budget(self, kind_name: str) -> InferenceBudget:
        """Return the registered budget for one public decision kind."""

        return self.inference_by_kind.get(str(kind_name).upper(), self.inference_default)

    def select_forced_action(self, legal_actions: Iterable[str]) -> int | None:
        """Select only a semantically forced action, or defer to the model.

        A single legal label, or several indices carrying the same label, makes
        the decision independent of strategy.  No semantic heuristic is hidden
        here: all other states remain model decisions.
        """

        if not self.bypass_forced_actions:
            return None
        labels = list(legal_actions)
        if not labels:
            raise HarnessRuntimeError("control flow received no legal actions")
        if len(labels) == 1 or all(label == labels[0] for label in labels):
            return 0
        return None

    def select_rule_action(
        self,
        observation: str,
        legal_actions: list[str],
        kind_name: str,
    ) -> RuleDecision | None:
        """Apply the artifact's public-state rule tree, or defer to the model."""

        if not self.rules.rules:
            return None
        return self.rules.decide(observation, legal_actions, kind_name)

    def guidance(self, kind_name: str) -> str:
        """Return the filtered language guidance for the current public kind."""

        if self.retrieval_mode == "all":
            return self.guidance_blocks.get("ALL", "")
        key = "COMBAT" if str(kind_name).upper() == "COMBAT" else "NONCOMBAT"
        return self.guidance_blocks.get(key, "")

    def tool_output(
        self,
        observation: str,
        legal_actions: Iterable[str],
    ) -> str:
        """Return deterministic tool evidence derived from public text only."""

        if not self.tools:
            return ""
        labels = list(legal_actions)
        if len(labels) > MAX_TOOL_LABELS:
            raise HarnessRuntimeError(
                f"tool input has {len(labels)} legal actions; limit is {MAX_TOOL_LABELS}"
            )
        lines: list[str] = []
        for tool in self.tools:
            if tool == "combat_budget":
                lines.append(_combat_budget(observation))
            elif tool == "action_inventory":
                lines.append(_action_inventory(labels))
        if not lines:
            return ""
        block = (
            f"DETERMINISTIC TOOL RESULTS (public state only; artifact {self.artifact_version}):\n"
            + "\n".join(f"- {line}" for line in lines)
        )
        if len(block) > self.tool_max_chars:
            raise HarnessRuntimeError(
                f"tool output is {len(block)} chars; limit is {self.tool_max_chars}"
            )
        return block

    def user_content(
        self,
        observation: str,
        legal_actions: Iterable[str],
        kind_name: str,
    ) -> str:
        """Build the model-visible user message: observation then public additions."""

        labels = list(legal_actions)
        parts = [observation.strip()]
        guidance = self.guidance(kind_name)
        if guidance:
            parts.append(guidance)
        tools = self.tool_output(observation, labels)
        if tools:
            parts.append(tools)
        return "\n\n".join(part for part in parts if part)


def resolve_observation_mode(
    artifact: HarnessArtifact,
    requested: str | None = None,
) -> str:
    """Resolve the public serializer mode before constructing an episode runner."""

    serializer = artifact.content.get("serializer")
    selected: str | None = None
    if serializer is not None:
        if not isinstance(serializer, dict):
            raise HarnessRuntimeError("serializer must be an object")
        unknown = sorted(set(serializer) - {"observation_mode"})
        if unknown:
            raise HarnessRuntimeError(f"unsupported serializer keys: {unknown}")
        raw_mode = serializer.get("observation_mode")
        if raw_mode is not None:
            if not isinstance(raw_mode, str) or raw_mode not in OBSERVATION_MODES:
                raise HarnessRuntimeError(
                    f"serializer.observation_mode must be one of {sorted(OBSERVATION_MODES)}"
                )
            selected = raw_mode
    if requested is not None:
        if requested not in OBSERVATION_MODES:
            raise HarnessRuntimeError(
                f"observation_mode must be one of {sorted(OBSERVATION_MODES)}"
            )
        if selected is not None and selected != requested:
            raise HarnessRuntimeError(
                f"serializer mode {selected!r} conflicts with requested {requested!r}"
            )
        return requested
    return selected or "default"


def compile_harness(
    artifact: HarnessArtifact,
    *,
    arm: str,
    base_system_prompt: str,
    observation_mode: str | None = None,
) -> HarnessRuntime:
    """Validate an artifact for an arm and compile its public additions."""

    arm_value = str(arm).upper()
    if arm_value not in HARNESS_ARMS:
        raise HarnessRuntimeError(f"unsupported harness arm: {arm!r}")
    violations = validate_artifact(artifact)
    if violations:
        raise HarnessRuntimeError("invalid artifact: " + "; ".join(violations))
    content = artifact.content
    if not isinstance(content, dict):
        raise HarnessRuntimeError("artifact content must be an object")
    allowed = FULL_SECTIONS if arm_value == "E" else LANGUAGE_SECTIONS
    forbidden_sections = sorted(set(content) - allowed)
    if forbidden_sections:
        raise HarnessRuntimeError(
            f"arm {arm_value} does not allow harness sections: {forbidden_sections}"
        )

    prompt_text = _prompt_text(content.get("prompt"))
    skills = _skills(content.get("skills"))
    notes = _notes(content.get("memory"))
    mode = _retrieval_mode(content.get("retrieval"))
    tools, max_tool_chars = _tool_policy(content.get("tool_policy"))
    control_flow = content.get("control_flow")
    bypass_forced_actions = False
    rules = RuleSet()
    if control_flow is not None:
        if not isinstance(control_flow, dict):
            raise HarnessRuntimeError("control_flow must be an object")
        unknown = sorted(set(control_flow) - {"mode", "bypass_forced_actions", "rules"})
        if unknown:
            raise HarnessRuntimeError(f"unsupported control_flow keys: {unknown}")
        value = control_flow.get("mode", "single_decision")
        if value != "single_decision":
            raise HarnessRuntimeError(
                "only control_flow.mode='single_decision' is implemented"
            )
        raw_bypass = control_flow.get("bypass_forced_actions", False)
        if not isinstance(raw_bypass, bool):
            raise HarnessRuntimeError("control_flow.bypass_forced_actions must be boolean")
        bypass_forced_actions = raw_bypass
        try:
            rules = parse_rules(control_flow.get("rules"))
        except HarnessRuleError as exc:
            raise HarnessRuntimeError(f"invalid control_flow.rules: {exc}") from exc
    inference_default, inference_by_kind = _inference_policy(content.get("inference"))

    effective_mode = resolve_observation_mode(artifact, observation_mode)
    if len(prompt_text) > MAX_PROMPT_CHARS:
        raise HarnessRuntimeError(
            f"prompt addition is {len(prompt_text)} chars; limit is {MAX_PROMPT_CHARS}"
        )
    system_prompt = base_system_prompt.strip()
    if prompt_text:
        system_prompt = (
            system_prompt
            + f"\n\nHARNESS PROMPT (public; artifact {artifact.version}):\n"
            + prompt_text
        )

    guidance_blocks = {
        key: _render_guidance(artifact.version, skills, notes, key)
        for key in ("ALL", "COMBAT", "NONCOMBAT")
    }
    guidance_chars = max((len(value) for value in guidance_blocks.values()), default=0)
    if guidance_chars > MAX_GUIDANCE_CHARS:
        raise HarnessRuntimeError(
            f"guidance is {guidance_chars} chars; limit is {MAX_GUIDANCE_CHARS}"
        )

    return HarnessRuntime(
        artifact_version=artifact.version,
        parent=artifact.parent,
        artifact_kind=artifact.kind,
        arm=arm_value,
        observation_mode=effective_mode,
        system_prompt=system_prompt,
        prompt_chars=len(prompt_text),
        guidance_blocks=guidance_blocks,
        retrieval_mode=mode,
        tools=tools,
        tool_max_chars=max_tool_chars,
        bypass_forced_actions=bypass_forced_actions,
        inference_default=inference_default,
        inference_by_kind=inference_by_kind,
        rules=rules,
    )


def load_harness_artifact(path: str | Path) -> HarnessArtifact:
    """Load a JSON snapshot and enforce its content-addressed version."""

    source = Path(path)
    try:
        raw = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HarnessRuntimeError(f"cannot read harness artifact {source}: {exc}") from exc
    if not isinstance(raw, dict):
        raise HarnessRuntimeError("harness artifact must be a JSON object")
    allowed = {"version", "parent", "kind", "content", "note"}
    unknown = sorted(set(raw) - allowed)
    if unknown:
        raise HarnessRuntimeError(f"unsupported artifact fields: {unknown}")
    version = raw.get("version")
    parent = raw.get("parent")
    kind = raw.get("kind", "seed")
    note = raw.get("note", "")
    content = raw.get("content")
    if not isinstance(version, str) or not isinstance(kind, str) or not isinstance(note, str):
        raise HarnessRuntimeError("artifact version/kind/note must be strings")
    if parent is not None and not isinstance(parent, str):
        raise HarnessRuntimeError("artifact parent must be a string or null")
    if not isinstance(content, dict):
        raise HarnessRuntimeError("artifact content must be an object")
    artifact = HarnessArtifact(
        version=version,
        parent=parent,
        kind=kind,
        content=content,
        note=note,
    )
    violations = validate_artifact(artifact)
    if violations:
        raise HarnessRuntimeError("invalid artifact: " + "; ".join(violations))
    expected = harness_version(content)
    if version != expected:
        raise HarnessRuntimeError(
            f"artifact version {version!r} does not match content identity {expected!r}"
        )
    return artifact


def _prompt_text(raw: Any) -> str:
    if raw is None:
        return ""
    if isinstance(raw, str):
        return raw.strip()
    if not isinstance(raw, dict):
        raise HarnessRuntimeError("prompt must be a string or an object")
    unknown = sorted(set(raw) - {"system"})
    if unknown:
        raise HarnessRuntimeError(f"unsupported prompt keys: {unknown}")
    value = raw.get("system", "")
    if not isinstance(value, str):
        raise HarnessRuntimeError("prompt.system must be a string")
    return value.strip()


def _skills(raw: Any) -> tuple[_Skill, ...]:
    if raw is None or raw == []:
        return ()
    if not isinstance(raw, dict):
        raise HarnessRuntimeError("skills must be a mapping by stable skill id")
    if len(raw) > MAX_SKILLS:
        raise HarnessRuntimeError(f"skills has {len(raw)} entries; limit is {MAX_SKILLS}")
    selected: list[_Skill] = []
    for raw_id in sorted(raw):
        skill_id = str(raw_id).strip()
        if not skill_id:
            raise HarnessRuntimeError("skill id must be non-empty")
        value = raw[raw_id]
        when = "ANY"
        if isinstance(value, str):
            text = value.strip()
        elif isinstance(value, dict):
            unknown = sorted(set(value) - {"text", "when"})
            if unknown:
                raise HarnessRuntimeError(f"skill {skill_id!r} has unsupported keys: {unknown}")
            text_value = value.get("text")
            if not isinstance(text_value, str):
                raise HarnessRuntimeError(f"skill {skill_id!r} text must be a string")
            text = text_value.strip()
            when_value = value.get("when", "ANY")
            if not isinstance(when_value, str):
                raise HarnessRuntimeError(f"skill {skill_id!r} when must be a string")
            when = when_value.upper()
        else:
            raise HarnessRuntimeError(f"skill {skill_id!r} must be a string or object")
        if not text:
            raise HarnessRuntimeError(f"skill {skill_id!r} text is empty")
        if when not in {"ANY", "COMBAT", "NONCOMBAT"}:
            raise HarnessRuntimeError(f"skill {skill_id!r} when must be ANY/COMBAT/NONCOMBAT")
        selected.append(_Skill(skill_id=skill_id, text=text, when=when))
    return tuple(selected)


def _notes(raw: Any) -> tuple[str, ...]:
    if raw is None or raw == []:
        return ()
    if isinstance(raw, str):
        values = [raw]
    elif isinstance(raw, list):
        values = raw
    elif isinstance(raw, dict):
        unknown = sorted(set(raw) - {"notes"})
        if unknown:
            raise HarnessRuntimeError(f"unsupported memory keys: {unknown}")
        notes = raw.get("notes", [])
        if not isinstance(notes, list):
            raise HarnessRuntimeError("memory.notes must be a list")
        values = notes
    else:
        raise HarnessRuntimeError("memory must be a string, list or object")
    if len(values) > MAX_MEMORY_NOTES:
        raise HarnessRuntimeError(
            f"memory has {len(values)} notes; limit is {MAX_MEMORY_NOTES}"
        )
    selected: list[str] = []
    for value in values:
        if not isinstance(value, str):
            raise HarnessRuntimeError("memory notes must be strings")
        note = value.strip()
        if note:
            selected.append(note)
    return tuple(selected)


def _retrieval_mode(raw: Any) -> str:
    if raw is None:
        return "all"
    if not isinstance(raw, dict):
        raise HarnessRuntimeError("retrieval must be an object")
    unknown = sorted(set(raw) - {"mode"})
    if unknown:
        raise HarnessRuntimeError(f"unsupported retrieval keys: {unknown}")
    mode = raw.get("mode", "all")
    if mode not in {"all", "kind"}:
        raise HarnessRuntimeError("retrieval.mode must be 'all' or 'kind'")
    return str(mode)


def _inference_policy(
    raw: Any,
) -> tuple[InferenceBudget, dict[str, InferenceBudget]]:
    """Validate optional per-kind reasoning and output budgets."""

    if raw is None:
        return _EMPTY_INFERENCE, {}
    if not isinstance(raw, dict):
        raise HarnessRuntimeError("inference must be an object")
    unknown = sorted(set(raw) - {"default", "by_kind"})
    if unknown:
        raise HarnessRuntimeError(f"unsupported inference keys: {unknown}")
    default = _inference_budget(raw.get("default", {}), "inference.default")
    by_raw = raw.get("by_kind", {})
    if not isinstance(by_raw, dict):
        raise HarnessRuntimeError("inference.by_kind must be an object")
    by_kind: dict[str, InferenceBudget] = {}
    for raw_kind, value in by_raw.items():
        kind = str(raw_kind).upper()
        if kind not in KNOWN_INFERENCE_KINDS:
            raise HarnessRuntimeError(f"unknown inference decision kind: {raw_kind!r}")
        if kind in by_kind:
            raise HarnessRuntimeError(f"duplicate inference decision kind: {kind}")
        by_kind[kind] = _inference_budget(value, f"inference.by_kind.{kind}")
    return default, by_kind


def _inference_budget(raw: Any, path: str) -> InferenceBudget:
    if not isinstance(raw, dict):
        raise HarnessRuntimeError(f"{path} must be an object")
    unknown = sorted(set(raw) - {"reasoning_effort", "max_tokens", "timeout_seconds"})
    if unknown:
        raise HarnessRuntimeError(f"unsupported {path} keys: {unknown}")
    effort = raw.get("reasoning_effort")
    if effort is not None:
        if not isinstance(effort, str) or effort not in REASONING_EFFORTS:
            raise HarnessRuntimeError(
                f"{path}.reasoning_effort must be one of {sorted(REASONING_EFFORTS)}"
            )
    max_tokens = raw.get("max_tokens")
    if max_tokens is not None:
        if isinstance(max_tokens, bool) or not isinstance(max_tokens, int):
            raise HarnessRuntimeError(f"{path}.max_tokens must be an integer")
        if not 64 <= max_tokens <= 8192:
            raise HarnessRuntimeError(f"{path}.max_tokens must be in 64..8192")
    timeout = raw.get("timeout_seconds")
    if timeout is not None:
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
            raise HarnessRuntimeError(f"{path}.timeout_seconds must be a number")
        if not 5 <= float(timeout) <= 180:
            raise HarnessRuntimeError(f"{path}.timeout_seconds must be in 5..180")
        timeout = float(timeout)
    return InferenceBudget(
        reasoning_effort=effort,
        max_tokens=max_tokens,
        timeout_seconds=timeout,
    )


def _tool_policy(raw: Any) -> tuple[tuple[str, ...], int]:
    if raw is None:
        return (), MAX_TOOL_CHARS
    if not isinstance(raw, dict):
        raise HarnessRuntimeError("tool_policy must be an object")
    unknown = sorted(set(raw) - {"tools", "max_output_chars"})
    if unknown:
        raise HarnessRuntimeError(f"unsupported tool_policy keys: {unknown}")
    tools = raw.get("tools", [])
    if not isinstance(tools, list) or any(not isinstance(tool, str) for tool in tools):
        raise HarnessRuntimeError("tool_policy.tools must be a list of strings")
    if len(tools) > len(KNOWN_TOOLS) or len(set(tools)) != len(tools):
        raise HarnessRuntimeError("tool_policy.tools must contain unique known tools")
    unknown_tools = sorted(set(tools) - KNOWN_TOOLS)
    if unknown_tools:
        raise HarnessRuntimeError(f"unknown deterministic tools: {unknown_tools}")
    limit = raw.get("max_output_chars", MAX_TOOL_CHARS)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 128 <= limit <= MAX_TOOL_CHARS:
        raise HarnessRuntimeError(
            f"tool_policy.max_output_chars must be an integer in 128..{MAX_TOOL_CHARS}"
        )
    return tuple(tools), limit


def _render_guidance(
    version: str,
    skills: tuple[_Skill, ...],
    notes: tuple[str, ...],
    context: str,
) -> str:
    selected = [
        skill
        for skill in skills
        if context == "ALL"
        or skill.when == "ANY"
        or skill.when == context
    ]
    if not selected and not notes:
        return ""
    lines = [f"HARNESS GUIDANCE (public; artifact {version}; advisory):"]
    if notes:
        lines.append("MEMORY:")
        lines.extend(f"- {note}" for note in notes)
    if selected:
        lines.append("SKILLS:")
        for skill in selected:
            lines.append(f"- [{skill.skill_id}] ({skill.when}) {skill.text}")
    return "\n".join(lines)


def _combat_budget(observation: str) -> str:
    if not observation.lstrip().startswith("DECISION COMBAT"):
        return "combat_budget: unavailable (not a COMBAT decision)"
    hp = ""
    hp_max = ""
    block = "?"
    energy = "?"
    playable = 0
    incoming_damage = 0
    incoming_hits = 0
    enemy_lines = 0
    in_enemies = False
    for line in observation.splitlines():
        if line.startswith("PLAYER "):
            hp_match = re.search(r"\bHP (\d+)/(\d+)\b", line)
            if hp_match:
                hp, hp_max = hp_match.group(1), hp_match.group(2)
            block_match = re.search(r"\bblock=(\d+)\b", line)
            if block_match:
                block = block_match.group(1)
            energy_match = re.search(r"\benergy=(\d+)/(\d+)\b", line)
            if energy_match:
                energy = f"{energy_match.group(1)}/{energy_match.group(2)}"
        if line.strip().startswith("card#") and line.rstrip().endswith(" playable"):
            playable += 1
        if line.strip() == "ENEMIES":
            in_enemies = True
            continue
        if in_enemies and line.startswith("  creature#"):
            enemy_lines += 1
            for match in re.finditer(r"\bdmg (\d+)(?: x(\d+))?", line):
                hits = int(match.group(2) or 1)
                incoming_damage += int(match.group(1)) * hits
                incoming_hits += hits
        elif in_enemies and line and not line.startswith(" "):
            in_enemies = False
    if not hp:
        return "combat_budget: unavailable (no PLAYER line in public observation)"
    block_number = int(block) if block.isdigit() else 0
    unblocked = max(0, incoming_damage - block_number)
    return (
        "combat_budget: "
        f"hp={hp}/{hp_max} block={block} energy={energy} playable_hand={playable} "
        f"enemies={enemy_lines} incoming_damage={incoming_damage} "
        f"incoming_hits={incoming_hits} unblocked_if_no_further_block={unblocked}"
    )


def _action_inventory(labels: list[str]) -> str:
    counts: dict[str, int] = {}
    end_turn_index = -1
    for index, label in enumerate(labels):
        verb = label.split(" ", 1)[0]
        counts[verb] = counts.get(verb, 0) + 1
        if label == "END_TURN":
            end_turn_index = index
    verb_text = ",".join(f"{verb}:{counts[verb]}" for verb in sorted(counts))
    return (
        "action_inventory: "
        f"total={len(labels)} max_index={len(labels) - 1} "
        f"end_turn_index={end_turn_index} verbs={verb_text}"
    )
