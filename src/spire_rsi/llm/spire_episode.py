"""Frozen-LLM public-observation episode loop for headless SpireHost."""

from __future__ import annotations

import json
import os
import sys
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

from ..baselines.spirenet import SpireNetRuntimePaths, _host_env
from ..config import REPO_ROOT, AppConfig, LLMConfig
from ..floor_progress import FloorProgress
from ..harness.runtime import compile_harness
from ..interfaces import HarnessArtifact
from ..llm.client import LLMRequestError, LLMResponse, LLMUsage, OpenAIChatClient
from ..protocol import (
    ACTION_SCHEMA_VERSION,
    DECISION_LOG_SCHEMA_VERSION,
    EPISODE_LOG_SCHEMA_VERSION,
    ActionFormatError,
    parse_json_action,
    validate_decision_record,
    validate_episode_summary,
)
from .macro import MacroPolicy
from .notes import compose_system_prompt, notes_metadata
from .spire_obs import (
    KIND_NAMES,
    PublicFrameRenderer,
    parse_action_response,
    validate_observation_mode,
)
from .strategy import StrategicCall, StrategicPolicy, StrategyConfig
from .value_search import ReplayValueSearch, StateValueModel

SYSTEM_PROMPT = (
    "You are playing Slay the Spire 2 (solo, Ascension 10) through a text interface. "
    "Choose the legal action that gives the highest chance to win the run. "
    "Use only the public state and ACTIONS list supplied in each turn.\n\n"
    "Reply with exactly one line and nothing else:\n"
    "ACTION <index>\n\n"
    "The index is the zero-based bracketed number in ACTIONS. Never invent an action, "
    "never explain, and never ask a question."
)

JSON_SYSTEM_PROMPT = (
    "You are playing Slay the Spire 2 (solo, Ascension 10) through a text interface. "
    "Choose the legal action that gives the highest chance to win the run. "
    "Use only the public state and ACTIONS list supplied in each turn.\n\n"
    "Reply with exactly one JSON object and nothing else:\n"
    f'{{"schema_version":"{ACTION_SCHEMA_VERSION}","action_index":0}}\n\n'
    "The index is the zero-based bracketed number in ACTIONS. The object has exactly "
    "the two shown fields; do not add a reason, markdown fences, or any other text."
)

REPAIR_PROMPT = (
    "That reply did not contain a valid action index. Reply with only "
    "ACTION <index>, using one of the shown brackets 0 through {last}."
)
JSON_REPAIR_PROMPT = (
    "That reply did not match the JSON action schema. Reply with only one JSON object: "
    f'{{{{"schema_version":"{ACTION_SCHEMA_VERSION}","action_index":<index>}}}}. '
    "Use an integer index from 0 through {last} and no extra fields."
)


def _parse_model_action(
    text: str, action_count: int, action_protocol: str
) -> int | None:
    if action_protocol == "json":
        try:
            return parse_json_action(text, action_count)
        except ActionFormatError:
            return None
    return parse_action_response(text, action_count)

RESULT_NAMES = {0: "IN_PROGRESS", 1: "WIN", 2: "LOSS", 3: "ABORTED"}


@dataclass
class EpisodeUsage:
    requests: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0
    total_tokens: int = 0
    llm_seconds: float = 0.0

    def add(self, usage: LLMUsage, seconds: float) -> None:
        self.requests += 1
        self.prompt_tokens += usage.prompt_tokens
        self.completion_tokens += usage.completion_tokens
        self.reasoning_tokens += usage.reasoning_tokens
        self.total_tokens += usage.total_tokens
        self.llm_seconds += seconds

    def as_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["llm_seconds"] = round(self.llm_seconds, 3)
        return data


def _chat(
    client: OpenAIChatClient,
    messages: list[dict[str, str]],
    *,
    max_tokens: int | None = None,
    reasoning_effort: str | None | object = ...,
    timeout_seconds: float | None = None,
) -> Any:
    """Call choices while keeping the client API easy to fake in tests."""

    kwargs: dict[str, Any] = {"max_tokens": max_tokens}
    if reasoning_effort is not ...:
        kwargs["reasoning_effort"] = reasoning_effort
    if timeout_seconds is not None:
        kwargs["timeout_seconds"] = timeout_seconds
    return client.chat(messages, **kwargs)


def run_llm_episode(
    app: AppConfig,
    paths: SpireNetRuntimePaths,
    *,
    character: str = "IRONCLAD",
    seed: int = 11,
    ascension: int = 10,
    max_decisions: int | None = None,
    llm_config: LLMConfig | None = None,
    client: OpenAIChatClient | None = None,
    output_log: Path | None = None,
    progress: Callable[[str], None] | None = None,
    max_bad_replies: int = 1,
    action_protocol: str = "json",
    notes: str | None = None,
    observation_mode: str | None = None,
    harness_artifact: HarnessArtifact | None = None,
    harness_arm: str | None = None,
    macro: MacroPolicy | None = None,
    strategy_config: StrategyConfig | None = None,
) -> dict[str, Any]:
    """Run one LLM-controlled episode and return a JSON-serializable record.

    The policy sees only the frame's public tables, legal-action rows, and the
    renderer's labels. Invalid replies are repaired once, then fall back to
    END_TURN (or the first legal action) and are counted.
    """

    if action_protocol not in {"json", "legacy_text"}:
        raise ValueError("action_protocol must be 'json' or 'legacy_text'")
    base_system_prompt = JSON_SYSTEM_PROMPT if action_protocol == "json" else SYSTEM_PROMPT
    notes_text = (notes or "").strip()
    if strategy_config is not None:
        if strategy_config.mode not in {"llm", "grid"}:
            raise ValueError("strategy_config.mode must be 'llm' or 'grid'")
        if macro is not None or harness_artifact is not None or notes_text:
            raise ValueError(
                "strategy_config is exclusive with macro, harness artifacts and notes"
            )
    if harness_artifact is None and harness_arm is not None:
        raise ValueError("harness_arm requires harness_artifact")
    if harness_artifact is not None and harness_arm is None:
        raise ValueError("harness_artifact requires harness_arm")
    if harness_artifact is not None and notes_text:
        raise ValueError("harness artifacts and bounded notes are mutually exclusive")
    harness = (
        compile_harness(
            harness_artifact,
            arm=harness_arm or "",
            base_system_prompt=base_system_prompt,
            observation_mode=observation_mode,
        )
        if harness_artifact is not None
        else None
    )
    effective_observation_mode = (
        harness.observation_mode if harness else (observation_mode or "default")
    )
    validate_observation_mode(effective_observation_mode)
    if effective_observation_mode == "full_public_cards" and notes_text:
        raise ValueError("full_public_cards cannot be combined with notes")
    system_prompt = (
        harness.system_prompt
        if harness is not None
        else compose_system_prompt(base_system_prompt, notes_text)
    )
    repair_prompt = (
        JSON_REPAIR_PROMPT if action_protocol == "json" else REPAIR_PROMPT
    )
    config = llm_config or app.llm
    renderer = PublicFrameRenderer(paths, observation_mode=effective_observation_mode)
    character_id = int(renderer.vocab.id("character", character.upper()))
    if str(paths.server_dir) not in sys.path:
        sys.path.insert(0, str(paths.server_dir))
    from spire.host import HostConfig, HostProcess  # type: ignore
    from spire.schema import G  # type: ignore

    if output_log is not None:
        output_log.parent.mkdir(parents=True, exist_ok=True)
        output_log.write_text("", encoding="utf-8")

    log_path = (
        REPO_ROOT / "artifacts" / "llm-eval"
        / f"SpireHost-{character.lower()}-{seed}-{os.getpid()}.stderr.log"
    )
    log_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        log_path.unlink()
    except FileNotFoundError:
        pass
    host_config = HostConfig(
        command=(str(paths.host_dist / "SpireHost.exe"), "--serve"),
        cwd=str(REPO_ROOT / "vendor" / "spirenet"),
        env=_host_env(paths.game_dir),
        start_timeout=180.0,
        reset_timeout=180.0,
        step_timeout=30.0,
        verify_hashes=True,
        expected_hashes=(renderer.vocab.hash, renderer.catalog.hash),
        name=f"llm-{character.lower()}-{seed}",
        transport="stdio",
        log_path=str(log_path),
    )

    limit = int(app.runtime.max_decisions if max_decisions is None else max_decisions)
    client = client or OpenAIChatClient(config)
    strategic = (
        StrategicPolicy(
            renderer,
            strategy_config,
            client=client,
            max_tokens=config.max_tokens,
            reasoning_effort=config.reasoning_effort,
            timeout_seconds=config.timeout_seconds,
        )
        if strategy_config is not None
        else None
    )
    usage = EpisodeUsage()
    started = time.perf_counter()
    reset_started = time.perf_counter()
    decision_time = 0.0
    host_step_time = 0.0
    decisions = 0
    invalid_replies = 0
    repair_requests = 0
    fallbacks = 0
    deterministic_decisions = 0
    rule_decisions = 0
    executor_proposals = 0
    executor_decisions = 0
    macro_llm_decisions = 0
    executor_seconds = 0.0
    grid_seconds = 0.0
    grid_decisions = 0
    strategy_calls = 0
    strategy_invalid_calls = 0
    prev_action = -1
    action_history: list[int] = []
    executor_req_id = 0
    first_action: int | None = None
    model_seen: str | None = None
    error: str | None = None
    floor_progress = FloorProgress()
    summary: dict[str, Any] = {
        "schema": "llm-episode-v1",
        "schema_version": EPISODE_LOG_SCHEMA_VERSION,
        "action_protocol": action_protocol,
        "policy": {
            "kind": (
                "llm_strategy_policy_grid"
                if strategic is not None and strategy_config is not None
                and strategy_config.mode == "llm"
                else "policy_grid"
                if strategic is not None
                else "llm_macro_hybrid"
                if macro is not None
                else f"llm_harness_{harness.arm.lower()}"
                if harness is not None
                else "llm_bounded_notes"
                if notes_text
                else "llm"
            ),
            "strategy_mode": strategy_config.mode if strategy_config is not None else None,
            "observation_mode": effective_observation_mode,
            "harness_version": harness.artifact_version if harness is not None else None,
            "model_requested": config.model,
            "reasoning_effort": config.reasoning_effort,
            "temperature": config.temperature,
            "max_tokens": config.max_tokens,
            "action_schema_version": (
                ACTION_SCHEMA_VERSION if action_protocol == "json" else "legacy-text"
            ),
        },
        "character": character.upper(),
        "character_id": character_id,
        "seed": seed,
        "ascension": ascension,
        "max_decisions": limit,
        "reset_flags": int(app.runtime.reset_flags),
        "host_dist": str(paths.host_dist),
        "game_dir": str(paths.game_dir),
        "decision_log": str(output_log) if output_log else None,
        "host_log": str(log_path),
        "decisions": 0,
        "first_action": None,
        "terminal": False,
        "completed": False,
        "truncated": False,
        "result": None,
        "result_name": "INCOMPLETE",
        "terminal_reason": None,
        "policy_decisions": None,
        "invalid_replies": 0,
        "repair_requests": 0,
        "fallbacks": 0,
        "deterministic_decisions": 0,
        "rule_decisions": 0,
        "macro_llm_decisions": 0,
        "executor_proposals": 0,
        "executor_decisions": 0,
        "grid_decisions": 0,
        "strategy_calls": 0,
        "strategy_invalid_calls": 0,
        "strategy": None,
        "macro": macro.metadata() if macro is not None else None,
        "error": None,
        "model_seen": None,
        "value_search": None,
        "notes": notes_metadata(notes_text),
        "harness": harness.metadata() if harness is not None else None,
        **floor_progress.as_summary_fields(),
    }

    frame: Any = None
    value_search: ReplayValueSearch | None = None
    try:
        with HostProcess(host_config) as host:
            if (
                strategic is not None
                and os.environ.get("SPIRE_GRID_VALUE_SEARCH", "").strip().lower()
                in {"1", "true", "yes", "on"}
            ):
                value_model_path = os.environ.get(
                    "SPIRE_STATE_VALUE_MODEL",
                    str(
                        REPO_ROOT
                        / "artifacts"
                        / "llm-eval"
                        / "state-value-clean-v1.json"
                    ),
                )
                value_search = ReplayValueSearch(
                    renderer,
                    StateValueModel.load(value_model_path),
                    host_config=replace(
                        host_config,
                        name=f"search-{character.lower()}-{seed}-{os.getpid()}",
                        log_path=None,
                    ),
                    seed=seed,
                    character_id=character_id,
                    ascension=ascension,
                    reset_flags=int(app.runtime.reset_flags),
                    top_k=int(
                        os.environ.get("SPIRE_GRID_VALUE_SEARCH_TOP_K", "2")
                    ),
                    max_decisions=int(
                        os.environ.get("SPIRE_GRID_VALUE_SEARCH_MAX_DECISIONS", "8")
                    ),
                    margin_threshold=float(
                        os.environ.get("SPIRE_GRID_VALUE_SEARCH_MARGIN", "2.0")
                    ),
                    min_value_gain=float(
                        os.environ.get(
                            "SPIRE_GRID_VALUE_SEARCH_MIN_GAIN", "0.02"
                        )
                    ),
                    rollout_steps=int(
                        os.environ.get("SPIRE_GRID_VALUE_SEARCH_ROLLOUT", "2")
                    ),
                )
            frame = host.reset(
                seed,
                [character_id],
                ascension=ascension,
                flags=int(app.runtime.reset_flags),
            )
            reset_time = time.perf_counter() - reset_started
            floor_progress.observe(int(frame.gvals[G.TOTAL_FLOOR]))
            while not frame.is_terminal and decisions < limit:
                kind = int(frame.gvals[G.KIND])
                step_id = int(frame.step_id)
                act = int(frame.gvals[G.ACT_INDEX]) + 1
                act_floor = int(frame.gvals[G.ACT_FLOOR])
                total_floor = int(frame.gvals[G.TOTAL_FLOOR])
                decision_started = time.perf_counter()
                render_started = time.perf_counter()
                observation, action_labels = renderer.render(frame)
                kind_name = KIND_NAMES.get(kind, str(kind))
                action_count = len(action_labels)
                if action_count == 0:
                    raise RuntimeError("host returned no legal actions")
                executor_proposal: int | None = None
                if macro is not None:
                    executor_req_id += 1
                    executor_started = time.perf_counter()
                    executor_proposal = macro.executor.select_action(
                        frame,
                        prev_action=prev_action,
                        req_id=executor_req_id,
                        game=f"macro-{character.lower()}-{seed}",
                        action_count=action_count,
                    )
                    executor_seconds += time.perf_counter() - executor_started
                    executor_proposals += 1
                render_time = time.perf_counter() - render_started
                grid_decision = None
                value_search_result = None
                strategy_call: StrategicCall | None = None
                if strategic is not None:
                    strategy_started = time.perf_counter()
                    grid_decision, strategy_call = strategic.choose(
                        frame, kind_name, observation, action_labels
                    )
                    grid_seconds += time.perf_counter() - strategy_started
                    grid_decisions += 1
                    if strategy_call is not None:
                        strategy_calls += 1
                        if strategy_call.outcome == "invalid":
                            strategy_invalid_calls += 1
                        usage.add(strategy_call.usage, strategy_call.latency_seconds)
                        if strategy_call.model:
                            model_seen = strategy_call.model
                request_started = time.perf_counter()
                tool_output = (
                    harness.tool_output(observation, action_labels)
                    if harness is not None and harness.tools
                    else ""
                )
                user_content = (
                    harness.user_content(observation, action_labels, kind_name)
                    if harness is not None
                    else observation
                )
                budget = harness.inference_budget(kind_name) if harness is not None else None
                requested_effort = (
                    budget.reasoning_effort
                    if budget is not None and budget.reasoning_effort is not None
                    else config.reasoning_effort
                )
                requested_max_tokens = (
                    budget.max_tokens
                    if budget is not None and budget.max_tokens is not None
                    else config.max_tokens
                )
                requested_timeout = (
                    budget.timeout_seconds
                    if budget is not None
                    else config.timeout_seconds
                    if strategic is not None
                    else None
                )
                forced_action = (
                    harness.select_forced_action(action_labels)
                    if harness is not None
                    else None
                )
                messages = [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_content},
                ]
                invalid_texts: list[dict[str, Any]] = []
                bad_for_this_decision = 0
                decision_source = "llm"
                fallback = False
                rule_id: str | None = None
                rule_decision = None
                use_llm = macro is None or macro.should_call_llm(kind_name)
                if forced_action is None and harness is not None:
                    rule_decision = harness.select_rule_action(
                        observation, action_labels, kind_name
                    )
                if strategic is not None:
                    assert grid_decision is not None
                    action = int(grid_decision.action)
                    decision_source = "policy_grid"
                    if value_search is not None and kind_name == "COMBAT":
                        value_search_result = value_search.choose(
                            action_history,
                            grid_decision,
                            strategic.plan,
                            expected_step_id=step_id,
                        )
                        if value_search_result is not None:
                            action = int(value_search_result.action)
                            decision_source = "policy_grid_value_search"
                    first_finish = "policy_grid"
                    first_text = ""
                    reply_text = ""
                    response = LLMResponse(
                        text="",
                        reasoning="",
                        model="",
                        finish_reason=first_finish,
                        usage=LLMUsage(),
                        latency_seconds=0.0,
                    )
                elif forced_action is not None or rule_decision is not None:
                    if forced_action is not None:
                        action = forced_action
                        decision_source = "harness_forced"
                        first_finish = "harness_forced"
                    else:
                        assert rule_decision is not None
                        action = rule_decision.index
                        rule_id = rule_decision.rule_id
                        decision_source = "harness_rule"
                        first_finish = "harness_rule"
                        rule_decisions += 1
                    deterministic_decisions += 1
                    first_text = ""
                    reply_text = ""
                    response = LLMResponse(
                        text="",
                        reasoning="",
                        model="",
                        finish_reason=first_finish,
                        usage=LLMUsage(),
                        latency_seconds=0.0,
                    )
                elif use_llm:
                    macro_llm_decisions += 1
                    response = _chat(
                        client,
                        messages,
                        max_tokens=requested_max_tokens,
                        reasoning_effort=requested_effort,
                        timeout_seconds=requested_timeout,
                    )
                    usage.add(response.usage, time.perf_counter() - request_started)
                    if response.model:
                        model_seen = response.model
                    action = _parse_model_action(
                        response.text, action_count, action_protocol
                    )
                    first_text = response.text
                    first_finish = response.finish_reason
                    if action is None:
                        invalid_texts.append(
                            {"text": response.text, "finish_reason": response.finish_reason}
                        )
                    reply_text = response.text
                    attempt = 0
                    while action is None and attempt < max_bad_replies:
                        attempt += 1
                        invalid_replies += 1
                        bad_for_this_decision += 1
                        repair_requests += 1
                        messages = messages + [
                            {"role": "assistant", "content": reply_text},
                            {
                                "role": "user",
                                "content": repair_prompt.format(last=action_count - 1),
                            },
                        ]
                        request_started = time.perf_counter()
                        response = _chat(
                            client,
                            messages,
                            max_tokens=requested_max_tokens,
                            reasoning_effort=requested_effort,
                            timeout_seconds=requested_timeout,
                        )
                        usage.add(response.usage, time.perf_counter() - request_started)
                        if response.model:
                            model_seen = response.model
                        reply_text = response.text
                        action = _parse_model_action(
                            reply_text, action_count, action_protocol
                        )
                        if action is None:
                            invalid_texts.append(
                                {
                                    "text": reply_text,
                                    "finish_reason": response.finish_reason,
                                }
                            )
                    if action is None:
                        invalid_replies += 1
                        bad_for_this_decision += 1
                        fallback = True
                        fallbacks += 1
                        action = 0
                        for idx, label in enumerate(action_labels):
                            if label == "END_TURN":
                                action = idx
                                break
                else:
                    if executor_proposal is None:
                        raise RuntimeError("macro policy has no executor proposal")
                    action = executor_proposal
                    decision_source = "macro_executor"
                    first_finish = "macro_executor"
                    first_text = ""
                    reply_text = ""
                    response = LLMResponse(
                        text="",
                        reasoning="",
                        model="",
                        finish_reason=first_finish,
                        usage=LLMUsage(),
                        latency_seconds=0.0,
                    )
                    executor_decisions += 1
                if first_action is None:
                    first_action = int(action)
                label = action_labels[action]
                step_started = time.perf_counter()
                prev_action = int(action)
                frame = host.step(int(action))
                action_history.append(int(action))
                floor_progress.observe(int(frame.gvals[G.TOTAL_FLOOR]))
                host_step_time += time.perf_counter() - step_started
                decision_time += time.perf_counter() - decision_started
                decisions += 1
                if output_log is not None:
                    record = {
                        "schema_version": DECISION_LOG_SCHEMA_VERSION,
                        "action_protocol": action_protocol,
                        "step": decisions,
                        "step_id": step_id,
                        "kind": kind,
                        "act": act,
                        "act_floor": act_floor,
                        "total_floor": total_floor,
                        "action": int(action),
                        "label": label,
                        "public_observation": observation,
                        "legal_actions": list(action_labels),
                        "response": reply_text,
                        "invalid_attempts": bad_for_this_decision,
                        "invalid_texts": invalid_texts,
                        "first_finish_reason": first_finish,
                        "fallback": fallback,
                        "decision_source": decision_source,
                        "reasoning_effort_requested": requested_effort,
                        "max_tokens_requested": requested_max_tokens,
                        "timeout_seconds_requested": requested_timeout,
                        "ledger": {
                            "prompt_tokens": response.usage.prompt_tokens,
                            "completion_tokens": response.usage.completion_tokens,
                            "reasoning_tokens": response.usage.reasoning_tokens,
                            "total_tokens": response.usage.total_tokens,
                            "latency_seconds": round(response.latency_seconds, 3),
                        },
                        "render_seconds": round(render_time, 4),
                    }
                    if harness is not None:
                        record["harness_version"] = harness.artifact_version
                        record["tool_output"] = tool_output
                    if rule_id is not None:
                        record["rule_id"] = rule_id
                    if strategic is not None:
                        if grid_decision is not None:
                            record["grid_decision"] = grid_decision.as_dict()
                        if value_search_result is not None:
                            record["value_search"] = value_search_result.as_dict()
                        record["plan_revision"] = strategic.plan.revision
                        if strategy_call is not None:
                            record["strategy_call"] = strategy_call.as_dict()
                    validate_decision_record(record)
                    with output_log.open("a", encoding="utf-8") as log_file:
                        log_file.write(json.dumps(record, ensure_ascii=False) + "\n")
                if progress is not None and (decisions % 10 == 0 or decisions == 1):
                    avg_llm = (
                        usage.llm_seconds / usage.requests if usage.requests else 0.0
                    )
                    progress(
                        f"step {decisions} kind={kind} action={action} {label[:80]} "
                        f"avg_llm={avg_llm:.2f}s "
                        f"tokens={usage.total_tokens}"
                    )
        summary["decisions"] = decisions
        summary["first_action"] = first_action
        summary["terminal"] = bool(frame is not None and frame.is_terminal)
        summary["completed"] = summary["terminal"]
        summary["truncated"] = not summary["terminal"]
        if frame is not None and frame.is_terminal:
            result = int(frame.result)
            summary["result"] = result
            summary["result_name"] = RESULT_NAMES.get(result, str(result))
            summary["terminal_reason"] = int(frame.gvals[G.TERMINAL_REASON])
            summary["policy_decisions"] = int(frame.gvals[G.POLICY_DECISIONS])
        summary["invalid_replies"] = invalid_replies
        summary["repair_requests"] = repair_requests
        summary["fallbacks"] = fallbacks
        summary["deterministic_decisions"] = deterministic_decisions
        summary["rule_decisions"] = rule_decisions
        summary["macro_llm_decisions"] = macro_llm_decisions
        summary["executor_proposals"] = executor_proposals
        summary["executor_decisions"] = executor_decisions
        summary["grid_decisions"] = grid_decisions
        summary["strategy_calls"] = strategy_calls
        summary["strategy_invalid_calls"] = strategy_invalid_calls
        summary["model_seen"] = model_seen
    except (LLMRequestError, Exception) as exc:  # noqa: BLE001 - retain partial accounting
        error = f"{type(exc).__name__}: {exc}"
        summary["error"] = error
        summary["decisions"] = decisions
        summary["first_action"] = first_action
        summary["invalid_replies"] = invalid_replies
        summary["repair_requests"] = repair_requests
        summary["fallbacks"] = fallbacks
        summary["deterministic_decisions"] = deterministic_decisions
        summary["rule_decisions"] = rule_decisions
        summary["macro_llm_decisions"] = macro_llm_decisions
        summary["executor_proposals"] = executor_proposals
        summary["executor_decisions"] = executor_decisions
        summary["grid_decisions"] = grid_decisions
        summary["strategy_calls"] = strategy_calls
        summary["strategy_invalid_calls"] = strategy_invalid_calls
        summary["model_seen"] = model_seen
        summary["host_log_tail"] = (
            log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-20:]
            if log_path.is_file()
            else []
        )

    if value_search is not None:
        summary["value_search"] = value_search.report()
        value_search.close()
    if strategic is not None:
        summary["strategy"] = strategic.report()
    summary.update(floor_progress.as_summary_fields())
    wall = time.perf_counter() - started
    summary["usage"] = usage.as_dict()
    summary["timing"] = {
        "wall_seconds": round(wall, 3),
        "reset_seconds": round(reset_time if "reset_time" in locals() else 0.0, 3),
        "host_step_seconds": round(host_step_time, 3),
        "executor_seconds": round(executor_seconds, 3),
        "grid_seconds": round(grid_seconds, 3),
        "decision_loop_seconds": round(decision_time, 3),
        "avg_llm_seconds": round(usage.llm_seconds / usage.requests, 3)
        if usage.requests
        else 0.0,
    }
    validate_episode_summary(summary)
    return summary
