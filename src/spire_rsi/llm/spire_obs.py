"""Render public SpireHost frames as compact text and legal-action labels.

This module deliberately uses only the public observation protocol. It does not
load SpireNet weights, probabilities, value estimates, or action preferences.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterable
from typing import Any

from ..baselines.spirenet import SpireNetRuntimePaths

_MARKUP_RE = re.compile(
    r"\[/?(?:gold|blue|green|red|orange|purple|white|gray|grey)(?:=[^\]]*)?\]",
    re.I,
)
_BRACE_RE = re.compile(r"\{([^{}]+)\}")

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

OBSERVATION_MODES = frozenset({"default", "full_public_cards"})


def validate_observation_mode(mode: str) -> str:
    value = str(mode)
    if value not in OBSERVATION_MODES:
        raise ValueError(
            f"observation_mode must be one of {sorted(OBSERVATION_MODES)}, got {value!r}"
        )
    return value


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


def _pretty(name: str) -> str:
    name = (name or "").strip()
    if not name or name.startswith("<"):
        return "unknown"
    words = name.replace("_", " ").lower().split()
    return " ".join(word.capitalize() for word in words)


class PublicFrameRenderer:
    """A deterministic, model-agnostic view of the protocol's public frame."""

    def __init__(
        self, paths: SpireNetRuntimePaths, *, observation_mode: str = "default"
    ) -> None:
        self.paths = paths
        self.observation_mode = validate_observation_mode(observation_mode)
        if str(paths.server_dir) not in sys.path:
            sys.path.insert(0, str(paths.server_dir))
        from spire import schema as S  # type: ignore
        from spire.vocab import Catalog, Vocab  # type: ignore

        self.S = S
        self.vocab = Vocab.load(paths.host_dist / "vocab" / "vocab.json")
        self.catalog = Catalog.load(
            paths.host_dist / "vocab" / "catalog.json", self.vocab
        )
        self._card_ratings: dict[str, int] | None = None

    # ------------------------------------------------------------------ names
    def name(self, category: str, idx: int) -> str:
        try:
            return _pretty(self.vocab.name(category, int(idx)))
        except Exception:  # noqa: BLE001 - unknown ids must never break a live episode
            return f"{category}:{int(idx)}"

    def _card_meta(self, card_id: int, upgrade: int) -> dict[str, Any] | None:
        entries = self.catalog.entries.get("card", {}).get(int(card_id))
        if not isinstance(entries, list) or not entries:
            return None
        return entries[min(max(int(upgrade), 0), len(entries) - 1)]

    def card_removal_rating(self, card_id: int) -> int | None:
        """Offline card-quality prior from SpireNet's removal-rating table.

        The table is static card knowledge (how painful a card is to lose);
        nothing here reads a checkpoint, logits, probabilities, or value head.
        """
        if self._card_ratings is None:
            ratings: dict[str, int] = {}
            for directory in (self.paths.vocab_dir, self.paths.host_dist / "vocab"):
                path = directory / "removal-ratings.json"
                if path.exists():
                    try:
                        raw = json.loads(path.read_text(encoding="utf-8"))
                        ratings = {
                            str(name).upper(): int(value)
                            for name, value in (raw.get("ratings") or {}).items()
                        }
                    except (OSError, ValueError, TypeError):
                        ratings = {}
                    break
            self._card_ratings = ratings
        if not self._card_ratings:
            return None
        try:
            name = str(self.vocab.name("card", int(card_id))).upper()
        except Exception:  # noqa: BLE001 - unknown ids stay neutral
            return None
        value = self._card_ratings.get(name)
        return int(value) if value is not None else None

    def _render_text(self, text: str, meta: dict[str, Any] | None, upgrade: int) -> str:
        if not text:
            return ""
        meta = meta or {}
        variables = meta.get("vars") or {}
        upgraded = int(upgrade) > 0

        def replace_brace(match: re.Match[str]) -> str:
            body = match.group(1).strip()
            parts = body.split(":")
            key = parts[0].strip()
            if key.startswith("IfUpgraded"):
                rest = ":".join(parts[1:])
                branches = rest.split("|", 1)
                if upgraded:
                    return branches[0]
                return branches[1] if len(branches) > 1 else ""
            if key.startswith("If") and len(parts) >= 3:
                # Unknown conditional; the first branch is the unupgraded default.
                return parts[1] if upgraded else parts[2]
            var = variables.get(key)
            if isinstance(var, dict):
                value = var.get("base")
                if value is not None:
                    return str(value)
            return key.replace("_", " ")

        rendered = _BRACE_RE.sub(replace_brace, text)
        rendered = _MARKUP_RE.sub("", rendered)
        rendered = re.sub(r"\[[^\]]+\]", "", rendered)
        rendered = re.sub(r"\s+", " ", rendered).strip()
        return rendered

    def card_label(
        self,
        card_row: Iterable[int],
        *,
        text_limit: int = 0,
        include_upgrade_text: bool = True,
    ) -> str:
        row = list(card_row)
        C = self.S.CardCol
        card_id = int(row[C.CARD_ID])
        upgrade = int(row[C.UPGRADE_LEVEL])
        name = self.name("card", card_id)
        if upgrade > 0:
            name += "+" * min(upgrade, 3)
        cost = int(row[C.ENERGY_COST])
        star_cost = int(row[C.STAR_COST])
        meta = self._card_meta(card_id, upgrade)
        if meta:
            card_type = str(meta.get("type") or "")
            cost_value = meta.get("energy_cost", cost)
        else:
            card_type = ""
            cost_value = cost
        parts = [name]
        if include_upgrade_text:
            parts.append(f"[{card_type}]" if card_type else "[card]")
        if int(row[C.COST_FLAGS]) & 1:
            cost_text = "X"
        else:
            cost_text = str(cost_value if cost_value is not None else cost)
        parts.append(f"cost {cost_text}")
        if star_cost >= 0:
            parts.append(f"stars {star_cost}")
        if text_limit and meta:
            body = self._render_text(str(meta.get("text") or ""), meta, upgrade)
            if body:
                if len(body) > text_limit:
                    body = body[: max(0, text_limit - 3)].rstrip() + "..."
                parts.append(body)
        return " ".join(parts)

    def _creature_name(self, row: int, creature_rows: list[list[int]]) -> str:
        S = self.S
        c = creature_rows[int(row)]
        kind = int(c[S.CreatureCol.KIND])
        if kind == int(S.CreatureKind.PLAYER):
            return "player"
        return self.name("monster", int(c[S.CreatureCol.MODEL_ID]))

    def _creature_brief(self, row: int, creature_rows: list[list[int]]) -> str:
        S = self.S
        c = creature_rows[int(row)]
        return (
            f"creature#{int(row)} {self._creature_name(int(row), creature_rows)} "
            f"HP {int(c[S.CreatureCol.HP])}/{int(c[S.CreatureCol.MAX_HP])}"
            + (f" block {int(c[S.CreatureCol.BLOCK])}" if int(c[S.CreatureCol.BLOCK]) else "")
        )

    def option_description(self, option_row: int, frame_data: dict[str, Any]) -> str:
        S = self.S
        C = S.OptionCol
        options = frame_data["options"]
        if not 0 <= int(option_row) < len(options):
            return f"option#{option_row}"
        row = options[int(option_row)]
        kind = int(row[C.KIND])
        key = int(row[C.KEY_ID])
        price = int(row[C.PRICE])
        amount = int(row[C.AMOUNT])
        ref_table = int(row[C.REF_TABLE])
        ref_row = int(row[C.REF_ROW])
        pieces: list[str] = []

        key_vocab = S.OPTION_KEY_VOCAB.get(kind)
        if key_vocab:
            pieces.append(self.name(key_vocab, key))

        cards = frame_data["cards"]
        if ref_table == int(S.Table.CARDS) and 0 <= ref_row < len(cards):
            pieces.append(self.card_label(cards[ref_row], text_limit=80))
        elif ref_table == int(S.Table.RELICS) and 0 <= ref_row < len(frame_data["relics"]):
            relic = frame_data["relics"][ref_row]
            pieces.append(self.name("relic", int(relic[S.RelicCol.RELIC_ID])))
        elif ref_table == int(S.Table.POTIONS) and 0 <= ref_row < len(frame_data["potions"]):
            potion = frame_data["potions"][ref_row]
            pieces.append(self.name("potion", int(potion[S.PotionCol.POTION_ID])))
        elif ref_table == int(S.Table.OPTIONS):
            pieces.append(f"option#{ref_row}")

        # Event options and some bundles carry their payload in the REFS table.
        for ref in frame_data["refs"]:
            if int(ref[S.RefCol.OWNER_TABLE]) != int(S.Table.OPTIONS):
                continue
            if int(ref[S.RefCol.OWNER_ROW]) != int(option_row):
                continue
            category = S.REF_CATEGORY_VOCAB.get(int(ref[S.RefCol.CATEGORY]))
            vocab_id = int(ref[S.RefCol.VOCAB_ID])
            if category and int(ref[S.RefCol.VOCAB_ID]) > 1:
                pieces.append(self.name(category, vocab_id))

        if price >= 0:
            pieces.append(f"price {price}")
        if amount > 0:
            pieces.append(f"amount {amount}")
        if not pieces:
            pieces.append(f"kind {kind} key {key}")
        # Remove consecutive duplicates produced by direct and ref resolution.
        out: list[str] = []
        for piece in pieces:
            if piece and piece not in out:
                out.append(piece)
        return "; ".join(out)

    # ------------------------------------------------------------------ actions
    def action_label(self, action_row: Iterable[int], frame_data: dict[str, Any]) -> str:
        S = self.S
        A = S.ActionCol
        row = list(action_row)
        verb = int(row[A.VERB])
        source_row = int(row[A.SRC_ROW])
        target_row = int(row[A.TGT_ROW])
        name = VERB_NAMES.get(verb, f"VERB_{verb}")
        try:
            if verb == 3:  # PLAY_CARD
                card = frame_data["cards"][source_row]
                label = f"PLAY_CARD {self.card_label(card, text_limit=90)}"
                if 0 <= target_row < len(frame_data["creatures"]):
                    label += f" -> {self._creature_brief(target_row, frame_data['creatures'])}"
                return label
            if verb == 4:  # USE_POTION
                potion = frame_data["potions"][source_row]
                label = f"USE_POTION {self.name('potion', int(potion[S.PotionCol.POTION_ID]))}"
                if 0 <= target_row < len(frame_data["creatures"]):
                    label += f" -> {self._creature_brief(target_row, frame_data['creatures'])}"
                return label
            if verb == 5:  # DISCARD_POTION
                potion = frame_data["potions"][source_row]
                return f"DISCARD_POTION {self.name('potion', int(potion[S.PotionCol.POTION_ID]))}"
            if verb == 6:  # TRAVEL
                node = frame_data["map_nodes"][source_row]
                row_no = int(node[S.MapNodeCol.ROW])
                col_no = int(node[S.MapNodeCol.COL])
                point = self.name("enum:MapPointType", int(node[S.MapNodeCol.POINT_TYPE]))
                return f"TRAVEL to row {row_no} column {col_no} ({point})"
            if verb == 7:  # SELECT_CARD
                card = frame_data["cards"][source_row]
                return f"SELECT_CARD {self.card_label(card, text_limit=90)}"
            if verb == 11:  # CHOOSE_OPTION
                return f"CHOOSE_OPTION {self.option_description(source_row, frame_data)}"
            if verb == 12:  # PICK_OFFER_CARD
                card = frame_data["cards"][source_row]
                return f"PICK_OFFER_CARD {self.card_label(card, text_limit=100)}"
            if verb == 15:  # CRYSTAL_CLICK
                cell = frame_data["cells"][source_row]
                return (
                    f"CRYSTAL_CLICK cell#{source_row} "
                    f"x={int(cell[S.CellCol.X])} y={int(cell[S.CellCol.Y])} "
                    f"type={int(cell[S.CellCol.ITEM_TYPE])}"
                )
        except (IndexError, KeyError, ValueError, TypeError):
            return f"{name} (details unavailable)"
        return name

    def _full_public_card_zone_lines(
        self, cards: Iterable[Iterable[int]]
    ) -> list[str]:
        """Render public card-zone multisets without positions or draw order."""

        S = self.S
        C = S.CardCol
        tracked_zones = (
            S.Zone.DECK,
            S.Zone.DRAW,
            S.Zone.DISCARD,
            S.Zone.EXHAUST,
            S.Zone.HAND,
            S.Zone.PLAY,
        )
        rows_by_zone: dict[int, list[list[int]]] = {
            int(zone): [] for zone in tracked_zones
        }
        for card_row in cards:
            row = list(card_row)
            zone = int(row[C.ZONE])
            if zone in rows_by_zone:
                rows_by_zone[zone].append(row)

        # Outside combat the master deck is in Zone.DECK. During combat the
        # host splits its physical cards across the piles, hand, and play; the
        # exact public union is the current deck, never a draw-order guess.
        deck_zone_ids = [int(S.Zone.DECK)]
        if not rows_by_zone[int(S.Zone.DECK)]:
            deck_zone_ids = [
                int(S.Zone.HAND),
                int(S.Zone.DRAW),
                int(S.Zone.DISCARD),
                int(S.Zone.EXHAUST),
                int(S.Zone.PLAY),
            ]

        def aggregate(zone_ids: Iterable[int]) -> dict[tuple[int, int], list[Any]]:
            groups: dict[tuple[int, int], list[Any]] = {}
            for zone in zone_ids:
                for row in rows_by_zone[int(zone)]:
                    key = (int(row[C.CARD_ID]), int(row[C.UPGRADE_LEVEL]))
                    aggregated = groups.get(key)
                    if aggregated is None:
                        groups[key] = [max(1, int(row[C.COUNT])), row]
                    else:
                        aggregated[0] += max(1, int(row[C.COUNT]))
            return groups

        def format_line(label: str, groups: dict[tuple[int, int], list[Any]]) -> str:
            total = sum(int(item[0]) for item in groups.values())
            entries = [
                f"{int(groups[key][0])}x "
                f"{self.card_label(groups[key][1], include_upgrade_text=False)}"
                for key in sorted(groups)
            ]
            noun = "card" if total == 1 else "cards"
            return (
                f"{label} ({total} {noun}; unordered): "
                f"{' | '.join(entries) or '(none)'}"
            )

        return [
            format_line("DECK", aggregate(deck_zone_ids)),
            format_line("DRAW PILE", aggregate([S.Zone.DRAW])),
            format_line("DISCARD PILE", aggregate([S.Zone.DISCARD])),
            format_line("EXHAUST PILE", aggregate([S.Zone.EXHAUST])),
        ]

    # ------------------------------------------------------------------ frame
    def render(self, frame: Any, *, max_actions: int = 80) -> tuple[str, list[str]]:
        S = self.S
        G = S.G
        g = [int(x) for x in frame.gvals]
        tables = [frame.tables[i].tolist() for i in range(16)]
        data = {
            "g": g,
            "cards": tables[int(S.Table.CARDS)],
            "relics": tables[int(S.Table.RELICS)],
            "potions": tables[int(S.Table.POTIONS)],
            "creatures": tables[int(S.Table.CREATURES)],
            "powers": tables[int(S.Table.POWERS)],
            "intents": tables[int(S.Table.INTENTS)],
            "map_nodes": tables[int(S.Table.MAP_NODES)],
            "options": tables[int(S.Table.OPTIONS)],
            "refs": tables[int(S.Table.REFS)],
            "cells": tables[int(S.Table.CELLS)],
        }
        kind = int(g[G.KIND])
        kind_name = KIND_NAMES.get(kind, str(kind))
        lines: list[str] = []
        lines.append(
            f"DECISION {kind_name} (kind_sub={int(g[G.KIND_SUB])}) step={int(frame.step_id)}"
        )
        lines.append(
            f"RUN act={int(g[G.ACT_INDEX]) + 1} act_id={self.name('act', int(g[G.ACT_ID]))} "
            f"floor={int(g[G.ACT_FLOOR])}/{int(g[G.TOTAL_FLOOR])} "
            f"room={self.name('enum:RoomType', int(g[G.ROOM_TYPE]))} "
            f"ascension={int(g[G.ASCENSION])}"
        )
        if kind == int(S.Kind.COMBAT):
            lines.append(
                f"COMBAT round={int(g[G.COMBAT_ROUND])} "
                f"side={self.name('enum:CombatSide', int(g[G.COMBAT_SIDE]))} "
                f"phase={self.name('enum:PlayerTurnPhase', int(g[G.PLAYER_PHASE]))}"
            )

        seats = tables[int(S.Table.SEATS)]
        player_seat = next((row for row in seats if int(row[S.SeatCol.SEAT]) == 0), None)
        _player_creature_row = int(player_seat[S.SeatCol.CREATURE_ROW]) if player_seat else 0
        if player_seat:
            p = player_seat
            energy = int(p[S.SeatCol.ENERGY])
            energy_text = f" energy={energy}/{int(p[S.SeatCol.MAX_ENERGY])}" if energy >= 0 else ""
            lines.append(
                f"PLAYER {self.name('character', int(p[S.SeatCol.CHARACTER_ID]))} "
                f"HP {int(p[S.SeatCol.HP])}/{int(p[S.SeatCol.MAX_HP])} "
                f"block={int(p[S.SeatCol.BLOCK])}{energy_text} "
                f"stars={int(p[S.SeatCol.STARS])} gold={int(p[S.SeatCol.GOLD])} "
                f"turn={int(p[S.SeatCol.TURN_NUMBER])} "
                f"draw={int(p[S.SeatCol.DRAW_COUNT])} discard={int(p[S.SeatCol.DISCARD_COUNT])} "
                f"exhaust={int(p[S.SeatCol.EXHAUST_COUNT])} deck={int(p[S.SeatCol.DECK_COUNT])}"
            )
            lines.append(
                f"POTIONS {
                    ', '.join(
                        self.name('potion', int(row[S.PotionCol.POTION_ID]))
                        for row in data['potions']
                        if int(row[S.PotionCol.POTION_ID]) > 1
                    ) or '(none)'
                }"
            )
            relic_text = ", ".join(
                self.name("relic", int(row[S.RelicCol.RELIC_ID]))
                for row in data["relics"]
                if int(row[S.RelicCol.RELIC_ID]) > 1
            )
            lines.append(f"RELICS {relic_text or '(none)'}")

            powers_by_owner: dict[int, list[str]] = {}
            for prow in data["powers"]:
                pid = int(prow[S.PowerCol.POWER_ID])
                if pid <= 1:
                    continue
                amount = int(prow[S.PowerCol.AMOUNT])
                owner = int(prow[S.PowerCol.OWNER_ROW])
                powers_by_owner.setdefault(owner, []).append(
                    f"{self.name('power', pid)} {amount}"
                )
        else:
            powers_by_owner = {}

        if self.observation_mode == "full_public_cards":
            lines.extend(self._full_public_card_zone_lines(data["cards"]))

        # The hand is the zone whose cards are actually being acted on.
        hand = [
            (idx, row)
            for idx, row in enumerate(data["cards"])
            if int(row[S.CardCol.ZONE]) == int(S.Zone.HAND)
        ]
        if hand and kind == int(S.Kind.COMBAT):
            lines.append("HAND")
            for idx, row in hand:
                label = self.card_label(row, text_limit=110)
                flag = int(row[S.CardCol.HAND_FLAGS])
                playable = " playable" if flag & 1 else " not-playable"
                lines.append(f"  card#{idx} {label}{playable}")

        enemies = [
            (idx, row)
            for idx, row in enumerate(data["creatures"])
            if int(row[S.CreatureCol.KIND]) == int(S.CreatureKind.ENEMY)
        ]
        if enemies:
            intents_by_owner: dict[int, list[str]] = {}
            for irow in data["intents"]:
                owner = int(irow[S.IntentCol.OWNER_ROW])
                itype = self.name(
                    "enum:IntentType", int(irow[S.IntentCol.INTENT_TYPE])
                )
                hits = int(irow[S.IntentCol.HITS])
                dmg = int(irow[S.IntentCol.DMG_SEAT0])
                detail = itype
                if dmg > 0:
                    detail += f" dmg {dmg}" + (f" x{hits}" if hits > 1 else "")
                intents_by_owner.setdefault(owner, []).append(detail)
            lines.append("ENEMIES")
            for idx, row in enemies:
                hp = int(row[S.CreatureCol.HP])
                max_hp = int(row[S.CreatureCol.MAX_HP])
                block = int(row[S.CreatureCol.BLOCK])
                powers = powers_by_owner.get(idx, [])
                intents = intents_by_owner.get(idx, [])
                line = (
                    f"  creature#{idx} {self.name('monster', int(row[S.CreatureCol.MODEL_ID]))} "
                    f"HP {hp}/{max_hp}"
                )
                if block:
                    line += f" block {block}"
                if intents:
                    line += f" intent: {', '.join(intents)}"
                if powers:
                    line += f" powers: {', '.join(powers)}"
                lines.append(line)

        if kind == int(S.Kind.MAP):
            lines.append("REACHABLE MAP NODES are shown in ACTIONS.")
        if data["options"] and kind not in (int(S.Kind.MAP),):
            lines.append("OPTIONS")
            for idx in range(len(data["options"])):
                lines.append(f"  option#{idx} {self.option_description(idx, data)}")
        if kind == int(S.Kind.CARD_SELECT):
            lines.append(
                f"SELECTION min={int(g[G.SEL_MIN])} "
                f"max={int(g[G.SEL_MAX])} count={int(g[G.SEL_COUNT])}"
            )
            # Show the cards referenced by legal SELECT_CARD actions; this is the
            # exact choice set even when the deck is large.
            shown_cards: set[int] = set()
            for arow in tables[int(S.Table.ACTIONS)]:
                if int(arow[S.ActionCol.VERB]) == 7:
                    ridx = int(arow[S.ActionCol.SRC_ROW])
                    if ridx not in shown_cards and 0 <= ridx < len(data["cards"]):
                        shown_cards.add(ridx)
            for ridx in sorted(shown_cards)[:40]:
                lines.append(
                    f"  card#{ridx} {self.card_label(data['cards'][ridx], text_limit=100)}"
                )
        if kind == int(S.Kind.CARD_REWARD) or kind == int(S.Kind.BUNDLE):
            lines.append("OFFERED CARDS are named in ACTIONS (PICK_OFFER_CARD).")
        if kind == int(S.Kind.EVENT):
            lines.append(
                f"EVENT {self.name('event', int(g[G.EVENT_ID]))} "
                f"page_key={int(g[G.EVENT_PAGE_KEY])}"
            )
        if kind == int(S.Kind.REST):
            lines.append("REST CHOICES are shown in ACTIONS (CHOOSE_OPTION).")
        if kind == int(S.Kind.SHOP):
            lines.append("SHOP ITEMS are shown in ACTIONS (CHOOSE_OPTION).")
        if kind == int(S.Kind.TREASURE):
            lines.append("TREASURE CHOICES are shown in ACTIONS.")

        action_rows = tables[int(S.Table.ACTIONS)]
        action_labels: list[str] = []
        lines.append("ACTIONS (choose one index):")
        action_labels = [self.action_label(arow, data) for arow in action_rows]
        limit = min(len(action_rows), max_actions)
        for idx, label in enumerate(action_labels[:limit]):
            lines.append(f"  [{idx}] {label}")
        if len(action_rows) > limit:
            lines.append(f"  ... {len(action_rows) - limit} more legal actions omitted")
        return "\n".join(lines), action_labels


def parse_action_response(text: str, action_count: int) -> int | None:
    """Extract exactly one valid 0-based action index from a model reply."""

    matches = re.findall(r"(?i)\bACTION\s*[:=]?\s*\[?(\d+)\]?", text or "")
    if not matches:
        return None
    value = int(matches[-1])
    if 0 <= value < action_count:
        return value
    return None

