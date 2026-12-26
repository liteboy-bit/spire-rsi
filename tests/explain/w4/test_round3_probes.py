"""Numerical and semantic gates for the actual round-three probes (no model in CI)."""

from copy import deepcopy

import pytest

from spire_rsi.explain.round3_probes import (
    check_offer_change,
    contrast,
    ensure_card_swap,
    factorial,
    keys,
    pairwise,
    set_slot,
)


def test_unshared_offer_not_paired_by_position():
    base = {"card:D": 2, "card:I": 1, "card:A": 3, "SKIP": 0}
    edit = {"card:D": 1, "card:B": 5, "card:A": 2, "SKIP": 3}
    r = contrast(base, edit)
    assert set(r["common_keys"]) == {"card:A", "card:D", "SKIP"}
    assert r["removed_keys"] == ["card:I"] and r["added_keys"] == ["card:B"]
    assert r["gap_changes"]["card:D - SKIP"] == -4
    assert len(r["gap_changes"]) == 3
    assert not any("card:I" in pair or "card:B" in pair for pair in r["gap_changes"])


@pytest.mark.parametrize("values", [[0, 1, 2], [0, True, 2, 3], [0, 1, float("nan"), 3]])
def test_nonfinite_or_incomplete_scores(values):
    with pytest.raises(ValueError):
        pairwise(dict(zip(("shrug", "colossus", "pact", "skip"), values, strict=False)))


def test_factorial_conditional_differences_not_marginal_single_card_claim():
    names = ("shrug", "colossus", "pact", "skip")
    cells = {
        k: dict(zip(names, v, strict=True))
        for k, v in {
            "00": [3, 2, 1, 0],
            "10": [4, 2, 1, 0],
            "01": [3, 3, 1, 0],
            "11": [6, 4, 1, 0],
        }.items()
    }
    result = factorial(cells)
    assert len(result) == 6
    assert result["shrug - colossus"] == {
        "Fury_at_V0": 1,
        "Fury_at_V1": 2,
        "Vuln_at_F0": -1,
        "Vuln_at_F1": 0,
        "interaction": 1,
    }
    with pytest.raises(ValueError, match="incomplete_grid"):
        factorial({k: z for k, z in cells.items() if k != "11"})
    with pytest.raises(ValueError, match="grid_keys_changed"):
        factorial({**cells, "01": {**cells["01"], "unexpected": 0}})


def _sig():
    return {
        "deck": {("basic", 0): (5, 0), ("old", 0): (3, 0)},
        "globals": (6,),
        "header": (4,),
        "seat": (80,),
        "fixed_tables": ("owned",),
        "actions": [("pick", ("a",)), ("pick", ("b",)), ("pick", ("c",)), ("opt", ("s",))],
    }


def test_offer_swap_may_not_change_common_source_or_context():
    a = _sig()
    b = deepcopy(a)
    b["actions"][1] = ("pick", ("new-card",))
    check_offer_change(a, b, ("a", "b", "c"), ("a", "new-card", "c"))
    b["actions"][0] = ("pick", ("changed-other-source",))
    with pytest.raises(ValueError, match="common_offer_source_changed"):
        check_offer_change(a, b, ("a", "b", "c"), ("a", "new-card", "c"))
    b = deepcopy(a)
    b["seat"] = (79,)
    with pytest.raises(ValueError, match="unexpected_offer_context"):
        check_offer_change(a, b, ("a", "b", "c"), ("a", "new-card", "c"))


def test_inverse_is_a_checked_edit_on_variant():
    cards = ("a", "b", "c")
    edited = set_slot(cards, 1, "b", "z")
    assert set_slot(edited, 1, "z", "b") == cards
    with pytest.raises(ValueError, match="wrong_inverse_slot"):
        set_slot(edited, 2, "z", "b")
    with pytest.raises(ValueError, match="invalid_offers"):
        keys(("a", "b", "a"))


def test_grid_edge_may_change_only_declared_deck_card():
    a = _sig()
    b = deepcopy(a)
    b["deck"] = {("basic", 0): (5, 0), ("new", 0): (1, 0)}
    ensure_card_swap(a, b, "old", "new")
    b["deck"][("basic", 0)] = (4, 0)
    with pytest.raises(ValueError, match="unrelated_deck_rows_changed"):
        ensure_card_swap(a, b, "old", "new")
