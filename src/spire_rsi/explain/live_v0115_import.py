"""Import local v0.115.0 live-captured frames into verified EX bundles.

Reads sanitized 32-table Calc6r4 ``live_frame/v1`` captures written by
``LLMAdvisor`` (``data/live_frames/run_*/``), decodes public state via the
installed SpireAdvisor v1.9.0 schema/vocab, runs local CPU float32 inference
with the latest pinned SpireNet v2.2 EMA checkpoints, audits live-vs-CPU parity,
writes a ``capture.read_bundle()``-compatible ``live_capture_v0115`` bundle, and
optionally executes single-factor counterfactual probes on real live frames.
"""

from __future__ import annotations

import hashlib
import inspect
import json
import math
import os
import re
import statistics
import struct
import sys
from collections.abc import Callable, Mapping, Sequence
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .capture import _BUNDLE_LIMIT, _LIMIT, portable_case, read_bundle
from .profiles import CASE_ID, FLAGS, LIVE, Invalid, digest, sha_file
from .public import project
from .teacher import normalize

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
_MAP_KIND_NORM = {
    "UNKNOWN": "QUESTION",
    "RESTSITE": "REST",
    "REST_SITE": "REST",
}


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


def _json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False).encode(
        "utf-8"
    )


class _LiveBundleWriter:
    """Stdlib-only EX bundle writer matching capture.read_bundle()."""

    def __init__(
        self,
        output_dir: Path,
        *,
        experiment_id: str,
        role: str,
        ascension: int,
        resource_digests: Mapping[str, str],
    ) -> None:
        if not CASE_ID.fullmatch(experiment_id):
            raise ValueError(f"invalid experiment_id: {experiment_id!r}")
        self.root = Path(output_dir)
        if self.root.exists() and any(self.root.iterdir()):
            raise FileExistsError(f"bundle output_dir must be new or empty: {self.root}")
        (self.root / "public").mkdir(parents=True, exist_ok=True)
        (self.root / "restricted").mkdir(parents=True, exist_ok=True)
        self.experiment_id = experiment_id
        self.role = role
        self.ascension = ascension
        self.resource_digests = dict(resource_digests)
        self.members: dict[str, dict[str, Any]] = {}
        self.total_bytes = 0

    def _write_member(self, rel: str, data: bytes) -> None:
        if len(data) > _LIMIT or self.total_bytes + len(data) > _BUNDLE_LIMIT:
            raise ValueError(f"bundle size limit exceeded at {rel}")
        (self.root / rel).write_bytes(data)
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
        frame_bytes: bytes,
    ) -> None:
        self._write_member(f"public/{case_id}.json", _json_bytes(portable_pub))
        self._write_member(f"restricted/{case_id}.json", _json_bytes(teacher))
        self._write_member(f"restricted/{case_id}.frame", bytes(frame_bytes))

    def finalize(self) -> dict[str, Any]:
        if not self.members:
            raise ValueError("cannot finalize empty bundle")
        manifest: dict[str, Any] = {
            "schema": "ex.manifest/1",
            "experiment_id": self.experiment_id,
            "source": "live_capture_v0115",
            "transport": "import",
            "game_build": "v0.115.0",
            "advisor_version": "1.9.0",
            "codec": "Calc6r4",
            "reset_flags": FLAGS,
            "table_count": 32,
            "role": self.role,
            "ascension": self.ascension,
            "mode": "standard",
            "device": "cpu",
            "precision": "float32",
            "guard": "off",
            "resource_digests": self.resource_digests,
            "members": self.members,
        }
        (self.root / "manifest.json").write_bytes(_json_bytes(manifest))
        return manifest

DEFAULT_INSTALL_DIR = Path(r"F:\SteamLibrary\steamapps\common\Slay the Spire 2")
DEFAULT_MODELS_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "SpireAdvisor" / "models"
DEFAULT_LIVE_FRAMES_DIR = Path(r"F:\projects\LLMAdvisor\data\live_frames")
DEFAULT_LLMADVISOR_ROOT = Path(r"F:\projects\LLMAdvisor")

LIVE_SCENES = frozenset({"CARD_REWARD", "EVENT", "REST", "SHOP", "MAP"})

# Latest SpireNet v2.2 EMA weights (1207ctrl) for all 6 characters.
WEIGHTS_BY_ROLE: dict[str, tuple[str, str]] = {
    "IRONCLAD": (
        "IRONCLAD-s49r4-h18-v97070-ema.pt",
        "c79ee4cafc1fa5939378eabb4855670184c4fb885fea640bbd6e367475a60222",
    ),
    "SILENT": (
        "SILENT-s59r4-h18-v244774-ema.pt",
        "a9637cc156e593df3516bb838cb0419f587d638efc31b201f68efeeb9175c96c",
    ),
    "DEFECT": (
        "DEFECT-s48d12-h15-v104813-ema.pt",
        "7ccd0b179b1835032d69410c169a5781e6501cc06481e1cb747172b28cf1225f",
    ),
    "REGENT": (
        "REGENT-s58r4-h15-v64618-ema.pt",
        "d8a02d6ed8370731739ac248924414367459fa8af1c27417aafcd4839eafd2b7",
    ),
    "NECROBINDER": (
        "NECROBINDER-s50r4-h12-v107696-ema.pt",
        "db5b4ef330d0ef63f8ec53ec2eb7ad482ee8f5698b85a9b84c4bf5827fd02b6b",
    ),
    "FOOL": (
        "FOOL-s44fr4-h15-v255133-ema.pt",
        "579f2cad5bc2076ba39a35d7050fe924ad33d67e2e74370f56037322ac9d52c0",
    ),
}

_HEADER = struct.Struct("<16i")
_ENTRY = struct.Struct("<iiiiI")
_FNV_OFFSET_BASIS = 0x811C9DC5
_FNV_PRIME = 0x01000193
_SLUG_RE = re.compile(r"[^a-z0-9_-]+")


def _fnv1a32(data: bytes) -> int:
    result = _FNV_OFFSET_BASIS
    for byte in data:
        result = ((result ^ byte) * _FNV_PRIME) & 0xFFFFFFFF
    return result


def _slug(value: str, fallback: str = "x") -> str:
    cleaned = _SLUG_RE.sub("_", value.lower()).strip("_-")
    return cleaned[:24] if cleaned else fallback


def make_case_id(run_id: str, step: int, kind: str, frame_sha: str) -> str:
    """Build a deterministic, opaque EX case_id matching profiles.CASE_ID."""
    run_tag = _slug(run_id, "run")[:12]
    kind_tag = _slug(kind, "scene")[:12]
    cid = f"lv115_{run_tag}_s{int(step):04d}_{kind_tag}_{frame_sha[:8]}"
    if not CASE_ID.fullmatch(cid):
        raise ValueError(f"invalid generated case_id: {cid!r}")
    return cid


def check_sanitized_v0115_frame_bytes(data: bytes, schema: Any) -> dict[str, Any]:
    """Verify 32-table Calc6r4 public frame structure, checksums, and whitelist invariants."""
    data_offset = int(getattr(schema, "DATA_OFFSET", 640))
    dir_offset = int(getattr(schema, "DIR_OFFSET", 320))
    base_tables = int(getattr(schema, "N_TABLES", 16))
    global_len = int(getattr(schema, "GLOBAL_LEN", 64))
    frame_magic = int(getattr(schema, "FRAME_MAGIC", 0x53545332))
    if len(data) < data_offset or len(data) % 4 != 0:
        raise Invalid("v0115_frame_bad_size")
    hdr = _HEADER.unpack_from(data, 0)
    magic, schema_ver, msg_type = hdr[0], hdr[1], hdr[2]
    frame_bytes, n_tables, g_len, flags, n_actions = hdr[7], hdr[8], hdr[9], hdr[10], hdr[12]
    if magic != frame_magic or schema_ver != 1 or msg_type != int(schema.MsgType.OBS):
        raise Invalid("v0115_frame_bad_header")
    if frame_bytes != len(data) or n_tables != 32 or g_len != global_len:
        raise Invalid("v0115_frame_bad_layout")
    private_flags = int(schema.FrameFlag.TEAM_VIEW | schema.FrameFlag.DECK_IN_COMBAT)
    if flags & private_flags:
        raise Invalid("v0115_frame_private_flags")
    if n_actions < 1:
        raise Invalid("v0115_frame_no_actions")

    # Verify table directory, offsets, and FNV-1a checksums across all 32 tables.
    pos = data_offset
    table_meta: list[tuple[int, int, int, int]] = []
    for tid in range(n_tables):
        entry_off = dir_offset + tid * _ENTRY.size if tid < base_tables else pos
        if entry_off + _ENTRY.size > len(data):
            raise Invalid("v0115_frame_truncated_dir")
        t_id, rows, width, offset, checksum = _ENTRY.unpack_from(data, entry_off)
        expected_off = pos if tid < base_tables else pos + _ENTRY.size
        if t_id != tid or rows < 0 or width < 0 or offset != expected_off:
            raise Invalid("v0115_frame_dir_mismatch")
        end = offset + rows * width * 4
        if end > len(data):
            raise Invalid("v0115_frame_truncated_table")
        if _fnv1a32(data[offset:end]) != checksum:
            raise Invalid("v0115_frame_checksum_mismatch")
        table_meta.append((rows, width, offset, end))
        pos = end
    if pos != len(data):
        raise Invalid("v0115_frame_trailing_bytes")

    # Check non-combat public whitelist: 0 CELLS, 1 SEAT, IN_COMBAT == 0, public card zones only.
    gvals = struct.unpack_from(f"<{global_len}i", data, 64)
    if gvals[int(schema.G.IN_COMBAT)] != 0:
        raise Invalid("v0115_frame_in_combat")
    if gvals[int(schema.G.N_SEATS)] != 1:
        raise Invalid("v0115_frame_not_single_seat")
    cells_rows = table_meta[int(schema.Table.CELLS)][0]
    seats_rows = table_meta[int(schema.Table.SEATS)][0]
    if cells_rows != 0 or seats_rows != 1:
        raise Invalid("v0115_frame_cells_or_seats_invalid")
    cards_rows, cards_w, cards_off, _ = table_meta[int(schema.Table.CARDS)]
    allowed_zones = {int(schema.Zone.DECK), int(schema.Zone.CHOICE), int(schema.Zone.OFFER)}
    preview_zone = int(schema.Zone.PREVIEW) if hasattr(schema.Zone, "PREVIEW") else None
    zone_col = int(schema.CardCol.ZONE)
    link_col = getattr(schema.CardCol, "LINK_ROW", None)
    cid_col = getattr(schema.CardCol, "CARD_ID", None)
    up_col = getattr(schema.CardCol, "UPGRADE_LEVEL", None)
    seat_col = getattr(schema.CardCol, "SEAT", None)

    card_rows_unpacked: list[tuple[int, ...]] = [
        struct.unpack_from(f"<{cards_w}i", data, cards_off + idx * cards_w * 4)
        for idx in range(cards_rows)
    ]
    preview_count = 0
    for row in card_rows_unpacked:
        zone = int(row[zone_col])
        if zone in allowed_zones:
            continue
        if (
            preview_zone is not None
            and zone == preview_zone
            and link_col is not None
            and cid_col is not None
            and up_col is not None
        ):
            link_idx = int(row[int(link_col)])
            if not (0 <= link_idx < cards_rows):
                raise Invalid("v0115_frame_invalid_preview_row")
            subject = card_rows_unpacked[link_idx]
            if int(subject[zone_col]) not in allowed_zones:
                raise Invalid("v0115_frame_invalid_preview_row")
            if int(row[int(cid_col)]) != int(subject[int(cid_col)]):
                raise Invalid("v0115_frame_invalid_preview_row")
            if int(row[int(up_col)]) != int(subject[int(up_col)]) + 1:
                raise Invalid("v0115_frame_invalid_preview_row")
            if seat_col is not None and int(row[int(seat_col)]) not in (-1, 0):
                raise Invalid("v0115_frame_invalid_preview_row")
            preview_count += 1
            continue
        raise Invalid("v0115_frame_private_card_zone")

    # Reject any unvisited map node carrying a non-zero RESOLVED_ROOM.
    map_nodes_tid = int(schema.Table.MAP_NODES)
    map_rows, map_w, map_off, _ = table_meta[map_nodes_tid]
    state_col = getattr(schema.MapNodeCol, "STATE", None)
    resolved_col = getattr(schema.MapNodeCol, "RESOLVED_ROOM", None)
    node_state_enum = getattr(schema, "MapNodeState", None)
    if (
        state_col is not None
        and resolved_col is not None
        and node_state_enum is not None
        and int(state_col) < map_w
        and int(resolved_col) < map_w
    ):
        public_states = {int(node_state_enum.VISITED), int(node_state_enum.CURRENT)}
        for idx in range(map_rows):
            mrow = struct.unpack_from(f"<{map_w}i", data, map_off + idx * map_w * 4)
            if int(mrow[int(state_col)]) not in public_states and int(mrow[int(resolved_col)]) != 0:
                raise Invalid("v0115_frame_unvisited_resolved_room")

    has_preview_flag = bool(
        hasattr(schema.FrameFlag, "UPGRADE_PREVIEW")
        and (flags & int(schema.FrameFlag.UPGRADE_PREVIEW))
    )
    return {
        "table_count": n_tables,
        "n_actions": n_actions,
        "all_columns_whitelisted": True,
        "preview_rows": preview_count,
        "has_preview_flag": has_preview_flag,
        "frame_sha256": hashlib.sha256(data).hexdigest(),
    }


def v0115_frame_to_snapshot(
    frame: Any,
    schema: Any,
    vocab: Any,
    *,
    case_id: str,
    game_build: str = "v0.115.0",
) -> dict[str, Any]:
    """Decode a sanitized v0.115.0 Calc6r4 Frame into a ``public.project`` snapshot."""
    if not CASE_ID.fullmatch(case_id):
        raise ValueError(f"invalid opaque case_id: {case_id!r}")
    G = schema.G
    T = schema.Table
    g = [int(x) for x in frame.gvals]
    base_tables = int(getattr(schema, "N_TABLES", 16))
    tables = [_to_rows(frame.table(i)) for i in range(base_tables)]
    struct_ref_arr = getattr(frame, "struct_ref", None)
    struct_refs_tbl = _to_rows(struct_ref_arr) if struct_ref_arr is not None else []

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

    deck_zone = int(schema.Zone.DECK)
    count_col = getattr(schema.CardCol, "COUNT", None)
    deck_cards: list[dict[str, Any]] = []
    for row in cards_tbl:
        if int(row[schema.CardCol.ZONE]) != deck_zone:
            continue
        cid = int(row[schema.CardCol.CARD_ID])
        if cid <= 1:
            continue
        qty = max(1, int(row[int(count_col)])) if count_col is not None else 1
        card_entry: dict[str, Any] = {
            "canonical_id": f"card:{_vocab_code(vocab, 'card', cid)}",
            "upgrade": max(0, int(row[schema.CardCol.UPGRADE_LEVEL])),
            "quantity": qty,
        }
        cost = int(row[schema.CardCol.ENERGY_COST])
        if cost >= 0:
            card_entry["cost"] = cost
        deck_cards.append(card_entry)

    observed_deck_qty = sum(c["quantity"] for c in deck_cards)
    if deck_cards:
        is_complete = deck_total is not None and observed_deck_qty == deck_total
        deck: dict[str, Any] = {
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

    owned_zone = int(getattr(schema, "ItemZone", None).OWNED) if hasattr(schema, "ItemZone") else 0
    relic_zone_col = getattr(schema.RelicCol, "ZONE", None)
    potion_zone_col = getattr(schema.PotionCol, "ZONE", None)

    relics = []
    for r in relics_tbl:
        if relic_zone_col is not None and int(r[int(relic_zone_col)]) != owned_zone:
            continue
        rid = int(r[schema.RelicCol.RELIC_ID])
        if rid > 1:
            relics.append(
                {
                    "canonical_id": f"relic:{_vocab_code(vocab, 'relic', rid)}",
                    "slot": len(relics),
                }
            )

    potions = []
    for p in potions_tbl:
        if potion_zone_col is not None and int(p[int(potion_zone_col)]) != owned_zone:
            continue
        pid = int(p[schema.PotionCol.POTION_ID])
        if pid > 1:
            potions.append(
                {
                    "canonical_id": f"potion:{_vocab_code(vocab, 'potion', pid)}",
                    "slot": len(potions),
                }
            )

    inventory: dict[str, Any] = {
        "status": "partial",
        "reason": "potion_capacity_not_decoded",
        "relics": relics,
        "potions": potions,
    }

    map_data: dict[str, Any] | None = None
    if map_nodes_tbl:
        nodes = []
        coord_to_id: dict[tuple[int, int], str] = {}
        for idx, mrow in enumerate(map_nodes_tbl):
            r_val = int(mrow[schema.MapNodeCol.ROW])
            c_val = int(mrow[schema.MapNodeCol.COL])
            raw_kind = _vocab_code(
                vocab, "enum:MapPointType", int(mrow[schema.MapNodeCol.POINT_TYPE]), "UNKNOWN"
            )
            nid = f"n{idx}"
            nodes.append(
                {
                    "id": nid,
                    "row": r_val,
                    "col": c_val,
                    "kind": _MAP_KIND_NORM.get(raw_kind, raw_kind),
                }
            )
            coord_to_id.setdefault((r_val, c_val), nid)
        edges: list[list[str]] = []
        seen_edges: set[tuple[str, str]] = set()
        edge_tid = int(T.MAP_EDGES)
        if edge_tid < len(tables):
            for erow in tables[edge_tid]:
                if len(erow) >= 2:
                    src_i, dst_i = int(erow[0]), int(erow[1])
                    if (
                        0 <= src_i < len(nodes)
                        and 0 <= dst_i < len(nodes)
                        and nodes[dst_i]["row"] > nodes[src_i]["row"]
                    ):
                        pair = (nodes[src_i]["id"], nodes[dst_i]["id"])
                        if pair not in seen_edges:
                            seen_edges.add(pair)
                            edges.append([pair[0], pair[1]])
        cur_row_col = getattr(G, "CUR_ROW", None)
        cur_col_col = getattr(G, "CUR_COL", None)
        cur_node = None
        if cur_row_col is not None and cur_col_col is not None:
            cur_node = coord_to_id.get((int(g[int(cur_row_col)]), int(g[int(cur_col_col)])))
        map_data = {
            "status": "partial",
            "reason": "edges_decoded" if edges else "map_edges_not_in_frame",
            "nodes": nodes,
            "edges": edges,
        }
        if cur_node is not None:
            map_data["current"] = cur_node

    # Pre-index STRUCT_REF_TABLE EVENT_GAIN_RELIC entries by option row.
    gain_relic_role = (
        int(schema.StructRefRole.EVENT_GAIN_RELIC) if hasattr(schema, "StructRefRole") else -1
    )
    opt_gain_relic: dict[int, int] = {}
    if gain_relic_role >= 0 and hasattr(schema, "StructRefCol"):
        sr = schema.StructRefCol
        for srow in struct_refs_tbl:
            if (
                int(srow[sr.OWNER_TABLE]) == int(T.OPTIONS)
                and int(srow[sr.ROLE]) == gain_relic_role
                and int(srow[sr.VOCAB_ID]) > 1
            ):
                opt_gain_relic.setdefault(int(srow[sr.OWNER_ROW]), int(srow[sr.VOCAB_ID]))

    card_reward_alt_kind = (
        int(schema.OptionKind.CARD_REWARD_ALT) if hasattr(schema, "OptionKind") else -1
    )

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

            # Normalize CARD_REWARD_ALT SKIP into canonical SKIP verb.
            if (
                okind == card_reward_alt_kind
                and _vocab_code(vocab, "card_reward_alt", okey, "") == "SKIP"
            ):
                act["verb"] = "SKIP"
            else:
                source_id: str | None = None
                if ref_tbl == int(T.CARDS) and 0 <= ref_row < len(cards_tbl):
                    crow = cards_tbl[ref_row]
                    source_id = (
                        f"card:{_vocab_code(vocab, 'card', int(crow[schema.CardCol.CARD_ID]))}"
                    )
                    act["upgrade"] = max(0, int(crow[schema.CardCol.UPGRADE_LEVEL]))
                elif ref_tbl == int(T.RELICS) and 0 <= ref_row < len(relics_tbl):
                    rid = int(relics_tbl[ref_row][schema.RelicCol.RELIC_ID])
                    source_id = f"relic:{_vocab_code(vocab, 'relic', rid)}"
                elif ref_tbl == int(T.POTIONS) and 0 <= ref_row < len(potions_tbl):
                    pid = int(potions_tbl[ref_row][schema.PotionCol.POTION_ID])
                    source_id = f"potion:{_vocab_code(vocab, 'potion', pid)}"
                if source_id is None and src_row in opt_gain_relic:
                    source_id = f"relic:{_vocab_code(vocab, 'relic', opt_gain_relic[src_row])}"
                if source_id is None:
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


def _policy_teacher_from_logits(
    *,
    case_id: str,
    portable_pub: Mapping[str, Any],
    row_to_key: Mapping[int, str],
    logits: Sequence[float],
    session_id: str,
    event_id: str,
    tick: int,
) -> dict[str, Any]:
    if len(logits) != len(row_to_key):
        raise ValueError(f"logit count {len(logits)} != action count {len(row_to_key)}")
    vals = [float(x) for x in logits]
    if not all(math.isfinite(x) for x in vals):
        raise ValueError("nonfinite_cpu_logit")
    ordered_rows = sorted(range(len(vals)), key=lambda r: (-vals[r], r))
    ordered_keys = [row_to_key[r] for r in ordered_rows]
    scores = {row_to_key[r]: vals[r] for r in ordered_rows}
    pub_digest = digest(portable_pub)
    return {
        "schema": "ex.teacher/1",
        "case_id": case_id,
        "source": "live_capture_v0115",
        "source_digest": pub_digest,
        "layer": "policy",
        "history_status": "unavailable",
        "ordered_keys": ordered_keys,
        "allowed_keys": list(ordered_keys),
        "top_key": ordered_keys[0],
        "banned": {},
        "forced_key": None,
        "scores": scores,
        "score_type": "logit",
        "score_origin": "native_reply",
        "same_scale": True,
        "rounded": False,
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


def _action_label(act: Mapping[str, Any]) -> str:
    """Format a concise human-readable label for a decoded snapshot action."""
    verb = str(act.get("verb") or "ACTION")
    if verb == "SKIP":
        return "SKIP"
    if verb == "TRAVEL" and isinstance(act.get("position"), list) and len(act["position"]) == 2:
        r, c = act["position"]
        return f"TRAVEL:[r{r},c{c}]"
    src = str(act.get("source") or "")
    up = int(act.get("upgrade") or 0)
    up_suffix = f"+{up}" if up > 0 else ""
    if verb == "PICK_OFFER_CARD" and src:
        short = src.split(":", 1)[1] if ":" in src else src
        return f"PICK:{short}{up_suffix}"
    if verb == "CHOOSE_OPTION" and src:
        short = src.split(":", 1)[1] if src.startswith("option:") else src
        cost = act.get("cost")
        cost_suffix = f"[{cost}g]" if isinstance(cost, int) and cost >= 0 else ""
        return f"OPT:{short}{up_suffix}{cost_suffix}"
    if src:
        return f"{verb}:{src}{up_suffix}"
    return verb


def _margin_info(logits: Sequence[float]) -> tuple[float | None, str]:
    """Compute Top1-Top2 logit margin and pilot margin bucket."""
    if len(logits) < 2:
        return None, "single"
    ordered = sorted((float(x) for x in logits), reverse=True)
    margin = ordered[0] - ordered[1]
    if margin < 0.3:
        bucket = "near_tie"
    elif margin < 1.0:
        bucket = "medium"
    else:
        bucket = "strong"
    return round(margin, 6), bucket


def compare_live_vs_cpu(
    *,
    live_reply: Mapping[str, Any] | None,
    row_to_key: Mapping[int, str],
    cpu_logits: Sequence[float],
    cpu_pwin: float,
    row_to_label: Mapping[int, str] | None = None,
) -> dict[str, Any]:
    """Compare recorded live SpireAdvisor reply against standalone CPU float32 policy."""
    labels = row_to_label or {}
    cpu_rows = sorted(range(len(cpu_logits)), key=lambda r: (-float(cpu_logits[r]), r))
    cpu_order = [row_to_key[r] for r in cpu_rows]
    margin, margin_bucket = _margin_info(cpu_logits)
    out: dict[str, Any] = {
        "cpu_top_row": cpu_rows[0],
        "cpu_top_key": cpu_order[0],
        "cpu_top_label": labels.get(cpu_rows[0], cpu_order[0]),
        "cpu_second_row": cpu_rows[1] if len(cpu_rows) >= 2 else None,
        "cpu_second_label": labels.get(cpu_rows[1], cpu_order[1]) if len(cpu_rows) >= 2 else None,
        "cpu_ordered_keys": cpu_order,
        "cpu_pwin": round(float(cpu_pwin), 6),
        "margin": margin,
        "margin_bucket": margin_bucket,
        "action_count": len(cpu_rows),
        "live_available": False,
        "top_agrees": None,
        "order_matches": None,
        "max_abs_logit_diff": None,
        "abs_pwin_diff": None,
        "live_guard_active": None,
        "live_ux_guard_event": None,
    }
    if not isinstance(live_reply, Mapping) or not isinstance(live_reply.get("actions"), list):
        return out
    live_actions = live_reply["actions"]
    live_allowed_rows = [
        int(a["row"])
        for a in live_actions
        if isinstance(a, Mapping) and not a.get("banned") and int(a["row"]) in row_to_key
    ]
    if not live_allowed_rows:
        return out
    live_top_row = live_allowed_rows[0]
    live_top_key = row_to_key[live_top_row]
    live_order = [
        row_to_key[int(a["row"])]
        for a in live_actions
        if isinstance(a, Mapping) and int(a["row"]) in row_to_key
    ]
    diffs = [
        abs(float(a["logit"]) - float(cpu_logits[int(a["row"])]))
        for a in live_actions
        if isinstance(a, Mapping)
        and int(a["row"]) in row_to_key
        and type(a.get("logit")) in (int, float)
        and math.isfinite(a["logit"])
    ]
    live_pwin = live_reply.get("pwin")
    out.update(
        live_available=True,
        live_top_row=live_top_row,
        live_top_key=live_top_key,
        live_top_label=labels.get(live_top_row, live_top_key),
        live_ordered_keys=live_order,
        top_agrees=(live_top_key == cpu_order[0]),
        order_matches=(live_order == cpu_order),
        max_abs_logit_diff=round(max(diffs), 6) if diffs else None,
        live_pwin=round(float(live_pwin), 6) if type(live_pwin) in (int, float) else None,
        abs_pwin_diff=(
            round(abs(float(live_pwin) - float(cpu_pwin)), 6)
            if type(live_pwin) in (int, float)
            else None
        ),
        live_guard_active=bool(live_reply.get("guard")),
        live_ux_guard_event=live_reply.get("ux_guard_event"),
    )
    return out


@dataclass
class LocalV0115Scorer:
    """Loaded SpireAdvisor v1.9.0 CPU float32 inference handle for local parity & probing."""

    install_dir: Path
    models_dir: Path
    role: str
    checkpoint_path: Path
    checkpoint_sha256: str
    resource_digests: dict[str, str]
    schema: Any
    parse_frame: Callable[[bytes], Any]
    model: Any
    vocab: Any

    def score_frames(self, frame_bytes_list: Sequence[bytes]) -> list[dict[str, Any]]:
        parsed = [self.parse_frame(b) for b in frame_bytes_list]
        if not parsed:
            return []
        try:
            import torch

            ctx: Any = torch.inference_mode()
        except ModuleNotFoundError:
            ctx = nullcontext()
        with ctx:
            _, logits_list, pwins, _ = self.model.forward_batch_with_trunk(
                parsed, want_g=False, use_compile=False, use_bf16=False, chunk_size=32
            )
        results: list[dict[str, Any]] = []
        for frm, lg, pwin in zip(parsed, logits_list, pwins, strict=True):
            vals = [float(x) for x in lg]
            if len(vals) != int(frm.n_actions) or not all(math.isfinite(x) for x in vals):
                raise ValueError("invalid_cpu_logits")
            results.append({"logits": vals, "pwin": float(pwin), "frame": frm})
        return results


def load_local_v0115_scorer(
    *,
    role: str = "IRONCLAD",
    install_dir: Path = DEFAULT_INSTALL_DIR,
    models_dir: Path = DEFAULT_MODELS_DIR,
    threads: int = 4,
    verify_pins: bool = True,
) -> LocalV0115Scorer:
    """Load installed SpireAdvisor v1.9.0 server + latest SpireNet v2.2 EMA weight on CPU."""
    role = role.upper()
    if role not in WEIGHTS_BY_ROLE:
        raise ValueError(f"unsupported role: {role!r}")
    weight_name, expected_ckpt_sha = WEIGHTS_BY_ROLE[role]
    install_dir = Path(install_dir).resolve()
    models_dir = Path(models_dir).resolve()
    mod_dir = install_dir / "mods" / "SpireAdvisor"
    server_dir = mod_dir / "server"
    vocab_dir = mod_dir / "vocab"
    ckpt_path = models_dir / weight_name

    paths = {
        "checkpoint": ckpt_path,
        "infer": server_dir / "infer.py",
        "decoder": server_dir / "spire" / "proto.py",
        "schema": server_dir / "spire" / "schema.py",
        "protocol": server_dir / "protocol.py",
        "vocab": vocab_dir / "vocab.json",
        "catalog": vocab_dir / "catalog.json",
        "localization": vocab_dir / "fair-localization-eng.json",
        "removal": vocab_dir / "removal-ratings.json",
        "release": install_dir / "release_info.json",
        "advisor_manifest": mod_dir / "SpireAdvisor.json",
    }
    digests: dict[str, str] = {}
    for key, path in paths.items():
        if not path.is_file():
            raise FileNotFoundError(f"missing required v0.115.0 file ({key}): {path}")
        actual = sha_file(path)
        if verify_pins:
            expected = expected_ckpt_sha if key == "checkpoint" else LIVE.get(key)
            if expected and actual != expected:
                raise Invalid(f"pin_mismatch:{key}")
        digests[key] = actual

    if str(server_dir) not in sys.path:
        sys.path.insert(0, str(server_dir))
    import infer as advisor_infer  # type: ignore[import-not-found]
    import spire.proto as spire_proto  # type: ignore[import-not-found]
    import spire.schema as spire_schema  # type: ignore[import-not-found]
    import torch

    torch.set_num_threads(max(1, min(4, int(threads))))
    model = advisor_infer.load_model(
        ckpt_path,
        device=torch.device("cpu"),
        weights="ema",
        rules_mode="ckpt",
        vocab_dir=vocab_dir,
    )
    if model.effective_character != role or model.is_dread or model.reset_flags != FLAGS:
        raise Invalid("loaded_checkpoint_scope_mismatch")
    return LocalV0115Scorer(
        install_dir=install_dir,
        models_dir=models_dir,
        role=role,
        checkpoint_path=ckpt_path,
        checkpoint_sha256=digests["checkpoint"],
        resource_digests=digests,
        schema=spire_schema,
        parse_frame=spire_proto.parse_frame,
        model=model,
        vocab=model.vocab,
    )


def make_v0115_frame_verifier(
    scorer: LocalV0115Scorer,
) -> Callable[[bytes, Mapping[str, Any], Mapping[str, Any], Mapping[str, Any]], dict[str, Any]]:
    """Build the trusted local ``verify_frame`` callback for ``capture.read_bundle``."""

    def _verify(
        data: bytes,
        manifest: Mapping[str, Any],
        pub_case: Mapping[str, Any],
        teacher_record: Mapping[str, Any],
    ) -> dict[str, Any]:
        cid = str(pub_case["case_id"])
        checked = check_sanitized_v0115_frame_bytes(data, scorer.schema)
        scored = scorer.score_frames([data])[0]
        parsed = scored["frame"]
        snap = v0115_frame_to_snapshot(
            parsed,
            scorer.schema,
            scorer.vocab,
            case_id=cid,
            game_build=str(manifest["game_build"]),
        )
        projected, row_to_key = project(snap)
        rebuilt_pub = portable_case(projected)
        raw_reply = _policy_teacher_from_logits(
            case_id=cid,
            portable_pub=rebuilt_pub,
            row_to_key=row_to_key,
            logits=scored["logits"],
            session_id="verify",
            event_id=cid,
            tick=0,
        )
        frame_desc = {
            "case_id": cid,
            "source_digest": digest(rebuilt_pub),
            "action_keys": [a["action_key"] for a in rebuilt_pub["actions"]],
        }
        recomputed = normalize(
            frame_desc, raw_reply, history_status="unavailable", layer="policy"
        )
        return {
            "status": "pass",
            "case_id": cid,
            "public_digest": digest(rebuilt_pub),
            "frame_sha256": checked["frame_sha256"],
            "table_count": checked["table_count"],
            "all_columns_whitelisted": checked["all_columns_whitelisted"],
            "model_fingerprint": scorer.checkpoint_sha256,
            "handle": parsed,
            "recomputed": recomputed,
        }

    return _verify


def discover_live_captures(
    live_frames_dir: Path,
    *,
    role: str | None = "IRONCLAD",
    ascension: int | None = 10,
    scenes: Sequence[str] | None = None,
    run_id: str | None = None,
) -> list[dict[str, Any]]:
    """Discover ``live_frame/v1`` capture pairs (.json + .frame) under ``live_frames_dir``."""
    root = Path(live_frames_dir)
    if not root.is_dir():
        return []
    wanted_scenes = frozenset(s.upper() for s in scenes) if scenes else LIVE_SCENES
    wanted_role = role.upper() if role else None
    found: list[dict[str, Any]] = []
    run_dirs = sorted(p for p in root.glob("run_*") if p.is_dir())
    for rdir in run_dirs:
        if run_id and rdir.name != f"run_{run_id}" and rdir.name != run_id:
            continue
        for meta_path in sorted(rdir.glob("*.json")):
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(meta, dict) or meta.get("schema") != "live_frame/v1":
                continue
            if meta.get("mode") != "Standard":
                continue
            if wanted_role and str(meta.get("role", "")).upper() != wanted_role:
                continue
            if ascension is not None and meta.get("ascension") != ascension:
                continue
            if str(meta.get("kind", "")).upper() not in wanted_scenes:
                continue
            frame_name = meta.get("frame_file")
            if not isinstance(frame_name, str) or not frame_name.endswith(".frame"):
                continue
            frame_path = rdir / frame_name
            if not frame_path.is_file():
                continue
            found.append({"meta": meta, "meta_path": meta_path, "frame_path": frame_path})
    return found


def probe_live_frame_with_llmadvisor(
    *,
    frame_bytes: bytes,
    scorer: LocalV0115Scorer,
    llmadvisor_root: Path = DEFAULT_LLMADVISOR_ROOT,
    row_to_label: Mapping[int, str] | None = None,
) -> dict[str, Any]:
    """Run single-factor counterfactual variants on a captured v0.115.0 frame via CPU weights."""
    root_str = str(Path(llmadvisor_root).resolve())
    if root_str not in sys.path:
        sys.path.insert(0, root_str)
    from src.knowledge.extractor import LOCK  # type: ignore[import-not-found]
    from src.knowledge.loader import KnowledgeBase  # type: ignore[import-not-found]
    from src.relay.counterfactual import sanitize_obs, variants  # type: ignore[import-not-found]
    from src.relay.wire import Baseline  # type: ignore[import-not-found]

    kb = KnowledgeBase.load()
    baseline = Baseline.load(LOCK)
    sig = inspect.signature(sanitize_obs)
    sanitize_kwargs: dict[str, Any] = {}
    if "preserve_public_previews" in sig.parameters:
        sanitize_kwargs["preserve_public_previews"] = True
    if "preserve_visited_rooms" in sig.parameters:
        sanitize_kwargs["preserve_visited_rooms"] = True
    clean = sanitize_obs(
        frame_bytes,
        baseline,
        {"game_mode": "Standard", "reset_flags": FLAGS, "peek": False},
        **sanitize_kwargs,
    )
    if clean is None:
        return {"status": "skipped", "reason": "not_sanitizable_macro_frame", "variants": []}

    labels = row_to_label or {}
    clean_bytes = clean.encode()
    vs = list(variants(clean, kb))
    batch_bytes = [clean_bytes, clean_bytes, *(v.frame.encode() for v in vs)]
    scored = scorer.score_frames(batch_bytes)
    base, repeat, *others = scored
    repeat_err = max(
        abs(a - b) for a, b in zip(base["logits"], repeat["logits"], strict=True)
    )
    if repeat_err != 0.0:
        raise Invalid("non_deterministic_cpu_repeat")

    base_logits = base["logits"]
    base_order = sorted(range(len(base_logits)), key=lambda r: (-base_logits[r], r))
    top = base_order[0]
    ref = base_order[1] if len(base_order) >= 2 else None
    margin, margin_bucket = _margin_info(base_logits)
    variant_rows = []
    for v, res in zip(vs, others, strict=True):
        avail = v.rows if v.rows is not None else tuple(range(len(res["logits"])))
        new_map = dict(zip(avail, res["logits"], strict=True))
        new_order = sorted(new_map, key=lambda r: (-new_map[r], r))
        new_top = new_order[0] if new_order else None
        delta_top = (new_map[top] - base_logits[top]) if top in new_map else None
        delta_gap = (
            (delta_top - (new_map[ref] - base_logits[ref]))
            if delta_top is not None and ref is not None and ref in new_map
            else None
        )
        variant_rows.append(
            {
                "factor": v.factor,
                "caption": v.caption,
                "id": v.id,
                "value": v.value,
                "delta_top_logit": round(delta_top, 4) if delta_top is not None else None,
                "delta_gap_vs_second": round(delta_gap, 4) if delta_gap is not None else None,
                "delta_pwin_pp": round((res["pwin"] - base["pwin"]) * 100.0, 4),
                "top1_flipped": bool(new_top is not None and new_top != top),
                "new_top_row": new_top,
                "new_top_label": (
                    labels.get(new_top, f"row{new_top}") if new_top is not None else None
                ),
                "logits": [round(x, 6) for x in res["logits"]],
            }
        )
    variant_rows.sort(
        key=lambda r: -max(abs(r["delta_gap_vs_second"] or 0.0), abs(r["delta_top_logit"] or 0.0))
    )
    return {
        "status": "pass",
        "repeat_max_abs_error": repeat_err,
        "base_top_row": top,
        "base_top_label": labels.get(top, f"row{top}"),
        "base_second_row": ref,
        "base_second_label": labels.get(ref, f"row{ref}") if ref is not None else None,
        "base_margin": margin,
        "base_margin_bucket": margin_bucket,
        "base_pwin": round(base["pwin"], 6),
        "base_logits": [round(x, 6) for x in base_logits],
        "variant_count": len(variant_rows),
        "variants": variant_rows,
    }


def build_counterfactual_atlas(
    parity_rows: Sequence[Mapping[str, Any]],
    probe_rows: Sequence[Mapping[str, Any]],
    *,
    experiment_id: str,
    role: str,
    checkpoint: str,
) -> tuple[dict[str, Any], str]:
    """Aggregate natural-run parity, margin buckets, verified flips, and disagreements."""
    parity_by_id = {str(r["case_id"]): r for r in parity_rows}
    scene_counts: dict[str, int] = {}
    margin_counts: dict[str, int] = {"near_tie": 0, "medium": 0, "strong": 0, "single": 0}
    agree_diffs: list[float] = []
    disagreements: list[dict[str, Any]] = []
    close_screens: list[dict[str, Any]] = []

    for row in parity_rows:
        scene = str(row.get("scene") or "UNKNOWN")
        scene_counts[scene] = scene_counts.get(scene, 0) + 1
        bucket = str(row.get("margin_bucket") or "single")
        margin_counts[bucket] = margin_counts.get(bucket, 0) + 1
        if row.get("top_agrees") is True:
            diff = row.get("max_abs_logit_diff")
            if isinstance(diff, (int, float)):
                agree_diffs.append(float(diff))
            if bucket in ("near_tie", "medium"):
                close_screens.append(
                    {
                        "case_id": row["case_id"],
                        "act": row["act"],
                        "floor": row["floor"],
                        "scene": scene,
                        "margin": row.get("margin"),
                        "margin_bucket": bucket,
                        "cpu_top_label": row.get("cpu_top_label"),
                        "cpu_second_label": row.get("cpu_second_label"),
                        "cpu_pwin": row.get("cpu_pwin"),
                    }
                )
        elif row.get("top_agrees") is False:
            disagreements.append(
                {
                    "case_id": row["case_id"],
                    "act": row["act"],
                    "floor": row["floor"],
                    "scene": scene,
                    "live_top_label": row.get("live_top_label"),
                    "cpu_top_label": row.get("cpu_top_label"),
                    "max_abs_logit_diff": row.get("max_abs_logit_diff"),
                    "abs_pwin_diff": row.get("abs_pwin_diff"),
                    "live_guard_active": row.get("live_guard_active"),
                    "has_preview_flag": row.get("has_preview_flag"),
                }
            )

    verified_flips: list[dict[str, Any]] = []
    strong_drivers: list[dict[str, Any]] = []
    disagreed_flips: list[dict[str, Any]] = []
    total_variants = 0

    for prow in probe_rows:
        if prow.get("status") != "pass":
            continue
        cid = str(prow["case_id"])
        par = parity_by_id.get(cid, {})
        agrees = par.get("top_agrees") is True
        variants_list = prow.get("variants") or []
        total_variants += len(variants_list)
        for v in variants_list:
            dgap = v.get("delta_gap_vs_second")
            dtop = v.get("delta_top_logit")
            mag = max(abs(dgap or 0.0), abs(dtop or 0.0))
            entry = {
                "case_id": cid,
                "act": prow.get("act"),
                "floor": prow.get("floor"),
                "scene": prow.get("scene"),
                "base_top_label": prow.get("base_top_label"),
                "base_second_label": prow.get("base_second_label"),
                "base_margin": prow.get("base_margin"),
                "base_pwin": prow.get("base_pwin"),
                "factor": v.get("factor"),
                "caption": v.get("caption"),
                "delta_gap_vs_second": dgap,
                "delta_top_logit": dtop,
                "delta_pwin_pp": v.get("delta_pwin_pp"),
                "new_top_label": v.get("new_top_label"),
                "top1_flipped": bool(v.get("top1_flipped")),
                "live_top_agrees": par.get("top_agrees"),
            }
            if entry["top1_flipped"]:
                if agrees:
                    verified_flips.append(entry)
                else:
                    disagreed_flips.append(entry)
            elif agrees and mag >= 0.5:
                strong_drivers.append(entry)

    def _sort_key(r: Mapping[str, Any]) -> float:
        return -max(abs(r["delta_gap_vs_second"] or 0.0), abs(r["delta_top_logit"] or 0.0))

    verified_flips.sort(key=_sort_key)
    strong_drivers.sort(key=_sort_key)
    disagreed_flips.sort(key=_sort_key)
    close_screens.sort(key=lambda r: (float(r["margin"]) if r["margin"] is not None else 999.0))

    atlas: dict[str, Any] = {
        "schema": "ex.live_v0115_atlas/1",
        "experiment_id": experiment_id,
        "role": role,
        "checkpoint": checkpoint,
        "total_cases": len(parity_rows),
        "probed_cases": sum(1 for r in probe_rows if r.get("status") == "pass"),
        "total_variants": total_variants,
        "live_top_agrees": sum(1 for r in parity_rows if r.get("top_agrees") is True),
        "live_top_disagrees": len(disagreements),
        "agree_median_max_abs_logit_diff": (
            round(statistics.median(agree_diffs), 6) if agree_diffs else None
        ),
        "agree_max_abs_logit_diff": round(max(agree_diffs), 6) if agree_diffs else None,
        "scene_counts": dict(sorted(scene_counts.items())),
        "margin_buckets": margin_counts,
        "verified_flip_count": len(verified_flips),
        "strong_driver_count": len(strong_drivers),
        "close_screen_count": len(close_screens),
        "quarantined_disagreed_flip_count": len(disagreed_flips),
        "verified_flips": verified_flips,
        "strong_drivers": strong_drivers[:40],
        "close_screens": close_screens,
        "disagreements": disagreements,
    }

    lines = [
        f"# Live v0.115.0 Natural-Run Counterfactual Atlas (`{experiment_id}`)",
        "",
        f"- Role: `{role}` | Checkpoint: `{checkpoint}`",
        (
            f"- Exported frames: `{atlas['total_cases']}` | Probed: `{atlas['probed_cases']}` | "
            f"Total variants: `{total_variants}`"
        ),
        (
            f"- Live-vs-CPU Top-1 parity: `{atlas['live_top_agrees']}/{atlas['total_cases']}` "
            f"agree, `{atlas['live_top_disagrees']}` quarantined disagreements"
        ),
        (
            f"- Agreeing-frame `max_abs_logit_diff`: median "
            f"`{atlas['agree_median_max_abs_logit_diff']}`, "
            f"max `{atlas['agree_max_abs_logit_diff']}`"
        ),
        f"- Scene counts: `{atlas['scene_counts']}`",
        f"- Margin buckets: `{margin_counts}`",
        "",
        f"## 1. Verified Natural-Run Top-1 Flips ({len(verified_flips)})",
        "",
        (
            "Strictly filtered to `live_top_agrees == True` screens so drifted/quarantined "
            "frames never contaminate attribution."
        ),
        "",
    ]
    if verified_flips:
        lines.append(
            "| Case | Act/Floor | Scene | Base Top → Second (m) | "
            "Intervention | Δgap | Δpwin | Flipped To |"
        )
        lines.append("|---|---|---|---|---|---:|---:|---|")
        for f in verified_flips[:30]:
            lines.append(
                f"| `{f['case_id']}` | A{f['act']}F{f['floor']} | {f['scene']} | "
                f"`{f['base_top_label']}` vs `{f['base_second_label']}` ({f['base_margin']}) | "
                f"`{f['factor']}` {f['caption']} | {f['delta_gap_vs_second']} | "
                f"{f['delta_pwin_pp']:+.2f}pp | `{f['new_top_label']}` |"
            )
    else:
        lines.append("_No verified Top-1 flips observed in this run._")

    lines.extend(
        [
            "",
            (
                f"## 2. High-Sensitivity Verified Non-Flipping Drivers "
                f"({len(strong_drivers)} total, top 20)"
            ),
            "",
        ]
    )
    if strong_drivers:
        lines.append(
            "| Case | Act/Floor | Scene | Base Top (m) | Intervention | Δgap | Δtop | Δpwin |"
        )
        lines.append("|---|---|---|---|---|---:|---:|---:|")
        for d in strong_drivers[:20]:
            lines.append(
                f"| `{d['case_id']}` | A{d['act']}F{d['floor']} | {d['scene']} | "
                f"`{d['base_top_label']}` ({d['base_margin']}) | `{d['factor']}` {d['caption']} | "
                f"{d['delta_gap_vs_second']} | {d['delta_top_logit']} | "
                f"{d['delta_pwin_pp']:+.2f}pp |"
            )
    else:
        lines.append("_None with |Δgap| or |Δtop| >= 0.5._")

    lines.extend(
        [
            "",
            f"## 3. Natural Near-Tie & Medium-Margin Screens (`m < 1.0`, {len(close_screens)})",
            "",
            (
                "Prime blind-eval (`EX-06`) and conditional-explanation targets where "
                "two legal options genuinely compete."
            ),
            "",
        ]
    )
    if close_screens:
        lines.append("| Case | Act/Floor | Scene | Bucket | Margin | Top-1 | Top-2 | pwin |")
        lines.append("|---|---|---|---|---:|---|---|---:|")
        for c in close_screens[:25]:
            lines.append(
                f"| `{c['case_id']}` | A{c['act']}F{c['floor']} | {c['scene']} | "
                f"`{c['margin_bucket']}` | {c['margin']} | `{c['cpu_top_label']}` | "
                f"`{c['cpu_second_label']}` | {c['cpu_pwin']} |"
            )
    else:
        lines.append("_No near-tie or medium-margin agreeing screens in this batch._")

    lines.extend(
        [
            "",
            f"## 4. Quarantined Live-vs-CPU Disagreements ({len(disagreements)})",
            "",
        ]
    )
    if disagreements:
        lines.append(
            "| Case | Act/Floor | Scene | Live Top | CPU Top | "
            "max |Δlogit| | Δpwin | Guard | PreviewFlag |"
        )
        lines.append("|---|---|---|---|---|---:|---:|---|---|")
        for q in disagreements:
            lines.append(
                f"| `{q['case_id']}` | A{q['act']}F{q['floor']} | {q['scene']} | "
                f"`{q['live_top_label']}` | `{q['cpu_top_label']}` | {q['max_abs_logit_diff']} | "
                f"{q['abs_pwin_diff']} | {q['live_guard_active']} | {q['has_preview_flag']} |"
            )
    else:
        lines.append("_Zero live-vs-CPU Top-1 disagreements._")
    lines.append("")
    return atlas, "\n".join(lines)


def export_live_v0115_bundle(
    *,
    captures: Sequence[Mapping[str, Any]],
    output_dir: Path,
    experiment_id: str,
    scorer: LocalV0115Scorer,
    run_probes: bool = False,
    llmadvisor_root: Path = DEFAULT_LLMADVISOR_ROOT,
) -> dict[str, Any]:
    """Export captured v0.115.0 live frames into a verified EX bundle + parity report."""
    if not captures:
        raise ValueError("no matching live_frame/v1 captures found")
    out_root = Path(output_dir)
    bundle_dir = out_root / "bundle"
    writer = _LiveBundleWriter(
        bundle_dir,
        experiment_id=experiment_id,
        role=scorer.role,
        ascension=10,
        resource_digests=scorer.resource_digests,
    )

    parity_rows: list[dict[str, Any]] = []
    probe_rows: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for idx, item in enumerate(captures):
        meta = item["meta"]
        frame_bytes = Path(item["frame_path"]).read_bytes()
        frame_sha = hashlib.sha256(frame_bytes).hexdigest()
        if meta.get("frame_sha256") and meta["frame_sha256"] != frame_sha:
            raise Invalid("recorded_frame_sha256_mismatch")
        checked = check_sanitized_v0115_frame_bytes(frame_bytes, scorer.schema)

        scored = scorer.score_frames([frame_bytes])[0]
        parsed = scored["frame"]
        cid = make_case_id(
            str(meta.get("run_id") or "live"),
            int(meta.get("step") or idx),
            str(meta.get("kind") or "scene"),
            frame_sha,
        )
        if cid in seen_ids:
            continue
        seen_ids.add(cid)

        snap = v0115_frame_to_snapshot(
            parsed, scorer.schema, scorer.vocab, case_id=cid, game_build="v0.115.0"
        )
        row_to_label = {int(a["row"]): _action_label(a) for a in snap["actions"]}
        projected, row_to_key = project(snap)
        portable_pub = portable_case(projected)

        teacher = _policy_teacher_from_logits(
            case_id=cid,
            portable_pub=portable_pub,
            row_to_key=row_to_key,
            logits=scored["logits"],
            session_id=_slug(str(meta.get("session_id") or "live"), "live"),
            event_id=cid,
            tick=int(meta.get("step") or idx) * 2,
        )
        writer.add_case(
            case_id=cid,
            portable_pub=portable_pub,
            teacher=teacher,
            frame_bytes=frame_bytes,
        )

        parity = compare_live_vs_cpu(
            live_reply=meta.get("advisor_reply"),
            row_to_key=row_to_key,
            cpu_logits=scored["logits"],
            cpu_pwin=scored["pwin"],
            row_to_label=row_to_label,
        )
        parity_rows.append(
            {
                "case_id": cid,
                "run_id": meta.get("run_id"),
                "step": meta.get("step"),
                "act": snap["act"],
                "floor": snap["floor"],
                "scene": snap["scene"],
                "frame_sha256": frame_sha,
                "preview_rows": checked["preview_rows"],
                "has_preview_flag": checked["has_preview_flag"],
                "action_labels": [
                    {"row": r, "key": row_to_key[r], "label": row_to_label[r]}
                    for r in sorted(row_to_key)
                ],
                **parity,
            }
        )

        if run_probes:
            probe_res = probe_live_frame_with_llmadvisor(
                frame_bytes=frame_bytes,
                scorer=scorer,
                llmadvisor_root=llmadvisor_root,
                row_to_label=row_to_label,
            )
            probe_rows.append(
                {
                    "case_id": cid,
                    "scene": snap["scene"],
                    "act": snap["act"],
                    "floor": snap["floor"],
                    "row_to_key": {str(k): v for k, v in row_to_key.items()},
                    "row_to_label": {str(k): v for k, v in row_to_label.items()},
                    **probe_res,
                }
            )

    manifest = writer.finalize()

    # Self-verify the exported bundle through capture.read_bundle + real CPU verify_frame!
    verified: dict[str, Any] | None = None
    if scorer.role == "IRONCLAD":
        verifier = make_v0115_frame_verifier(scorer)
        verified = read_bundle(bundle_dir, verify_frame=verifier)

    summary = {
        "schema": "ex.live_v0115_import/1",
        "status": "pass",
        "experiment_id": experiment_id,
        "role": scorer.role,
        "checkpoint": scorer.checkpoint_path.name,
        "checkpoint_sha256": scorer.checkpoint_sha256,
        "exported_cases": len(seen_ids),
        "bundle_dir": str(bundle_dir),
        "bundle_verified_replayable": (
            sum(1 for v in verified["capabilities"].values() if v == "replayable")
            if verified is not None
            else None
        ),
        "live_top_agrees": sum(1 for r in parity_rows if r.get("top_agrees") is True),
        "live_top_disagrees": sum(1 for r in parity_rows if r.get("top_agrees") is False),
        "parity": parity_rows,
    }
    (out_root / "parity-report.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )

    atlas: dict[str, Any] | None = None
    if run_probes:
        probe_dir = out_root / "probes"
        probe_dir.mkdir(parents=True, exist_ok=True)
        (probe_dir / "counterfactuals.json").write_text(
            json.dumps(probe_rows, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        atlas, atlas_md = build_counterfactual_atlas(
            parity_rows,
            probe_rows,
            experiment_id=experiment_id,
            role=scorer.role,
            checkpoint=scorer.checkpoint_path.name,
        )
        (probe_dir / "atlas.json").write_text(
            json.dumps(atlas, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        (probe_dir / "atlas.md").write_text(atlas_md, encoding="utf-8")
        md_lines = [
            f"# Live v0.115.0 Counterfactual Attribution ({experiment_id})",
            "",
            f"- Role: `{scorer.role}` | Checkpoint: `{scorer.checkpoint_path.name}`",
            f"- Cases probed: `{len(probe_rows)}`",
            "",
        ]
        for row in probe_rows:
            md_lines.append(
                f"## {row['case_id']} (Act {row['act']} Floor {row['floor']} · {row['scene']})"
            )
            if row["status"] != "pass":
                md_lines.append(f"- Skipped: `{row.get('reason')}`\n")
                continue
            md_lines.append(
                f"- Base: `{row['base_top_label']}` vs `{row['base_second_label']}` "
                f"(m={row['base_margin']}, bucket=`{row['base_margin_bucket']}`, "
                f"pwin={row['base_pwin']:.4f}) | Repeat err: `{row['repeat_max_abs_error']}` | "
                f"Variants: `{row['variant_count']}`"
            )
            for v in row["variants"][:8]:
                flip_tag = f" **[FLIP → `{v['new_top_label']}`]**" if v["top1_flipped"] else ""
                md_lines.append(
                    f"  - `{v['factor']}` {v['caption']}: Δgap={v['delta_gap_vs_second']} "
                    f"Δtop={v['delta_top_logit']} Δpwin={v['delta_pwin_pp']:+.2f}pp{flip_tag}"
                )
            md_lines.append("")
        (probe_dir / "counterfactuals.md").write_text("\n".join(md_lines), encoding="utf-8")

    return {
        "summary": summary,
        "manifest": manifest,
        "verified": verified,
        "probes": probe_rows,
        "atlas": atlas,
    }
