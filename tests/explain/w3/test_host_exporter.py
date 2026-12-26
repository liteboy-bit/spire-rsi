"""Offline unit tests for the v0.114.0 read-only pre-step EX bundle exporter."""

from __future__ import annotations

import hashlib
from enum import IntEnum
from types import SimpleNamespace

import pytest

from spire_rsi.explain.capture import read_bundle
from spire_rsi.explain.host_exporter import (
    BundleWriter,
    build_teacher_record,
    export_episode_loop,
    export_from_host,
    frame_to_snapshot,
    validate_export_seeds,
)
from spire_rsi.explain.profiles import FLAGS, WEIGHT_DIGEST, digest
from spire_rsi.explain.public import project
from spire_rsi.splits import SealedSplitError


class _G(IntEnum):
    KIND = 0
    ACT_INDEX = 1
    TOTAL_FLOOR = 2
    ASCENSION = 3


class _Table(IntEnum):
    SEATS = 0
    CARDS = 1
    RELICS = 2
    POTIONS = 3
    CREATURES = 4
    MAP_NODES = 5
    OPTIONS = 6
    REFS = 7
    ACTIONS = 8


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
    CARD_ID = 0
    UPGRADE_LEVEL = 1
    ENERGY_COST = 2
    ZONE = 3


class _RelicCol(IntEnum):
    RELIC_ID = 0


class _PotionCol(IntEnum):
    POTION_ID = 0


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


class _OptionCol(IntEnum):
    KIND = 0
    KEY_ID = 1
    PRICE = 2
    REF_TABLE = 3
    REF_ROW = 4


class _RefCol(IntEnum):
    OWNER_TABLE = 0
    OWNER_ROW = 1
    CATEGORY = 2
    VOCAB_ID = 3


class _ActionCol(IntEnum):
    VERB = 0
    SRC_ROW = 1
    TGT_ROW = 2


class _Zone(IntEnum):
    DECK = 1
    OFFER = 2


_SCHEMA = SimpleNamespace(
    G=_G,
    Table=_Table,
    SeatCol=_SeatCol,
    CardCol=_CardCol,
    RelicCol=_RelicCol,
    PotionCol=_PotionCol,
    CreatureCol=_CreatureCol,
    CreatureKind=_CreatureKind,
    MapNodeCol=_MapNodeCol,
    OptionCol=_OptionCol,
    RefCol=_RefCol,
    ActionCol=_ActionCol,
    Zone=_Zone,
    REF_CATEGORY_VOCAB={1: "relic"},
    OPTION_KEY_VOCAB={1: "rest_option"},
)


class _Vocab:
    _NAMES = {
        ("character", 2): "IRONCLAD",
        ("card", 10): "STRIKE_IRONCLAD",
        ("card", 11): "STOKE",
        ("card", 12): "DARK_EMBRACE",
        ("card", 13): "IRON_WAVE",
        ("relic", 20): "BURNING_BLOOD",
        ("potion", 30): "FIRE_POTION",
        ("enum:MapPointType", 1): "MONSTER",
        ("rest_option", 1): "SMITH",
        ("rest_option", 2): "HEAL",
    }

    def name(self, category: str, idx: int) -> str:
        return self._NAMES[(category, int(idx))]


def _make_card_reward_frame(payload: bytes = b"FAKE_CALC6_FRAME_BYTES") -> SimpleNamespace:
    tables = [
        [[0, 2, 62, 80, 115, 0, -1, 2]],  # SEATS
        [
            [10, 0, 1, int(_Zone.DECK)],  # card 0: deck strike
            [11, 0, 1, int(_Zone.DECK)],  # card 1: deck stoke
            [12, 0, 2, int(_Zone.OFFER)],  # card 2: offer dark embrace
            [13, 0, 1, int(_Zone.OFFER)],  # card 3: offer iron wave
        ],
        [[20]],  # RELICS
        [[30]],  # POTIONS
        [],  # CREATURES
        [[1, 2, 1]],  # MAP_NODES
        [],  # OPTIONS
        [],  # REFS
        [
            [12, 2, -1],  # PICK_OFFER_CARD Dark Embrace
            [12, 3, -1],  # PICK_OFFER_CARD Iron Wave
            [10, -1, -1],  # SKIP
        ],
    ]
    return SimpleNamespace(
        gvals=[5, 0, 6, 10],  # KIND=CARD_REWARD, ACT=1, FLOOR=6, ASC=10
        tables=tables,
        payload=payload,
        is_terminal=False,
    )


def _make_terminal_frame() -> SimpleNamespace:
    return SimpleNamespace(
        gvals=[5, 0, 7, 10], tables=[[] for _ in range(9)], payload=b"", is_terminal=True
    )


class _FakeHost:
    def __init__(self, frames: list[SimpleNamespace]) -> None:
        self._frames = frames
        self.stepped: list[int] = []
        self._idx = 0

    def reset(self, seed, chars, ascension, flags):
        assert flags == FLAGS
        self._idx = 0
        return self._frames[0]

    def step(self, action: int):
        self.stepped.append(action)
        self._idx += 1
        return self._frames[min(self._idx, len(self._frames) - 1)]


class _FakeEngine:
    def __init__(self, *, with_logits: bool = True) -> None:
        self.with_logits = with_logits

    def infer(self, *, req_id, game, frame_bytes, prev_action, peek):
        assert peek is False
        actions = [
            {"row": 0, "prob": 0.92, "banned": False},
            {"row": 2, "prob": 0.06, "banned": False},
            {"row": 1, "prob": 0.02, "banned": False},
        ]
        if self.with_logits:
            actions[0]["logit"] = 2.5
            actions[1]["logit"] = -0.2
            actions[2]["logit"] = -1.3
        return {"ok": True, "actions": actions}


def test_seed_guard_rejects_sealed_test_and_main_splits() -> None:
    with pytest.raises(SealedSplitError):
        validate_export_seeds([3000])
    with pytest.raises(ValueError, match="overlaps main-arm"):
        validate_export_seeds([1000])
    with pytest.raises(ValueError, match="overlaps main-arm"):
        validate_export_seeds([2005])
    assert validate_export_seeds([4000, 4001]) == [4000, 4001]
    assert validate_export_seeds([1000], allow_main_dev_splits=True) == [1000]


def test_export_question_only_bundle_passes_capture_read_bundle(tmp_path) -> None:
    out = tmp_path / "bundle_qonly"
    writer = BundleWriter(
        out,
        experiment_id="host_v0114_pilot",
        table_count=16,
        guard="on",
        resource_digests={"checkpoint": WEIGHT_DIGEST},
    )
    host = _FakeHost([_make_card_reward_frame(), _make_terminal_frame()])
    engine = _FakeEngine(with_logits=True)

    ep = export_episode_loop(
        host=host,
        engine=engine,
        schema=_SCHEMA,
        vocab=_Vocab(),
        writer=writer,
        seed=4000,
        character_id=2,
        ascension=10,
        reset_flags=FLAGS,
        episode_index=1,
        first_card_reward_only=True,
        include_frames=False,
    )
    writer.finalize()

    # Original top action row=0 was stepped unmodified.
    assert host.stepped == [0]
    assert ep["captured_count"] == 1
    assert ep["captured"][0]["score_type"] == "logit"

    loaded = read_bundle(out)
    assert loaded["status"] == "pass"
    assert loaded["source"] == "host_v0114"
    cid = ep["captured"][0]["case_id"]
    assert loaded["capabilities"][cid] == "question_only"
    assert loaded["restricted"][cid]["score_type"] == "logit"
    assert loaded["restricted"][cid]["margin"] == pytest.approx(2.7)


def test_export_with_frames_and_prob_only_fallback(tmp_path) -> None:
    out = tmp_path / "bundle_frames"
    raw_bytes = b"WHITELISTED_BINARY_FRAME_V1"
    writer = BundleWriter(
        out,
        experiment_id="host_v0114_frame_pilot",
        table_count=16,
        guard="on",
        resource_digests={"checkpoint": WEIGHT_DIGEST},
    )
    host = _FakeHost([_make_card_reward_frame(raw_bytes), _make_terminal_frame()])
    engine = _FakeEngine(with_logits=True)

    ep = export_episode_loop(
        host=host,
        engine=engine,
        schema=_SCHEMA,
        vocab=_Vocab(),
        writer=writer,
        seed=4001,
        character_id=2,
        ascension=10,
        reset_flags=FLAGS,
        episode_index=1,
        first_card_reward_only=True,
        include_frames=True,
    )
    writer.finalize()
    cid = ep["captured"][0]["case_id"]

    def _verifier(data, manifest, pub, teacher):
        return {
            "status": "pass",
            "case_id": cid,
            "public_digest": digest(pub),
            "frame_sha256": hashlib.sha256(data).hexdigest(),
            "table_count": manifest["table_count"],
            "all_columns_whitelisted": True,
            "model_fingerprint": WEIGHT_DIGEST,
            "handle": {"verified": True},
            "recomputed": teacher,
        }

    loaded = read_bundle(out, verify_frame=_verifier)
    assert loaded["status"] == "pass"
    assert loaded["capabilities"][cid] == "replayable"

    # Also verify prob-only engine response never reconstructs fake logits.
    snap = frame_to_snapshot(_make_card_reward_frame(), _SCHEMA, _Vocab(), case_id="h114_nologit")
    proj, r2k = project(snap, locale="en")
    from spire_rsi.explain.capture import portable_case

    pub = portable_case(proj)
    rec = build_teacher_record(
        case_id="h114_nologit",
        portable_pub=pub,
        row_to_key=r2k,
        response=_FakeEngine(with_logits=False).infer(
            req_id=1, game="g", frame_bytes=b"", prev_action=-1, peek=False
        ),
        session_id="ep001",
        event_id="ev00001",
        tick=2,
    )
    assert rec["score_type"] == "unavailable"
    assert rec["scores"] is None


def test_export_episode_loop_quarantines_teacher_execution_mismatch(tmp_path) -> None:
    out = tmp_path / "bundle_mismatch"
    writer = BundleWriter(
        out,
        experiment_id="host_v0114_mismatch",
        table_count=16,
        guard="on",
        resource_digests={"checkpoint": WEIGHT_DIGEST},
    )

    class _MisorderedEngine:
        def infer(self, *, req_id, game, frame_bytes, prev_action, peek):
            # First allowed action is row 1 (prob=0.10); max-prob action is row 0 (prob=0.80).
            return {
                "ok": True,
                "actions": [
                    {"row": 1, "prob": 0.10, "logit": -1.0, "banned": False},
                    {"row": 0, "prob": 0.80, "logit": 2.5, "banned": False},
                    {"row": 2, "prob": 0.10, "logit": -1.2, "banned": False},
                ],
            }

    host = _FakeHost([_make_card_reward_frame(), _make_terminal_frame()])
    ep = export_episode_loop(
        host=host,
        engine=_MisorderedEngine(),
        schema=_SCHEMA,
        vocab=_Vocab(),
        writer=writer,
        seed=4002,
        character_id=2,
        ascension=10,
        reset_flags=FLAGS,
        episode_index=1,
        first_card_reward_only=True,
        include_frames=False,
    )
    assert host.stepped == [0]
    assert ep["captured_count"] == 0
    assert ep["skipped"].get("teacher_execution_mismatch") == 1


def test_export_from_host_rejects_unverified_raw_frames_without_opt_in(tmp_path) -> None:
    dummy_paths = SimpleNamespace()
    with pytest.raises(ValueError, match="allow_unverified_raw_frames"):
        export_from_host(
            dummy_paths,  # type: ignore[arg-type]
            seeds=[4000],
            output_dir=tmp_path / "raw_bundle",
            include_frames=True,
        )
