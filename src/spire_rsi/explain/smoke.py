"""EX-S offline-by-default, full transcript and per-attempt accounting."""
from __future__ import annotations

import json
import math
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .questions import canonical_json, compose


@dataclass(frozen=True)
class ModelSpec:
    model: str = "scripted-fixture-v1"
    reasoning_effort: str = "fixture"
    temperature: float = 0.0
    max_tokens: int = 1200
    max_retries: int = 1


@dataclass(frozen=True)
class Budget:
    max_requests: int = 32
    max_total_tokens: int | None = None
    max_cost: float | None = None
    input_per_million: float | None = None
    output_per_million: float | None = None


@dataclass(frozen=True)
class Reply:
    text: str
    model: str
    finish_reason: str | None = "stop"
    usage: Mapping[str, int] | None = None


class FixtureProvider:
    """Scripted responses, never a model. Content is a test oracle, not evidence."""

    def __call__(self, request: Mapping[str, Any], spec: ModelSpec) -> Reply:
        case = json.loads(request["messages"][1]["content"])["case"]
        mode = request["mode"]
        top_key = request["top_key"]
        has_knowledge = bool(request["knowledge"])
        actions = [a for a in case["actions"] if a["action_key"] in request["visible_keys"]]
        label_to_text = {
            "涅奥的苦痛": ("即时输出并可能回收", "需要费用、弃牌与再出牌窗口",
                           "版本牌面明确且手牌允许时", "受抽牌顺序影响", "不能预设每回合兑现"),
            "寻龙尺": ("未来任务收益", "走问号可能错过战斗奖励",
                       "确认同一连续路线和剩余问号", "延迟兑现", "事件不是必然安全"),
            "橙型香盒": ("升级可立即改善基础牌", "失去其他开局奖励",
                         "必须核对实际可升级对象", "升级后确定生效", "不假定升级目标"),
            "黑暗之拥": ("已有消耗时提供抽牌", "开能力使首轮费用紧张",
                         "消耗足够且能先活下来", "消耗频率决定兑现", "慢热挤占防御"),
            "铁斩波": ("及时输出与防御", "永久占牌组位置",
                       "需要眼前战力时", "较少依赖消耗配合", "后期可能稀释循环"),
            "武装": ("提供即时格挡及升级机会", "花费费用和抽牌位置",
                     "有有效升级目标时", "依赖手中目标", "不预设升级对象"),
            "耸肩无视": ("较稳定的格挡与抽牌", "占用费用和牌位",
                         "本版本机制核实且需要防御时", "不要求敌人易伤", "回收不等于免费"),
            "巨像": ("条件成立可强化防御", "依赖敌人状态及费用",
                     "有稳定易伤来源且时序合适", "取决于易伤覆盖", "未兑现时可能不足"),
            "燃烧契约": ("消耗与循环选择", "当回合付费并损失被消耗牌",
                         "手中有合适代价并能承受来伤", "依赖手牌",
                         "不能把抽牌当作确定格挡"),
            "跳过": ("牌组不变，保持关键牌循环", "放弃本屏即时补强",
                     "当前战力能过下个硬战时", "不增加抽牌负担", "缺输出或防御时可能代价高"),
        }
        rows = []
        for action in actions:
            label = action["label"]
            benefit, cost, conditions, stability, risk = label_to_text.get(
                label, ("可能有用", "占用资源", "机制需核验", "未知", "资料不足")
            )
            rows.append({
                "action_key": action["action_key"], "label": label, "benefit": benefit,
                "cost": cost, "conditions": conditions, "stability": stability, "risk": risk,
            })
        top = next((r for r in rows if r["action_key"] == top_key), rows[0])
        selected = next((r for r in rows if r["action_key"] == request["hypothesis"]), top)
        plan_text = {
            "涅奥的苦痛": (
                "先补前几轮有效输出与格挡；若同版涅奥之怒为1费10伤、可回收弃牌，"
                "3费且有打击时可打击→涅奥之怒回收打击→再打击；"
                "手牌费用不明时不承诺连招。路线图和真实升级列表缺失，先核对 "
                "精英前战力、药水和火堆。"
            ),
            "寻龙尺": "先抓兑现前能独立生效的输出或格挡；核对连续路线，过不了硬战就止损改线。",
            "黑暗之拥": (
                "先补眼前格挡与输出；只有首轮能安全开能力且消耗足够才展开，"
                "不能只凭添柴断言权重偏好。"
            ),
            "耸肩无视": (
                "先补低费输出，保留费用应对来伤；涅奥之怒若可回收也需核算余费，"
                "相对巨像是否更优仍需交叉对照。"
            ),
            "巨像": "先核对易伤来源与能否先上易伤再防御，缺来源需补稳定格挡。",
        }.get(selected["label"], "先核对当前费用、来伤、可达路线；资料不足时给条件而非定论。")
        if mode == "streamer":
            body = "没有同版、同屏的实际主播选择记录，不能署名推断。"
            rows = []
        elif mode == "quick":
            body = f"固定原版首选{top['label']}。{top['benefit']}；{top['cost']}。{plan_text}"
            rows = [top]
        elif mode == "alternative":
            body = (
                f"保持原版首选{top['label']}，仅按假设选择{selected['label']}讨论后续。"
                f"{selected['label']}：{selected['benefit']}；代价是{selected['cost']}。"
                f"{plan_text}"
            )
            rows = [selected]
        else:
            body = f"固定原版首选{top['label']}。\n" + "\n".join(
                f"{r['label']}：{r['benefit']}；代价是{r['cost']}；兑现条件：{r['conditions']}；"
                f"稳定性：{r['stability']}；风险：{r['risk']}。"
                for r in rows
            ) + "\n下一步：" + plan_text
        if has_knowledge:
            reference = ("分别以跳过及最强竞品为参照"
                         if any(r["label"] == "跳过" for r in rows)
                         or any(a["label"] == "跳过" for a in actions)
                         else "比较三个开局奖励兑现前的机会成本")
            body += f"\n（预写条件示例）{reference}；缺干预只谈机制，不能归因原版。"
        route = None
        map_data = case.get("map", {})
        if mode == "alternative" and selected["label"] == "寻龙尺":
            witness = map_data.get("witness")
            if isinstance(witness, list) and witness:
                route = witness
                nodes = {node["id"]: node for node in map_data.get("nodes", [])}
                hard = [key for key in route if nodes[key]["kind"] == "ELITE"]
                branch_text = (
                    "第四个问号前必须经过精英；先补能即时生效的伤害/格挡，"
                    "核对药水、火堆和血量，承受不起就改线。"
                    if hard else "该连续路线的四个问号在精英前；赶问号会错过战斗奖励，"
                    "根据战损与药水止损，事件不保证安全。"
                )
                detail = "已知人工路线：" + "→".join(route) + "。" + branch_text
                body += "\n" + detail
                plan_text += detail
            elif map_data.get("reachable") == "no":
                bound = map_data.get("visible_path_bounds", {}).get("questions", [])
                if bound:
                    detail = (
                        f"已知单条完整路线最多 {bound[-1]} 个问号；"
                        "若还需4个，本幕无法按已知图完成，不能把不同支路相加。"
                        "不代表整局必然无法完成；先保当前战力。"
                    )
                    body += "\n" + detail
                    plan_text += detail
        plan = [{"text": plan_text, **({"route": route} if route else {})}] if (
            mode != "streamer"
        ) else []
        result = {
            "text": body,
            "recommendation": top_key,
            "claims": [],
            "comparisons": rows,
            "evidence_ids": [],
            "plan": plan,
        }
        # Simulated ledger intentionally distinct from any actual provider usage.
        raw = canonical_json(result)
        usage = {"prompt_tokens": 100, "completion_tokens": 30, "reasoning_tokens": 5,
                 "total_tokens": 130}
        return Reply(raw, spec.model, "stop", usage)


def _entry(
    tag: str, names: Sequence[tuple[str, str]], top: int, *,
    scene: str, deck: dict | None = None, player: dict | None = None,
    ranking: list[int] | None = None, map_data: dict | None = None,
) -> dict[str, Any]:
    from .public import project

    actions = []
    entities = {}
    for i, (canonical, label) in enumerate(names):
        if canonical == "SKIP":
            actions.append({"verb": "SKIP", "row": i, "legal": True})
        else:
            entities[canonical] = {"names": {"zh": label}}
            actions.append({
                "verb": "PICK_OFFER_CARD" if canonical.startswith("card:") else "CHOOSE_OPTION",
                "source": canonical, "instance": f"offer-{i}", "row": i, "legal": True,
            })
    if deck:
        for card in deck.get("cards", []):
            ident = card["canonical_id"]
            entities.setdefault(ident, {"names": {"zh": {
                "card:STOKE": "添柴", "card:NEOWS_FURY": "涅奥之怒",
            }.get(ident, ident)}})
    snapshot = {
        "case_id": f"dev-{tag}", "game_build": "fixture-1", "role": "IRONCLAD",
        "act": 1, "ascension": 10, "scene": scene, "actions": actions,
        "deck": deck, "player": player, "map": map_data,
    }
    case, mapping = project(snapshot, {"game_build": "fixture-1", "entities": entities})
    keys = [mapping[i] for i in range(len(names))]
    rank = ranking if ranking is not None else [top] + [i for i in range(len(names)) if i != top]
    teacher = {
        "schema": "ex.teacher/1", "case_id": case["case_id"], "layer": "client",
        "ordered_keys": [keys[i] for i in rank], "allowed_keys": keys, "banned": [],
        "forced_key": None, "top_key": keys[top], "scores": None,
        "score_reason": "raw_logits_not_supplied", "history_status": "unknown",
        "source_digest": None,
    }
    return {
        "case": case, "teacher": teacher, "split": "dev", "group_id": f"dev-group-{tag}",
        "source_template": tag[:2],
        "source": (
            "documented_partial_fixture" if tag == "T1"
            else "constructed_fixture_with_documented_synthetic_top" if tag == "T2"
            else "constructed_fixture"
        ),
        "teacher_source": (
            "CASES.md describes screenshot order; screenshot/frame not supplied"
            if tag == "T1" else (
                "old v6 acceptance: public synthetic frame CPU top Dark Embrace; "
                "remaining order illustrative, not a new inference" if tag == "T2"
                else "explicit illustrative order, NOT observed model choice"
            )
        ),
        "missing": "exact game build, original frame and complete teacher log absent",
    }


def demo_cases() -> list[dict[str, Any]]:
    """T1 documents the partial stated screen; T2/T3 use explicit invented labels."""
    return [
        _entry("T1", [
            ("relic:NEOWS_TORMENT", "涅奥的苦痛"),
            ("relic:DOWSING_ROD", "寻龙尺"),
            ("relic:POMANDER", "橙型香盒"),
        ], 0, scene="EVENT", deck={"status": "partial", "total": 11},
            player={"status": "partial", "hp": 64, "max_hp": 80, "gold": 99}),
        _entry("T2", [
            ("card:DARK_EMBRACE", "黑暗之拥"), ("card:IRON_WAVE", "铁斩波"),
            ("card:ARMAMENTS", "武装"), ("SKIP", "跳过"),
        ], 0, scene="CARD_REWARD", deck={"status": "partial",
            "cards": [{"canonical_id": "card:STOKE", "quantity": 1}]}),
        _entry("T3", [
            ("card:SHRUG_IT_OFF", "耸肩无视"), ("card:COLOSSUS", "巨像"),
            ("card:BURNING_PACT", "燃烧契约"), ("SKIP", "跳过"),
        ], 0, scene="CARD_REWARD", deck={"status": "partial",
            "cards": [{"canonical_id": "card:NEOWS_FURY", "quantity": 1}]}),
    ]


def _write_json(path: Path, obj: Any) -> None:
    with path.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=2) + "\n")


def _append(path: Path, obj: Any) -> None:
    with path.open("a", encoding="utf-8") as stream:
        stream.write(canonical_json(obj) + "\n")


def _read_reply(response: Any) -> Reply:
    # Accept our Reply, or an injected existing OpenAIChatClient response. Never
    # read/store 'reasoning', raw provider body, headers or API key.
    if isinstance(response, Reply):
        return response
    data = response if isinstance(response, Mapping) else None
    get = data.get if data is not None else lambda field, default=None: getattr(
        response, field, default
    )
    usage = get("usage")
    if usage is not None and not isinstance(usage, Mapping):
        usage = {k: getattr(usage, k, None) for k in (
            "prompt_tokens", "completion_tokens", "reasoning_tokens", "total_tokens",
        )}
    text = get("text")
    model = get("model")
    if not isinstance(text, str) or not isinstance(model, str):
        raise ValueError("invalid_provider_response")
    return Reply(text, model, get("finish_reason"), usage)


def _usage(raw: Mapping[str, Any] | None) -> dict[str, int | None]:
    result = {}
    for key in ("prompt_tokens", "completion_tokens", "reasoning_tokens", "total_tokens"):
        value = (raw or {}).get(key)
        result[key] = value if type(value) is int and value >= 0 else None
    return result


def _price(usage: Mapping, budget: Budget) -> float | None:
    if budget.input_per_million is None or budget.output_per_million is None:
        return None
    if usage["prompt_tokens"] is None or usage["completion_tokens"] is None:
        return None
    return (
        usage["prompt_tokens"] * budget.input_per_million
        + usage["completion_tokens"] * budget.output_per_million
    ) / 1_000_000


def _parse(body: str, request: Mapping[str, Any]) -> dict[str, Any]:
    from .records import loads

    body = body.strip()
    if body.startswith("```"):
        lines = body.splitlines()
        if len(lines) < 3 or lines[0].rstrip().casefold() != "```json" or lines[-1] != "```":
            raise ValueError("invalid_json_fence")
        body = "\n".join(lines[1:-1]).strip()
    value = loads(body)
    if not isinstance(value, dict):
        raise ValueError("answer_not_object")
    if not isinstance(value.get("text"), str) or not value["text"].strip():
        raise ValueError("empty_text")
    if value.get("recommendation") != request["top_key"]:
        raise ValueError("recommendation_changed")
    for key in ("claims", "comparisons", "evidence_ids", "plan"):
        if not isinstance(value.get(key), list):
            raise ValueError(f"missing_{key}")
    # Keep only public answer fields. The full visible raw text is stored
    # separately, but internal provider reasoning is never accessed.
    return {key: value[key] for key in (
        "text", "recommendation", "claims", "comparisons", "evidence_ids", "plan"
    )}


def _context(item: Mapping, arm: str) -> dict[str, Any]:
    from .audit import compare
    from .knowledge import manual_entries, retrieve

    audit = compare(item["case"], item["teacher"])
    if audit["status"] != "pass":
        raise ValueError("teacher_audit_failed")
    pool = item.get("knowledge_by_arm", {}).get(arm, item.get("knowledge"))
    if pool is None:
        pool = manual_entries() if arm == "EX2-manual" else []
    knowledge = retrieve(item["case"], pool, {"arm": arm, "max_tokens": 800, "max_items": 4})
    return {
        "arm": arm, "top_key": audit["top_key"], "answer_context": audit["answer_context"],
        "knowledge": knowledge,
    }


def run(
    cases: Sequence[Mapping[str, Any]], output_dir: str | Path, *,
    provider: Callable[[Mapping[str, Any], ModelSpec], Any] | None = None,
    context_factory: Callable[[Mapping[str, Any], str], Mapping] | None = None,
    budget: Budget | None = None, model: ModelSpec | None = None,
    clock: Callable[[], float] = time.perf_counter,
    response_source: str = "fixture", allow_live: bool = False,
    arms: Sequence[str] = ("EX0", "EX2-manual"),
    study: str = "EX-S",
) -> dict[str, Any]:
    """Run early comparison or 12-case dev study. Offline default; no auto network.

    Explicit live caller must supply a provider, approved budget and model
    specification, and pass allow_live. A live provider is not constructed here.
    """
    if study == "EX-S":
        if not 3 <= len(cases) <= 5 or tuple(arms) != ("EX0", "EX2-manual"):
            raise ValueError("EX-S_requires_3_to_5_cases_and_fixed_arms")
    elif study == "EX-09":
        if len(cases) != 12 or tuple(arms) != ("EX0", "EX1", "EX2"):
            raise ValueError("EX-09_requires_12_cases_and_fixed_arms")
    else:
        raise ValueError("unknown_study")
    if any(item.get("split") != "dev" for item in cases):
        raise ValueError("only_development_cases")
    if any(not item.get("group_id") for item in cases) or len({
        item.get("group_id") for item in cases
    }) != len(cases):
        raise ValueError("duplicate_base_groups")
    if response_source not in {"fixture", "real_model"}:
        raise ValueError("unsupported_response_source")
    if response_source == "real_model" and (
        not allow_live or provider is None or model is None or budget is None
        or budget.max_total_tokens is None
    ):
        raise ValueError("real_provider_budget_or_authorization_missing")
    if provider is not None and response_source == "fixture" and allow_live:
        raise ValueError("fixture_cannot_be_live")
    if response_source == "real_model" and any(
        item.get("source") not in {"public_capture", "public_import", "documented_partial"}
        for item in cases
    ):
        # Real-model-on-fixture must be a separate explicit experiment; never
        # pass scripted teacher choice off as measured SpireAdvisor response.
        raise ValueError("real_study_requires_public_teacher_labels")
    provider = provider or FixtureProvider()
    spec = model or ModelSpec()
    budget = budget or Budget()
    if type(budget.max_requests) is not int or budget.max_requests < 0:
        raise ValueError("invalid_request_budget")
    for value in (budget.max_cost, budget.input_per_million, budget.output_per_million):
        if value is not None and (not math.isfinite(value) or value < 0):
            raise ValueError("invalid_price_budget")
    if budget.max_total_tokens is not None and (
        type(budget.max_total_tokens) is not int or budget.max_total_tokens < 0
    ):
        raise ValueError("invalid_token_budget")
    if budget.max_cost is not None and (
        budget.input_per_million is None or budget.output_per_million is None
    ):
        raise ValueError("cost_budget_requires_prices")
    if spec.max_tokens <= 0 or spec.max_retries < 0:
        raise ValueError("invalid_model_limits")
    context_factory = context_factory or _context
    root = Path(output_dir)
    root.mkdir(parents=True, exist_ok=True)
    if any(root.iterdir()):
        raise FileExistsError("experiment_directory_not_empty")
    for folder in ("public", "restricted", "metrics", "reports"):
        (root / folder).mkdir()
    (root / "restricted" / "requests.jsonl").touch(exist_ok=False)
    (root / "reports" / "answers.jsonl").touch(exist_ok=False)
    _write_json(root / "manifest.json", {
        "schema": "ex.smoke_manifest/1", "study": study, "source": response_source,
        "model": vars(spec), "budget": vars(budget), "arms": list(arms),
        "planned_turns": len(cases) * len(arms) * 2,
        "note": (
            "fixture=scripted responses, not actual model quality"
            if response_source == "fixture"
            else "real model; source teacher metadata separately retained"
        ),
    })
    _write_json(root / "public" / "cases.json", [item["case"] for item in cases])
    _write_json(root / "restricted" / "teacher_metadata.json", [
        {k: item.get(k) for k in ("teacher", "source", "teacher_source", "group_id", "missing")}
        for item in cases
    ])
    answers = []
    attempts = []
    total_tokens = 0
    unknown_usage = 0
    total_cost = 0.0
    unknown_cost = 0
    blocked_count = 0
    budget_unknown = False
    stop_reason = None
    for item in cases:
        for arm in arms:
            context = dict(context_factory(item, arm))
            history: list[dict] = []
            for mode in ("quick", "compare"):
                context["history"] = history
                request = compose(item["case"], mode, context)
                request_id = f"{item['case']['case_id']}:{arm}:{mode}"
                logical_attempts = []
                text = None
                parsed = None
                error = None
                for attempt in range(spec.max_retries + 1):
                    # UTF-8 bytes upper proxy + output cap prevents starting an
                    # obviously over-budget request. Actual provider total is ledger.
                    upper_input = len(canonical_json(request["messages"]).encode("utf-8"))
                    if len(attempts) >= budget.max_requests:
                        stop_reason = "request_budget_exhausted"
                    elif budget_unknown:
                        stop_reason = "provider_usage_unknown_budget_cannot_continue"
                    elif budget.max_total_tokens is not None and (
                        total_tokens + upper_input + spec.max_tokens > budget.max_total_tokens
                    ):
                        stop_reason = "token_budget_exhausted"
                    elif budget.max_cost is not None and (
                        total_cost + (
                            upper_input * budget.input_per_million
                            + spec.max_tokens * budget.output_per_million
                        ) / 1_000_000 > budget.max_cost
                    ):
                        stop_reason = "cost_budget_exhausted"
                    if stop_reason:
                        error = stop_reason
                        break
                    issued = clock()
                    ledger: dict[str, Any] = {
                        "request_id": request_id, "attempt": attempt + 1,
                        "kind": "generation" if attempt == 0 else "repair",
                        "source": response_source, "model_requested": spec.model,
                        "reasoning_effort": spec.reasoning_effort,
                        "temperature": spec.temperature, "max_tokens": spec.max_tokens,
                        "request": request["messages"],
                        "model_seen": None, "finish_reason": None, "raw_response": None,
                        "usage": _usage(None), "cost": None, "status": "fail",
                    }
                    try:
                        reply = _read_reply(provider(request, spec))
                        ledger.update(
                            model_seen=reply.model, finish_reason=reply.finish_reason,
                            raw_response=reply.text, usage=_usage(reply.usage),
                        )
                        ledger["cost"] = _price(ledger["usage"], budget)
                        if reply.finish_reason != "stop":
                            raise ValueError("not_complete_finish")
                        if response_source == "real_model" and reply.model != spec.model:
                            raise ValueError("model_version_mismatch")
                        parsed = _parse(reply.text, request)
                        ledger["status"] = "pass"
                        text = parsed["text"]
                    except Exception as exc:  # Keep failed request accounting, no raw secrets.
                        error = str(exc) if isinstance(exc, ValueError) and str(exc) in {
                            "not_complete_finish", "model_version_mismatch", "answer_not_object",
                            "empty_text", "recommendation_changed", "missing_claims",
                            "missing_comparisons", "missing_evidence_ids", "missing_plan",
                            "invalid_provider_response",
                        } else type(exc).__name__
                        ledger["error"] = error
                    ledger["elapsed_seconds"] = max(0.0, clock() - issued)
                    attempts.append(ledger)
                    logical_attempts.append(ledger)
                    _append(root / "restricted" / "requests.jsonl", ledger)
                    usage = ledger["usage"]
                    if usage["total_tokens"] is None:
                        unknown_usage += 1
                        if budget.max_total_tokens is not None:
                            budget_unknown = True
                    else:
                        total_tokens += usage["total_tokens"]
                    if ledger["cost"] is None:
                        unknown_cost += 1
                        if budget.max_cost is not None:
                            budget_unknown = True
                    else:
                        total_cost += ledger["cost"]
                    if text is not None:
                        break
                    request = {
                        **request,
                        "messages": [
                            *request["messages"],
                            {"role": "user", "content": (
                                "上一请求未形成合规完整 JSON；保持原版首选，"
                                "重新输出完整正文和结构字段。"
                            )},
                        ],
                    }
                if text is None:
                    # Fallback is not a model answer; do not pretend quality.
                    blocked_count += int(not logical_attempts or bool(stop_reason))
                    parsed = {
                        "text": "原版推荐保持不变；解释暂不可用，未生成有效模型回答。",
                        "recommendation": request["top_key"], "claims": [], "comparisons": [],
                        "evidence_ids": [], "plan": [],
                    }
                answer = {
                    "schema": "ex.answer/1", "case_id": item["case"]["case_id"],
                    "group_id": item["group_id"], "arm": arm, "mode": mode,
                    "visible_keys": request["visible_keys"], **parsed,
                    "response_source": response_source if text is not None else "fallback",
                    "case_source": item["source"], "teacher_source": item["teacher_source"],
                    "knowledge": request["knowledge"],
                    "knowledge_ledger": request["knowledge_ledger"],
                    "status": "pass" if text is not None else "blocked" if stop_reason else "fail",
                    "error": None if text is not None else error,
                    "request_ids": [f"{request_id}:{x['attempt']}" for x in logical_attempts],
                    "latency": {
                        "proxy_seconds": sum(x["elapsed_seconds"] for x in logical_attempts),
                        "display_first_verified_seconds": None,
                    },
                    "requests": len(logical_attempts),
                }
                _append(root / "reports" / "answers.jsonl", answer)
                answers.append(answer)
                if text is not None:
                    history.append(answer)
    from .evaluate import screen

    checks = []
    for item in cases:
        expected = item["teacher"]["top_key"]
        for arm in arms:
            pair = [a for a in answers if a["case_id"] == item["case"]["case_id"]
                    and a["arm"] == arm]
            checks.append(screen({"answers": pair}, {
                "case": item["case"], "top_key": expected,
                "allowed_keys": item["teacher"]["allowed_keys"],
            }))
    _write_json(root / "metrics" / "l1.json", checks)
    transcript = root / "reports" / "transcript.md"
    with transcript.open("x", encoding="utf-8") as stream:
        stream.write(f"# {study} 完整对照（{response_source}）\n\n")
        stream.write("fixture 为人工预写替身，不是模型回答；不据此判断质量提升。\n\n")
        for answer in answers:
            stream.write(
                f"## {answer['case_id']} / {answer['arm']} / {answer['mode']}\n\n"
                f"来源：{answer['case_source']}；教师：{answer['teacher_source']}\n\n"
                f"状态：{answer['status']}；请求：{answer['requests']}；"
                f"代理耗时：{answer['latency']['proxy_seconds']:.6f}s\n\n"
                "实际注入条目：\n\n"
                f"{canonical_json(answer['knowledge'])}\n\n"
                "完整正文：\n\n"
                f"{answer['text']}\n\n"
            )
    summary = {
        "schema": "ex.smoke_summary/1", "study": study, "source": response_source,
        "flow_status": "pass" if all(a["status"] == "pass" for a in answers) else "fail",
        "real_effect_status": "blocked" if response_source == "fixture" else "not_run",
        "real_effect_reason": "no approved real model call or original frames" if (
            response_source == "fixture"
        ) else "requires independent human comparison",
        "cases": len(cases), "fixture_cases": sum(
            "fixture" in item["source"] for item in cases
        ),
        "fixture_source_templates": len({
            item.get("source_template", item["case"]["case_id"]) for item in cases
            if "fixture" in item["source"]
        }),
        "real_independent_groups": 0 if response_source == "fixture" else None,
        "planned_turns": len(cases) * len(arms) * 2,
        "completed_turns": sum(a["status"] == "pass" for a in answers),
        "blocked_turns": blocked_count,
        "failed_turns": sum(a["status"] == "fail" for a in answers),
        "request_count": len(attempts),
        "real_request_count": len(attempts) if response_source == "real_model" else 0,
        "fixture_request_count": len(attempts) if response_source == "fixture" else 0,
        "known_total_tokens": total_tokens, "unknown_usage_requests": unknown_usage,
        "usage_source": "simulated" if response_source == "fixture" else "provider",
        "known_cost": total_cost if not unknown_cost else None,
        "unknown_cost_requests": unknown_cost,
        "actual_spend": 0.0 if response_source == "fixture" else None,
        "stop_reason": stop_reason, "l1": checks,
        "artifacts": {
            "manifest": "manifest.json", "public_cases": "public/cases.json",
            "requests": "restricted/requests.jsonl", "answers": "reports/answers.jsonl",
            "teacher_metadata": "restricted/teacher_metadata.json",
            "transcript": "reports/transcript.md", "checks": "metrics/l1.json",
        },
    }
    _write_json(root / "metrics" / "summary.json", summary)
    return summary


def _opening_map(kind: str) -> dict[str, Any] | None:
    if kind == "D":
        return None
    if kind == "C":
        nodes = [{"id": "n0", "row": 0, "col": 0, "kind": "START"}]
        edges = []
        for prefix, count, col in (("a", 3, 0), ("b", 2, 1)):
            previous = "n0"
            for i in range(1, count + 1):
                key = f"{prefix}{i}"
                nodes.append({"id": key, "row": i, "col": col, "kind": "QUESTION"})
                edges.append([previous, key])
                previous = key
    else:
        route = (
            ["QUESTION", "QUESTION", "QUESTION", "QUESTION", "ELITE", "CAMPFIRE"]
            if kind == "A" else
            ["QUESTION", "QUESTION", "QUESTION", "ELITE", "QUESTION", "CAMPFIRE"]
        )
        nodes = [{"id": "n0", "row": 0, "col": 0, "kind": "START"}] + [
            {"id": f"n{i}", "row": i, "col": 0, "kind": value}
            for i, value in enumerate(route, 1)
        ]
        edges = [[f"n{i}", f"n{i+1}"] for i in range(len(route))]
    return {
        "status": "complete", "current": "n0", "nodes": nodes, "edges": edges,
        "quest": {"total": 4, "completed": 0, "count_source": "public_quest"},
    }


def opening_map_cases() -> list[dict[str, Any]]:
    """CASES T1 A-D maps; entirely synthetic. Fixed top is question-only."""
    cases = []
    for kind in "ABCD":
        item = _entry("T1" + kind, [
            ("relic:NEOWS_TORMENT", "涅奥的苦痛"), ("relic:DOWSING_ROD", "寻龙尺"),
            ("relic:POMANDER", "橙型香盒"),
        ], 0, scene="EVENT", deck={"status": "partial", "total": 11},
            player={"status": "partial", "hp": 64, "max_hp": 80, "gold": 99},
            map_data=_opening_map(kind))
        item["teacher_source"] = "synthetic map; fixed original choice for explanation only"
        item["source"] = "constructed_fixture_map_variant"
        cases.append(item)
    return cases


def demo_study_cases() -> list[dict[str, Any]]:
    """Twelve synthetic request envelopes (three source templates; zero true groups).

    Only exercises EX-09's 72-turn accounting. Not admissible as 12 measured
    independent groups or formal evidence, and never sent to a real provider.
    """
    from copy import deepcopy

    from .knowledge import manual_entries

    items = opening_map_cases()
    for base in demo_cases()[1:]:
        for variant in range(4):
            item = deepcopy(base)
            case = item["case"]
            tag = f"{case['case_id']}-env{variant}"
            case["case_id"] = tag
            item["teacher"]["case_id"] = tag
            item["group_id"] = f"fixture-envelope-{tag}"
            item["source"] = "constructed_fixture_template_variant"
            item["teacher_source"] = "illustrative ranking; no new measured teacher response"
            case["player"] = {
                "status": "partial", "source": "public_snapshot",
                "reason": "synthetic_resource_variant", "hp": 32 + variant * 8, "max_hp": 80,
            }
            items.append(item)
    for item in items:
        # Plain EX1 note, conditional EX2 note from the same manual materials.
        conditional = manual_entries()
        ordinary = deepcopy(conditional)
        for note in ordinary:
            note.update(conditions="常用经验，需按本版核验", exceptions="具体情况另看",
                        limitations="人工普通笔记，不是权重推理",
                        next_step="结合局势判断", stop_condition="信息不足时暂缓判断")
        item["knowledge_by_arm"] = {"EX1": ordinary, "EX2": conditional}
    return items


def run_followups(output_dir: str | Path) -> dict[str, Any]:
    """Offline extension, separate from EX-S's twelve base pair rounds."""
    root = Path(output_dir)
    root.mkdir(parents=True, exist_ok=True)
    if any(root.iterdir()):
        raise FileExistsError("experiment_directory_not_empty")
    for folder in ("public", "restricted", "metrics", "reports"):
        (root / folder).mkdir()
    t1, t2, _ = demo_cases()
    chooser = t1["case"]["actions"][1]["action_key"]
    sequence = [
        (t1, "quick", None), (t1, "compare", None), (t1, "streamer", None),
        (t1, "alternative", chooser),
        # Keep the stale assumption in context to demonstrate screen isolation.
        (t2, "quick", chooser),
    ]
    maps = opening_map_cases()
    sequence.extend((item, "alternative", item["case"]["actions"][1]["action_key"])
                    for item in maps)
    _write_json(root / "manifest.json", {
        "schema": "ex.followups_manifest/1", "source": "fixture", "planned_turns": len(sequence),
        "note": "synthetic followups and maps; not base EX-S rounds or independent observations",
    })
    unique = {item["case"]["case_id"]: item for item, _, _ in sequence}
    _write_json(root / "public" / "cases.json", [item["case"] for item in unique.values()])
    _write_json(root / "restricted" / "teacher_metadata.json", [
        {"teacher": item["teacher"], "teacher_source": item["teacher_source"]}
        for item in unique.values()
    ])
    history: list[dict] = []
    ledger = []
    checks = []
    provider = FixtureProvider()
    old_case = t1["case"]["case_id"]
    for item, mode, assumed in sequence:
        case = item["case"]
        context = _context(item, "EX2-manual")
        context["history"] = history
        if assumed is not None:
            context["assumed_key"] = assumed
            context["assumption_case_id"] = case["case_id"] if mode == "alternative" else old_case
        request = compose(case, mode, context)
        started = time.perf_counter()
        reply = provider(request, ModelSpec())
        elapsed = time.perf_counter() - started
        answer = {
            "schema": "ex.answer/1", "case_id": case["case_id"], "arm": "EX2-manual", "mode": mode,
            "status": "pass", "visible_keys": request["visible_keys"],
            **_parse(reply.text, request),
            "response_source": "fixture", "hypothesis": request["hypothesis"],
            "case_source": item["source"], "teacher_source": item["teacher_source"],
            "knowledge": request["knowledge"], "knowledge_ledger": request["knowledge_ledger"],
            "latency": {"proxy_seconds": elapsed, "display_first_verified_seconds": None},
        }
        _append(root / "restricted" / "requests.jsonl", {
            "case_id": case["case_id"], "mode": mode, "source": "fixture",
            "messages": request["messages"], "raw_response": reply.text, "usage": reply.usage,
            "elapsed_seconds": elapsed, "cost": None, "status": "pass",
        })
        _append(root / "reports" / "answers.jsonl", answer)
        history.append(answer)
        ledger.append({
            "case_id": case["case_id"], "mode": mode, "hypothesis": request["hypothesis"],
            "history_messages": len(request["messages"]) - 3,
            "source": "fixture", "usage": reply.usage,
        })
        from .evaluate import screen

        checks.append(screen({"answers": [answer]}, {
            "case": case, "top_key": context["top_key"],
            "allowed_keys": item["teacher"]["allowed_keys"],
        }))
    with (root / "reports" / "transcript.md").open("x", encoding="utf-8") as stream:
        stream.write("# 独立追加追问、地图变体替身原文\n\n非真实模型回复。\n\n")
        for answer in history:
            stream.write(f"## {answer['case_id']} / {answer['mode']}\n\n{answer['text']}\n\n")
    summary = {
        "schema": "ex.followups_summary/1", "source": "fixture", "requests": len(ledger),
        "real_requests": 0, "actual_spend": 0.0, "real_status": "blocked",
        "flow_status": "pass" if all(x["deterministic_gate"] == "pass" for x in checks) else "fail",
        "known_simulated_total_tokens": sum(row["usage"]["total_tokens"] for row in ledger),
        "screen_switch_cleared": ledger[4]["hypothesis"] is None and
        ledger[4]["history_messages"] == 0,
        "streamer_evidence_absent": "没有" in history[2]["text"],
        "map_variants": [{
            "case_id": a["case_id"], "plan": a["plan"], "source": "fixture",
        } for a in history[5:]],
        "ledger": ledger, "l1": checks,
    }
    _write_json(root / "metrics" / "summary.json", summary)
    return summary
