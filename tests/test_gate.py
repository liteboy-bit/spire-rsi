import pytest

from spire_rsi.gate import GateError, GateRun, evaluate_gate

SEEDS = tuple(range(2000, 2030))


def make_run(run_id: str, floors: dict[int, int], **overrides) -> GateRun:
    values = {
        "wins": 0,
        "invalid_replies": 9,
        "fallbacks": 3,
        "total_tokens": 6_000_000,
        "total_wall_seconds": 30_000.0,
    }
    values.update(overrides)
    return GateRun(
        run_id=run_id,
        floors=tuple(sorted(floors.items())),
        completed=len(floors),
        decisions=3_000,
        requests=3_100,
        **values,
    )


def baseline_floors() -> dict[int, int]:
    return {seed: 10 + index % 7 for index, seed in enumerate(SEEDS)}


def shifted(floors: dict[int, int], delta: int) -> dict[int, int]:
    return {seed: floor + delta for seed, floor in floors.items()}


def test_clear_floor_improvement_is_eligible_and_selected() -> None:
    base = make_run("incumbent", baseline_floors())
    candidate = make_run("candidate", shifted(base.floor_map, 2))

    result = evaluate_gate(base, [candidate])

    assert result["selected_candidate"] == "candidate"
    assert result["n_candidates_complete"] == 1
    row = result["candidates"][0]
    assert row["decision"] == "eligible"
    assert row["eligible"] is True
    assert row["reasons"] == []
    assert row["primary"]["mean_difference"] == 2.0
    assert row["primary"]["paired_ci95"] == [2.0, 2.0]
    assert row["primary"]["holm_adjusted_p"] <= 0.05
    assert all(check["passed"] for check in row["guardrails"])


def test_no_improvement_does_not_promote() -> None:
    base = make_run("incumbent", baseline_floors())
    candidate = make_run("candidate", baseline_floors())

    result = evaluate_gate(base, [candidate])

    row = result["candidates"][0]
    assert result["selected_candidate"] is None
    assert row["decision"] == "not_eligible"
    assert row["primary"]["mean_difference"] == 0.0
    assert "primary_difference_not_positive" in row["reasons"]


def test_cost_guardrail_rejects_otherwise_statistically_positive_candidate() -> None:
    base = make_run("incumbent", baseline_floors())
    candidate = make_run(
        "expensive",
        shifted(base.floor_map, 2),
        total_tokens=7_800_000,
    )

    result = evaluate_gate(base, [candidate])

    row = result["candidates"][0]
    assert row["primary"]["holm_adjusted_p"] <= 0.05
    assert row["decision"] == "not_eligible"
    token_check = next(check for check in row["guardrails"] if check["name"] == "tokens_per_game")
    assert token_check["relative_change"] == pytest.approx(0.3)
    assert token_check["passed"] is False
    assert "guardrail_failed:tokens_per_game" in row["reasons"]
    assert result["selected_candidate"] is None


def test_win_rate_guardrail_rejects_fewer_wins() -> None:
    base = make_run("incumbent", baseline_floors(), wins=1)
    candidate = make_run("candidate", shifted(base.floor_map, 2), wins=0)

    result = evaluate_gate(base, [candidate])

    row = result["candidates"][0]
    win_check = next(check for check in row["guardrails"] if check["name"] == "win_rate")
    assert win_check["delta"] == pytest.approx(-1 / 30)
    assert win_check["passed"] is False
    assert row["eligible"] is False


def test_invalid_rate_guardrail_rejects_an_increase_above_margin() -> None:
    base = make_run("incumbent", baseline_floors())
    candidate = make_run(
        "noisy",
        shifted(base.floor_map, 2),
        invalid_replies=100,
    )

    result = evaluate_gate(base, [candidate])

    row = result["candidates"][0]
    check = next(
        item for item in row["guardrails"] if item["name"] == "invalid_reply_rate"
    )
    assert check["delta"] == pytest.approx(91 / 3100)
    assert check["passed"] is False
    assert "guardrail_failed:invalid_reply_rate" in row["reasons"]
    assert row["eligible"] is False
    assert result["selected_candidate"] is None


def test_fallback_rate_guardrail_rejects_an_increase_above_margin() -> None:
    base = make_run("incumbent", baseline_floors())
    candidate = make_run(
        "fallback-heavy",
        shifted(base.floor_map, 2),
        fallbacks=50,
    )

    result = evaluate_gate(base, [candidate])

    row = result["candidates"][0]
    check = next(
        item for item in row["guardrails"] if item["name"] == "fallback_rate"
    )
    assert check["delta"] == pytest.approx(47 / 3000)
    assert check["passed"] is False
    assert "guardrail_failed:fallback_rate" in row["reasons"]
    assert row["eligible"] is False
    assert result["selected_candidate"] is None


def test_holm_correction_can_reject_a_borderline_candidate() -> None:
    base = make_run("incumbent", {seed: 10 for seed in SEEDS})
    borderline = {
        seed: 10 + (1 if index < 21 else -1) for index, seed in enumerate(SEEDS)
    }
    candidate_a = make_run("a-borderline", borderline)
    candidate_b = make_run("b-null", {seed: 10 for seed in SEEDS})

    result = evaluate_gate(base, [candidate_a, candidate_b])

    row_a = result["candidates"][0]
    assert row_a["primary"]["raw_p"] <= 0.05
    assert row_a["primary"]["holm_adjusted_p"] > 0.05
    assert row_a["decision"] == "not_eligible"
    assert "holm_adjusted_p_above_alpha" in row_a["reasons"]
    assert result["selected_candidate"] is None


def test_eligible_tie_selects_lexicographically_smallest_id() -> None:
    base = make_run("incumbent", baseline_floors())
    floors = shifted(base.floor_map, 2)
    first = make_run("z-candidate", floors)
    second = make_run("a-candidate", floors)

    result = evaluate_gate(base, [first, second])

    assert result["selected_candidate"] == "a-candidate"


def test_missing_seed_is_marked_incomplete_without_a_statistical_test() -> None:
    base = make_run("incumbent", baseline_floors())
    floors = shifted(base.floor_map, 2)
    floors.pop(2029)
    candidate = make_run("incomplete", floors)

    result = evaluate_gate(base, [candidate])

    row = result["candidates"][0]
    assert row["decision"] == "incomplete"
    assert row["reasons"] == ["missing_seeds"]
    assert "primary" not in row
    assert result["selected_candidate"] is None
    assert result["n_candidates_complete"] == 0


def test_extra_non_meta_val_seed_is_rejected_as_incomplete() -> None:
    base = make_run("incumbent", baseline_floors())
    floors = shifted(base.floor_map, 2)
    floors.pop(2029)
    floors[2030] = 99

    result = evaluate_gate(base, [make_run("wrong-split", floors)])

    row = result["candidates"][0]
    assert row["decision"] == "incomplete"
    assert row["reasons"] == ["missing_seeds", "extra_seeds"]


def test_baseline_must_match_the_registered_meta_val_split() -> None:
    floors = baseline_floors()
    floors.pop(2029)
    base = make_run("incumbent", floors)

    with pytest.raises(GateError, match="baseline floors"):
        evaluate_gate(base, [])


def test_gate_result_and_selected_candidate_are_deterministic() -> None:
    base = make_run("incumbent", baseline_floors())
    candidates = [
        make_run("strong", shifted(base.floor_map, 2)),
        make_run("borderline", baseline_floors()),
    ]

    first = evaluate_gate(base, candidates)
    second = evaluate_gate(base, candidates)

    assert first == second
    assert first["selected_candidate"] == "strong"


def test_run_from_complete_aggregate_and_error_rejection() -> None:
    aggregate = {
        "schema_version": "spire-eval-aggregate-v1",
        "n_attempted": 30,
        "n_completed": 30,
        "n_errors": 0,
        "wins": 0,
        "decisions": 3_000,
        "requests": 3_100,
        "invalid_replies": 9,
        "fallbacks": 3,
        "total_tokens": 6_000_000,
        "furthest_floor_by_seed": {
            str(seed): floor for seed, floor in baseline_floors().items()
        },
        "total_episode_wall_seconds": 30_000.0,
    }

    run = GateRun.from_aggregate("from-aggregate", aggregate)

    assert run.completed == 30
    assert run.floor_map == baseline_floors()
    assert run.run_id == "from-aggregate"

    aggregate["n_errors"] = 1
    with pytest.raises(GateError, match="error-free"):
        GateRun.from_aggregate("bad", aggregate)
