"""Slow strategic supervisor for the hierarchical H arm.

The supervisor decides *when* a strategic LLM call is worth making, asks for a
validated ``RunPlan`` update, and otherwise lets the policy grid run.  It never
asks the LLM to pick a single card or target.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from collections import Counter
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from typing import Any

from .client import LLMUsage
from .concept_value import ConceptValueModel
from .memory import MemoryQuery, MemoryStore
from .policy_contract import (
    HeuristicGrid,
    PolicyBudget,
    PolicyContext,
    PolicyRouter,
)
from .policy_grid import GRID_VERSION, STRATEGIC_KINDS, GridDecision, PolicyGrid
from .run_plan import RUN_PLAN_SCHEMA_VERSION, PlanValidationError, RunPlan, merge_plan
from .skills import SkillLibrary
from .strategic_packet import ExecutionReport, StrategicPacket, StrategicPacketBuilder

CALL_HARD_CAP = 12

SYSTEM_PROMPT = """You are the strategic planner for a Slay the Spire 2 run.
You do not choose atomic actions.  A deterministic low-level policy grid plays
cards, targets enemies, takes routine rooms and handles routine rewards.

Your job is to maintain an executable RunPlan for the current act:
- archetype: which deck archetype to build or pivot toward, with confidence;
- deck: role targets and optional role priorities for keep, remove and upgrade;
- route: act goal, risk level, preferred and avoided map nodes;
- resources: HP floor, gold reserve, potion policy;
- combat_stance: normal/elite/boss stance;
- review: next triggers and open questions.

Use only public information in the observation.  Do not use hidden draw order,
RNG, a seed, or information outside the observation.  Do not select an action
index.  Make every plan field concrete enough for a deterministic policy grid
to execute.  Prefer changing the plan when evidence changes; return no_change
when the existing plan still fits.

Return exactly one JSON object and nothing else, with this shape:
{
  "schema_version": "run-plan-v1",
  "action": "update" | "no_change",
  "reason": "short reason",
  "update": {
    "archetype": {"primary": "...", "confidence": 0.0, "pivot_condition": "..."},
    "deck": {
      "role_targets": ["..."], "keep_roles": ["..."],
      "remove_roles": ["..."], "upgrade_order": ["..."],
      "rare_card_policy": "always_take|consider|skip|pivot"
    },
    "route": {
      "act_goal": "...", "risk_level": "low|medium|high",
      "preferred_nodes": ["..."], "avoid_nodes": ["..."]
    },
    "resources": {
      "hp_floor": 0.35, "gold_reserve": 50,
      "potion_policy": "always|use_on_elite_or_boss|save_for_boss|never"
    },
    "combat_stance": {
      "normal": "aggressive|balanced|defensive|burst",
      "elite": "...", "boss": "..."
    },
    "review": {"next_triggers": ["..."], "open_questions": ["..."]}
  }
}

All fields inside update are optional, but any field you send must satisfy the
schema.  Allowed deck roles are attack, block, scaling, aoe, draw, energy,
exhaust, debuff, heal, utility.  Every list under deck (role_targets,
keep_roles, remove_roles, upgrade_order) may contain ONLY those role words;
never put a specific card name such as "Bash" in a deck list.  If action is
no_change, omit update.  You may optionally include
"memory_candidates": [{"text": "...",
"kind": "run_fact|episode_summary|strategic_lesson|skill_card",
"tags": ["..."], "confidence": 0.0}].
Those are candidates only; the offline feedback loop decides promotion."""


@dataclass(frozen=True)
class StrategyConfig:
    mode: str = "llm"
    max_calls_per_game: int = CALL_HARD_CAP
    reserve_for_mandatory: int = 3
    low_confidence_threshold: float = 0.35
    fixed_plan: Mapping[str, Any] | None = None
    low_level_model_dir: str | None = None
    concept_model_path: str | None = None
    concept_low_win_threshold: float | None = None

    def initial_plan(self) -> RunPlan:
        if self.fixed_plan is None:
            return RunPlan()
        return RunPlan.from_mapping(self.fixed_plan)

    @property
    def effective_max_calls(self) -> int:
        return max(0, min(CALL_HARD_CAP, int(self.max_calls_per_game)))


@dataclass(frozen=True)
class TriggerDecision:
    name: str
    priority: int
    mandatory: bool
    key: tuple[Any, ...]
    detail: str


@dataclass
class StrategicCall:
    trigger: str
    priority: int
    kind: str
    act: int
    step_id: int
    outcome: str
    outcome_detail: str
    plan_revision_before: int
    plan_revision_after: int
    changed_fields: tuple[str, ...]
    reason: str
    usage: LLMUsage = field(default_factory=LLMUsage)
    latency_seconds: float = 0.0
    model: str | None = None
    error: str | None = None
    response_excerpt: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "trigger": self.trigger,
            "priority": self.priority,
            "kind": self.kind,
            "act": self.act,
            "step_id": self.step_id,
            "outcome": self.outcome,
            "outcome_detail": self.outcome_detail,
            "plan_revision_before": self.plan_revision_before,
            "plan_revision_after": self.plan_revision_after,
            "changed_fields": list(self.changed_fields),
            "reason": self.reason,
            "usage": asdict(self.usage),
            "latency_seconds": round(self.latency_seconds, 3),
            "model": self.model,
            "error": self.error,
            "response_excerpt": self.response_excerpt,
        }


class StrategicPolicy:
    """Trigger and budget policy around the strategic LLM."""

    def __init__(
        self,
        renderer: Any,
        config: StrategyConfig,
        *,
        client: Any | None = None,
        max_tokens: int = 8192,
        reasoning_effort: str | None = None,
        timeout_seconds: float = 180.0,
        memory_store: MemoryStore | None = None,
        skill_library: SkillLibrary | None = None,
        policy_router: PolicyRouter | None = None,
    ) -> None:
        self.renderer = renderer
        self.config = config
        self.client = client
        self.grid = PolicyGrid(renderer)
        low_level_name = "heuristic_grid"
        policies: dict[str, Any] = {"heuristic_grid": HeuristicGrid(self.grid)}
        model_dir = (
            self.config.low_level_model_dir
            or os.environ.get("SPIRE_LOW_LEVEL_MODEL_DIR", "")
        ).strip()
        if model_dir:
            from .distilled_policy import (
                DistilledLowLevelPolicy,
                load_model_dir,
            )

            models = load_model_dir(model_dir)
            if models:
                card_reward_mode = os.environ.get(
                    "SPIRE_LOW_LEVEL_CARD_REWARD_MODE", "model"
                ).strip() or "model"
                threshold_raw = os.environ.get(
                    "SPIRE_LOW_LEVEL_CONFIDENCE", ""
                ).strip()
                confidence_threshold = (
                    float(threshold_raw) if threshold_raw else None
                )
                policies["distilled_low_level"] = DistilledLowLevelPolicy(
                    self.grid,
                    models,
                    card_reward_mode=card_reward_mode,
                    confidence_threshold=confidence_threshold,
                )
                low_level_name = "distilled_low_level"
        self.router = policy_router or PolicyRouter(
            policies, default=low_level_name
        )
        self.low_level_name = low_level_name
        concept_path = (
            self.config.concept_model_path
            or os.environ.get("SPIRE_CONCEPT_MODEL", "")
        ).strip()
        self.concept_model: ConceptValueModel | None = None
        self.concept_model_error: str | None = None
        if concept_path:
            try:
                self.concept_model = ConceptValueModel.load(concept_path)
            except Exception as exc:  # noqa: BLE001 - keep H runnable
                self.concept_model_error = f"{type(exc).__name__}: {exc}"
        self._last_concept_win: float | None = None
        self._concept_trigger_count = 0
        self.memory = memory_store or MemoryStore()
        self.skills = skill_library or SkillLibrary()
        self.packet_builder = StrategicPacketBuilder(self.memory)
        self.plan = config.initial_plan()
        self.initial_plan = self.plan
        self.max_tokens = max_tokens
        self.reasoning_effort = reasoning_effort
        self.timeout_seconds = timeout_seconds
        self.calls: list[StrategicCall] = []
        self.plan_history: list[dict[str, Any]] = [
            {"revision": self.plan.revision, "changes": [], "trigger": "initial"}
        ]
        self.skipped: list[dict[str, Any]] = []
        self._handled_keys: set[tuple[Any, ...]] = set()
        self._first = True
        self._last_act: int | None = None
        self._step_id = 0
        self._grid_decisions = 0
        self._infeasible_decisions = 0
        self._low_confidence_decisions = 0
        self._last_reason = ""
        self._last_cell = ""
        self._last_route = ""
        self.memory_candidates: list[str] = []
        self.last_packet: StrategicPacket | None = None

    @property
    def used_calls(self) -> int:
        return len(self.calls)

    def choose(
        self,
        frame: Any,
        kind_name: str,
        observation: str,
        action_labels: list[str],
    ) -> tuple[GridDecision, StrategicCall | None]:
        """Return the low-level action and, if triggered, the strategic call."""

        context = self._policy_context(frame, kind_name)
        decision = self.router.select(
            frame, kind_name, self.plan, action_labels, context
        )
        self._last_route = self.router.last_route or ""
        trigger = self._trigger(frame, kind_name, decision)
        call = None
        if trigger is not None:
            allowed, skip_reason = self._allowed(trigger)
            if allowed:
                self._handled_keys.add(trigger.key)
                call = self._invoke(frame, kind_name, observation, trigger)
                if call.plan_revision_after != call.plan_revision_before:
                    context = self._policy_context(frame, kind_name)
                    decision = self.router.select(
                        frame, kind_name, self.plan, action_labels, context
                    )
                    self._last_route = self.router.last_route or ""
            else:
                self._handled_keys.add(trigger.key)
                self.skipped.append(
                    {
                        "trigger": trigger.name,
                        "kind": kind_name,
                        "act": _act_index(frame, self.renderer),
                        "detail": trigger.detail,
                        "reason": skip_reason,
                    }
                )
        self._observe(frame, kind_name, decision)
        return decision, call

    # ------------------------------------------------------------- policy context
    def _policy_context(self, frame: Any, kind_name: str) -> PolicyContext:
        act = _act_index(frame, self.renderer)
        state = {
            "act": act,
            "kind": kind_name,
            "archetype": self.plan.archetype.primary,
            "hp_fraction": _hp_fraction(frame, self.renderer),
            "step_id": self._step_id,
        }
        remaining = max(0, self.config.effective_max_calls - self.used_calls)
        return PolicyContext(
            plan=self.plan,
            skills=self.skills.available(state),
            memory=self.memory.retrieve(
                MemoryQuery(
                    act=act,
                    archetype=self.plan.archetype.primary,
                    step=self._step_id,
                    limit=4,
                    max_chars=800,
                )
            ),
            budget=PolicyBudget(
                llm_calls_remaining=remaining,
                metadata={"act": act, "step_id": self._step_id},
            ),
            metadata={"act": act, "step_id": self._step_id, "kind_name": kind_name},
        )

    def execution_report(self) -> ExecutionReport:
        return ExecutionReport(
            decisions=self._grid_decisions,
            grid_decisions=self._grid_decisions,
            llm_calls=self.used_calls,
            plan_revisions=max(0, len(self.plan_history) - 1),
            infeasible_instructions=self._infeasible_decisions,
            low_confidence_decisions=self._low_confidence_decisions,
            invalid_instructions=sum(
                1 for call in self.calls if call.outcome == "invalid"
            ),
            last_reason=self._last_reason,
            last_cell=self._last_cell,
            last_route=self._last_route,
        )

    # ----------------------------------------------------------------- triggers
    def _trigger(
        self, frame: Any, kind_name: str, decision: GridDecision
    ) -> TriggerDecision | None:
        if self.config.mode != "llm":
            return None
        act = _act_index(frame, self.renderer)
        if self._first:
            candidate = TriggerDecision(
                "run_start", 100, True, ("run_start",), "first public decision"
            )
        elif self._last_act is not None and act != self._last_act:
            candidate = TriggerDecision(
                "act_transition", 90, True, ("act_transition", act), f"act {act}"
            )
        elif decision.infeasible:
            candidate = TriggerDecision(
                "plan_infeasible",
                80,
                True,
                ("plan_infeasible", act, decision.cell),
                "policy grid found no positive local action",
            )
        elif decision.high_impact:
            candidate = TriggerDecision(
                "high_impact_fork",
                70,
                True,
                ("high_impact", act, kind_name),
                decision.high_impact_reason,
            )
        elif (
            kind_name in STRATEGIC_KINDS
            and decision.confidence < self.config.low_confidence_threshold
        ):
            candidate = TriggerDecision(
                "low_confidence",
                30,
                False,
                ("low_confidence", act, kind_name),
                f"grid confidence {decision.confidence:.2f}",
            )
        else:
            hp_fraction = _hp_fraction(frame, self.renderer)
            if (
                hp_fraction <= self.plan.resources.hp_floor
                and kind_name in {"MAP", "REST", "SHOP"}
            ):
                candidate = TriggerDecision(
                    "resource_threshold",
                    40,
                    False,
                    ("resource_threshold", act),
                    f"hp fraction {hp_fraction:.2f}",
                )
            else:
                concept = self._concept_payload(frame)
                threshold = self.config.concept_low_win_threshold
                if (
                    concept is not None
                    and threshold is not None
                    and concept["win_probability"] <= threshold
                ):
                    candidate = TriggerDecision(
                        "concept_low_win",
                        35,
                        False,
                        ("concept_low_win", act, kind_name),
                        f"concept win probability {concept['win_probability']:.2f}",
                    )
                else:
                    return None
        if candidate.key in self._handled_keys:
            return None
        return candidate

    def _concept_payload(self, frame: Any) -> dict[str, Any] | None:
        if self.concept_model is None:
            return None
        try:
            probability, concepts = self.concept_model.predict_frame(
                frame, self.renderer
            )
        except Exception as exc:  # noqa: BLE001 - value signal must not break H
            self.concept_model_error = f"{type(exc).__name__}: {exc}"
            return None
        self._last_concept_win = probability
        return {
            "win_probability": probability,
            "features": {
                name: float(concepts.get(name, 0.0))
                for name in self.concept_model.feature_names
            },
        }

    def _allowed(self, trigger: TriggerDecision) -> tuple[bool, str]:
        if self.used_calls >= self.config.effective_max_calls:
            return False, "max_calls_reached"
        if not trigger.mandatory:
            reserve = max(0, self.config.reserve_for_mandatory)
            limit = max(0, self.config.effective_max_calls - reserve)
            if self.used_calls >= limit:
                return False, "conditional_budget_reserved"
        return True, ""

    def _observe(
        self, frame: Any, kind_name: str, decision: GridDecision
    ) -> None:
        act = _act_index(frame, self.renderer)
        self._first = False
        self._last_act = act
        self._step_id += 1
        self._grid_decisions += 1
        self._last_cell = str(getattr(decision, "cell", ""))
        self._last_reason = str(getattr(decision, "reason", ""))
        if getattr(decision, "infeasible", False):
            self._infeasible_decisions += 1
        if float(getattr(decision, "confidence", 1.0)) < self.config.low_confidence_threshold:
            self._low_confidence_decisions += 1

    # ------------------------------------------------------------------ calling
    def _invoke(
        self,
        frame: Any,
        kind_name: str,
        observation: str,
        trigger: TriggerDecision,
    ) -> StrategicCall:
        act = _act_index(frame, self.renderer)
        before = self.plan.revision
        if trigger.name == "concept_low_win":
            self._concept_trigger_count += 1
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": self._user_message(
                    observation, kind_name, trigger, act, frame
                ),
            },
        ]
        started = time.perf_counter()
        response = None
        try:
            kwargs: dict[str, Any] = {
                "max_tokens": self.max_tokens,
                "timeout_seconds": self.timeout_seconds,
            }
            if self.reasoning_effort:
                kwargs["reasoning_effort"] = self.reasoning_effort
            response = self.client.chat(messages, **kwargs)
            latency = float(
                getattr(response, "latency_seconds", time.perf_counter() - started)
            )
            usage = getattr(response, "usage", LLMUsage())
            model = getattr(response, "model", None)
            text = str(getattr(response, "text", ""))
            reason, update, parse_outcome, error = _parse_response(text)
            self._last_reason = reason
            self.memory_candidates.extend(
                self._record_memory_candidates(text, act=act, trigger=trigger)
            )
            if parse_outcome == "confirmed":
                call = StrategicCall(
                    trigger=trigger.name,
                    priority=trigger.priority,
                    kind=kind_name,
                    act=act,
                    step_id=self._step_id,
                    outcome="confirmed",
                    outcome_detail=reason or "plan confirmed",
                    plan_revision_before=before,
                    plan_revision_after=before,
                    changed_fields=(),
                    reason=reason,
                    usage=usage,
                    latency_seconds=latency,
                    model=model,
                )
                self.calls.append(call)
                return call
            if parse_outcome != "changed":
                call = StrategicCall(
                    trigger=trigger.name,
                    priority=trigger.priority,
                    kind=kind_name,
                    act=act,
                    step_id=self._step_id,
                    outcome="invalid",
                    outcome_detail="invalid plan response",
                    plan_revision_before=before,
                    plan_revision_after=before,
                    changed_fields=(),
                    reason=reason,
                    usage=usage,
                    latency_seconds=latency,
                    model=model,
                    error=error,
                    response_excerpt=_excerpt(text),
                )
                self.calls.append(call)
                return call
            new_plan, changed_fields = merge_plan(self.plan, update or {})
            self.plan = new_plan
            if new_plan.revision != before:
                self.plan_history.append(
                    {
                        "revision": new_plan.revision,
                        "changes": list(changed_fields),
                        "trigger": trigger.name,
                        "reason": reason,
                    }
                )
            outcome = "changed" if new_plan.revision != before else "confirmed"
            call = StrategicCall(
                trigger=trigger.name,
                priority=trigger.priority,
                kind=kind_name,
                act=act,
                step_id=self._step_id,
                outcome=outcome,
                outcome_detail=(
                    f"revision {before} -> {new_plan.revision}"
                    if outcome == "changed"
                    else "no executable change"
                ),
                plan_revision_before=before,
                plan_revision_after=new_plan.revision,
                changed_fields=changed_fields,
                reason=reason,
                usage=usage,
                latency_seconds=latency,
                model=model,
            )
            self.calls.append(call)
            return call
        except PlanValidationError as exc:
            latency = float(
                getattr(response, "latency_seconds", time.perf_counter() - started)
            )
            usage = getattr(response, "usage", LLMUsage()) if response else LLMUsage()
            model = getattr(response, "model", None) if response else None
            call = StrategicCall(
                trigger=trigger.name,
                priority=trigger.priority,
                kind=kind_name,
                act=act,
                step_id=self._step_id,
                outcome="invalid",
                outcome_detail="plan validation failed",
                plan_revision_before=before,
                plan_revision_after=before,
                changed_fields=(),
                reason="",
                usage=usage,
                latency_seconds=latency,
                model=model,
                error=str(exc),
                response_excerpt=_excerpt(getattr(response, "text", "")) if response else None,
            )
            self.calls.append(call)
            return call
        except Exception as exc:  # noqa: BLE001 - episode must continue
            latency = time.perf_counter() - started
            usage = getattr(response, "usage", LLMUsage()) if response else LLMUsage()
            model = getattr(response, "model", None) if response else None
            call = StrategicCall(
                trigger=trigger.name,
                priority=trigger.priority,
                kind=kind_name,
                act=act,
                step_id=self._step_id,
                outcome="error",
                outcome_detail="strategic LLM call failed",
                plan_revision_before=before,
                plan_revision_after=before,
                changed_fields=(),
                reason="",
                usage=usage,
                latency_seconds=latency,
                model=model,
                error=str(exc),
            )
            self.calls.append(call)
            return call

    def _user_message(
        self,
        observation: str,
        kind_name: str,
        trigger: TriggerDecision,
        act: int,
        frame: Any,
    ) -> str:
        concept = self._concept_payload(frame)
        budget = {
            "max_calls_per_game": self.config.effective_max_calls,
            "used_calls": self.used_calls,
            "remaining_calls": max(
                0, self.config.effective_max_calls - self.used_calls
            ),
            "grid_version": GRID_VERSION,
        }
        if concept is not None:
            budget["concept_value"] = concept
        packet = self.packet_builder.build(
            trigger=trigger.name,
            priority=trigger.priority,
            detail=trigger.detail,
            act=act,
            kind_name=kind_name,
            step_id=self._step_id,
            observation=observation,
            plan=self.plan,
            execution_report=self.execution_report(),
            budget=budget,
        )
        self.last_packet = packet
        return (
            packet.render()
            + "\n\nReturn only the JSON plan update described by the system prompt. "
            "Do not return an action index. "
            "You may add an optional memory_candidates list of objects "
            "{\"text\",\"kind\",\"tags\",\"confidence\"}; these are proposals and "
            "only offline feedback can promote them."
        )

    def _record_memory_candidates(
        self, text: str, *, act: int, trigger: TriggerDecision
    ) -> list[str]:
        try:
            payload = _extract_json_object(text)
        except (ValueError, json.JSONDecodeError):
            return []
        raw = payload.get("memory_candidates")
        if raw is None:
            return []
        if isinstance(raw, Mapping):
            raw = [raw]
        if not isinstance(raw, list):
            return []
        ids: list[str] = []
        for candidate in raw[:8]:
            if not isinstance(candidate, Mapping):
                continue
            candidate_text = str(candidate.get("text", "")).strip()
            if not candidate_text:
                continue
            kind = str(candidate.get("kind", "strategic_lesson"))
            if kind not in {"run_fact", "episode_summary", "strategic_lesson", "skill_card"}:
                continue
            item = self.memory.propose(
                candidate_text,
                kind=kind,
                act=candidate.get("act", act),
                archetype=candidate.get("archetype", self.plan.archetype.primary),
                trigger=str(candidate.get("trigger", trigger.name)),
                tags=candidate.get("tags", ()),
                confidence=float(candidate.get("confidence", 0.35)),
                provenance="online_llm",
                step=self._step_id,
            )
            ids.append(item.item_id)
        return ids

    # ------------------------------------------------------------------- report
    def report(self) -> dict[str, Any]:
        triggers = Counter(call.trigger for call in self.calls)
        outcomes = Counter(call.outcome for call in self.calls)
        tokens = sum(call.usage.total_tokens for call in self.calls)
        return {
            "mode": self.config.mode,
            "fixed_plan": self.config.fixed_plan is not None,
            "initial_plan_hash": plan_hash(self.initial_plan),
            "max_calls_per_game": self.config.effective_max_calls,
            "configured_max_calls": self.config.max_calls_per_game,
            "reserve_for_mandatory": self.config.reserve_for_mandatory,
            "low_confidence_threshold": self.config.low_confidence_threshold,
            "calls": len(self.calls),
            "plan_revision": self.plan.revision,
            "plan_changes": max(0, len(self.plan_history) - 1),
            "plan_history": self.plan_history,
            "trigger_counts": dict(triggers),
            "call_outcomes": dict(outcomes),
            "skipped": self.skipped,
            "total_tokens": tokens,
            "grid_version": GRID_VERSION,
            "low_level_policy": self.low_level_name,
            "concept_model": (
                self.concept_model.as_dict()
                if self.concept_model is not None
                else None
            ),
            "concept_model_error": self.concept_model_error,
            "concept_last_win_probability": self._last_concept_win,
            "concept_trigger_count": self._concept_trigger_count,
            "execution_report": self.execution_report().as_dict(),
            "policy_router": self.router.report(),
            "memory": self.memory.report(),
            "memory_candidate_ids": list(self.memory_candidates),
            "skills": self.skills.report(),
            "last_packet": (
                self.last_packet.as_dict() if self.last_packet is not None else None
            ),
        }


def plan_hash(plan: RunPlan) -> str:
    payload = json.dumps(
        plan.to_dict(), sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _parse_response(
    text: str,
) -> tuple[str, Mapping[str, Any] | None, str, str | None]:
    """Return (reason, update, outcome, error)."""

    try:
        payload = _extract_json_object(text)
    except (ValueError, json.JSONDecodeError) as exc:
        return "", None, "invalid", f"response is not one JSON object: {exc}"
    if not isinstance(payload, Mapping):
        return "", None, "invalid", "response must be a JSON object"
    action = str(payload.get("action", "update")).strip().lower()
    reason = str(payload.get("reason", "")).strip()[:400]
    if action in {"no_change", "noupdate", "keep", "confirm", "none"}:
        return reason, None, "confirmed", None
    if action not in {"update", "revise"}:
        return reason, None, "invalid", f"unknown action {action!r}"
    update = payload.get("update")
    if update is None:
        update = payload.get("plan")
    if update is None:
        # Accept a bare section update as a convenience.
        update = {
            key: value
            for key, value in payload.items()
            if key in {"archetype", "deck", "route", "resources", "combat_stance", "review"}
        }
    if not isinstance(update, Mapping):
        return reason, None, "invalid", "update must be a JSON object"
    version = payload.get("schema_version")
    if version is not None and version != RUN_PLAN_SCHEMA_VERSION:
        return reason, None, "invalid", f"unsupported schema_version {version!r}"
    return reason, update, "changed", None


def _extract_json_object(text: str) -> Mapping[str, Any]:
    raw = text.strip()
    if raw.startswith("```"):
        lines = raw.splitlines()
        if lines:
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        raw = "\n".join(lines).strip()
    start = raw.find("{")
    if start < 0:
        raise ValueError("no JSON object found")
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(raw)):
        char = raw[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                payload = json.loads(raw[start : index + 1])
                if not isinstance(payload, Mapping):
                    raise ValueError("JSON value is not an object")
                return payload
    raise ValueError("unterminated JSON object")


def _excerpt(text: str, limit: int = 500) -> str:
    value = text.strip()
    return value if len(value) <= limit else value[: limit - 3] + "..."


def _act_index(frame: Any, renderer: Any) -> int:
    return int(frame.gvals[int(renderer.S.G.ACT_INDEX)])


def _hp_fraction(frame: Any, renderer: Any) -> float:
    S = renderer.S
    seats = frame.tables[int(S.Table.SEATS)].tolist()
    if not seats:
        return 0.0
    seat = seats[0]
    return int(seat[int(S.SeatCol.HP)]) / max(1, int(seat[int(S.SeatCol.MAX_HP)]))
