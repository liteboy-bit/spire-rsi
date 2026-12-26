"""Offline unit tests for live_capture_v0115 frame validation, import, and parity audit."""

from __future__ import annotations

import hashlib
import json
import struct
from enum import IntEnum
from pathlib import Path
from types import SimpleNamespace

import pytest

from spire_rsi.explain.capture import read_bundle
from spire_rsi.explain.live_v0115_import import (
    WEIGHTS_BY_ROLE,
    LocalV0115Scorer,
    _fnv1a32,
    build_counterfactual_atlas,
    check_sanitized_v0115_frame_bytes,
    compare_live_vs_cpu,
    discover_live_captures,
    export_live_v0115_bundle,
    make_case_id,
    make_v0115_frame_verifier,
)
from spire_rsi.explain.profiles import Invalid


class _MsgType(IntEnum):
    OBS = 1


class _FrameFlag(IntEnum):
    HAS_MAP = 1
    TEAM_VIEW = 2
    DECK_IN_COMBAT = 4
    UPGRADE_PREVIEW = 64


class _G(IntEnum):
    KIND = 0
    N_SEATS = 2
    ASCENSION = 6
    ACT_INDEX = 8
    TOTAL_FLOOR = 11
    IN_COMBAT = 19


class _Table(IntEnum):
    SEATS = 0
    CARDS = 1
    VARS = 2
    CREATURES = 3
    POWERS = 4
    INTENTS = 5
    RELICS = 6
    POTIONS = 7
    ORBS = 8
    ARROWS = 9
    MAP_NODES = 10
    MAP_EDGES = 11
    OPTIONS = 12
    REFS = 13
    CELLS = 14
    ACTIONS = 15


class _SeatCol(IntEnum):
    SEAT = 0
    CHARACTER_ID = 1
    HP = 2
    MAX_HP = 3
    GOLD = 4
    BLOCK = 5
    ENERGY = 6
    DECK_COUNT = 7


class _CardCol(IntEnum):
    ZONE = 0
    COUNT = 1
    CARD_ID = 2
    UPGRADE_LEVEL = 3
    ENERGY_COST = 4
    SEAT = 5
    LINK_ROW = 6


class _RelicCol(IntEnum):
    ZONE = 0
    RELIC_ID = 1


class _PotionCol(IntEnum):
    ZONE = 0
    POTION_ID = 1


class _CreatureCol(IntEnum):
    KIND = 0
    MODEL_ID = 1


class _CreatureKind(IntEnum):
    PLAYER = 1
    ENEMY = 2


class _MapNodeCol(IntEnum):
    ROW = 0
    COL = 1
    POINT_TYPE = 2
    STATE = 3
    RESOLVED_ROOM = 4


class _MapNodeState(IntEnum):
    NORMAL = 0
    REACHABLE = 1
    VISITED = 2
    CURRENT = 3


class _OptionCol(IntEnum):
    KIND = 0
    KEY_ID = 1
    PRICE = 2
    REF_TABLE = 3
    REF_ROW = 4


class _OptionKind(IntEnum):
    CARD_REWARD_ALT = 3


class _RefCol(IntEnum):
    OWNER_TABLE = 0
    OWNER_ROW = 1
    CATEGORY = 2
    VOCAB_ID = 3


class _StructRefCol(IntEnum):
    OWNER_TABLE = 0
    OWNER_ROW = 1
    ROLE = 2
    VOCAB_ID = 3


class _StructRefRole(IntEnum):
    EVENT_GAIN_RELIC = 7


class _ActionCol(IntEnum):
    VERB = 0
    SRC_ROW = 1
    TGT_ROW = 2


class _Zone(IntEnum):
    DECK = 1
    HAND = 2
    CHOICE = 3
    OFFER = 4
    PREVIEW = 9


class _ItemZone(IntEnum):
    OWNED = 0
    OFFER = 1


_SCHEMA = SimpleNamespace(
    FRAME_MAGIC=0x53545332,
    DATA_OFFSET=640,
    DIR_OFFSET=320,
    N_TABLES=16,
    GLOBAL_LEN=64,
    STRUCT_REF_TABLE=20,
    MsgType=_MsgType,
    FrameFlag=_FrameFlag,
    G=_G,
    Table=_Table,
    SeatCol=_SeatCol,
    CardCol=_CardCol,
    RelicCol=_RelicCol,
    PotionCol=_PotionCol,
    CreatureCol=_CreatureCol,
    CreatureKind=_CreatureKind,
    MapNodeCol=_MapNodeCol,
    MapNodeState=_MapNodeState,
    OptionCol=_OptionCol,
    OptionKind=_OptionKind,
    RefCol=_RefCol,
    StructRefCol=_StructRefCol,
    StructRefRole=_StructRefRole,
    ActionCol=_ActionCol,
    Zone=_Zone,
    ItemZone=_ItemZone,
    REF_CATEGORY_VOCAB={1: "relic"},
    OPTION_KEY_VOCAB={3: "card_reward_alt"},
)


class _Vocab:
    _NAMES = {
        ("character", 2): "IRONCLAD",
        ("card", 10): "STRIKE_IRONCLAD",
        ("card", 11): "STOKE",
        ("card", 12): "DARK_EMBRACE",
        ("card", 13): "IRON_WAVE",
        ("relic", 20): "BURNING_BLOOD",
        ("relic", 21): "DOWSING_ROD",
        ("potion", 30): "FIRE_POTION",
        ("enum:MapPointType", 1): "MONSTER",
        ("card_reward_alt", 1): "SKIP",
    }

    def name(self, category: str, idx: int) -> str:
        return self._NAMES[(category, int(idx))]


def _pack_32_table_frame(
    *,
    flags: int = 0,
    in_combat: int = 0,
    card_zone_override: int | None = None,
    extra_cards: list[list[int]] | None = None,
    map_nodes_override: list[list[int]] | None = None,
) -> bytes:
    gvals = [0] * 64
    gvals[int(_G.KIND)] = 5  # CARD_REWARD
    gvals[int(_G.N_SEATS)] = 1
    gvals[int(_G.ASCENSION)] = 10
    gvals[int(_G.ACT_INDEX)] = 0
    gvals[int(_G.TOTAL_FLOOR)] = 6
    gvals[int(_G.IN_COMBAT)] = in_combat

    tables: list[tuple[int, list[list[int]]]] = [(1, []) for _ in range(32)]
    tables[int(_Table.SEATS)] = (8, [[0, 2, 55, 80, 115, 0, 3, 6]])
    base_cards = [
        [card_zone_override or int(_Zone.DECK), 5, 10, 0, 1, 0, -1],
        [int(_Zone.DECK), 1, 11, 0, 1, 0, -1],
        [int(_Zone.OFFER), 1, 12, 0, 2, -1, -1],
        [int(_Zone.OFFER), 1, 13, 0, 1, -1, -1],
    ]
    if extra_cards:
        base_cards.extend(extra_cards)
    tables[int(_Table.CARDS)] = (7, base_cards)
    tables[int(_Table.RELICS)] = (
        2,
        [
            [int(_ItemZone.OWNED), 20],
            [int(_ItemZone.OFFER), 21],  # offer relic must not leak into owned inventory
        ],
    )
    tables[int(_Table.POTIONS)] = (2, [[int(_ItemZone.OWNED), 30]])
    tables[int(_Table.MAP_NODES)] = (
        5,
        map_nodes_override
        if map_nodes_override is not None
        else [
            [0, 1, 1, int(_MapNodeState.VISITED), 2],
            [1, 1, 1, int(_MapNodeState.REACHABLE), 0],
        ],
    )
    tables[int(_Table.MAP_EDGES)] = (2, [[0, 1]])
    tables[int(_Table.OPTIONS)] = (5, [[int(_OptionKind.CARD_REWARD_ALT), 1, -1, -1, -1]])
    tables[int(_Table.ACTIONS)] = (
        3,
        [
            [12, 2, -1],  # PICK_OFFER_CARD Dark Embrace
            [12, 3, -1],  # PICK_OFFER_CARD Iron Wave
            [11, 0, -1],  # CHOOSE_OPTION -> CARD_REWARD_ALT SKIP
        ],
    )

    directory: list[bytes] = []
    chunks: list[bytes] = []
    pos = 640
    for tid, (width, rows) in enumerate(tables):
        raw = b"".join(struct.pack(f"<{width}i", *r) for r in rows)
        chk = _fnv1a32(raw)
        at = pos + (20 if tid >= 16 else 0)
        entry = struct.pack("<iiiiI", tid, len(rows), width, at, chk)
        if tid < 16:
            directory.append(entry)
            chunks.append(raw)
        else:
            chunks.append(entry + raw)
        pos = at + len(raw)

    hdr = [0] * 16
    hdr[0] = 0x53545332
    hdr[1] = 1
    hdr[2] = int(_MsgType.OBS)
    hdr[7] = pos
    hdr[8] = 32
    hdr[9] = 64
    hdr[10] = flags
    hdr[12] = len(tables[int(_Table.ACTIONS)][1])
    return struct.pack("<16i", *hdr) + struct.pack("<64i", *gvals) + b"".join(directory + chunks)


def _fake_parse_frame(data: bytes) -> SimpleNamespace:
    hdr = struct.unpack_from("<16i", data, 0)
    gvals = list(struct.unpack_from("<64i", data, 64))
    n_tables = hdr[8]
    n_actions = hdr[12]
    tables: list[list[list[int]]] = []
    pos = 640
    for tid in range(n_tables):
        off = 320 + tid * 20 if tid < 16 else pos
        _, rows, width, data_off, _ = struct.unpack_from("<iiiiI", data, off)
        trows = [
            list(struct.unpack_from(f"<{width}i", data, data_off + i * width * 4))
            for i in range(rows)
        ]
        tables.append(trows)
        pos = data_off + rows * width * 4
    return SimpleNamespace(
        gvals=gvals,
        n_actions=n_actions,
        struct_ref=tables[20] if len(tables) > 20 else [],
        table=lambda i: tables[i],
    )


class _FakeModel:
    def forward_batch_with_trunk(self, frames, **_kwargs):
        logits = [[4.2, -1.0, 0.5][: f.n_actions] for f in frames]
        pwins = [0.85 for _ in frames]
        return None, logits, pwins, None


def test_frame_validator_rejects_private_flags_combat_and_hand_cards() -> None:
    good = _pack_32_table_frame()
    checked = check_sanitized_v0115_frame_bytes(good, _SCHEMA)
    assert checked["table_count"] == 32 and checked["all_columns_whitelisted"] is True

    with pytest.raises(Invalid, match="private_flags"):
        check_sanitized_v0115_frame_bytes(
            _pack_32_table_frame(flags=int(_FrameFlag.DECK_IN_COMBAT)), _SCHEMA
        )
    with pytest.raises(Invalid, match="in_combat"):
        check_sanitized_v0115_frame_bytes(_pack_32_table_frame(in_combat=1), _SCHEMA)
    with pytest.raises(Invalid, match="private_card_zone"):
        check_sanitized_v0115_frame_bytes(
            _pack_32_table_frame(card_zone_override=int(_Zone.HAND)), _SCHEMA
        )
    corrupted = bytearray(good)
    corrupted[-1] ^= 0xFF
    with pytest.raises(Invalid, match="checksum_mismatch"):
        check_sanitized_v0115_frame_bytes(bytes(corrupted), _SCHEMA)


def test_discover_export_and_read_bundle_verify_frame_roundtrip(tmp_path: Path) -> None:
    live_root = tmp_path / "live_frames"
    run_dir = live_root / "run_demo01"
    run_dir.mkdir(parents=True)
    frame_bytes = _pack_32_table_frame()
    frame_sha = hashlib.sha256(frame_bytes).hexdigest()
    (run_dir / "0006_card_reward.frame").write_bytes(frame_bytes)
    meta = {
        "schema": "live_frame/v1",
        "source": "live_capture_v0115",
        "game_build": "v0.115.0",
        "advisor_version": "1.9.0",
        "run_id": "demo01",
        "session_id": "sess01",
        "step": 6,
        "role": "IRONCLAD",
        "mode": "Standard",
        "ascension": 10,
        "kind": "CARD_REWARD",
        "frame_file": "0006_card_reward.frame",
        "frame_sha256": frame_sha,
        "advisor_reply": {
            "guard": False,
            "pwin": 0.84,
            "ux_guard_event": None,
            "actions": [
                {"row": 0, "logit": 4.19, "prob": 0.96, "banned": False},
                {"row": 2, "logit": 0.51, "prob": 0.03, "banned": False},
                {"row": 1, "logit": -1.02, "prob": 0.01, "banned": False},
            ],
        },
    }
    (run_dir / "0006_card_reward.json").write_text(json.dumps(meta), encoding="utf-8")

    found = discover_live_captures(live_root, role="IRONCLAD", ascension=10)
    assert len(found) == 1

    ckpt_name, ckpt_sha = WEIGHTS_BY_ROLE["IRONCLAD"]
    scorer = LocalV0115Scorer(
        install_dir=tmp_path,
        models_dir=tmp_path,
        role="IRONCLAD",
        checkpoint_path=tmp_path / ckpt_name,
        checkpoint_sha256=ckpt_sha,
        resource_digests={"checkpoint": ckpt_sha},
        schema=_SCHEMA,
        parse_frame=_fake_parse_frame,
        model=_FakeModel(),
        vocab=_Vocab(),
    )
    out_dir = tmp_path / "exported"
    res = export_live_v0115_bundle(
        captures=found,
        output_dir=out_dir,
        experiment_id="live_v0115_unit",
        scorer=scorer,
        run_probes=False,
    )
    summary = res["summary"]
    assert summary["exported_cases"] == 1
    assert summary["bundle_verified_replayable"] == 1
    assert summary["live_top_agrees"] == 1
    assert summary["live_top_disagrees"] == 0
    assert summary["parity"][0]["max_abs_logit_diff"] == pytest.approx(0.02)

    # Re-read explicitly through capture.read_bundle + verify_frame.
    verified = read_bundle(out_dir / "bundle", verify_frame=make_v0115_frame_verifier(scorer))
    cid = make_case_id("demo01", 6, "CARD_REWARD", frame_sha)
    assert verified["capabilities"] == {cid: "replayable"}
    pub = verified["public"][cid]
    # Deck count 5 + 1 = 6 -> complete! And offer relic must not appear in owned inventory.
    assert pub["deck"]["status"] == "complete"
    assert [r["canonical_id"] for r in pub["inventory"]["relics"]] == ["relic:BURNING_BLOOD"]
    # Map edges must be preserved and SKIP normalized.
    assert pub["map"]["edges"] == [["n0", "n1"]]
    assert any(a["verb"] == "SKIP" for a in pub["actions"])


def test_compare_live_vs_cpu_detects_top_flip() -> None:
    row_to_key = {0: "ak_a", 1: "ak_b"}
    out = compare_live_vs_cpu(
        live_reply={
            "guard": True,
            "ux_guard_event": "cycle_ban",
            "pwin": 0.5,
            "actions": [
                {"row": 1, "logit": 0.1, "banned": False},
                {"row": 0, "logit": 2.0, "banned": True},
            ],
        },
        row_to_key=row_to_key,
        cpu_logits=[2.0, 0.1],
        cpu_pwin=0.52,
    )
    assert out["top_agrees"] is False
    assert out["live_top_key"] == "ak_b"
    assert out["cpu_top_key"] == "ak_a"
    assert out["live_guard_active"] is True


def test_frame_validator_preview_and_unvisited_room_guardrails() -> None:
    valid_preview = _pack_32_table_frame(
        flags=int(_FrameFlag.UPGRADE_PREVIEW),
        # Upgrades offer card row 2 (id=12, up=0->1)
        extra_cards=[[int(_Zone.PREVIEW), 1, 12, 1, 1, -1, 2]],
    )
    checked = check_sanitized_v0115_frame_bytes(valid_preview, _SCHEMA)
    assert checked["preview_rows"] == 1
    assert checked["has_preview_flag"] is True

    # Mismatched card_id on preview must fail
    bad_cid = _pack_32_table_frame(
        extra_cards=[[int(_Zone.PREVIEW), 1, 13, 1, 1, -1, 2]],
    )
    with pytest.raises(Invalid, match="invalid_preview_row"):
        check_sanitized_v0115_frame_bytes(bad_cid, _SCHEMA)

    # Unlinked preview must fail
    unlinked = _pack_32_table_frame(
        extra_cards=[[int(_Zone.PREVIEW), 1, 12, 1, 1, -1, -1]],
    )
    with pytest.raises(Invalid, match="invalid_preview_row"):
        check_sanitized_v0115_frame_bytes(unlinked, _SCHEMA)

    # Unvisited map node with non-zero RESOLVED_ROOM must fail
    leaked_room = _pack_32_table_frame(
        map_nodes_override=[
            [0, 1, 1, int(_MapNodeState.VISITED), 2],
            [1, 1, 1, int(_MapNodeState.REACHABLE), 4],
        ]
    )
    with pytest.raises(Invalid, match="unvisited_resolved_room"):
        check_sanitized_v0115_frame_bytes(leaked_room, _SCHEMA)


def test_build_counterfactual_atlas_separates_verified_flips_and_disagreements() -> None:
    parity = [
        {
            "case_id": "c_agree",
            "act": 1,
            "floor": 6,
            "scene": "CARD_REWARD",
            "top_agrees": True,
            "max_abs_logit_diff": 0.01,
            "margin": 0.25,
            "margin_bucket": "near_tie",
            "cpu_top_label": "PICK:DARK_EMBRACE",
            "cpu_second_label": "SKIP",
            "cpu_pwin": 0.85,
        },
        {
            "case_id": "c_drift",
            "act": 1,
            "floor": 7,
            "scene": "REST",
            "top_agrees": False,
            "max_abs_logit_diff": 1.4,
            "abs_pwin_diff": 0.03,
            "margin": 0.6,
            "margin_bucket": "medium",
            "live_top_label": "OPT:HEAL",
            "cpu_top_label": "OPT:SMITH",
            "live_guard_active": False,
            "has_preview_flag": False,
        },
    ]
    probes = [
        {
            "case_id": "c_agree",
            "status": "pass",
            "act": 1,
            "floor": 6,
            "scene": "CARD_REWARD",
            "base_top_label": "PICK:DARK_EMBRACE",
            "base_second_label": "SKIP",
            "base_margin": 0.25,
            "base_pwin": 0.85,
            "variants": [
                {
                    "factor": "deck",
                    "caption": "移除《添柴》",
                    "delta_gap_vs_second": -3.2,
                    "delta_top_logit": -2.8,
                    "delta_pwin_pp": -4.5,
                    "top1_flipped": True,
                    "new_top_label": "SKIP",
                }
            ],
        },
        {
            "case_id": "c_drift",
            "status": "pass",
            "act": 1,
            "floor": 7,
            "scene": "REST",
            "base_top_label": "OPT:SMITH",
            "base_second_label": "OPT:HEAL",
            "base_margin": 0.6,
            "base_pwin": 0.72,
            "variants": [
                {
                    "factor": "hp",
                    "caption": "生命 50→40",
                    "delta_gap_vs_second": -2.1,
                    "delta_top_logit": -1.5,
                    "delta_pwin_pp": -5.0,
                    "top1_flipped": True,
                    "new_top_label": "OPT:HEAL",
                }
            ],
        },
    ]
    atlas, md = build_counterfactual_atlas(
        parity, probes, experiment_id="unit_atlas", role="IRONCLAD", checkpoint="demo.pt"
    )
    assert atlas["verified_flip_count"] == 1
    assert atlas["quarantined_disagreed_flip_count"] == 1
    assert atlas["verified_flips"][0]["case_id"] == "c_agree"
    assert atlas["close_screen_count"] == 1
    assert len(atlas["disagreements"]) == 1
    assert "Verified Natural-Run Top-1 Flips (1)" in md
    assert "Quarantined Live-vs-CPU Disagreements (1)" in md
