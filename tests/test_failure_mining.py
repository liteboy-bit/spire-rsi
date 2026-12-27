import json

import pytest

from spire_rsi.failure_mining import mine_directory, profile_episode


def _summary(seed: int, floor: int, *, result: str = "LOSS") -> dict:
    return {
        "seed": seed,
        "result_name": result,
        "completed": True,
        "truncated": False,
        "error": None,
        "furthest_floor": floor,
        "final_floor": floor,
        "invalid_replies": 1,
        "repair_requests": 1,
        "fallbacks": 0,
        "usage": {"requests": 5},
    }


def _row(floor: int, label: str, *, attempts: int = 0, **extra) -> dict:
    return {
        "total_floor": floor,
        "act": 1,
        "label": label,
        "invalid_attempts": attempts,
        **extra,
    }


def _write_episode(directory, seed: int, rows: list[dict], *, floor: int) -> None:
    (directory / f"seed-{seed}.json").write_text(
        json.dumps(_summary(seed, floor)), encoding="utf-8"
    )
    (directory / f"seed-{seed}.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )


def test_profile_episode_counts_protocol_and_floor_signals() -> None:
    rows = [
        _row(5, "CHOOSE_OPTION Card", attempts=2),
        _row(5, "PLAY_CARD Defend Ironclad"),
        _row(5, "END_TURN"),
        _row(6, "PLAY_CARD Strike Ironclad", public_observation={"hp": 10}),
        _row(6, "CHOOSE_OPTION Gold"),
    ]
    profile = profile_episode(_summary(1000, 6), rows)
    assert profile.decisions == 5
    assert profile.completed and not profile.truncated and not profile.has_error
    assert profile.furthest_floor == 6
    assert profile.max_act == 1
    assert profile.repaired_decisions == 1
    assert profile.max_invalid_attempts == 2
    assert profile.combat_decisions == 3
    assert profile.noncombat_decisions == 2
    assert profile.end_turn_count == 1
    assert profile.longest_same_floor_decisions == 3
    assert profile.longest_same_floor_value == 5
    assert profile.longest_floor_total_decisions == 3
    assert profile.longest_floor_combat_decisions == 2
    assert profile.longest_floor_action_counts == {
        "CHOOSE_OPTION": 1,
        "END_TURN": 1,
        "PLAY_CARD": 1,
    }
    assert profile.furthest_floor_decisions == 2
    assert profile.action_counts == {
        "CHOOSE_OPTION": 2,
        "END_TURN": 1,
        "PLAY_CARD": 2,
    }
    assert profile.state_evidence_present


def test_mine_directory_aggregates_meta_train_only(tmp_path) -> None:
    _write_episode(
        tmp_path,
        1000,
        [_row(5, "PLAY_CARD Strike Ironclad"), _row(5, "END_TURN")],
        floor=5,
    )
    _write_episode(
        tmp_path,
        1001,
        [_row(8, "CHOOSE_OPTION Gold"), _row(8, "CHOOSE_OPTION Skip")],
        floor=8,
    )
    report = mine_directory(tmp_path)
    aggregate = report["aggregate"]
    assert report["schema_version"] == "spire-failure-mining-v1"
    assert report["split"] == "meta-train"
    assert report["seeds"] == [1000, 1001]
    assert aggregate["n_episodes"] == 2
    assert aggregate["n_losses"] == 2
    assert aggregate["n_wins"] == 0
    assert aggregate["total_decisions"] == 4
    assert aggregate["combat_decisions"] == 2
    assert aggregate["invalid_reply_rate"] == 0.2
    assert aggregate["episodes_with_state_evidence"] == 0
    assert aggregate["furthest_floor_histogram"] == {"5": 1, "8": 1}
    assert aggregate["top_stall_seeds"] == [1000, 1001]


def test_mine_directory_rejects_eval_seed(tmp_path) -> None:
    _write_episode(tmp_path, 2000, [_row(5, "END_TURN")], floor=5)
    with pytest.raises(ValueError, match="outside meta-train"):
        mine_directory(tmp_path)


def test_mine_directory_rejects_non_training_split(tmp_path) -> None:
    _write_episode(tmp_path, 1000, [_row(5, "END_TURN")], floor=5)
    with pytest.raises(ValueError, match="only the meta-train split"):
        mine_directory(tmp_path, split="meta-val")


def test_mine_directory_requires_decision_log(tmp_path) -> None:
    (tmp_path / "seed-1000.json").write_text(
        json.dumps(_summary(1000, 5)), encoding="utf-8"
    )
    with pytest.raises(FileNotFoundError, match="missing decision log"):
        mine_directory(tmp_path)


def test_mine_directory_rejects_bad_decision_json(tmp_path) -> None:
    _write_episode(tmp_path, 1000, [], floor=5)
    (tmp_path / "seed-1000.jsonl").write_text("{not json}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="invalid decision JSON"):
        mine_directory(tmp_path)
