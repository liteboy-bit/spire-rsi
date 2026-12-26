"""In-memory structural and numerical negative controls, no native dependency."""

from copy import deepcopy

import pytest

from spire_rsi.explain.t2_controls import (
    CONTROLS,
    KEYS,
    SKIP,
    TARGET,
    apply_edit,
    check_signatures,
    compare_scores,
    undo_edit,
)


@pytest.mark.parametrize("op", CONTROLS)
def test_declared_edit_roundtrip_single_group(op):
    deck = (("STRIKE", 0), ("STOKE", 0), ("TWIN_STRIKE", 0), ("BASH", 1))
    variant, i = apply_edit(deck, op)
    assert len(variant) == len(deck) - int(op.new is None)
    assert undo_edit(variant, op, i) == deck
    assert (op.old, 0) not in variant
    if op.new is not None:
        assert variant[i] == (op.new, 0)
        with pytest.raises(ValueError, match="wrong_inverse_target"):
            undo_edit(variant, op, 0)


def test_does_not_choose_one_of_ambiguous_instances_or_duplicate_replacement():
    op = CONTROLS[1]
    for deck in ((("STOKE", 1),), (("STOKE", 0), ("STOKE", 0))):
        with pytest.raises(ValueError, match="missing_or_nonunique"):
            apply_edit(deck, op)
    with pytest.raises(ValueError, match="ambiguous_replacement"):
        apply_edit((("STOKE", 0), ("ONE_TWO_PUNCH", 0)), op)


def test_comparisons_keep_both_fixed_reference_cards_after_flip():
    result = compare_scores([2.0, 0.5, -1.0, 1.0], [1.0, -2.0, 2.6, 3.0])
    assert result["before_order"][0] == TARGET and result["after_order"][0] == SKIP
    assert result["fixed_strongest_non_skip_competitor"] == KEYS[1]
    assert result["after_strongest_non_skip_competitor"] == KEYS[2]
    assert result["comparisons"][TARGET]["vs_skip"]["delta"] == -3
    assert result["comparisons"][TARGET]["vs_fixed_competitor"]["delta"] == 1.5
    assert result["comparisons"][TARGET]["delta_logit"] == -1
    assert result["comparisons"][KEYS[1]]["vs_skip"]["after"] == -5
    assert result["flip"] and set(result["comparisons"]) == set(KEYS)


@pytest.mark.parametrize(
    "after,keys",
    [
        ([0, 1, 2], KEYS),
        ([0, 1, float("nan"), 2], KEYS),
        ([0, 1, True, 2], KEYS),
        ([0, 1, 2, 3], (TARGET, "A", "B", "C")),
        ([0, 1, 2, 3], (TARGET, "A", "A", SKIP)),
    ],
)
def test_broken_candidates_never_score(after, keys):
    with pytest.raises(ValueError):
        compare_scores([1, 2, 3, 4], after, keys=keys)


def signature():
    return {
        "deck": {("BASE", 0): (6, 1, 10), ("STOKE", 0): (6, 1, 22), ("OTHER", 0): (6, 1, 30)},
        "actions": [("pick", "offer-one"), ("skip", 0)],
        "globals": (1, 10),
        "header": (32,),
        "seat": (80, 21),
        "fixed_tables": ("owned",),
    }


def test_resolved_sources_not_raw_rows_and_no_collateral_effect():
    sig = signature()
    new = deepcopy(sig)
    new["deck"] = {
        ("BASE", 0): (6, 1, 10),
        ("ONE_TWO_PUNCH", 0): (6, 1, 32),
        ("OTHER", 0): (6, 1, 30),
    }
    assert check_signatures(sig, new, CONTROLS[1]) is None
    new["actions"][0] = ("pick", "offer-two")
    with pytest.raises(ValueError, match="unexpected_change:actions"):
        check_signatures(sig, new, CONTROLS[1])


def test_preserve_retained_tokens_physical_order_and_values():
    sig = signature()
    new = deepcopy(sig)
    new["deck"] = {("OTHER", 0): (6, 1, 30), ("BASE", 0): (6, 1, 10)}
    with pytest.raises(ValueError, match="collateral_deck_change"):
        check_signatures(sig, new, CONTROLS[0])
    new["deck"] = {("BASE", 0): (6, 1, 10), ("OTHER", 0): (6, 1, 40)}
    with pytest.raises(ValueError, match="collateral_deck_change"):
        check_signatures(sig, new, CONTROLS[0])
