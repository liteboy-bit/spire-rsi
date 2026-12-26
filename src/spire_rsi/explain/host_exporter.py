"""Read-only pre-step EX bundle exporter for v0.114.0 SpireHost + SpireAdvisor.

Captures public state projections, paired teacher outputs, and optional raw frame
bytes strictly AFTER ``engine.infer(..., peek=False)`` and BEFORE ``host.step(action)``.
Never modifies SpireAdvisor's chosen action, never touches B/C/D/E main arms, and
rejects sealed test seeds.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from ..baselines.spirenet import (
    SpireNetRuntimePaths,
    _host_env,
    resolve_checkpoint,
)
from ..config import REPO_ROOT
from ..splits import DEFAULT_SPLITS_PATH, SealedSplitError, load_data_splits
from .capture import _BUNDLE_LIMIT, _LIMIT, portable_case, read_bundle
from .profiles import CASE_ID, FLAGS, digest, sha_file
from .public import project

DEFAULT_SCENES = frozenset({"CARD_REWARD", "EVENT", "REST", "SHOP", "MAP"})
KIND_NAMES = {
    1: "MAP",
    2: "COMBAT",
    3: "CARD_SELECT",
    4: "REWARD",
    5: "CARD_REWARD",
    6: "EVENT",
    7: "SHOP",
    8: "REST",
    9: "TREASURE",
    10: "CONFIRM",
    11: "BUNDLE",
    12: "CRYSTAL",
}
VERB_NAMES = {
    1: "END_TURN",
    2: "UNDO_END_TURN",
    3: "PLAY_CARD",
    4: "USE_POTION",
    5: "DISCARD_POTION",
    6: "TRAVEL",
    7: "SELECT_CARD",
    8: "CONFIRM_SELECTION",
    9: "CANCEL",
    10: "SKIP",
    11: "CHOOSE_OPTION",
    12: "PICK_OFFER_CARD",
    13: "PROCEED",
    14: "OPEN_CHEST",
    15: "CRYSTAL_CLICK",
}
_FORBIDDEN_CODE_WORDS = frozenset(
    {
        "HDRAW",
        "HIDDEN",
        "SEED",
        "PRIVATE",
        "FUTURE",
        "USERNAME",
        "PASSWORD",
        "CHAT",
        "TOKEN",
        "RNG",
        "LOGIT",
        "SCORES",
        "TEACHER",
    }
)


def validate_export_seeds(
    seeds: Sequence[int],
    *,
    splits_path: Path = DEFAULT_SPLITS_PATH,
    allow_main_dev_splits: bool = False,
) -> list[int]:
    """Reject sealed test seeds (and by default main-arm train/val seeds too)."""
    if not seeds:
        raise ValueError("at least one seed is required")
    ordered = [int(s) for s in seeds]
    if len(set(ordered)) != len(ordered):
        raise ValueError("duplicate seeds in export request")
    splits = load_data_splits(splits_path)
    test_spec = splits.specs["test"]
    for seed in ordered:
        if test_spec.start <= seed <= test_spec.end:
            raise SealedSplitError(
                f"seed {seed} belongs to sealed test split "
                f"({test_spec.start}..{test_spec.end})"
            )
    if not allow_main_dev_splits:
        for split_name in ("meta_train", "meta_val"):
            spec = splits.specs[split_name]
            for seed in ordered:
                if spec.start <= seed <= spec.end:
                    raise ValueError(
                        f"seed {seed} overlaps main-arm {split_name} "
                        f"({spec.start}..{spec.end}); use dedicated EX dev seeds "
                        f"(e.g. 4000+) or pass allow_main_dev_splits=True"
                    )
    return ordered


def _safe_code(raw: str, fallback: str = "UNKNOWN") -> str:
    text = (raw or "").strip().upper()
    if not text or text.startswith("<"):
        return fallback
    cleaned = "".join(ch if ch.isalnum() or ch in "_-" else "_" for ch in text).strip("_")
    if not cleaned:
        return fallback
    parts = [p for p in cleaned.split("_") if p]
    if any(p in _FORBIDDEN_CODE_WORDS for p in parts):
        return fallback
    return cleaned[:96]


def _vocab_code(vocab: Any, category: str, idx: int, fallback: str = "UNKNOWN") -> str:
    try:
        return _safe_code(str(vocab.name(category, int(idx))), fallback=fallback)
    except Exception:  # noqa: BLE001
        return fallback


def _to_rows(table: Any) -> list[list[int]]:
    if hasattr(table, "tolist"):
        return table.tolist()
    return [list(row) for row in table]


def frame_to_snapshot(
    frame: Any,
    schema: Any,
    vocab: Any,
    *,
    case_id: str,
    game_build: str = "v0.114.0",
) -> dict[str, Any]:
    """Convert a public SpireHost frame into a ``public.project`` snapshot."""
    if not CASE_ID.fullmatch(case_id):
        raise ValueError(f"invalid opaque case_id: {case_id!r}")
    G = schema.G
    T = schema.Table
    g = [int(x) for x in frame.gvals]
    tables = [_to_rows(t) for t in frame.tables]

    kind = int(g[G.KIND])
    scene = KIND_NAMES.get(kind, f"KIND_{kind}")
    seats = tables[int(T.SEATS)]
    cards_tbl = tables[int(T.CARDS)]
    relics_tbl = tables[int(T.RELICS)]
    potions_tbl = tables[int(T.POTIONS)]
    creatures_tbl = tables[int(T.CREATURES)]
    map_nodes_tbl = tables[int(T.MAP_NODES)]
    options_tbl = tables[int(T.OPTIONS)]
    refs_tbl = tables[int(T.REFS)]
    actions_tbl = tables[int(T.ACTIONS)]

    seat0 = next((row for row in seats if int(row[schema.SeatCol.SEAT]) == 0), None)
    role = "IRONCLAD"
    player: dict[str, Any] = {"status": "partial", "reason": "public_frame_fields"}
    deck_total: int | None = None
    if seat0 is not None:
        role = _vocab_code(vocab, "character", int(seat0[schema.SeatCol.CHARACTER_ID]), "IRONCLAD")
        player["hp"] = max(0, int(seat0[schema.SeatCol.HP]))
        player["max_hp"] = max(1, int(seat0[schema.SeatCol.MAX_HP]))
        player["gold"] = max(0, int(seat0[schema.SeatCol.GOLD]))
        player["block"] = max(0, int(seat0[schema.SeatCol.BLOCK]))
        energy = int(seat0[schema.SeatCol.ENERGY])
        if energy >= 0:
            player["energy"] = energy
        deck_count = int(seat0[schema.SeatCol.DECK_COUNT])
        if deck_count >= 0:
            deck_total = deck_count

    # Deck cards (master deck zone)
    deck_zone = int(getattr(schema.Zone, "DECK", -1))
    deck_cards: list[dict[str, Any]] = []
    for row in cards_tbl:
        zone = int(row[schema.CardCol.ZONE])
        if deck_zone >= 0 and zone != deck_zone:
            continue
        cid = int(row[schema.CardCol.CARD_ID])
        if cid <= 1:
            continue
        card_entry: dict[str, Any] = {
            "canonical_id": f"card:{_vocab_code(vocab, 'card', cid)}",
            "upgrade": max(0, int(row[schema.CardCol.UPGRADE_LEVEL])),
            "quantity": 1,
        }
        cost = int(row[schema.CardCol.ENERGY_COST])
        if cost >= 0:
            card_entry["cost"] = cost
        deck_cards.append(card_entry)

    deck: dict[str, Any]
    if deck_cards:
        is_complete = deck_total is not None and len(deck_cards) == deck_total
        deck = {
            "status": "complete" if is_complete else "partial",
            "cards": deck_cards,
        }
        if deck_total is not None:
            deck["total"] = deck_total
        if not is_complete:
            deck["reason"] = "deck_zone_count_differs"
    else:
        deck = {"status": "partial", "reason": "deck_cards_not_in_frame"}
        if deck_total is not None:
            deck["total"] = deck_total

    relics = [
        {
            "canonical_id": (
                f"relic:{_vocab_code(vocab, 'relic', int(r[schema.RelicCol.RELIC_ID]))}"
            ),
            "slot": idx,
        }
        for idx, r in enumerate(relics_tbl)
        if int(r[schema.RelicCol.RELIC_ID]) > 1
    ]
    potions = [
        {
            "canonical_id": (
                f"potion:{_vocab_code(vocab, 'potion', int(p[schema.PotionCol.POTION_ID]))}"
            ),
            "slot": idx,
        }
        for idx, p in enumerate(potions_tbl)
        if int(p[schema.PotionCol.POTION_ID]) > 1
    ]
    inventory: dict[str, Any] = {
        "status": "partial",
        "reason": "potion_capacity_not_decoded",
        "relics": relics,
        "potions": potions,
    }

    # Map nodes (and edges if table exists)
    map_data: dict[str, Any] | None = None
    if map_nodes_tbl:
        nodes = []
        for idx, mrow in enumerate(map_nodes_tbl):
            nodes.append(
                {
                    "id": f"n{idx}",
                    "row": int(mrow[schema.MapNodeCol.ROW]),
                    "col": int(mrow[schema.MapNodeCol.COL]),
                    "kind": _vocab_code(
                        vocab,
                        "enum:MapPointType",
                        int(mrow[schema.MapNodeCol.POINT_TYPE]),
                        "UNKNOWN",
                    ),
                }
            )
        edges: list[list[str]] = []
        seen_edges: set[tuple[str, str]] = set()
        edge_table_id = getattr(T, "MAP_EDGES", None)
        if edge_table_id is not None and int(edge_table_id) < len(tables):
            for erow in tables[int(edge_table_id)]:
                if len(erow) >= 2:
                    src_i, dst_i = int(erow[0]), int(erow[1])
                    if (
                        0 <= src_i < len(nodes)
                        and 0 <= dst_i < len(nodes)
                        and nodes[dst_i]["row"] > nodes[src_i]["row"]
                    ):
                        pair = (f"n{src_i}", f"n{dst_i}")
                        if pair not in seen_edges:
                            seen_edges.add(pair)
                            edges.append([pair[0], pair[1]])
        map_data = {
            "status": "partial",
            "reason": "edges_decoded" if edges else "map_edges_not_in_frame",
            "nodes": nodes,
            "edges": edges,
        }

    # Actions
    actions: list[dict[str, Any]] = []
    for row_idx, arow in enumerate(actions_tbl):
        verb_id = int(arow[schema.ActionCol.VERB])
        verb = VERB_NAMES.get(verb_id, f"VERB_{verb_id}")
        src_row = int(arow[schema.ActionCol.SRC_ROW])
        tgt_row = int(arow[schema.ActionCol.TGT_ROW])
        act: dict[str, Any] = {"row": row_idx, "verb": verb, "legal": True}

        if (
            verb in ("PLAY_CARD", "SELECT_CARD", "PICK_OFFER_CARD")
            and 0 <= src_row < len(cards_tbl)
        ):
            crow = cards_tbl[src_row]
            act["source"] = f"card:{_vocab_code(vocab, 'card', int(crow[schema.CardCol.CARD_ID]))}"
            act["upgrade"] = max(0, int(crow[schema.CardCol.UPGRADE_LEVEL]))
            act["instance"] = f"c{src_row}"
            cost = int(crow[schema.CardCol.ENERGY_COST])
            if cost >= 0:
                act["cost"] = cost
        elif verb in ("USE_POTION", "DISCARD_POTION") and 0 <= src_row < len(potions_tbl):
            prow = potions_tbl[src_row]
            pid = int(prow[schema.PotionCol.POTION_ID])
            act["source"] = f"potion:{_vocab_code(vocab, 'potion', pid)}"
            act["slot"] = src_row
        elif verb == "TRAVEL" and 0 <= src_row < len(map_nodes_tbl):
            mrow = map_nodes_tbl[src_row]
            act["position"] = [int(mrow[schema.MapNodeCol.ROW]), int(mrow[schema.MapNodeCol.COL])]
            act["instance"] = f"m{src_row}"
        elif verb == "CHOOSE_OPTION" and 0 <= src_row < len(options_tbl):
            orow = options_tbl[src_row]
            okind = int(orow[schema.OptionCol.KIND])
            okey = int(orow[schema.OptionCol.KEY_ID])
            ref_tbl = int(orow[schema.OptionCol.REF_TABLE])
            ref_row = int(orow[schema.OptionCol.REF_ROW])
            source_id: str | None = None
            if ref_tbl == int(T.CARDS) and 0 <= ref_row < len(cards_tbl):
                crow = cards_tbl[ref_row]
                source_id = f"card:{_vocab_code(vocab, 'card', int(crow[schema.CardCol.CARD_ID]))}"
                act["upgrade"] = max(0, int(crow[schema.CardCol.UPGRADE_LEVEL]))
            elif ref_tbl == int(T.RELICS) and 0 <= ref_row < len(relics_tbl):
                rid = int(relics_tbl[ref_row][schema.RelicCol.RELIC_ID])
                source_id = f"relic:{_vocab_code(vocab, 'relic', rid)}"
            elif ref_tbl == int(T.POTIONS) and 0 <= ref_row < len(potions_tbl):
                pid = int(potions_tbl[ref_row][schema.PotionCol.POTION_ID])
                source_id = f"potion:{_vocab_code(vocab, 'potion', pid)}"
            if source_id is None:
                # Check REFS table for event option payload (e.g., Neow relic options)
                for rrow in refs_tbl:
                    if (
                        int(rrow[schema.RefCol.OWNER_TABLE]) == int(T.OPTIONS)
                        and int(rrow[schema.RefCol.OWNER_ROW]) == src_row
                    ):
                        cat = schema.REF_CATEGORY_VOCAB.get(int(rrow[schema.RefCol.CATEGORY]))
                        vid = int(rrow[schema.RefCol.VOCAB_ID])
                        if cat in ("card", "relic", "potion") and vid > 1:
                            source_id = f"{cat}:{_vocab_code(vocab, cat, vid)}"
                            break
            if source_id is None:
                key_vocab = getattr(schema, "OPTION_KEY_VOCAB", {}).get(okind)
                code_name = (
                    _vocab_code(vocab, key_vocab, okey) if key_vocab else f"OPT_{okind}_{okey}"
                )
                source_id = f"option:{code_name}"
            act["source"] = source_id
            act["instance"] = f"opt{src_row}"
            price = int(orow[schema.OptionCol.PRICE])
            if price >= 0:
                act["cost"] = price
        elif verb != "SKIP":
            act["instance"] = f"a{row_idx}"

        if 0 <= tgt_row < len(creatures_tbl):
            crow = creatures_tbl[tgt_row]
            ckind = int(crow[schema.CreatureCol.KIND])
            if ckind == int(schema.CreatureKind.PLAYER):
                act["target"] = {"canonical_id": "player:SELF", "instance": f"cr{tgt_row}"}
            else:
                mid = int(crow[schema.CreatureCol.MODEL_ID])
                act["target"] = {
                    "canonical_id": f"monster:{_vocab_code(vocab, 'monster', mid)}",
                    "instance": f"cr{tgt_row}",
                }
        actions.append(act)

    return {
        "case_id": case_id,
        "game_build": game_build,
        "scene": scene,
        "role": role,
        "act": int(g[G.ACT_INDEX]) + 1,
        "floor": max(0, int(g[G.TOTAL_FLOOR])),
        "ascension": max(0, int(g[G.ASCENSION])),
        "player": player,
        "deck": deck,
        "inventory": inventory,
        "map": map_data,
        "actions": actions,
    }


def _extract_raw_logit(entry: Mapping[str, Any]) -> float | None:
    for key in ("logit", "raw_logit"):
        val = entry.get(key)
        if type(val) in (int, float) and math.isfinite(val):
            return float(val)
    return None


def build_teacher_record(
    *,
    case_id: str,
    portable_pub: Mapping[str, Any],
    row_to_key: Mapping[int, str],
    response: Mapping[str, Any],
    source: str = "host_v0114",
    layer: str = "advisor",
    history_status: str = "verified",
    session_id: str,
    event_id: str,
    tick: int,
) -> dict[str, Any]:
    """Pair an AdvisorEngine/SpireNet response with a portable public case."""
    pub_digest = digest(portable_pub)
    raw_actions = response.get("actions") or []
    by_row: dict[int, Mapping[str, Any]] = {}
    ordered_rows: list[int] = []
    for entry in raw_actions:
        row = int(entry["row"])
        if row not in row_to_key:
            raise ValueError(f"teacher returned unknown action row {row}")
        if row in by_row:
            raise ValueError(f"teacher returned duplicate action row {row}")
        by_row[row] = entry
        ordered_rows.append(row)

    # Include any action row omitted by response at the tail as banned/unavailable.
    for row in sorted(row_to_key):
        if row not in by_row:
            ordered_rows.append(row)

    ordered_keys = [row_to_key[r] for r in ordered_rows]
    allowed_keys: list[str] = []
    banned: dict[str, str] = {}
    forced_key: str | None = None
    raw_scores: dict[str, float | None] = {}

    for row in ordered_rows:
        key = row_to_key[row]
        entry = by_row.get(row)
        if entry is None:
            banned[key] = "OMITTED_BY_ENGINE"
            raw_scores[key] = None
            continue
        is_banned = bool(entry.get("banned"))
        reasons = entry.get("guard_reasons") or []
        if is_banned:
            code = _safe_code(str(reasons[0]), "GUARD_BANNED") if reasons else "GUARD_BANNED"
            banned[key] = code
        else:
            allowed_keys.append(key)
            if entry.get("forced") is True and forced_key is None:
                forced_key = key
        raw_scores[key] = _extract_raw_logit(entry)

    if not allowed_keys:
        raise ValueError("no allowed actions in teacher response")
    top_key = allowed_keys[0]
    if forced_key is not None and forced_key != top_key:
        # Place forced key first so normalized order aligns with forced decision.
        ordered_keys = [forced_key] + [k for k in ordered_keys if k != forced_key]
        allowed_keys = [forced_key] + [k for k in allowed_keys if k != forced_key]
        top_key = forced_key

    complete_logits = all(raw_scores.get(k) is not None for k in allowed_keys)
    record: dict[str, Any] = {
        "schema": "ex.teacher/1",
        "case_id": case_id,
        "source": source,
        "source_digest": pub_digest,
        "layer": layer,
        "ordered_keys": ordered_keys,
        "allowed_keys": allowed_keys,
        "top_key": top_key,
        "banned": banned,
        "forced_key": forced_key,
        "scores": raw_scores if complete_logits else None,
        "score_type": "logit" if complete_logits else "unavailable",
        "history_status": history_status,
        "observed": {
            "request": {
                "session": session_id,
                "event_id": event_id,
                "tick": tick,
                "public_digest": pub_digest,
            },
            "reply": {
                "session": session_id,
                "event_id": event_id,
                "tick": tick + 1,
                "public_digest": pub_digest,
            },
        },
        "stale": False,
        "peek": False,
    }
    if complete_logits:
        record["score_origin"] = "native_reply"
        record["same_scale"] = True
        record["rounded"] = False
    return record


def _json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False).encode(
        "utf-8"
    )


class BundleWriter:
    """Write a capture.read_bundle()-compatible EX bundle with strict size & digest checks."""

    def __init__(
        self,
        output_dir: Path,
        *,
        experiment_id: str,
        source: str = "host_v0114",
        game_build: str = "v0.114.0",
        advisor_version: str = "1.7.4",
        role: str = "IRONCLAD",
        ascension: int = 10,
        table_count: int = 16,
        guard: str = "on",
        resource_digests: Mapping[str, str] | None = None,
    ) -> None:
        if not CASE_ID.fullmatch(experiment_id):
            raise ValueError(f"invalid experiment_id: {experiment_id!r}")
        self.root = Path(output_dir)
        if self.root.exists() and any(self.root.iterdir()):
            raise FileExistsError(f"bundle output_dir must be new or empty: {self.root}")
        (self.root / "public").mkdir(parents=True, exist_ok=True)
        (self.root / "restricted").mkdir(parents=True, exist_ok=True)
        self.experiment_id = experiment_id
        self.source = source
        self.game_build = game_build
        self.advisor_version = advisor_version
        self.role = role
        self.ascension = ascension
        self.table_count = table_count
        self.guard = guard
        self.resource_digests = dict(resource_digests or {})
        self.members: dict[str, dict[str, Any]] = {}
        self.total_bytes = 0

    def _write_member(self, rel: str, data: bytes) -> None:
        if len(data) > _LIMIT or self.total_bytes + len(data) > _BUNDLE_LIMIT:
            raise ValueError(f"bundle size limit exceeded at {rel}")
        path = self.root / rel
        path.write_bytes(data)
        self.members[rel] = {
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        }
        self.total_bytes += len(data)

    def add_case(
        self,
        *,
        case_id: str,
        portable_pub: Mapping[str, Any],
        teacher: Mapping[str, Any],
        frame_bytes: bytes | None = None,
    ) -> None:
        self._write_member(f"public/{case_id}.json", _json_bytes(portable_pub))
        self._write_member(f"restricted/{case_id}.json", _json_bytes(teacher))
        if frame_bytes is not None:
            self._write_member(f"restricted/{case_id}.frame", bytes(frame_bytes))

    def finalize(self) -> dict[str, Any]:
        if not self.members:
            raise ValueError("cannot finalize empty bundle")
        manifest: dict[str, Any] = {
            "schema": "ex.manifest/1",
            "experiment_id": self.experiment_id,
            "source": self.source,
            "transport": "import",
            "game_build": self.game_build,
            "advisor_version": self.advisor_version,
            "codec": "Calc6r4",
            "reset_flags": FLAGS,
            "table_count": self.table_count,
            "role": self.role,
            "ascension": self.ascension,
            "mode": "standard",
            "device": "cpu",
            "precision": "float32",
            "guard": self.guard,
            "resource_digests": self.resource_digests,
            "members": self.members,
        }
        (self.root / "manifest.json").write_bytes(_json_bytes(manifest))
        return manifest


def select_original_action(response: Mapping[str, Any]) -> int:
    """Replicate SpireNetBaseline's unmodified action selection."""
    candidates = [
        act
        for act in response.get("actions", [])
        if not act.get("banned") and float(act.get("prob", 0.0)) > 0.0
    ]
    if not candidates:
        raise RuntimeError(f"no selectable action: {response.get('actions', [])[:3]}")
    return int(max(candidates, key=lambda item: float(item["prob"]))["row"])


def export_episode_loop(
    *,
    host: Any,
    engine: Any,
    schema: Any,
    vocab: Any,
    writer: BundleWriter,
    seed: int,
    character_id: int,
    ascension: int,
    reset_flags: int,
    episode_index: int,
    scenes: Iterable[str] = DEFAULT_SCENES,
    max_decisions: int = 30_000,
    max_cases: int = 8,
    first_card_reward_only: bool = False,
    include_frames: bool = False,
    layer: str = "advisor",
    history_status: str = "verified",
) -> dict[str, Any]:
    """Run one read-only episode, capture matching decisions before host.step, never alter play."""
    allowed_scenes = {s.upper() for s in scenes}
    frame = host.reset(seed, [character_id], ascension=ascension, flags=int(reset_flags))
    decisions = 0
    req_id = 0
    prev_action = -1
    captured: list[dict[str, Any]] = []
    skipped_reasons: dict[str, int] = {}
    session_id = f"ep{episode_index:03d}"

    while not frame.is_terminal and decisions < max_decisions:
        req_id += 1
        frame_payload = bytes(frame.payload)
        response = engine.infer(
            req_id=req_id,
            game=f"ex-export-ep{episode_index:03d}",
            frame_bytes=frame_payload,
            prev_action=prev_action,
            peek=False,
        )
        if not response.get("ok"):
            raise RuntimeError(f"inference failed: {response}")

        # Always choose the exact unmodified SpireAdvisor action.
        chosen_row = select_original_action(response)

        # Read-only capture check BEFORE host.step(chosen_row).
        kind = int(frame.gvals[schema.G.KIND])
        scene = KIND_NAMES.get(kind, f"KIND_{kind}")
        if len(captured) < max_cases and scene in allowed_scenes:
            n_actions = len(_to_rows(frame.tables[int(schema.Table.ACTIONS)]))
            want = True
            if first_card_reward_only:
                verbs = {
                    VERB_NAMES.get(int(arow[schema.ActionCol.VERB]), "")
                    for arow in _to_rows(frame.tables[int(schema.Table.ACTIONS)])
                }
                want = scene == "CARD_REWARD" and n_actions >= 2 and "SKIP" in verbs
            elif n_actions < 2:
                want = False
                skipped_reasons["single_action"] = skipped_reasons.get("single_action", 0) + 1

            if want:
                case_id = f"h114_e{episode_index:03d}_s{decisions:04d}_{scene.lower()[:8]}"
                try:
                    snap = frame_to_snapshot(
                        frame, schema, vocab, case_id=case_id, game_build=writer.game_build
                    )
                    projected, row_to_key = project(snap, locale="en")
                    portable_pub = portable_case(projected)
                    teacher_rec = build_teacher_record(
                        case_id=case_id,
                        portable_pub=portable_pub,
                        row_to_key=row_to_key,
                        response=response,
                        source=writer.source,
                        layer=layer,
                        history_status=history_status,
                        session_id=session_id,
                        event_id=f"ev{req_id:05d}",
                        tick=req_id * 2,
                    )
                    key_to_row = {k: r for r, k in row_to_key.items()}
                    teacher_top_row = key_to_row.get(teacher_rec["top_key"])
                    if teacher_top_row != chosen_row:
                        skipped_reasons["teacher_execution_mismatch"] = (
                            skipped_reasons.get("teacher_execution_mismatch", 0) + 1
                        )
                    else:
                        writer.add_case(
                            case_id=case_id,
                            portable_pub=portable_pub,
                            teacher=teacher_rec,
                            frame_bytes=frame_payload if include_frames else None,
                        )
                        captured.append(
                            {
                                "case_id": case_id,
                                "scene": scene,
                                "step": decisions,
                                "floor": snap["floor"],
                                "action_count": n_actions,
                                "score_type": teacher_rec["score_type"],
                                "teacher_top_row": teacher_top_row,
                                "executed_row": chosen_row,
                                "execution_agrees": True,
                                "has_frame": include_frames,
                            }
                        )
                except Exception as exc:  # noqa: BLE001
                    key = type(exc).__name__
                    skipped_reasons[key] = skipped_reasons.get(key, 0) + 1

        frame = host.step(chosen_row)
        prev_action = chosen_row
        decisions += 1

        if first_card_reward_only and captured:
            break

    return {
        "episode_index": episode_index,
        "decisions": decisions,
        "terminal": bool(frame.is_terminal),
        "captured_count": len(captured),
        "captured": captured,
        "skipped": skipped_reasons,
    }


def export_from_host(
    paths: SpireNetRuntimePaths,
    *,
    seeds: Sequence[int],
    output_dir: Path,
    experiment_id: str = "host_v0114_dev",
    character: str = "IRONCLAD",
    ascension: int = 10,
    ux_guard: bool = True,
    scenes: Iterable[str] = DEFAULT_SCENES,
    max_per_episode: int = 8,
    first_card_reward_only: bool = False,
    include_frames: bool = False,
    allow_unverified_raw_frames: bool = False,
    allow_main_dev_splits: bool = False,
    checkpoint: Path | None = None,
    verify_frame: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run SpireHost + SpireAdvisor on collaborator's v0.114.0 machine and export EX bundle."""
    if include_frames and verify_frame is None and not allow_unverified_raw_frames:
        raise ValueError(
            "include_frames=True requires a verify_frame callback or explicit "
            "allow_unverified_raw_frames=True opt-in (raw host frames are not whitelisted)"
        )
    checked_seeds = validate_export_seeds(
        seeds, allow_main_dev_splits=allow_main_dev_splits
    )
    if str(paths.server_dir) not in sys.path:
        sys.path.insert(0, str(paths.server_dir))

    import infer  # type: ignore
    import torch  # type: ignore
    from spire import schema as S  # type: ignore
    from spire.host import HostConfig, HostProcess  # type: ignore
    from spire.vocab import Catalog, Vocab  # type: ignore

    ckpt = resolve_checkpoint(paths.models_dir, character, checkpoint)
    vocab = Vocab.load(paths.host_dist / "vocab" / "vocab.json")
    catalog = Catalog.load(paths.host_dist / "vocab" / "catalog.json", vocab)
    model = infer.load_model(
        ckpt, device=torch.device("cpu"), weights="ema", vocab_dir=paths.vocab_dir
    )
    char_id = int(vocab.id("character", character.upper()))

    digests = {
        "checkpoint": sha_file(ckpt),
        "vocab": sha_file(paths.host_dist / "vocab" / "vocab.json"),
        "catalog": sha_file(paths.host_dist / "vocab" / "catalog.json"),
        "infer": sha_file(paths.server_dir / "infer.py"),
    }
    writer = BundleWriter(
        output_dir,
        experiment_id=experiment_id,
        source="host_v0114",
        game_build="v0.114.0",
        advisor_version="1.7.4",
        role=character.upper(),
        ascension=ascension,
        table_count=int(model.expected_n_tables),
        guard="on" if ux_guard else "off",
        resource_digests=digests,
    )

    episodes: list[dict[str, Any]] = []
    for idx, seed in enumerate(checked_seeds, 1):
        host_cfg = HostConfig(
            command=(str(paths.host_dist / "SpireHost.exe"), "--serve"),
            cwd=str(REPO_ROOT / "vendor" / "spirenet"),
            env=_host_env(paths.game_dir),
            start_timeout=180.0,
            reset_timeout=180.0,
            step_timeout=30.0,
            verify_hashes=True,
            expected_hashes=(vocab.hash, catalog.hash),
            name=f"ex-export-{character.lower()}-{idx}-{os.getpid()}",
            transport="stdio",
        )
        engine = infer.AdvisorEngine.from_loaded_model(model, ux_guard=ux_guard)
        with HostProcess(host_cfg) as host:
            ep = export_episode_loop(
                host=host,
                engine=engine,
                schema=S,
                vocab=vocab,
                writer=writer,
                seed=seed,
                character_id=char_id,
                ascension=ascension,
                reset_flags=int(model.reset_flags),
                episode_index=idx,
                scenes=scenes,
                max_cases=1 if first_card_reward_only else max_per_episode,
                first_card_reward_only=first_card_reward_only,
                include_frames=include_frames,
                layer="advisor" if ux_guard else "policy",
                history_status="verified" if ux_guard else "unavailable",
            )
            episodes.append(ep)
            if first_card_reward_only and ep["captured_count"] > 0:
                break

    manifest = writer.finalize()
    bundle_check = None
    frame_status = "no_frames"
    if not include_frames:
        bundle_check = read_bundle(output_dir, verify_frame=None)
    elif verify_frame is not None:
        bundle_check = read_bundle(output_dir, verify_frame=verify_frame)
        frame_status = "verified_by_callback"
    else:
        frame_status = "unverified_raw_payload"

    verified_ok = bundle_check is not None and bundle_check.get("status") == "pass"
    return {
        "status": "pass" if verified_ok else "unverified_raw_frames",
        "experiment_id": experiment_id,
        "output_dir": str(Path(output_dir).resolve()),
        "episodes_run": len(episodes),
        "cases_exported": sum(e["captured_count"] for e in episodes),
        "include_frames": include_frames,
        "frame_sanitization_status": frame_status,
        "bundle_verified": verified_ok,
        "member_count": len(manifest["members"]),
        "episodes": episodes,
    }
