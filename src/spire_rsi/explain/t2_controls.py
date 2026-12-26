"""Preregistered T2 probes on the historical, *synthetic* public reward screen.

The optional native command imports the author's local v0.115 fixture encoder and
locked stdio-only CPU scorer. It never reads a player run, starts a Host, samples
a game, calls a language model or changes the original recommendation.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import os
import runpy
import sys
from collections import Counter
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from time import perf_counter

OFFERS = ("DARK_EMBRACE", "IRON_WAVE", "ARMAMENTS")
KEYS = (*("card:" + c for c in OFFERS), "SKIP")
TARGET, SKIP = KEYS[0], KEYS[-1]
MODEL = "IRONCLAD-s49r4-h18-v97070-ema.pt"
BASE_DIGEST = "7c569645c19a818bacc16e3ba9d9705151760c38ec543ba728ed0fd91c0d83bb"


@dataclass(frozen=True)
class Control:
    name: str
    old: str
    new: str | None
    hypothesis: str
    confounds: str


CONTROLS = (
    Control(
        "delete_stoke_anchor",
        "STOKE",
        None,
        "reproduce the historical negative gap shift",
        "both the exhaust source and one card are lost",
    ),
    Control(
        "matched_non_exhaust",
        "STOKE",
        "ONE_TWO_PUNCH",
        "losing exhaust synergy should reduce the target/skip gap at fixed deck size",
        "same role, rare skill, 1 energy, unupgraded; extra attacks are not random generation",
    ),
    Control(
        "unrelated_deletion",
        "TWIN_STRIKE",
        None,
        "expect less gap loss than deleting STOKE if thickness alone is insufficient",
        "no exhaust/draw; removing one early attack also changes combat strength",
    ),
    Control(
        "alternative_exhaust",
        "STOKE",
        "BURNING_PACT",
        "a different exhaust source should rescue some gap vs the matched non-exhaust control",
        "same role, skill, 1 energy and size; different rarity, draw and one-card exhaust",
    ),
)


def require(value, reason):
    if not value:
        raise ValueError(reason)


def fingerprint(value):
    return hashlib.sha256(value).hexdigest()


def write_json(path, value):
    with path.open("x", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")


def apply_edit(deck, control):
    """Represent one named structural change without observing the resulting scores."""
    key = (control.old, 0)
    require(deck.count(key) == 1, "missing_or_nonunique_edit_target")
    index = deck.index(key)
    result = list(deck)
    if control.new is None:
        result.pop(index)
    else:
        require((control.new, 0) not in deck, "ambiguous_replacement_row")
        result[index] = (control.new, 0)
    return tuple(result), index


def undo_edit(variant_deck, control, index):
    """Reinsert at the original slot or restore the variant's verified replacement."""
    out = list(variant_deck)
    if control.new is None:
        require(0 <= index <= len(out), "bad_inverse_slot")
        out.insert(index, (control.old, 0))
    else:
        require(0 <= index < len(out) and out[index] == (control.new, 0), "wrong_inverse_target")
        out[index] = (control.old, 0)
    return tuple(out)


def compare_scores(before, after, keys=KEYS):
    require(len(keys) == len(before) == len(after) and len(set(keys)) == len(keys), "score_shape")
    require(TARGET in keys and SKIP in keys, "missing_target_or_skip")
    require(
        all(type(x) in (int, float) and math.isfinite(x) for x in (*before, *after)),
        "nonfinite_score",
    )
    z, q = dict(zip(keys, before, strict=True)), dict(zip(keys, after, strict=True))
    old_order = sorted(keys, key=z.__getitem__, reverse=True)
    new_order = sorted(keys, key=q.__getitem__, reverse=True)
    fixed = next(k for k in old_order if k not in (TARGET, SKIP))

    def gap(a, b):
        return {"before": z[a] - z[b], "after": q[a] - q[b], "delta": (q[a] - q[b]) - (z[a] - z[b])}

    return {
        "before_logits": z,
        "after_logits": q,
        "before_order": old_order,
        "after_order": new_order,
        "flip": old_order[0] != new_order[0],
        "fixed_strongest_non_skip_competitor": fixed,
        "after_strongest_non_skip_competitor": next(
            k for k in new_order if k not in (TARGET, SKIP)
        ),
        "fixed_strongest_legal_competitor": next(k for k in old_order if k != TARGET),
        "comparisons": {
            k: {
                "delta_logit": q[k] - z[k],
                "vs_skip": gap(k, SKIP),
                "vs_fixed_competitor": gap(k, fixed),
                "vs_strongest_other_at_baseline": gap(k, next(a for a in old_order if a != k)),
            }
            for k in keys
        },
    }


def _signature(frame, deck, kb, enc, S, expected_offers=OFFERS):
    """Reject layouts outside THIS fixture, not a permissive generic OBS adapter."""
    T, C, A, Opt, V = S.Table, S.CardCol, S.ActionCol, S.OptionCol, S.VarCol
    ts = frame.tables
    require(len(ts) == 32 and frame.kind == "CARD_REWARD", "unsupported_fixture_layout")
    nonempty = {i for i, rows in enumerate(ts) if rows}
    require(
        nonempty
        == {T.SEATS, T.CARDS, T.ACTIONS, T.OPTIONS, T.VARS, T.RELICS, T.POTIONS, S.PUB_RUN_TABLE},
        "unexpected_table_or_dependency",
    )
    require(len(ts[T.SEATS]) == 1 and frame.globals[S.G.ASCENSION] == 10, "seat_or_ascension")
    (seat,) = ts[T.SEATS]
    require(seat[S.SeatCol.DECK_COUNT] == len(deck), "deck_count_mismatch")
    require(frame.header[S.H.N_ACTIONS] == len(ts[T.ACTIONS]) == 4, "action_count_mismatch")
    require(
        frame.globals[S.G.CARD_REWARD_FLAGS] & int(S.CardRewardFlag.CAN_SKIP), "skip_not_available"
    )
    seen, deck_rows, offers = Counter(), {}, []
    for row in ts[T.CARDS]:
        ident = kb.lookup("card", row[C.CARD_ID])
        require(ident is not None and row[C.SEAT] == 0 and row[C.COUNT] > 0, "card_owner_or_id")
        key = (ident, row[C.UPGRADE_LEVEL])
        if row[C.ZONE] == S.Zone.DECK:
            require(key not in deck_rows and row[C.POS] == -1, "deck_row_or_private_order")
            seen[key] += row[C.COUNT]
            deck_rows[key] = row
        else:
            require(row[C.ZONE] == S.Zone.OFFER and row[C.POS] == len(offers), "offer_zone_or_pos")
            offers.append(key)
        expected = enc.card(ident, key[1], row[C.COUNT], row[C.ZONE], row[C.POS])
        require(all(row[k] == v for k, v in expected.items()), "card_static_field_mismatch")
    require(
        seen == Counter(deck) and offers == [(k, 0) for k in expected_offers],
        "deck_or_offers_changed",
    )
    # No option references to cards beyond the direct PICK actions in this fixture.
    require(len(ts[T.OPTIONS]) == 1, "unexpected_option")
    (option,) = ts[T.OPTIONS]
    require(
        option[Opt.KIND] == S.OptionKind.CARD_REWARD_ALT
        and kb.lookup("card_reward_alt", option[Opt.KEY_ID]) == SKIP
        and option[Opt.REF_ROW] == option[Opt.REF_TABLE] == -1,
        "skip_option_mismatch",
    )
    # Every var belongs to a real, stable owned relic or potion and has the correct CSR slice.
    for index, row in enumerate(ts[T.VARS]):
        table, owner = row[V.OWNER_TABLE], row[V.OWNER_ROW]
        require(
            table in (T.RELICS, T.POTIONS)
            and 0 <= owner < len(ts[table])
            and row[V.TARGET_ROW] == -1,
            "variable_reference",
        )
        cols = S.RelicCol if table == T.RELICS else S.PotionCol
        parent = ts[table][owner]
        require(
            parent[cols.VAR_OFF] <= index < parent[cols.VAR_OFF] + parent[cols.VAR_CNT],
            "variable_slice",
        )
    actions = []
    for i, row in enumerate(ts[T.ACTIONS]):
        require(row[A.SEAT] == 0 and row[A.TGT_ROW] == -1, "different_seat_or_target")
        tab, idx = row[A.SRC_TABLE], row[A.SRC_ROW]
        require(0 <= idx < len(ts[tab]), "action_reference")
        if i < len(expected_offers):
            require(row[A.VERB] == S.Verb.PICK_OFFER_CARD and tab == T.CARDS, "not_card_offer")
            src = ts[tab][idx]
            require(
                src[C.ZONE] == S.Zone.OFFER
                and src[C.POS] == i
                and kb.lookup("card", src[C.CARD_ID]) == expected_offers[i],
                "changed_offer_target",
            )
        else:
            require(
                row[A.VERB] == S.Verb.CHOOSE_OPTION and (tab, idx) == (T.OPTIONS, 0),
                "changed_skip_target",
            )
            src = option
        # Numeric row may move; compare complete resolved source and all other action fields.
        actions.append((tuple(v for j, v in enumerate(row) if j != A.SRC_ROW), src))
    return {
        "deck": deck_rows,
        "actions": actions,
        "globals": frame.globals,
        "header": tuple(v for i, v in enumerate(frame.header) if i != S.H.FRAME_BYTES),
        "seat": tuple(v for i, v in enumerate(seat) if i != S.SeatCol.DECK_COUNT),
        "fixed_tables": tuple(
            t for i, t in enumerate(ts) if i not in (T.CARDS, T.SEATS, T.ACTIONS)
        ),
    }


def check_signatures(base, changed, control):
    for k in ("actions", "globals", "header", "seat", "fixed_tables"):
        require(base[k] == changed[k], "unexpected_change:" + k)
    a, b = dict(base["deck"]), dict(changed["deck"])
    require((control.old, 0) in a and (control.old, 0) not in b, "wrong_removed_card")
    a.pop((control.old, 0))
    if control.new is not None:
        require((control.new, 0) in b and (control.new, 0) not in a, "wrong_added_card")
        b.pop((control.new, 0))
    require(list(a.items()) == list(b.items()), "collateral_deck_change")


def _field_diff(base, variant, op, S, kb):
    """Describe raw changes, including row rebases that keep identical action sources."""
    T, C, A = S.Table, S.CardCol, S.ActionCol

    def one(frame, ident):
        rows = [
            (i, row)
            for i, row in enumerate(frame.tables[T.CARDS])
            if row[C.ZONE] == S.Zone.DECK
            and row[C.UPGRADE_LEVEL] == 0
            and kb.lookup("card", row[C.CARD_ID]) == ident
        ]
        require(len(rows) == 1, "wrong_target_multiplicity")
        return rows[0]

    old_index, old = one(base, op.old)
    new_index, new = one(variant, op.new) if op.new else (None, None)
    columns = {}
    if new is not None:
        require(old_index == new_index, "replacement_moved")
        columns = {col.name: [old[col], new[col]] for col in C if old[col] != new[col]}
        require(
            set(columns) <= {"CARD_ID", "ENERGY_COST", "STAR_COST", "COST_FLAGS", "KEYWORD_BITS"},
            "unexpected_replacement_column",
        )
    return {
        "deck_card_before": [op.old, 0, old_index],
        "deck_card_after": [op.new, 0, new_index] if new is not None else None,
        "replacement_changed_columns": columns,
        "removed_row_columns": {col.name: old[col] for col in C} if new is None else None,
        "seat_deck_counts": [x.tables[T.SEATS][0][S.SeatCol.DECK_COUNT] for x in (base, variant)],
        "action_source_row_rebase": {
            key: [old_a[A.SRC_ROW], new_a[A.SRC_ROW]]
            for key, old_a, new_a in zip(
                KEYS, base.tables[T.ACTIONS], variant.tables[T.ACTIONS], strict=True
            )
        },
        "table_row_counts_before_after": {
            str(t): [len(x), len(y)]
            for t, (x, y) in enumerate(zip(base.tables, variant.tables, strict=True))
            if x != y
        },
    }


def _source(root):
    """Only opt-in native runs use the caller's existing pinned local installation."""
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(root))
    from src.relay.counterfactual import ProbeWorker, sanitize_obs, variants
    from src.relay.wire import Baseline
    from tools.extract_spirenet_laws import LOCK, Encoder, KnowledgeBase, S, scene

    require(LOCK.resolve() == root / "config/baseline.lock.json", "wrong_fixture_source")
    v5 = runpy.run_path(str(root / "tests/integration/test_v5_live_probe.py"))
    lock = json.loads(LOCK.read_bytes())
    b, kb = Baseline.load(LOCK), KnowledgeBase.load()
    require(b.models.get(MODEL) == "IRONCLAD", "wrong_model")
    enc = Encoder(kb, lock["protocol"])
    s = scene(
        kb, "IRONCLAD", (1, "UNDERDOCKS", "WATERFALL_GIANT_BOSS"), "transition", hp=25, distance=11
    )
    deck = tuple(c for c in s.deck if c[0] not in ("STOKE", "DARK_EMBRACE", "FEEL_NO_PAIN"))
    deck += (("STOKE", 0),)
    req = {"game_mode": "Standard", "reset_flags": b.reset_flags}

    def decode(raw):
        frame = sanitize_obs(raw, b, req)
        require(frame is not None, "public_sanitizer_rejected")
        return frame

    def make(d):
        frame = decode(enc.frame(replace(s, deck=d), S.Kind.CARD_REWARD, OFFERS))
        require(decode(frame.encode()).encode() == frame.encode(), "codec_not_idempotent")
        return frame

    old = decode(v5["_floor6"](enc, kb)).encode()
    require(
        old == make(deck).encode() and fingerprint(old) == BASE_DIGEST,
        "historical_base_bytes_mismatch",
    )
    model_metadata = next(x for x in lock["weights"]["files"] if x["filename"] == MODEL)
    pins = {k: model_metadata[k] for k in ("filename", "sha256", "upstream_match")}
    pins.update(
        {
            "fixture_builder_sha256": fingerprint(
                (root / "tests/integration/test_v5_live_probe.py").read_bytes()
            ),
            "encoder_sha256": fingerprint((root / "tools/extract_spirenet_laws.py").read_bytes()),
            "worker_sha256": fingerprint((root / "tools/probe_worker.py").read_bytes()),
            "protocol": b.wire_version,
            "reset_flags": b.reset_flags,
            "vocab_hash": b.vocab_hash,
            "catalog_hash": b.catalog_hash,
            "game_build": b.game_version,
            "advisor_version": b.mod_version,
        }
    )
    return b, kb, enc, S, deck, make, variants, ProbeWorker, pins


async def _experiment(root, report):
    b, kb, enc, schema, deck, make, variants, worker_cls, pins = _source(root)
    f = make(deck)
    base = f.encode()
    sig = _signature(f, deck, kb, enc, schema)
    report.update(
        pins=pins,
        baseline_deck=deck,
        baseline_frame_sha256=fingerprint(base),
        baseline_actions=KEYS,
        precision="CPU fp32 EMA, rules_mode=ckpt; no UXGuard",
    )
    report["matching_facts"] = {}
    for key in ("STOKE", "ONE_TWO_PUNCH", "TWIN_STRIKE", "BURNING_PACT"):
        meta = kb.get("cards", key)["base"]
        report["matching_facts"][key] = {
            k: meta.get(k) for k in ("character", "type", "rarity", "energy_cost", "keywords")
        }
        report["matching_facts"][key]["description_en"] = kb.describe("cards", key, lang="en")
    spec = report["matching_facts"]
    for key in ("STOKE", "ONE_TWO_PUNCH", "BURNING_PACT"):
        require(
            (spec[key]["character"], spec[key]["type"], spec[key]["energy_cost"])
            == ("IRONCLAD", "Skill", 1),
            "cost_type_role_mismatch",
        )
    require(
        spec["STOKE"]["rarity"] == spec["ONE_TWO_PUNCH"]["rarity"] == "Rare",
        "matched_rarity_mismatch",
    )
    require(
        all("exhaust" in spec[key]["description_en"].lower() for key in ("STOKE", "BURNING_PACT")),
        "missing_exhaust_source",
    )
    require(
        all(
            "exhaust" not in spec[key]["description_en"].lower()
            for key in ("ONE_TWO_PUNCH", "TWIN_STRIKE")
        ),
        "negative_control_has_exhaust",
    )
    edits = []
    for op in CONTROLS:
        d, slot = apply_edit(deck, op)
        variant = make(d)
        check_signatures(sig, _signature(variant, d, kb, enc, schema), op)
        restored = undo_edit(d, op, slot)
        reverse = make(restored)
        require(restored == deck and reverse.encode() == base, "roundtrip_not_exact")
        edits.append((op, variant, reverse, _field_diff(f, variant, op, schema, kb)))
    report["checks"] = {
        "base_matches_original_builder_and_pinned_digest": True,
        "named_action_identity": True,
        "all_unaffected_tables_identical": True,
        "catalog_derived_card_fields": True,
        "seat_aggregate_and_CSR": True,
        "inverse_edit_plus_encoding_exact": True,
        "codec_idempotent": True,
        "verified_control_count": len(edits),
    }
    calls = []
    worker = worker_cls(b)
    try:
        await worker.start()
        require(await worker.warm("IRONCLAD", MODEL), "warmup_failed")

        async def score(name, frames):
            t = perf_counter()
            result = await worker.score("IRONCLAD", MODEL, frames, timeout=0.4)
            calls.append(
                {
                    "name": name,
                    "n": len(frames),
                    "elapsed_ms": (perf_counter() - t) * 1000,
                    "status": worker.last_status,
                }
            )
            require(result is not None and len(result) == len(frames), "score_failed:" + name)
            return [r["logits"] for r in result]

        (first,) = await score("single_baseline", [base])
        (again,) = await score("single_repeat", [base])
        require(first == again, "single_baseline_nondeterministic")
        legal = tuple(sorted(range(len(KEYS)), key=first.__getitem__, reverse=True))
        history = variants(f, kb, allowed=legal, target=OFFERS[0])
        (anchor,) = [i for i, v in enumerate(history, 1) if v.factor == "deck" and v.id == "STOKE"]
        require(
            len(history) == 15 and history[anchor - 1].frame.encode() == edits[0][1].encode(),
            "historical_anchor_or_batch_mismatch",
        )
        scores = await score("historical_batch16", [base, *(v.frame.encode() for v in history)])
        old = compare_scores(scores[0], scores[anchor])
        delta = old["comparisons"][TARGET]
        report["historical_batch16"] = {
            "frame_count": len(scores),
            "stoke_deletion_batch_index": anchor,
            "names": ["base", *[{"factor": v.factor, "id": v.id} for v in history]],
            "all_policy_logits": scores,
            "anchor": old,
            "single_vs_batch_base_max_abs": max(
                abs(a - b) for a, b in zip(first, scores[0], strict=True)
            ),
        }
        # Historical JSON published to four decimal places, comparison at that precision only.
        require(
            round(delta["delta_logit"], 4) == -7.4295
            and round(delta["vs_skip"]["delta"], 4) == -10.5767
            and old["before_order"][0] == TARGET
            and old["after_order"][0] == SKIP,
            "historical_effect_not_reproduced",
        )
        report["controls"] = {}
        for control, frame, inverse, diff in edits:
            name = control.name
            (restored,) = await score(name + "_inverse", [inverse.encode()])
            require(restored == first, "nonzero_inverse_score_error:" + name)
            (row,) = await score(name + "_variant", [frame.encode()])
            (repeated,) = await score(name + "_repeat", [frame.encode()])
            require(row == repeated, "nonzero_variant_repeat_error:" + name)
            result = compare_scores(first, row)
            result.update(
                status="pass",
                source="synthetic_public_state_real_cpu_policy",
                inverse_max_abs_error=0.0,
                repeat_max_abs_error=0.0,
                frame_sha256=fingerprint(frame.encode()),
                restored_sha256=fingerprint(inverse.encode()),
                edited_deck_count=len(deck) - int(control.new is None),
                field_diff=diff,
            )
            report["controls"][name] = result
        report["status"] = "pass"
    finally:
        await worker.close()
        report["score_calls"] = calls
        report["forward_frames_requested"] = sum(x["n"] for x in calls)
        report["single_frame_calls"] = sum(x["n"] == 1 for x in calls)
        report["batch16_calls"] = sum(x["n"] == 16 for x in calls)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--external-root", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    out = args.output_dir.resolve()
    allowed = Path(__file__).resolve().parents[3] / "artifacts/explain"
    require(
        out.is_relative_to(allowed) and out != allowed, "output_outside_ignored_experiment_root"
    )
    out.mkdir(parents=True, exist_ok=False)
    (out / "tmp").mkdir()
    os.environ.update(TEMP=str(out / "tmp"), TMP=str(out / "tmp"), PYTHONDONTWRITEBYTECODE="1")
    write_json(
        out / "preregistration.json",
        {
            "schema": "ex.t2_controls_design/1",
            "changes": [asdict(x) for x in CONTROLS],
            "pairs": ["DARK_EMBRACE vs SKIP", "DARK_EMBRACE vs baseline strongest non-skip card"],
            "controls_all_identified_before_any_scoring": True,
            "independent_real_groups": 0,
            "primary_comparison": "single CPU per frame; repeat baseline, inverse, variant",
            "history_comparison": "original 16-frame batch; rounded anchor at four decimals",
            "publication": False,
        },
    )
    report = {
        "schema": "ex.t2_controls_result/1",
        "status": "blocked",
        "synthetic_base_groups": 1,
        "historical_player_states": 0,
        "real_host_starts": 0,
        "language_model_requests": 0,
        "spend": 0,
        "guard_history": "unavailable",
        "real_strategy_effect": "not_measured",
        "independent_direction_calibration": "unavailable; numeric gaps only",
        "counterfactual_reachability": "unknown; no gameplay or rollout",
    }
    start = perf_counter()
    try:
        asyncio.run(_experiment(args.external_root.resolve(strict=True), report))
    except (ValueError, OSError, ImportError, KeyError, RuntimeError, TimeoutError) as exc:
        report.update(status="blocked", reason=f"{type(exc).__name__}: {exc}")
    report["wall_seconds"] = perf_counter() - start
    write_json(out / "result.json", report)
    print(json.dumps({k: report[k] for k in ("status", "wall_seconds", "reason") if k in report}))
    return int(report["status"] != "pass")


if __name__ == "__main__":
    raise SystemExit(main())
