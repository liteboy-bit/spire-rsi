"""Unit tests for public-frame rendering helpers and reply parsing."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from spire_rsi.llm.spire_obs import (
    PublicFrameRenderer,
    parse_action_response,
    validate_observation_mode,
)


def test_parse_action_response_accepts_bracketed_and_plain_forms() -> None:
    assert parse_action_response("ACTION 0", 3) == 0
    assert parse_action_response("action: [2]", 3) == 2
    assert parse_action_response("thinking...\nACTION=1\n", 3) == 1


def test_parse_action_response_rejects_missing_or_out_of_range() -> None:
    assert parse_action_response("", 3) is None
    assert parse_action_response("ACTION 3", 3) is None
    assert parse_action_response("choose the best card", 3) is None


def test_if_upgraded_template_removes_pipe_separator() -> None:
    renderer = PublicFrameRenderer.__new__(PublicFrameRenderer)
    text = "{IfUpgraded:show:| at random}"
    assert renderer._render_text(text, {"vars": {}}, 0).strip() == "at random"
    assert renderer._render_text(text, {"vars": {}}, 1).strip() == "show:"


def test_render_text_interpolates_vars_and_strips_markup() -> None:
    renderer = PublicFrameRenderer.__new__(PublicFrameRenderer)
    meta = {"vars": {"Damage": {"base": 6}}}
    text = "Deal {Damage:diff()} [gold]damage[/gold]."
    assert renderer._render_text(text, meta, 0) == "Deal 6 damage."


def test_public_card_zones_render_stable_multisets_without_positions() -> None:
    renderer = PublicFrameRenderer.__new__(PublicFrameRenderer)
    C = SimpleNamespace(ZONE=0, POS=2, COUNT=3, CARD_ID=4, UPGRADE_LEVEL=5)
    Z = SimpleNamespace(HAND=1, DRAW=2, DISCARD=3, EXHAUST=4, PLAY=5, DECK=6, OFFER=8)
    renderer.S = SimpleNamespace(CardCol=C, Zone=Z)
    renderer.card_label = lambda row, **_: (
        f"card{row[C.CARD_ID]}{'+' * row[C.UPGRADE_LEVEL]}"
    )
    rows = [
        [Z.DECK, 0, 9, 1, 7, 0],
        [Z.DECK, 0, 2, 1, 5, 0],
        [Z.DECK, 0, 0, 1, 5, 0],
        [Z.DECK, 0, 4, 1, 5, 1],
        [Z.DRAW, 0, 7, 3, 8, 0],
        [Z.DISCARD, 0, 1, 1, 9, 0],
        [Z.HAND, 0, 0, 1, 99, 0],
        [Z.OFFER, 0, 0, 1, 98, 0],
        [Z.EXHAUST, 0, 0, 1, 10, 0],
    ]

    lines = renderer._full_public_card_zone_lines(rows)

    assert lines == [
        "DECK (4 cards; unordered): 2x card5 | 1x card5+ | 1x card7",
        "DRAW PILE (3 cards; unordered): 3x card8",
        "DISCARD PILE (1 card; unordered): 1x card9",
        "EXHAUST PILE (1 card; unordered): 1x card10",
    ]
    assert "pos" not in "\n".join(lines)
    assert "card99" not in "\n".join(lines)
    assert "card98" not in "\n".join(lines)
    assert renderer._full_public_card_zone_lines(list(reversed(rows))) == lines


def test_public_card_zones_reconstruct_master_deck_in_combat() -> None:
    renderer = PublicFrameRenderer.__new__(PublicFrameRenderer)
    C = SimpleNamespace(ZONE=0, POS=2, COUNT=3, CARD_ID=4, UPGRADE_LEVEL=5)
    Z = SimpleNamespace(HAND=1, DRAW=2, DISCARD=3, EXHAUST=4, PLAY=5, DECK=6, OFFER=8)
    renderer.S = SimpleNamespace(CardCol=C, Zone=Z)
    renderer.card_label = lambda row, **_: (
        f"card{row[C.CARD_ID]}{'+' * row[C.UPGRADE_LEVEL]}"
    )
    rows = [
        [Z.HAND, 0, 0, 1, 1, 0],
        [Z.DRAW, 0, 1, 2, 2, 0],
        [Z.DISCARD, 0, 0, 1, 1, 1],
        [Z.EXHAUST, 0, 0, 1, 3, 0],
        [Z.PLAY, 0, 0, 1, 2, 0],
        [Z.OFFER, 0, 0, 1, 99, 0],
    ]

    lines = renderer._full_public_card_zone_lines(rows)

    assert lines == [
        "DECK (6 cards; unordered): 1x card1 | 1x card1+ | 3x card2 | 1x card3",
        "DRAW PILE (2 cards; unordered): 2x card2",
        "DISCARD PILE (1 card; unordered): 1x card1+",
        "EXHAUST PILE (1 card; unordered): 1x card3",
    ]
    assert "card99" not in "\n".join(lines)
    assert "pos" not in "\n".join(lines)


def test_observation_mode_only_accepts_known_values() -> None:
    assert validate_observation_mode("default") == "default"
    assert validate_observation_mode("full_public_cards") == "full_public_cards"
    with pytest.raises(ValueError):
        validate_observation_mode("unknown")
