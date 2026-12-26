"""Round-three synthetic reward-screen probes, local CPU only, no gameplay or LLM.

Run with the historical scorer environment as for t2_controls. All proposals are
fixed before any forward pass. Rebuild and sanitize each frame and its inverse;
do not compare changed offer identities as if they were one original action.
"""

from __future__ import annotations

import argparse
import asyncio
import itertools
import json
import math
import os
from dataclasses import replace
from pathlib import Path
from time import perf_counter

from .t2_controls import (
    BASE_DIGEST,
    MODEL,
    OFFERS,
    _signature,
    _source,
    fingerprint,
    require,
    write_json,
)

T3_OFFERS = ("SHRUG_IT_OFF", "COLOSSUS", "BURNING_PACT")
G_OFFERS = {
    "G_attack": (OFFERS[0], "BLUDGEON", OFFERS[2]),
    "G_defense": (OFFERS[0], OFFERS[1], "FLAME_BARRIER"),
    "G_both": (OFFERS[0], "BLUDGEON", "FLAME_BARRIER"),
}
SLOTS = (("TWIN_STRIKE", "NEOWS_FURY"), ("ARMAMENTS", "TREMBLE"))
HP_LEVELS = (15, 40, 75)


def keys(offers):
    require(len(offers) == len(set(offers)) == 3, "invalid_offers")
    return tuple("card:" + k for k in offers) + ("SKIP",)


def pairwise(scores):
    require(
        len(scores) == 4
        and all(type(s) in (int, float) and math.isfinite(s) for s in scores.values()),
        "invalid_four_scores",
    )
    return {f"{a} - {b}": scores[a] - scores[b] for a, b in itertools.combinations(scores, 2)}


def contrast(lhs, rhs):
    """Compare only actual semantic-key intersections; no positional reidentification."""
    common = [k for k in lhs if k in rhs]
    return {
        "common_keys": common,
        "removed_keys": [k for k in lhs if k not in rhs],
        "added_keys": [k for k in rhs if k not in lhs],
        "gap_changes": {
            f"{a} - {b}": (rhs[a] - rhs[b]) - (lhs[a] - lhs[b])
            for a, b in itertools.combinations(common, 2)
        },
        "own_logit_changes": {k: rhs[k] - lhs[k] for k in common},
    }


def factorial(cells):
    required = {"00", "10", "01", "11"}
    require(set(cells) == required, "incomplete_grid")
    require(all(list(cells[k]) == list(cells["00"]) for k in cells), "grid_keys_changed")
    gaps = {k: pairwise(v) for k, v in cells.items()}
    return {
        p: {
            "Fury_at_V0": gaps["10"][p] - gaps["00"][p],
            "Fury_at_V1": gaps["11"][p] - gaps["01"][p],
            "Vuln_at_F0": gaps["01"][p] - gaps["00"][p],
            "Vuln_at_F1": gaps["11"][p] - gaps["10"][p],
            "interaction": gaps["11"][p] - gaps["10"][p] - gaps["01"][p] + gaps["00"][p],
        }
        for p in gaps["00"]
    }


def set_slot(items, pos, old, new):
    require(0 <= pos < len(items) and items[pos] == old, "wrong_inverse_slot")
    return items[:pos] + (new,) + items[pos + 1 :]


def design():
    return {
        "schema": "ex.round3_w4_design/1",
        "seed_access": False,
        "source": "two public synthetic recipe families, one locked CPU policy; no game",
        "F_hp": {
            "hp": HP_LEVELS,
            "units": "absolute HP / 80, all else fixed",
            "hypothesis": "a slow power may rank lower at low HP; allow nonmonotonicity",
        },
        "F_energy_resource": {
            "edit": "3 to 4 energy, add PHILOSOPHERS_STONE and its variables",
            "hypothesis": "more energy may ease power setup, but enemy strength is inseparable",
            "pure_energy": "not admitted: CARD_REWARD is not a combat turn; no validated "
            "mechanism for independently changing spent energy",
        },
        "G_competitors": G_OFFERS,
        "G_prior": "alternate immediate burst/block might compress "
        "DARK_EMBRACE-SKIP; unchanged or opposite are valid; intersect action keys only",
        "T3": {
            "offers": T3_OFFERS,
            "slots": SLOTS,
            "base": "A10 Ironclad Act 1 floor 2, "
            "60/80 HP, starting deck + Ascenders Bane + two unupgraded matched slots, "
            "Burning Blood and 1 Block Potion; 3 energy; pre-existing Bash",
            "hypothesis": "more Vulnerable may close SHRUG-COLOSSUS; recovery is available "
            "to both defenses and need not separate them; test all six pairs/interaction",
            "confounds": "Fury exchanges a 1-cost two-hit 10-base attack for a one-hit "
            "10-base attack with retrieval and Exhaust. Tremble exchanges a 1-cost common "
            "block/upgrade skill for a 1-cost common self-exhaust Vulnerable skill. "
            "These are causal interventions on card identity in encoded synthetic states, "
            "not isolated keyword or reachable gameplay effects.",
        },
        "fixed_outcomes": ["all logits/order, all common pair deltas, double-run repeat, inverse"],
        "guard_history": "none; policy only",
        "calibration": "no independent error band",
        "real_host": 0,
        "real_model_api": 0,
        "winner_selection": "no tuning after scoring",
    }


def check_offer_change(a, b, before, after):
    require(len(before) == len(after) == 3, "bad_offer_count")
    for k in ("deck", "globals", "header", "seat", "fixed_tables"):
        require(a[k] == b[k], "unexpected_offer_context:" + k)
    for i, (a_action, b_action) in enumerate(zip(a["actions"], b["actions"], strict=True)):
        require(a_action[0] == b_action[0], "action_metadata_changed")
        if i == 3 or before[i] == after[i]:
            require(a_action[1] == b_action[1], "common_offer_source_changed")


def ensure_card_swap(before, after, old, new):
    for k in ("globals", "header", "seat", "fixed_tables", "actions"):
        require(before[k] == after[k], "collateral_deck_edit:" + k)
    a, b = before["deck"].copy(), after["deck"].copy()
    require(
        (old, 0) in a and (new, 0) not in a and (new, 0) in b and (old, 0) not in b,
        "unexpected_deck_replacement",
    )
    a.pop((old, 0))
    b.pop((new, 0))
    require(list(a.items()) == list(b.items()), "unrelated_deck_rows_changed")


def verify_energy(before, after, S, kb):
    T, SC, RC, PC, VC = S.Table, S.SeatCol, S.RelicCol, S.PotionCol, S.VarCol
    for i, (a, b) in enumerate(zip(before.tables, after.tables, strict=True)):
        if i not in {T.SEATS, T.RELICS, T.POTIONS, T.VARS}:
            require(a == b, "non_energy_table_changed")
    require(before.globals == after.globals, "non_energy_globals")
    a, b = before.tables[T.SEATS][0], after.tables[T.SEATS][0]
    changed = {i for i in range(len(a)) if a[i] != b[i]}
    require(
        changed == {SC.ENERGY, SC.MAX_ENERGY} and all(a[i] == 3 and b[i] == 4 for i in changed),
        "energy_fields",
    )
    ra, rb = before.tables[T.RELICS], after.tables[T.RELICS]
    require(
        rb[:-1] == ra and kb.lookup("relic", rb[-1][RC.RELIC_ID]) == "PHILOSOPHERS_STONE",
        "unexpected_energy_relic",
    )
    require(
        all(
            tuple(v for j, v in enumerate(x) if j != PC.VAR_OFF)
            == tuple(v for j, v in enumerate(y) if j != PC.VAR_OFF)
            for x, y in zip(before.tables[T.POTIONS], after.tables[T.POTIONS], strict=True)
        ),
        "potion_semantic_changed",
    )
    keep = tuple(
        v
        for v in after.tables[T.VARS]
        if not (v[VC.OWNER_TABLE] == T.RELICS and v[VC.OWNER_ROW] == len(ra))
    )
    require(keep == before.tables[T.VARS], "old_item_variables_changed")
    return {
        "seat_columns": ["ENERGY", "MAX_ENERGY"],
        "derived": "append owned stone and its catalog VARS, rebase potion CSR offsets",
        "pure_energy_identified": False,
    }


async def experiment(root, result):
    baseline, kb, enc, S, deck, old_make, _, worker_cls, pins = _source(root)
    from src.relay.counterfactual import sanitize_obs
    from tools.extract_spirenet_laws import BOSS_ROWS, scene

    def make(s, offers):
        frame = sanitize_obs(
            enc.frame(s, S.Kind.CARD_REWARD, offers),
            baseline,
            {"game_mode": "Standard", "reset_flags": baseline.reset_flags},
        )
        require(frame is not None, "sanitizer_rejected")
        enc2 = sanitize_obs(
            frame.encode(), baseline, {"game_mode": "Standard", "reset_flags": baseline.reset_flags}
        )
        require(enc2 is not None and enc2.encode() == frame.encode(), "unstable_reencoding")
        return frame, _signature(frame, s.deck, kb, enc, S, expected_offers=offers)

    def single(s, offers, inverse_s, inverse_offers, base_bytes):
        frame, sig = make(s, offers)
        restored, _ = make(inverse_s, inverse_offers)
        require(restored.encode() == base_bytes, "inverse_byte_mismatch")
        return frame.encode(), sig, restored.encode()

    t2 = replace(
        scene(kb, "IRONCLAD", (1, "UNDERDOCKS", "WATERFALL_GIANT_BOSS"), hp=25, distance=11),
        deck=deck,
    )
    base, base_sig = make(t2, OFFERS)
    raw = base.encode()
    require(raw == old_make(deck).encode() and fingerprint(raw) == BASE_DIGEST, "base_changed")
    seat = base.tables[S.Table.SEATS][0]
    max_hp, hp = seat[S.SeatCol.MAX_HP], seat[S.SeatCol.HP]
    require(max_hp == 80 and hp == 20, "unexpected_baseline_health")
    variants = {}
    diffs = {}
    for v in HP_LEVELS:
        name = f"F_hp_{v}"
        alt = replace(t2, hp_pct=v * 100 / max_hp)
        image, sig, inverse = single(alt, OFFERS, replace(alt, hp_pct=t2.hp_pct), OFFERS, raw)
        frame, _ = make(alt, OFFERS)
        actual = frame.tables[S.Table.SEATS][0]
        require(
            actual[S.SeatCol.HP] == v
            and [i for i in range(len(seat)) if actual[i] != seat[i]] == [S.SeatCol.HP],
            "bad_hp_only_change",
        )
        require(all(base_sig[k] == sig[k] for k in base_sig if k != "seat"), "hp_collateral")
        variants[name] = (image, OFFERS, inverse)
        diffs[name] = {"field": "SEATS.HP", "before": hp, "after": v, "max_hp": max_hp}
    stone = "PHILOSOPHERS_STONE"
    require(stone not in t2.relics and not t2.extra_energy, "energy_baseline")
    meta = kb.get("relics", stone)["base"]["vars"]
    require(meta["Energy"]["base"] == meta["StrengthPower"]["base"] == 1, "stone_not_matched")
    alt = replace(t2, relics=(*t2.relics, stone), extra_energy=True)
    image, _, inverse = single(
        alt, OFFERS, replace(alt, relics=alt.relics[:-1], extra_energy=False), OFFERS, raw
    )
    af, _ = make(alt, OFFERS)
    diffs["F_energy_bundle"] = verify_energy(base, af, S, kb)
    variants["F_energy_bundle"] = (image, OFFERS, inverse)
    for name, offers in G_OFFERS.items():
        back = offers
        for j in range(3):
            if offers[j] != OFFERS[j]:
                back = set_slot(back, j, offers[j], OFFERS[j])
        image, sig, inverse = single(t2, offers, t2, back, raw)
        check_offer_change(base_sig, sig, OFFERS, offers)
        variants[name] = (image, offers, inverse)
        diffs[name] = {"old_offers": OFFERS, "new_offers": offers, "no_row_key_equivalence": True}
    # Fresh, fixed early-act synthetic recipe. No player-history record is used.
    t3 = scene(
        kb,
        "IRONCLAD",
        (1, "UNDERDOCKS", "WATERFALL_GIANT_BOSS"),
        axis="blank",
        hp=75,
        distance=BOSS_ROWS[1] - 1,
        potions=0,
    )
    basic = kb.data["characters"]["IRONCLAD"]["base"]
    base_deck = t3.deck + tuple((x[0], 0) for x in SLOTS)
    t3 = replace(
        t3, deck=base_deck, relics=tuple(basic["starting_relics"]), potions=("BLOCK_POTION",)
    )
    grid = {}
    for a, b in itertools.product((0, 1), repeat=2):
        d = base_deck
        for j, flag in enumerate((a, b)):
            if flag:
                d = set_slot(d, len(d) - 2 + j, (SLOTS[j][0], 0), (SLOTS[j][1], 0))
        frame, sig = make(replace(t3, deck=d), T3_OFFERS)
        grid[f"{a}{b}"] = (d, frame, sig)
    _, f00, s00 = grid["00"]
    require(
        f00.globals[S.G.ACT_FLOOR] == 2 and f00.tables[S.Table.SEATS][0][S.SeatCol.HP] == 60,
        "t3_context",
    )
    for a, b in (("00", "10"), ("01", "11"), ("00", "01"), ("10", "11")):
        j = next(i for i, (x, y) in enumerate(zip(a, b, strict=True)) if x != y)
        ensure_card_swap(grid[a][2], grid[b][2], *SLOTS[j])
    for key, (d, frame, _) in grid.items():
        back = d
        for j in (1, 0):
            if key[j] == "1":
                back = set_slot(back, len(back) - 2 + j, (SLOTS[j][1], 0), (SLOTS[j][0], 0))
        restored, _ = make(replace(t3, deck=back), T3_OFFERS)
        require(back == base_deck and restored.encode() == f00.encode(), "grid_inverse_failed")
        variants["T3_" + key] = (frame.encode(), T3_OFFERS, restored.encode())
        diffs["T3_" + key] = {
            "Fury": int(key[0]),
            "Tremble": int(key[1]),
            "deck_size": len(d),
            "factor_slots": list(d[-2:]),
        }
    result.update(
        pins=pins,
        t2_base=BASE_DIGEST,
        t3_base=fingerprint(f00.encode()),
        t2_deck=deck,
        t3_base_deck=base_deck,
        field_diffs=diffs,
        tier="CPU fp32 EMA, policy only; synthetic recipe, not natural outcomes",
        encodings_verified_before_scoring=True,
        score_calls=[],
    )
    result["catalog"] = {}
    for k in sorted(set(OFFERS + G_OFFERS["G_both"] + T3_OFFERS + sum(SLOTS, ()))):
        meta = kb.get("cards", k)["base"]
        result["catalog"][k] = {
            "text": kb.describe("cards", k, lang="en"),
            **{c: meta.get(c) for c in ("energy_cost", "type", "rarity")},
        }
    worker = worker_cls(baseline)
    try:
        await worker.start()
        require(await worker.warm("IRONCLAD", MODEL), "warm_failed")

        async def score(name, data, offers):
            t = perf_counter()
            got = await worker.score("IRONCLAD", MODEL, [data], timeout=0.4)
            result["score_calls"].append(
                {"name": name, "ms": (perf_counter() - t) * 1000, "status": worker.last_status}
            )
            require(got is not None and len(got) == 1, "score_failed:" + name)
            z = dict(zip(keys(offers), got[0]["logits"], strict=True))
            pairwise(z)
            return z

        bases = {}
        for family, data, offers in (("T2", raw, OFFERS), ("T3", f00.encode(), T3_OFFERS)):
            z = await score(family + "_base", data, offers)
            require(z == await score(family + "_base_repeat", data, offers), "base_not_repeatable")
            bases[family] = z
        result["baselines"] = bases
        result["variants"] = {}
        for name, (data, offers, inverse) in variants.items():
            family = "T3" if name.startswith("T3_") else "T2"
            base_z = bases[family]
            inv = await score(name + "_undo", inverse, T3_OFFERS if family == "T3" else OFFERS)
            require(inv == base_z, "nonzero_inverse_logits:" + name)
            z = await score(name, data, offers)
            require(
                z == await score(name + "_repeat", data, offers), "nonzero_repeat_logits:" + name
            )
            result["variants"][name] = {
                "scores": z,
                "order": sorted(z, key=z.get, reverse=True),
                "gaps": pairwise(z),
                "vs_family_base": contrast(base_z, z),
                "repeat_max_abs": 0.0,
                "inverse_max_abs": 0.0,
                "frame_sha256": fingerprint(data),
            }
        result["T3_factorial"] = factorial(
            {k: result["variants"]["T3_" + k]["scores"] for k in grid}
        )
        result["status"] = "pass"
    finally:
        await worker.close()


def audit(r):
    if r["status"] != "pass":
        return "# W4 权重探针未完成\n\n" + r.get("reason", "unknown") + "\n"
    v = r["variants"]
    lines = [
        "# 第三轮 W4 · 真实 CPU 权重 × 公开合成奖励屏",
        "",
        "两个合成基础局面，实际玩家局面/真实 Host/语言模型调用/费用均为 0。",
        "预登记在推理前写入；权重、编解码指纹及每次前向耗时见 result.json。",
        "逐变体规范重编码及逆操作校验，所有恢复与重复分数最大绝对误差为 0。",
        "",
        "## T2-F/G",
        "",
        "|条件|黑暗之拥−跳过|相对基线 Δg|完整排序|",
        "|---|---:|---:|---|",
    ]
    base = r["baselines"]["T2"]
    target = "card:DARK_EMBRACE"
    bg = base[target] - base["SKIP"]
    lines.append(
        f"|原基线 20/80|{bg:.4f}|0|{' > '.join(sorted(base, key=base.get, reverse=True))}|"
    )
    for name, row in v.items():
        if name.startswith("T3_"):
            continue
        gap = row["scores"][target] - row["scores"]["SKIP"]
        lines.append(f"|{name}|{gap:.4f}|{gap - bg:+.4f}|{' > '.join(row['order'])}|")
    lines += [
        "",
        "HP 是绝对值；贤者之石组合改变 3→4 能量并伴随敌人力量，"
        "不是纯费用因果；奖励屏不能证明当前回合余费。G 只比较共同实体，换走的卡不按行续接。",
        "",
        "## T3 四格（等长替换）",
        "",
        "F=双重打击→涅奥之怒，V=武装→战栗。"
        "始终已有痛击，V 是额外来源而非从无到有。不同卡本身也有不同伤害、消耗及升级效果。",
        "",
        "|F,V|耸肩−巨像|耸肩−跳过|全部候选排序|",
        "|---|---:|---:|---|",
    ]
    for key in ("00", "10", "01", "11"):
        row = v["T3_" + key]
        a, b = row["scores"]["card:SHRUG_IT_OFF"], row["scores"]["card:COLOSSUS"]
        lines.append(
            f"|{key}|{a - b:.4f}|{a - row['scores']['SKIP']:.4f}|{' > '.join(row['order'])}|"
        )
    lines += ["", "|对比|F@V0|F@V1|V@F0|V@F1|交互差分|", "|---|---:|---:|---:|---:|---:|"]
    for pair, vals in r["T3_factorial"].items():
        lines.append("|" + pair + "|" + "|".join(f"{x:+.4f}" for x in vals.values()) + "|")
    lines += ["", "## 全候选原始分数和差值", ""]
    for name, row in v.items():
        lines.append(f"- **{name}** logits: " + json.dumps(row["scores"], ensure_ascii=False))
        lines.append("  当前六对分差：" + json.dumps(row["gaps"], ensure_ascii=False))
        lines.append(
            "  对同一基线的共同动作对 Δg："
            + json.dumps(row["vs_family_base"]["gap_changes"], ensure_ascii=False)
        )
    lines += [
        "",
        "本报告表示给定教师在两个指定合成配方上的输入敏感性。"
        "没有自然局面复现、独立误差带、真实护栏历史或后续胜率，不能推出通用策略因果。",
    ]
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--external-root", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    out = args.output_dir.resolve()
    allow = Path(__file__).resolve().parents[3] / "artifacts/explain"
    require(out.is_relative_to(allow) and out != allow, "outside_ignored_artifacts")
    out.mkdir(parents=True, exist_ok=False)
    (out / "tmp").mkdir()
    os.environ.update(TEMP=str(out / "tmp"), TMP=str(out / "tmp"), PYTHONDONTWRITEBYTECODE="1")
    write_json(out / "preregistration.json", design())
    r = {
        "schema": "ex.round3_w4_probes/1",
        "status": "blocked",
        "synthetic_base_groups": 2,
        "real_player_states": 0,
        "host_starts": 0,
        "paid_requests": 0,
        "spend": 0,
        "pure_energy_control": {
            "status": "not_run",
            "reason": "noncombat current energy without a generating mechanism is not identified",
        },
    }
    t = perf_counter()
    try:
        asyncio.run(experiment(args.external_root.resolve(strict=True), r))
    except (ValueError, ImportError, OSError, RuntimeError, KeyError, TimeoutError) as exc:
        r["reason"] = f"{type(exc).__name__}: {exc}"
    r["wall_seconds"] = perf_counter() - t
    write_json(out / "result.json", r)
    (out / "audit.md").write_text(audit(r), encoding="utf-8")
    print(json.dumps({k: r.get(k) for k in ("status", "reason", "wall_seconds")}))
    return int(r["status"] != "pass")


if __name__ == "__main__":
    raise SystemExit(main())
