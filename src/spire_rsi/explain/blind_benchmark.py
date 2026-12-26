"""R4 private preparation and post-seal scoring. No provider or inference imports."""

import json
import re
import secrets
from collections import Counter
from decimal import Decimal
from pathlib import Path

from . import blind, metrics
from . import general_knowledge as knowledge
from .history_groups import audit_wire
from .history_resources import _mechanism
from .records import digest, loads

RUNS = ("c60eb0369d40499f8a30f36e35bef074", "e0b5b9f26dab41e993e61d0a9f3562ec")
STRATA = ("near_tie", "medium", "strong")
BLIND = (
    "预测SpireAdvisor在铁甲A10此屏会如何排序，考虑所有合法动作。只输出JSON对象，"
    "ordered_prediction为从优到劣全部短ID数组，tie_keys为你判断与首项接近的ID数组"
    "（含首项，无接近项则仅首项），abstain为布尔值，弃答时两数组均空。"
)
RESTRICTED = re.compile(
    r"top_key|ordered_keys|allowed_keys|action_key|pwin|logits?|prob(?:ability)?\b|"
    r"run_id|case_id|question_id|policy_key|(?:^|\W)row(?:\W|$)|\.(?:jsonl?|ya?ml|txt)\b|"
    r"(?:[a-z]:[\\/]|/home/|/users/)|Q0[1-4]\b|\bAF1\b|sk-[a-z0-9]{12,}",
    re.I,
)


def compact(obj):
    return json.dumps(
        obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def read(path):
    return loads(Path(path).read_bytes())


def audit(body, forbidden=()):
    wire = compact(body)
    if (
        RESTRICTED.search(wire)
        or audit_wire(body["messages"], forbidden_values=forbidden)["status"] != "pass"
    ):
        raise ValueError("wire_leak")
    return digest(body)


def _action(raw):
    src = raw["source"] or {}
    item = src.get("item") or src
    kind = item.get("kind", "option").lower()
    if kind not in {"card", "potion", "relic", "map_node"}:
        kind = "option"
    verb = raw["verb"]
    action = {"verb": verb, "legal": True, "source": kind + ":" + item.get("id", verb)}
    if raw.get("target") or src.get("locked") or raw["guard_reasons"]:
        raise ValueError("unresolved_action")
    if "upgraded" in item:
        action["upgrade"] = item["upgraded"]
    if src.get("price") is not None:
        action["cost"] = src["price"]
    if kind == "map_node":
        action["position"] = [src["grid_row"], src["col"]]
        route = raw.get("route") or {}
        if route.get("status") == "complete":
            action["label"] = "至首领各路范围 " + " ".join(
                f"{label}{route[f'min_{key}_to_boss']}-{route[f'max_{key}_to_boss']}"
                for label, key in zip(
                    ("精英", "火", "店", "?"), ("elites", "rests", "shops", "unknowns"), strict=True
                )
            )
    if kind == "potion" and verb != "CHOOSE_OPTION":
        action["slot"] = src["instance"]
    return {**action, "action_key": "ak_" + digest(action)[:32]}


def project(record):
    """Join accepted rows by identity. Only the allowlisted public values leave this adapter."""
    s = record["snapshot"]
    if (
        record["schema"] != "decision/v2"
        or s["schema"] != "state/v3"
        or s["mode"] != "Standard"
        or s["role"] != "IRONCLAD"
        or s["ascension"] != 10
        or s["guard"] is not False
        or not s["deck_complete"]
        or any(record[k] != s[k] for k in ("role", "step", "floor", "kind"))
        or s["run"] != record["run_id"]
        or any(x.get(k) for x in (record, s) for k in ("peek", "stale"))
    ):
        raise ValueError("invalid_snapshot")
    rows = s["actions"]
    if (
        {x["row"] for x in rows} != set(range(len(rows)))
        or [{k: x[k] for k in ("row", "policy_key", "banned")} for x in rows] != record["actions"]
        or any(type(x["banned"]) is not bool for x in rows)
    ):
        raise ValueError("unbound_rows")
    legal = [x for x in rows if not x["banned"]]
    if len(legal) < 2 or legal[0]["row"] != record["original_row"]:
        raise ValueError("unconfirmed_top")
    actions = [_action(x) for x in legal]
    keys = [x["action_key"] for x in actions]
    if len(set(keys)) != len(keys):
        raise ValueError("ambiguous_action")
    cid = digest([s["run"], s["step"], s["kind"]])
    case = {
        "case_id": cid,
        "scene": s["kind"],
        "act": s["act_index"] + 1,
        "floor": s["floor"],
        "role": s["role"],
        "ascension": 10,
        "player": {k: s["player"][k] for k in ("hp", "max_hp", "gold", "max_energy")},
        "scene_context": {k: s[k] for k in ("room", "boss", "second_boss", "event", "act_floor")},
        "deck": [
            {
                "canonical_id": "card:" + x["id"],
                "upgrade": x["upgraded"],
                "count": x["count"],
                "label": x["enchantment"],
                "amount": x["enchant_amount"],
            }
            for x in s["deck"]
        ],
        "inventory": {k: [k[:-1] + ":" + x["id"] for x in s[k]] for k in ("relics", "potions")},
        "actions": sorted(actions, key=lambda x: x["action_key"]),
    }
    teacher = {
        "case_id": cid,
        "ordered_keys": keys,
        "top_key": keys[0],
        "allowed_keys": keys,
        "scores": {k: x["logit"] for k, x in zip(keys, legal, strict=True)},
        "score_type": "logit",
        "same_scale": True,
        "layer": "advisor",
    }
    return case, teacher


def pool(root, artifacts):
    dev = read(artifacts / "r3-history-import/restricted/index.json")
    excluded = {x["run_token"] for x in dev}
    if len(excluded) < 4 or any(digest(["run", r]) in excluded for r in RUNS):
        raise ValueError("development_overlap")
    parity = read(artifacts / "live_v0115_run2_full/parity-report.json")
    accepted = {
        x["step"]: x for x in parity["parity"] if x["run_id"] == RUNS[1] and x["top_agrees"] is True
    }
    if len(accepted) != 113 or len(parity["parity"]) != 118:
        raise ValueError("unverified_parity")
    result = []
    for run in RUNS:
        seen = set()
        for line in (root / "runs" / f"run_{run}.jsonl").read_bytes().splitlines():
            r = loads(line)
            scene, step = r["kind"], r["step"]
            if scene not in {"CARD_REWARD", "REST", "SHOP", "MAP", "EVENT"}:
                continue
            if r["run_id"] != run or step in seen:
                raise ValueError("identity_conflict")
            seen.add(step)
            if run == RUNS[1]:
                if step not in accepted:
                    continue
                p = accepted[step]
                if (p["live_top_row"], p["floor"], p["scene"]) != (
                    r["original_row"],
                    r["floor"],
                    scene,
                ):
                    raise ValueError("parity_binding")
            s = r["snapshot"]
            legal = [x for x in s["actions"] if not x["banned"]]
            choices = [x for x in legal if x["verb"] == "CHOOSE_OPTION"]
            if len(legal) < 2 or not s["deck_complete"]:
                continue
            if scene == "EVENT" and (
                len(choices) < 2 or any(not x["source"].get("item") for x in choices)
            ):
                continue
            if scene == "REST" and not {"HEAL", "SMITH"} <= {x["source"]["id"] for x in choices}:
                continue
            if scene == "SHOP" and not choices:
                continue
            if scene == "MAP" and sum(x["verb"] == "TRAVEL" for x in legal) < 2:
                continue
            case, teacher = project(r)
            z = [Decimal(str(x["logit"])) for x in legal]
            if z != sorted(z, reverse=True):
                raise ValueError("score_order_mismatch")
            gap = z[0] - z[1]
            bucket = STRATA[0 if gap < metrics.TIE else 1 if gap < 1 else 2]
            result.append(
                {
                    "case": case,
                    "teacher": teacher,
                    "stratum": bucket,
                    "step": step,
                    "group": digest(["run", run]),
                }
            )
    return result, excluded


def sample(items):
    """Two equal run blocks. Reserve different screens for streaming before any calls."""
    selected, used = [], set()
    for i, run in enumerate(RUNS):
        group = digest(["run", run])
        plan = [
            ("B1", "CARD_REWARD", 0),
            ("B1", "CARD_REWARD", 1),
            ("B1", "CARD_REWARD", 2),
            ("B1", "REST", 1),
            ("B1", "SHOP", 1),
            ("B1", "MAP" if not i else "EVENT", 0),
            ("B3", "CARD_REWARD", 1),
            ("B3", "REST", 2),
            ("B3", "EVENT" if not i else "SHOP", 1 if not i else 2),
            ("reserve", "CARD_REWARD", 2),
            ("reserve", "REST", 2),
            ("reserve", "SHOP", 2),
            ("reserve", "EVENT" if not i else "MAP", 2),
        ]
        for task, scene, index in plan:
            options = [
                x
                for x in items
                if x["group"] == group
                and x["case"]["scene"] == scene
                and (group, scene, x["case"]["floor"]) not in used
            ]
            choice = min(
                options,
                key=lambda x: (x["stratum"] != STRATA[index], len(x["case"]["actions"]), x["step"]),
            )
            used.add((group, scene, choice["case"]["floor"]))
            selected.append(dict(choice, task=task))
    return selected


def brief(q, catalog):
    """Sort reference facts independently of both the original rows and the shuffle."""
    ctx = q["scene_context"]
    facts = set()

    def label(ref, level=0, detail=False):
        kind, key = ref.split(":", 1)
        if kind not in {"card", "relic", "potion"}:
            return key
        row = _mechanism(catalog, ref, level, "zh", q["scene"])
        name = row["label"] + (f"+{level}" if level else "")
        if detail:
            cost = str(row["reference_cost"]) + "费" if "reference_cost" in row else ""
            rule = row["rule"] if row["status"] == "reference_text" else "效果未知"
            if row["rule"]:
                clean = re.sub(
                    r"\{IfUpgraded:show:([^|{}]+)\}", r"\1" if level else "", row["rule"]
                ).split("{CardTitles.StringValue:cond:")[0]
                if "{" not in clean:
                    rule = clean
            facts.add(name + " " + cost + " " + rule)
        return name

    actions = {}
    for a in q["actions"]:
        desc = a["verb"] + " " + label(a["source"], a.get("upgrade", 0), True)
        if "cost" in a:
            desc += f" {a['cost']}金"
        if "position" in a:
            desc += f" {a['position']} " + a.get("label", "路线未知")
        if "slot" in a:
            desc += f" 槽{a['slot']}"
        actions[a["id"]] = desc
    deck = [
        label(
            x["canonical_id"],
            x["upgrade"],
            q["scene"] == "REST"
            and x["canonical_id"] not in {"card:STRIKE_IRONCLAD", "card:DEFEND_IRONCLAD"},
        )
        + f"×{x['count']}"
        + (f"({x['label']}{x['amount']})" if x["label"] else "")
        for x in q["deck"]
    ]
    inventory = {
        k: [
            label(
                r,
                detail=k == "potions"
                or r in {"relic:BURNING_BLOOD", "relic:MEAT_ON_THE_BONE", "relic:STONE_HUMIDIFIER"},
            )
            for r in refs
        ]
        for k, refs in q["inventory"].items()
    }
    data = {
        "幕": q["act"],
        "层": q["floor"],
        "场景": q["scene"],
        "状态": q["player"],
        "可见": ctx,
        "牌组": deck,
        **inventory,
        "图鉴": sorted(facts),
        "动作": list(actions.items()),
        "地图全图与升级预览": "未提供",
    }
    if q["scene"] == "CARD_REWARD":
        data["本幕首领已击败"] = ctx["room"] == "Boss"
    return compact(data)


def prepare(items, catalog):
    groups = {x["case"]["case_id"]: x["group"] for x in items}
    # Reference-only development sources; no gameplay origin or evaluation-run atlas.
    groups.update({"catalog+contract": "reference", "prior-dev-notes": "notes"})
    manifest = {
        "case_to_group": groups,
        "case_to_split": {
            k: "dev" if v in {"reference", "notes"} else "validation" for k, v in groups.items()
        },
    }
    manifest["split_digest"] = digest(manifest)
    for x in items:
        case = x["case"]
        q, mapping = blind.make_question(case, secrets.token_hex(24))
        if len(mapping["by_id"]) < 2 or not all(
            re.fullmatch("q[0-9a-f]{10}", sid) for sid in mapping["by_id"]
        ):
            raise ValueError("anonymous_actions")
        recall = knowledge.retrieve(q)
        materials = [
            dict(m, arm="EX", view="blind", source_cases=["catalog+contract", "prior-dev-notes"])
            for m in recall["entries"]
        ]
        if not 0 < len(materials) <= 4 or recall["upper_tokens"] > 800:
            raise ValueError("knowledge_budget")
        for arm in ("EX0", "EX2"):
            blind.check_materials(materials if arm == "EX2" else [], case["case_id"], manifest, arm)
        yield q, mapping, brief(q, catalog), recall


def seal(q, text, path=None):
    try:
        prediction = loads(text)
        if (
            not isinstance(prediction, dict)
            or set(prediction) != {"ordered_prediction", "tie_keys", "abstain"}
            or (
                prediction["abstain"] is False
                and (
                    not isinstance(prediction["ordered_prediction"], list)
                    or len(prediction["ordered_prediction"]) != len(q["actions"])
                    or not isinstance(prediction["tie_keys"], list)
                    or prediction["ordered_prediction"][0] not in prediction["tie_keys"]
                )
            )
        ):
            prediction = text
    except ValueError:
        prediction = text
    return blind.seal_prediction(q, prediction, path)


def score(receipt, private, pin):
    r = metrics.score(
        receipt,
        private["teacher"],
        private["mapping"],
        {
            "pinned_digest": pin,
            "scene": private["case"]["scene"],
            "model": "deepseek-flash",
            "version": "live-logit",
        },
    )
    if r["stratum"] != private["stratum"]:
        raise ValueError("stratum_changed")
    r["run_block"] = private["group"]
    r["screen"] = private["screen"]
    return r


def summary(rows):
    def stats(part):
        data = metrics.aggregate(part)
        data["abstain_rate"] = sum(r["abstain"] for r in part) / len(part) if part else None
        data["pair_correct"] = sum(r["pair_correct"] for r in part)
        return data

    return {
        "overall": stats(rows),
        **{s: stats([r for r in rows if r["stratum"] == s]) for s in STRATA},
        "by_run": {
            g: stats([r for r in rows if r["run_block"] == g])
            for g in Counter(x["run_block"] for x in rows)
        },
    }
