from dataclasses import replace

import pytest

from spire_rsi.splits import SealedSplitError, load_data_splits


def test_split_manifest_ranges_and_metadata() -> None:
    splits = load_data_splits()
    assert splits.split_id == "M1-01-v1"
    assert splits.characters == ("IRONCLAD",)
    assert splits.ascension == 10
    assert splits.seeds("meta-train")[0] == 1000
    assert splits.seeds("meta-train")[-1] == 1099
    assert len(splits.seeds("meta_val")) == 30
    assert splits.seeds("meta_val")[0] == 2000
    assert splits.seeds("meta_val")[-1] == 2029
    assert len(splits.train_val_seeds()) == 130
    assert 11 in splits.diagnostic_seeds
    assert all(seed not in splits.train_val_seeds() for seed in splits.diagnostic_seeds)


def test_sealed_test_split_requires_final_access() -> None:
    splits = load_data_splits()
    with pytest.raises(SealedSplitError):
        splits.seeds("test")
    with pytest.raises(SealedSplitError):
        splits.seeds("test", access="rsi")
    final_seeds = splits.seeds("test", access="final")
    assert len(final_seeds) == 30
    assert final_seeds[0] == 3000
    assert final_seeds[-1] == 3029


def test_validate_rejects_overlapping_splits() -> None:
    splits = load_data_splits()
    bad = replace(
        splits,
        specs={
            **splits.specs,
            "meta_val": replace(splits.specs["meta_val"], start=1099, end=1105),
        },
    )
    with pytest.raises(ValueError, match="appears in both"):
        bad.validate()


def test_unknown_split_is_rejected() -> None:
    splits = load_data_splits()
    with pytest.raises(ValueError, match="unknown split"):
        splits.seeds("does-not-exist")
