"""Round 4.5 evaluation: calibrated blind prediction + anchored sidebar 2x2 benchmark.

Fixes the four concrete engineering bottlenecks exposed by Round 4 Track B:
1. Calibrated ``max_tokens`` (4096 low / 6144 high) so reasoning no longer truncates at 2304.
2. Clean mutually-exclusive action serialization (eliminates ``SKIP SKIP`` and multi-pick errors).
3. Full catalog 1-line rules for ALL owned relics & potions (+ REST catalog upgrade previews
   and explicit unknown potion-capacity note).
4. Strict separation between B1 Blind Prediction (zero teacher info) and B3 Anchored Sidebar
   (SpireAdvisor Top-1 & runner-up labels only, matching real LLMAdvisor production UI).
"""

from __future__ import annotations

import re
import secrets
from collections import Counter
from typing import Any

from . import blind
from . import blind_benchmark as bench
from . import general_knowledge as knowledge
from . import streaming_eval as stream
from .history_resources import _mechanism
from .records import digest, loads

ARMS_B3 = {
    "R45-A": ("low", "EX0", 4096),
    "R45-B": ("low", "EX2", 4096),
    "R45-C": ("high", "EX0", 6144),
    "R45-D": ("high", "EX2", 6144),
}
B1_EFFORT = "low"
B1_MAX_TOKENS = 4096
LIMITS = {"B1": 120_000, "B3": 160_000, "REG": 20_000}
CALL_CAPS = {"B1": 24, "B3": 24, "REG": 2}

BLIND_PROMPT = (
    "预测SpireAdvisor在铁甲A10此屏的排序。本屏为互斥单选，只能执行其中1项动作。"
    "仅依据当前公开信息，只输出合法JSON对象，不要额外解释："
    '{"ordered_prediction":["短ID从优到劣排全所有动作"],"tie_keys":["与首项接近的短ID，至少含首项"],"abstain":false}。'
    "无法判断时设abstain为true且两数组均空。"
)

SIDEBAR_ANCHORED_PROMPT = (
    "你是《杀戮尖塔2》铁甲A10实时侧栏教练。本屏为互斥单选，只能执行1项动作。"
    "SpireAdvisor保留唯一默认决策权：必须沿用给定的原版首选，不可改选或同时推荐多项，"
    "但可指出首选风险与改选条件。仅用简体中文紧凑Markdown输出130至190字，不要标题、"
    "固定开场、占位符、短ID或JSON。直接写：①为何原版首选契合当前牌组/遗物/血量与本幕压力；"
    "②对比原版次选或最强替代项及改选条件；③选后的下一步与用药注意。缺信息须明说，勿编数值。"
)

_ANCHORED_FORBIDDEN = re.compile(
    r"top_key|ordered_keys|allowed_keys|action_key|pwin|logits?|prob(?:ability)?\b|"
    r"run_id|case_id|question_id|policy_key|\.(?:jsonl?|ya?ml|txt)\b|"
    r"(?:[a-z]:[\\/]|/home/|/users/)|Q0[1-4]\b|\bAF1\b|sk-[a-z0-9]{12,}",
    re.I,
)


def _clean_rule(row: dict[str, Any], level: int) -> str:
    rule = row.get("rule") or ""
    if row.get("status") != "reference_text" or not rule:
        return "效果未记录"
    clean = re.sub(r"\{IfUpgraded:show:([^|{}]+)\}", r"\1" if level else "", rule)
    clean = clean.split("{CardTitles.StringValue:cond:")[0].strip()
    return clean if "{" not in clean and clean else rule


def format_action_zh(action: dict[str, Any], label_fn) -> str:
    """Format a mutually-exclusive action cleanly without duplicated verbs like SKIP SKIP."""
    verb = str(action.get("verb") or "").upper()
    src = str(action.get("source") or "")
    kind, key = src.split(":", 1) if ":" in src else ("option", src)
    up = int(action.get("upgrade") or 0)
    if verb == "SKIP" or (kind == "option" and key.upper() == "SKIP"):
        return "跳过（不拿任何牌）"
    if verb == "PROCEED" or (kind == "option" and key.upper() == "PROCEED"):
        return "离开/继续前进"
    if verb == "TRAVEL":
        pos = action.get("position")
        coord = f"[行{pos[0]},列{pos[1]}]" if isinstance(pos, list) and len(pos) == 2 else ""
        route = action.get("label") or "路线未知"
        return f"前往路线{coord}（{route}）"
    if verb == "USE_POTION":
        name = label_fn(src, 0, True)
        slot = action.get("slot")
        return f"使用药水：{name}" + (f"（槽{slot}）" if slot is not None else "")
    if verb == "PICK_OFFER_CARD":
        name = label_fn(src, up, True)
        return f"拿取卡牌：{name}"
    if verb == "CHOOSE_OPTION":
        upper = key.upper()
        if kind == "option" and upper == "SMITH":
            return "锻造（升级1张牌）"
        if kind == "option" and upper == "HEAL":
            return "休息（回复生命）"
        if kind in {"card", "relic", "potion"}:
            name = label_fn(src, up, True)
            cost = action.get("cost")
            price = f"（{cost}金）" if cost is not None else ""
            prefix = "购买" if cost is not None else "选择"
            return f"{prefix}{name}{price}"
        cost = action.get("cost")
        if upper == "CARD_REMOVAL":
            return f"删牌服务（{cost}金）" if cost is not None else "删牌服务"
        return f"选择选项：{key}" + (f"（{cost}金）" if cost is not None else "")
    name = label_fn(src, up, kind in {"card", "relic", "potion"}) if src else verb
    return f"{verb}：{name}" if name and name != verb else verb


def brief_v2(
    q: dict[str, Any],
    catalog: dict[str, Any],
    *,
    anchor: dict[str, str] | None = None,
) -> str:
    """Build compact, unambiguous public brief with full owned-relic/potion rules."""
    ctx = q["scene_context"]
    facts: set[str] = set()
    upgrade_previews: list[str] = []

    def label(ref: str, level: int = 0, detail: bool = False) -> str:
        kind, key = ref.split(":", 1) if ":" in ref else ("option", ref)
        if kind not in {"card", "relic", "potion"}:
            return key
        row = _mechanism(catalog, ref, level, "zh", q["scene"])
        name = row["label"] + (f"+{level}" if level else "")
        if detail:
            cost = f"{row['reference_cost']}费 " if "reference_cost" in row else ""
            rule = _clean_rule(row, level)
            facts.add(f"{name}：{cost}{rule}")
        return name

    action_pairs: list[list[str]] = []
    id_to_desc: dict[str, str] = {}
    for a in q["actions"]:
        desc = format_action_zh(a, label)
        id_to_desc[a["id"]] = desc
        if anchor is None:
            action_pairs.append([a["id"], desc])
        else:
            action_pairs.append([desc])

    deck_lines: list[str] = []
    seen_preview: set[str] = set()
    for x in q["deck"]:
        cid = x["canonical_id"]
        up = int(x["upgrade"])
        is_basic = cid in {"card:STRIKE_IRONCLAD", "card:DEFEND_IRONCLAD"}
        nm = label(cid, up, detail=(not is_basic))
        mod = f"({x['label']}{x['amount']})" if x.get("label") else ""
        deck_lines.append(f"{nm}×{x['count']}{mod}")
        if q["scene"] == "REST" and not is_basic and up == 0 and cid not in seen_preview:
            seen_preview.add(cid)
            r0 = _mechanism(catalog, cid, 0, "zh", "REST")
            r1 = _mechanism(catalog, cid, 1, "zh", "REST")
            if r1.get("status") == "reference_text":
                c0 = f"{r0['reference_cost']}费" if "reference_cost" in r0 else ""
                c1 = f"{r1['reference_cost']}费" if "reference_cost" in r1 else ""
                upgrade_previews.append(
                    f"{r0['label']}→+1：{c0}→{c1} {_clean_rule(r1, 1)}"
                )

    relics = [label(r, 0, detail=True) for r in q["inventory"]["relics"]]
    potions = [label(p, 0, detail=True) for p in q["inventory"]["potions"]]
    deck_total = sum(int(x["count"]) for x in q["deck"])
    player_view = dict(q["player"])
    player_view["牌组总张数"] = deck_total
    hp_now, hp_max = player_view.get("hp"), player_view.get("max_hp")
    if isinstance(hp_now, int) and isinstance(hp_max, int) and hp_max > 0:
        player_view["当前缺血量"] = max(0, hp_max - hp_now)
        player_view["是否满血"] = hp_now >= hp_max

    data: dict[str, Any] = {
        "幕": q["act"],
        "层": q["floor"],
        "场景": q["scene"],
        "选择规则": "本屏为互斥单选，只能执行其中1项动作，不可同时选多项。",
        "状态": player_view,
        "可见": ctx,
        "牌组": deck_lines,
        "遗物": relics,
        "药水": potions,
        "药水栏位上限": "未提供（勿断言已满或有空位）",
        "图鉴": sorted(facts),
        "候选动作": [p[0] for p in action_pairs] if anchor is not None else action_pairs,
        "地图全图": "未提供" if q["scene"] != "MAP" else "仅列当前可选分支统计",
    }
    if q["scene"] == "CARD_REWARD":
        data["本幕首领已击败"] = ctx.get("room") == "Boss"
    if upgrade_previews:
        data["图鉴升级参考（非实屏锁定目标）"] = sorted(upgrade_previews)
    if anchor is not None:
        data["SpireAdvisor原版首选"] = anchor["top"]
        if anchor.get("second"):
            data["SpireAdvisor原版次选"] = anchor["second"]
    return bench.compact(data)


def audit_r45(body: dict[str, Any], *, anchored: bool, forbidden: tuple[str, ...] = ()) -> str:
    """Strict leak audit: B1 blocks all teacher info; B3 blocks scores/logits/pwin/paths."""
    if not anchored:
        return bench.audit(body, forbidden)
    wire = bench.compact(body)
    if _ANCHORED_FORBIDDEN.search(wire):
        raise ValueError("anchored_wire_leak")
    for token in forbidden:
        if token and token in wire:
            raise ValueError("anchored_forbidden_token")
    return digest(body)


def arms_r45(task: str, index: int) -> list[str]:
    if task == "B3":
        keys = list(ARMS_B3)
    elif task == "REG":
        return ["R45-B"]
    else:
        keys = ["EX0", "EX2"]
    offset = index % len(keys)
    return keys[offset:] + keys[:offset]


def payload_r45(arm: str, base: str, extra: str) -> dict[str, Any]:
    if arm in ARMS_B3:
        effort, mode, max_tok = ARMS_B3[arm]
        sys_prompt = SIDEBAR_ANCHORED_PROMPT
    else:
        effort, mode, max_tok = B1_EFFORT, arm, B1_MAX_TOKENS
        sys_prompt = BLIND_PROMPT
    body: dict[str, Any] = {
        "model": stream.MODEL,
        "reasoning_effort": effort,
        "temperature": 0.0,
        "messages": [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": base},
        ],
        "stream": True,
        "stream_options": {"include_usage": True},
        "max_tokens": max_tok,
    }
    if mode == "EX2":
        body["messages"].append({"role": "user", "content": extra.strip()})
    if arm not in ARMS_B3:
        body["response_format"] = {"type": "json_object"}
    return body


def sample_r45(
    pool: list[dict[str, Any]],
    r4_exposed: set[tuple[str, int]],
    r4_regression_targets: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Select 12 fresh unseen B1 + 6 fresh unseen B3 screens disjoint from R4 exposed screens."""
    fresh = [x for x in pool if (x["group"], x["step"]) not in r4_exposed]
    selected: list[dict[str, Any]] = []
    used: set[tuple[str, str, int]] = set()
    used_steps: set[tuple[str, int]] = set()

    for i, run in enumerate(bench.RUNS):
        group = digest(["run", run])
        # 6 B1 + 3 B3 per run = 12 B1 + 6 B3 total, balanced across scenes & strata.
        plan = [
            ("B1", "CARD_REWARD", 0),
            ("B1", "CARD_REWARD", 1),
            ("B1", "CARD_REWARD", 2),
            ("B1", "REST", 2),
            ("B1", "SHOP", 0 if i else 1),
            ("B1", "MAP" if not i else "EVENT", 1 if not i else 2),
            ("B3", "CARD_REWARD", 1),
            ("B3", "REST", 2),
            ("B3", "EVENT" if not i else "SHOP", 2 if not i else 0),
        ]
        for task, scene, strat_idx in plan:
            options = [
                x
                for x in fresh
                if x["group"] == group
                and x["case"]["scene"] == scene
                and (group, x["step"]) not in used_steps
                and (group, scene, x["case"]["floor"]) not in used
            ]
            if not options:
                # Fallback to another scene-matched fresh floor in the same run.
                options = [
                    x
                    for x in fresh
                    if x["group"] == group
                    and x["case"]["scene"] == scene
                    and (group, x["step"]) not in used_steps
                ]
            if not options:
                raise ValueError(f"insufficient_fresh_screens:{task}:{scene}:{i}")
            wanted = bench.STRATA[strat_idx]
            choice = min(
                options,
                key=lambda x: (
                    x["stratum"] != wanted,
                    len(x["case"]["actions"]),
                    x["step"],
                ),
            )
            used.add((group, scene, choice["case"]["floor"]))
            used_steps.add((group, choice["step"]))
            selected.append(dict(choice, task=task))

    if r4_regression_targets:
        for item in r4_regression_targets:
            selected.append(dict(item, task="REG"))
    return selected


def preflight_r45(data, artifacts, out):
    catalog = bench.read(data / "knowledge/sts2_v01150_zh.json")
    if catalog["meta"]["game"] != "v0.115.0":
        raise ValueError("wrong_reference_version")
    pool, excluded = bench.pool(data, artifacts)
    r4_priv = bench.read(artifacts / "r4-trackb-preflight/restricted/scorer.json")
    r4_exposed = {(x["group"], x["step"]) for x in r4_priv if x["task"] in ("B1", "B3")}
    # Quarantined regression targets: R4 B3-01 (SKIP SKIP multi-pick) & R4 B3-05 (Pantograph).
    by_gs = {(x["group"], x["step"]): x for x in pool}
    reg_targets = [
        by_gs[(x["group"], x["step"])]
        for x in r4_priv
        if x.get("screen") in ("B3-01", "B3-05") and (x["group"], x["step"]) in by_gs
    ]
    items = sample_r45(pool, r4_exposed, reg_targets)

    groups = {x["case"]["case_id"]: x["group"] for x in items}
    groups.update({"catalog+contract": "reference", "prior-dev-notes": "notes"})
    manifest = {
        "case_to_group": groups,
        "case_to_split": {
            k: "dev" if v in {"reference", "notes"} else "validation" for k, v in groups.items()
        },
    }
    manifest["split_digest"] = digest(manifest)

    jobs: list[dict[str, Any]] = []
    questions: dict[str, Any] = {}
    private: list[dict[str, Any]] = []
    report: list[dict[str, Any]] = []
    counts = Counter()

    for x in items:
        task = x["task"]
        index = counts[task]
        counts[task] += 1
        screen = f"{task}-{index + 1:02}"
        case = x["case"]
        teacher = x["teacher"]
        q, mapping = blind.make_question(case, secrets.token_hex(24))
        recall = knowledge.retrieve(q)
        materials = [
            dict(m, arm="EX", view="blind", source_cases=["catalog+contract", "prior-dev-notes"])
            for m in recall["entries"]
        ]
        if not 0 < len(materials) <= 4 or recall["upper_tokens"] > 800:
            raise ValueError("knowledge_budget")
        for arm_chk in ("EX0", "EX2"):
            blind.check_materials(
                materials if arm_chk == "EX2" else [], case["case_id"], manifest, arm_chk
            )

        anchored = task in ("B3", "REG")
        anchor_info: dict[str, str] | None = None
        if anchored:
            inv_map = {ak: sid for sid, ak in mapping["by_id"].items()}
            act_by_sid = {a["id"]: a for a in q["actions"]}

            def _lbl_only(
                ref: str, lvl: int = 0, _d: bool = False, _scene: str = q["scene"]
            ) -> str:
                kind, key = ref.split(":", 1) if ":" in ref else ("option", ref)
                if kind not in {"card", "relic", "potion"}:
                    return key
                r = _mechanism(catalog, ref, lvl, "zh", _scene)
                return r["label"] + (f"+{lvl}" if lvl else "")

            top_sid = inv_map[teacher["top_key"]]
            top_desc = format_action_zh(act_by_sid[top_sid], _lbl_only)
            sec_desc = ""
            if len(teacher["ordered_keys"]) >= 2:
                sec_sid = inv_map[teacher["ordered_keys"][1]]
                sec_desc = format_action_zh(act_by_sid[sec_sid], _lbl_only)
            anchor_info = {"top": top_desc, "second": sec_desc}

        base = brief_v2(q, catalog, anchor=anchor_info)
        if "SKIP SKIP" in base:
            raise ValueError("duplicate_skip_token")
        extra = knowledge.block(recall["entries"])
        questions[screen] = q
        private.append(dict(x, screen=screen, mapping=mapping, recall=recall, anchor=anchor_info))

        pair = []
        forbidden = (*bench.RUNS, *mapping["all_keys"], mapping["case_id"])
        for arm in arms_r45(task, index):
            body = payload_r45(arm, base, extra)
            pin = audit_r45(body, anchored=anchored, forbidden=forbidden)
            pair.append(
                {
                    "task": task,
                    "index": index,
                    "screen": screen,
                    "arm": arm,
                    "anchored": anchored,
                    "body": body,
                    "hash": pin,
                }
            )
        # Verify byte-identical base across all arms in this screen pair.
        for j in pair:
            if j["body"]["messages"][1]["content"] != base:
                raise ValueError("pair_base_mismatch")
        jobs.extend(pair)
        report.append(
            {
                "screen": screen,
                "task": task,
                "n": len(q["actions"]),
                "scene": q["scene"],
                "floor": q["floor"],
                "stratum": x["stratum"],
                "anchored": anchored,
                "anchor": anchor_info,
                "base_hash": digest(base),
                "upper_tokens": recall["upper_tokens"],
                "entries": [e["material_id"] for e in recall["entries"]],
            }
        )

    if counts["B1"] != 12 or counts["B3"] != 6 or counts["REG"] != len(reg_targets):
        raise ValueError(f"wrong_r45_counts:{dict(counts)}")
    order_rank = {"B1": 0, "B3": 1, "REG": 2}
    plan = {
        "jobs": sorted(jobs, key=lambda j: (order_rank[j["task"]], j["index"])),
        "questions": questions,
    }
    summary = {
        "schema": "ex.round45_preflight/1",
        "pool": len(pool),
        "dev_runs_excluded": len(excluded),
        "r4_exposed_excluded": len(r4_exposed),
        "fresh_unseen_pool": len(pool) - len(r4_exposed),
        "counts": dict(counts),
        "wires": len(jobs),
        "paid_calls": 0,
        "audit": "pass",
        "plan_digest": digest(plan),
        "private_digest": digest(private),
        "screens": report,
    }
    stream.save(out / "restricted/scorer.json", private)
    stream.save(out / "public/plan.json", plan)
    stream.save(out / "manifest.json", summary)
    return {k: v for k, v in summary.items() if k != "screens"}


def execute_r45(plan: dict[str, Any], pin: str, out, client) -> dict[str, int]:
    if digest(plan) != pin:
        raise ValueError("wrong_plan_digest")
    jobs = plan["jobs"]
    out.mkdir(parents=True, exist_ok=False)
    stream.save(out / "dispatch.json", {"pin": pin, "jobs": [x["hash"] for x in jobs]})
    calls, used = Counter(), Counter()
    with (out / "ledger.jsonl").open("x", encoding="utf8") as log:
        for n, job in enumerate(jobs, 1):
            task, screen, arm = job["task"], job["screen"], job["arm"]
            body = job["body"]
            bound = len(bench.compact(body).encode()) + 512 + body["max_tokens"]
            if calls[task] >= CALL_CAPS[task] or used[task] + bound > LIMITS[task]:
                raise ValueError(f"budget_stop:{task}")
            if audit_r45(body, anchored=bool(job.get("anchored"))) != job["hash"]:
                raise ValueError("last_mile_change")
            calls[task] += 1
            row = stream.attempt(client, body)
            row.update(
                task=task,
                screen=screen,
                arm=arm,
                anchored=bool(job.get("anchored")),
                attempt=1,
                request=n,
                kind="initial",
                wire_hash=job["hash"],
                reserved=bound,
            )
            total = (row["usage"] or {}).get("total_tokens")
            if type(total) is int:
                used[task] += total
                if used[task] > LIMITS[task]:
                    row["fatal"] = "budget_exceeded"
            log.write(bench.compact(row) + "\n")
            log.flush()
            ttft_s = f"{row['ttft']:.2f}s" if row["ttft"] is not None else "None"
            r_tok = (row["usage"] or {}).get("reasoning_tokens")
            print(
                f"[{n:02d}/{len(jobs)}] {screen:6s} {arm:5s} {row['status']:9s} "
                f"ttft={ttft_s:6s} tot={row['seconds']:5.2f}s tok={total} (r={r_tok})",
                flush=True,
            )
            if task == "B1":
                path = out / f"{screen}-{arm}.json"
                receipt = bench.seal(
                    plan["questions"][screen], row["text"] if row["status"] == "ok" else "", path
                )
                stream.save(path.with_suffix(".pin"), receipt["prediction_digest"])
            if row["fatal"]:
                raise ValueError(row["fatal"])
    return dict(used)


def evaluate_r45(pre, real) -> dict[str, Any]:
    manifest = bench.read(pre / "manifest.json")
    private = bench.read(pre / "restricted/scorer.json")
    if (
        digest(private) != manifest["private_digest"]
        or bench.read(real / "dispatch.json")["pin"] != manifest["plan_digest"]
    ):
        raise ValueError("wrong_experiment")
    plan = bench.read(pre / "public/plan.json")
    jobs = plan["jobs"]
    by_screen = {x["screen"]: x for x in private}
    rows = [loads(line) for line in (real / "ledger.jsonl").read_bytes().splitlines()]
    if len(rows) != len(jobs):
        raise ValueError("incomplete_ledger")

    b1_scores: dict[str, list[dict[str, Any]]] = {"EX0": [], "EX2": []}
    for row, job in zip(rows, jobs, strict=True):
        screen, arm = row["screen"], row["arm"]
        if (screen, arm, row["wire_hash"]) != (job["screen"], job["arm"], job["hash"]):
            raise ValueError("mismatched_receipt")
        if job["task"] == "B1":
            path = real / f"{screen}-{arm}.json"
            b1_scores[arm].append(
                bench.score(
                    bench.read(path), by_screen[screen], bench.read(path.with_suffix(".pin"))
                )
            )

    # Common-valid paired B1 comparison
    by_s0 = {r["screen"]: r for r in b1_scores["EX0"]}
    by_s2 = {r["screen"]: r for r in b1_scores["EX2"]}
    common_screens = sorted(
        s for s in by_s0 if by_s0[s]["prediction_valid"] and by_s2[s]["prediction_valid"]
    )
    common_paired = {
        "n": len(common_screens),
        "screens": common_screens,
        "EX0": bench.summary([by_s0[s] for s in common_screens])["overall"]
        if common_screens
        else None,
        "EX2": bench.summary([by_s2[s] for s in common_screens])["overall"]
        if common_screens
        else None,
    }

    b3_rows = [r for r in rows if r["task"] == "B3"]
    reg_rows = [r for r in rows if r["task"] == "REG"]
    data = {
        "schema": "ex.round45_metrics/1",
        "blind": {a: bench.summary(rs) for a, rs in b1_scores.items()},
        "blind_common_valid": common_paired,
        "b1_scores": b1_scores,
        "b1_timing": {
            a: stream.timings([r for r in rows if r["task"] == "B1" and r["arm"] == a])
            for a in ("EX0", "EX2")
        },
        "b3_sidebar": {
            a: stream.sidebar_timings([r for r in b3_rows if r["arm"] == a]) for a in ARMS_B3
        },
        "regression_quarantined": stream.sidebar_timings(reg_rows) if reg_rows else None,
    }
    path = real / "metrics.json"
    if not path.exists():
        stream.save(path, data)
    return data
