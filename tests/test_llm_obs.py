"""Unit tests for public-frame rendering helpers and reply parsing."""

from __future__ import annotations

from spire_rsi.llm.spire_obs import PublicFrameRenderer, parse_action_response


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
