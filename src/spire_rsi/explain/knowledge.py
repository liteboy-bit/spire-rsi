"""Bounded, deterministic retrieval from a caller-approved knowledge pool.

This module does not read a teacher store, evaluator, file, or network. The
caller must first apply its split manifest and pass only the allowed pool.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping, Sequence
from copy import deepcopy
from datetime import datetime
from typing import Any


def _norm(value: Any) -> str:
    return "".join(character for character in str(value).casefold() if character.isalnum())


def _manual(
    identifier: str,
    topics: list[str],
    condition: str,
    fact: str,
    exception: str,
    next_step: str,
    stop: str,
) -> dict[str, Any]:
    return {
        "schema": "ex.evidence/1",
        "evidence_id": identifier,
        "case_id": None,
        "scope": "mechanism",
        "version": "conditional_local_rules",
        "role": "IRONCLAD",
        "competitors": topics,
        "match_any": True,
        "conditions": condition,
        "resource_limits": {},
        "facts": fact,
        "delta": None,
        "exceptions": exception,
        "limitations": "人工条件提示；核对本版机制，不是同屏干预或教师归因。",
        "next_step": next_step,
        "stop_condition": stop,
        "status": "valid",
        "parent_version": "manual-v1",
        "independent_groups": 0,
        "support": 0,
        "opposite": 0,
        "unchanged": 0,
        "invalid": 0,
        "source": "manual_condition",
        "source_split": "development",
        "source_case_ids": [],
        "source_group_ids": [],
    }


def manual_entries() -> list[dict[str, Any]]:
    """General conditional mechanisms, never current-case labels or observations."""
    return [
        _manual(
            "manual-opening-tradeoffs",
            [
                "relic:NEOWS_TORMENT", "涅奥的苦痛", "card:NEOWS_FURY", "涅奥之怒",
                "relic:DOWSING_ROD", "寻龙尺", "relic:POMANDER", "橙型香盒",
            ],
            "限同版可核实的手牌、费用、升级差值和地图。",
            "若回收牌1费10伤，3费可打击→回收→重打；升级按差值，任务按相连路径。",
            "高费牌或未知手牌不保证重打；不可跨支路数问号；事件非安全房。",
            "比较兑现前战损、奖励代价，先补即时伤防。",
            "缺图或升级列表只给条件；硬战前战力不足止损改线。",
        ),
        _manual(
            "manual-exhaust-power",
            ["card:DARK_EMBRACE", "黑暗之拥"],
            "核对本版能力费用、消耗来源和触发频率。",
            "能力需支付启动费用；收益依赖后续消耗与抽牌能否利用。",
            "单张配合不保证首轮兑现；等张替换与无关删牌需区分。",
            "把眼前伤害/格挡和能力启动回合一起比较。",
            "硬战前来不及启动时，不以未来配合替代本轮战力。",
        ),
        _manual(
            "manual-hand-exchange-offer",
            ["card:STOKE", "添柴"],
            "核对本版文字与当回合能先使用的手牌。",
            "若添柴消耗当前手牌并随机补牌，先打出的牌不会一起换走。",
            "新抽到的随机牌不能作为确定格挡；抓到手段不等于已拥有它。",
            "比较留存关键牌和消耗换牌的机会成本。",
            "如果必须保留手中某张牌，先算付费后是否还能使用。",
        ),
        _manual(
            "manual-block-vulnerable",
            ["card:SHRUG_IT_OFF", "耸肩无视", "card:COLOSSUS", "巨像"],
            "核对本版格挡、回收、易伤触发条件和费用。",
            "分别比较稳定格挡、依赖敌人状态的收益和回收时剩余费用。",
            "共同收益不能解释两牌排序；只有对跳过上升不构成两牌相对改善。",
            "按当前缺口补稳定易伤、费用安排或即时伤防。",
            "敌人状态未知时不保证条件收益。",
        ),
    ]


def _aslist(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value]


def _candidate_tags(case: Mapping[str, Any]) -> set[str]:
    result = set()
    for action in case.get("actions") or []:
        if not isinstance(action, Mapping) or action.get("legal") is not True:
            continue
        # If a typed source is present its translated display name cannot
        # override its identity. Label-only legacy fixtures remain supported.
        source = action.get("source")
        if isinstance(source, Mapping):
            source = source.get("canonical_id") or source.get("id")
        legacy_label = () if isinstance(source, str) and ":" in source else ("label",)
        for field in ("action_key", "source", *legacy_label, "verb", "target"):
            value = action.get(field)
            if isinstance(value, Mapping):
                result.update(
                    _norm(value.get(name)) for name in ("canonical_id", "id", "label")
                    if value.get(name)
                )
                value = value.get("canonical_id") or value.get("id")
            if isinstance(value, str):
                result.add(_norm(value))
                result.add(_norm(value.rsplit(":", 1)[-1]))
    return result


def _match(tag: Any, candidates: set[str]) -> bool:
    wanted = _norm(tag)
    if not wanted:
        return False
    # Exact match for canonical identities, and for text aliases that carry
    # a prefix/suffix such as the verb, upgrade or translated target.
    return wanted in candidates or (
        any("\\u4e00" <= character <= "\\u9fff" for character in wanted)
        and len(wanted) >= 2 and any(wanted in c for c in candidates)
    )


def _lookup(case: Mapping[str, Any], path: str) -> Any:
    current: Any = case
    for key in path.split("."):
        if not isinstance(current, Mapping) or key not in current:
            return None
        current = current[key]
    return current


def _constraint(value: Any, requirement: Any) -> bool | None:
    if value is None:
        return None
    if not isinstance(requirement, Mapping):
        return value == requirement
    if "eq" in requirement and value != requirement["eq"]:
        return False
    if "in" in requirement and value not in requirement["in"]:
        return False
    for name in ("min", "max"):
        if name in requirement:
            limit = requirement[name]
            if (
                isinstance(value, bool) or not isinstance(value, (int, float))
                or isinstance(limit, bool) or not isinstance(limit, (int, float))
                or not math.isfinite(value) or not math.isfinite(limit)
            ):
                return None
            if name == "min" and value < limit or name == "max" and value > limit:
                return False
    return True


def _version_match(entry: Mapping[str, Any], case: Mapping[str, Any]) -> bool:
    version = entry.get("version")
    if version == "conditional_local_rules":
        return entry.get("source") == "manual_condition" and entry.get("scope") == "mechanism"
    if isinstance(version, Mapping):
        # Every required fingerprint must be supplied in the case.
        return bool(version) and all(
            case.get(key) == val and val is not None for key, val in version.items()
        )
    return version is not None and version in (
        case.get("version"), case.get("game_build"), case.get("game_version"),
    )


def _private_provenance(
    entry: Mapping[str, Any], case: Mapping[str, Any], excluded: set[str],
) -> str | None:
    if entry.get("source_split") in {"test", "gold", "sealed", "meta-test", "meta-val"}:
        return "sealed_or_evaluation_material"
    if entry.get("source") in {"teacher_answer", "answer", "judge", "test", "private"}:
        return "forbidden_source"
    source_cases = set(_aslist(entry.get("source_case_ids")))
    if entry.get("case_id") is not None:
        source_cases.add(entry["case_id"])
    if source_cases & (excluded | {case.get("case_id")}):
        return "same_origin_case"
    source_groups = set(_aslist(entry.get("source_group_ids")))
    if entry.get("group_id") is not None:
        source_groups.add(entry["group_id"])
    case_groups = {
        case[k] for k in ("group_id", "split_group", "run_group", "template_group", "variant_group")
        if case.get(k) is not None
    }
    if source_groups & case_groups:
        return "same_origin_group"
    return None


def _public(entry: Mapping[str, Any]) -> dict[str, Any]:
    # Expose descriptive evidence only, not source case/group/split identifiers,
    # restricted teacher records, file names, scores or answer text.
    fields = (
        "evidence_id", "evidence_ids", "scope", "conditions", "facts", "exceptions",
        "limitations",
        "next_step", "stop_condition", "anomaly_status",
    )
    return {key: deepcopy(entry[key]) for key in fields if entry.get(key) is not None}


def _render(entries: Sequence[Mapping[str, Any]]) -> str:
    if not entries:
        return ""
    return "补充条件知识（先核对本屏，不改原版首选）：\n" + "\n".join(
        json.dumps(_public(entry), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        for entry in entries
    )


def _downgrade(entry: dict[str, Any], reason: str) -> dict[str, Any] | None:
    summary = entry.get("mechanism_summary")
    if not isinstance(summary, str) or not summary.strip():
        return None
    if entry.get("scope") == "risk":
        return None
    # Local score statements, estimates, and source-specific plans must not
    # sneak into a generic mechanism on a different competitor set.
    result = {
        "evidence_id": entry["evidence_id"],
        "scope": "mechanism",
        "facts": summary,
        "conditions": "仅按本版客观机制重新核对",
        "limitations": f"{reason}；不能外推原版排序、分差或后果。",
    }
    if entry.get("mechanism_exception"):
        result["exceptions"] = entry["mechanism_exception"]
    return result


def grade_anomaly(proof: Mapping[str, Any]) -> str:
    """Constrain P1/risk claims to their demonstrated evidence level."""
    local = (
        proof.get("deterministic_rule_proof") is True
        or proof.get("same_start_reproducible_alternative") is True
    )
    if not local:
        return "suspected_anomaly"
    if (
        proof.get("independent_holdout_replication") is True
        and proof.get("versions_match") is True
        and proof.get("guards_match") is True
        and proof.get("human_review") is True
    ):
        return "known_teacher_blindspot"
    return "verified_anomaly"


_FORBIDDEN_KEYS = {
    "raw_frame", "frame_payload", "payload", "seed", "rng_seed", "hidden_state",
    "api_key", "authorization", "credentials", "private_chat", "provider_key",
    "teacher", "scores", "logits", "restricted_mapping", "row_to_key",
}
_PRIVATE_TEXT = re.compile(
    r"(?i)(?:[A-Za-z]:[\\\\/](?:Users|projects|agentSec)|"
    r"/(?:home|Users|workspace)/|(?:api[_ -]?key|authorization)\s*[:=]\s*\S+|"
    r"Bearer\s+[A-Za-z0-9._-]{16,}|rng[_ -]?seed\s*[:=]\s*\d+)"
)


def _restricted(value: Any) -> bool:
    if isinstance(value, Mapping):
        return any(str(key).casefold() in _FORBIDDEN_KEYS or _restricted(item)
                   for key, item in value.items())
    if isinstance(value, (list, tuple)):
        return any(_restricted(item) for item in value)
    return isinstance(value, str) and _PRIVATE_TEXT.search(value) is not None


def _expired(entry: Mapping[str, Any], as_of: Any) -> bool:
    expiry = entry.get("expiry") or entry.get("expires_at")
    if entry.get("expired") is True:
        return True
    if expiry is None:
        return False
    try:
        end = datetime.fromisoformat(expiry.replace("Z", "+00:00"))
        current = datetime.fromisoformat(as_of.replace("Z", "+00:00"))
        return end.tzinfo is None or current.tzinfo is None or end <= current
    except (AttributeError, TypeError, ValueError):
        return True  # actual expiry cannot be verified


def _eligible(
    entry: dict[str, Any],
    case: Mapping[str, Any],
    candidates: set[str],
    excluded: set[str],
    as_of: Any,
) -> tuple[dict[str, Any] | None, str, int]:
    if entry.get("status") not in {"pass", "valid"}:
        return None, "evidence_not_valid", 0
    private = _private_provenance(entry, case, excluded)
    if private:
        return None, private, 0
    if _expired(entry, as_of):
        return None, "expired_or_unverifiable", 0
    if _restricted(entry):
        return None, "restricted_material", 0
    gain = entry.get("holdout_gain")
    if isinstance(gain, (int, float)) and not isinstance(gain, bool) and gain <= 0:
        return None, "no_holdout_gain", 0
    if not _version_match(entry, case):
        return None, "version_unknown_or_mismatch", 0
    if entry.get("role") and _norm(entry["role"]) != _norm(case.get("role")):
        return None, "role_mismatch", 0
    if entry.get("scene") and entry["scene"] != case.get("scene"):
        return None, "scene_mismatch", 0
    if entry.get("scope") not in {"mechanism", "same_screen", "cross_run", "branch", "risk"}:
        return None, "unknown_scope", 0
    topics = _aslist(entry.get("competitors"))
    matches = [_match(topic, candidates) for topic in topics]
    match_any = entry.get("match_any") is True and entry.get("scope") == "mechanism"
    if topics and not (any(matches) if match_any else all(matches)):
        if any(matches):
            down = _downgrade(entry, "竞争项不完整或不同")
            if down:
                return down, "downgraded_competitors", 1
        return None, "competitor_mismatch", 0
    deck = case.get("deck")
    if entry.get("requires_complete_deck") is True and (
        not isinstance(deck, Mapping) or deck.get("status") != "complete"
    ):
        down = _downgrade(entry, "牌组信息不完整")
        return (down, "downgraded_deck", 1) if down else (None, "deck_unknown", 0)
    for path, requirement in (entry.get("resource_limits") or {}).items():
        check = _constraint(_lookup(case, path), requirement)
        if check is not True:
            reason = "资源条件未知" if check is None else "资源条件不适用"
            down = _downgrade(entry, reason)
            return (down, "downgraded_resources", 1) if down else (None, reason, 0)
    # Same-screen evidence from another case must never be presented as
    # evidence for this screen, even if the competitor names are the same.
    if entry.get("scope") == "same_screen":
        down = _downgrade(entry, "另一局面同屏实验")
        return (down, "downgraded_other_screen", 1) if down else (None, "other_screen", 0)
    if entry.get("scope") == "risk":
        entry["anomaly_status"] = grade_anomaly(entry.get("proof") or {})
        entry["limitations"] = (
            str(entry.get("limitations") or "")
            + " 风险仅供复核，不更改首选。"
        ).strip()
    # Broad rules are intentionally lower-priority than exact scope matches.
    score = 5 + sum(matches) + (2 if entry.get("scene") else 0)
    return entry, "eligible", score


def _stable_key(entry: Mapping[str, Any]) -> str:
    return json.dumps(_public(entry), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _merge_key(entry: Mapping[str, Any]) -> str:
    value = {
        name: entry.get(name)
        for name in (
            "scope", "conditions", "facts", "direction", "version", "competitors",
            "anomaly_status", "conflict_key",
        )
    }
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _merge_caveats(first: dict[str, Any], second: Mapping[str, Any]) -> None:
    ids = _aslist(first.get("evidence_ids")) or [first["evidence_id"]]
    first["evidence_ids"] = sorted(set(ids + [second["evidence_id"]]))
    for field in ("exceptions", "limitations", "next_step", "stop_condition"):
        a, b = first.get(field), second.get(field)
        items = _aslist(a) + _aslist(b)
        if items:
            unique = sorted({str(item) for item in items})
            first[field] = "；".join(unique)


def retrieve(
    case: Mapping[str, Any],
    allowed: Sequence[Mapping[str, Any]] | Mapping[str, Any],
    budget: int | Mapping[str, Any],
) -> dict[str, Any]:
    """Return bounded, whole, stable evidence entries and a selection ledger."""
    options = {"max_tokens": budget} if isinstance(budget, int) else dict(budget)
    arm = options.get("arm", "EX2")
    max_items = min(4, max(0, int(options.get("max_items", 4))))
    max_tokens = min(800, max(0, int(options.get("max_tokens", 800))))
    counter = options.get("count_tokens")
    if counter is not None and not callable(counter):
        raise TypeError("count_tokens must be a callable")
    meter = options.get("meter", "provided_counter") if counter else "utf8_bytes_upper_bound"

    def count(text: str) -> int:
        value = counter(text) if counter is not None else len(text.encode("utf-8"))
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise ValueError("token meter must return a nonnegative int")
        return value

    decisions: list[dict[str, Any]] = []
    pool: Any = allowed
    excluded: set[str] = set(_aslist(case.get("retrieval_exclusions")))
    if isinstance(allowed, Mapping):
        pool = allowed.get("entries", [])
        excluded.update(_aslist(allowed.get("excluded_case_ids")))
        # W2 manifest shape: lookup exclusions for the current case.
        index = allowed.get("retrieval_exclusions")
        if isinstance(index, Mapping):
            excluded.update(_aslist(index.get(case.get("case_id"))))
    eligible: list[tuple[int, dict[str, Any]]] = []
    tags = _candidate_tags(case)
    if not isinstance(pool, (list, tuple)):
        raise TypeError("allowed must contain an explicit sequence of entries")
    seen_ids: dict[str, str] = {}
    duplicate_ids: set[str] = set()
    for original in pool:
        if not isinstance(original, Mapping) or not isinstance(original.get("evidence_id"), str):
            decisions.append({
                "evidence_id": None, "decision": "excluded", "reason": "invalid_entry",
            })
            continue
        identifier = original["evidence_id"]
        entry = deepcopy(dict(original))
        if arm == "EX0":
            decisions.append({"evidence_id": identifier, "decision": "excluded", "reason": "EX0"})
            continue
        text_key = json.dumps(entry, ensure_ascii=False, sort_keys=True, allow_nan=False)
        if identifier in seen_ids:
            if text_key != seen_ids[identifier]:
                duplicate_ids.add(identifier)
            decisions.append({
                "evidence_id": identifier, "decision": "excluded", "reason": "duplicate_id",
            })
            continue
        seen_ids[identifier] = text_key
        item, reason, score = _eligible(entry, case, tags, excluded, options.get("as_of"))
        if item is None:
            decisions.append({"evidence_id": identifier, "decision": "excluded", "reason": reason})
        else:
            item["retrieval_reason"] = reason
            eligible.append((score, item))
    eligible = [pair for pair in eligible if pair[1]["evidence_id"] not in duplicate_ids]
    eligible.sort(key=lambda pair: (-pair[0], _stable_key(pair[1])))
    unique: list[dict[str, Any]] = []
    merged_keys: dict[str, dict[str, Any]] = {}
    for _, item in eligible:
        identifier = item["evidence_id"]
        merge = _merge_key(item)
        if merge in merged_keys:
            first = merged_keys[merge]
            _merge_caveats(first, item)
            decisions.append({
                "evidence_id": identifier, "decision": "merged",
                "reason": "same_condition_and_direction", "into": first["evidence_id"],
            })
            continue
        merged_keys[merge] = item
        unique.append(item)

    selected: list[dict[str, Any]] = []
    handled: set[str] = set()
    for item in unique:
        identifier = item["evidence_id"]
        if identifier in handled:
            continue
        conflict = item.get("conflict_key")
        cluster = [
            other for other in unique if conflict and other.get("conflict_key") == conflict
        ] or [item]
        # Opposing conditional conclusions travel together or not at all;
        # never truncate a counterexample or drop the contradicting half.
        handled.update(other["evidence_id"] for other in cluster)
        candidate = [*selected, *cluster]
        reason = (
            "item_budget" if len(candidate) > max_items
            else "token_budget" if count(_render(candidate)) > max_tokens
            else None
        )
        if reason is None:
            selected = candidate
        for other in cluster:
            decisions.append({
                "evidence_id": other["evidence_id"],
                "decision": "dropped" if reason else "included",
                "reason": reason or other.get("retrieval_reason", "eligible"),
            })
    text = _render(selected)
    used = count(text) if text else 0
    if used > max_tokens or len(selected) > max_items:
        raise ValueError("token meter changed during retrieval")
    return {
        "status": "pass",
        "arm": arm,
        "entries": [_public(entry) for entry in selected],
        "text": text,
        "token_count": used,
        "meter": meter,
        "equal_budget_comparable": counter is not None and options.get("meter") is not None,
        "max_tokens": max_tokens,
        "max_items": max_items,
        "decisions": decisions,
    }
