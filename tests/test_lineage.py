from __future__ import annotations

import json
from pathlib import Path

import pytest

from spire_rsi.gate import GateRun, evaluate_gate
from spire_rsi.harness.lineage import LineageArchive, LineageError
from spire_rsi.interfaces import HarnessArtifact


def fixed_clock() -> str:
    return "2026-12-27T00:00:00+00:00"


def artifact(version: str, parent: str | None = None, text: str | None = None) -> HarnessArtifact:
    return HarnessArtifact(
        version=version,
        parent=parent,
        kind="seed" if parent is None else "candidate",
        content={"prompt": {"text": text or version}},
        note=f"snapshot {version}",
    )


def gate_row(
    candidate_id: str,
    *,
    eligible: bool | None = None,
    mean: float | None = None,
) -> dict:
    if eligible is None or mean is None:
        return {
            "candidate_id": candidate_id,
            "decision": "incomplete",
            "eligible": False,
            "reasons": ["missing_seeds"],
        }
    return {
        "candidate_id": candidate_id,
        "decision": "eligible" if eligible else "not_eligible",
        "eligible": eligible,
        "reasons": [] if eligible else ["primary_ci_lower_not_positive"],
        "primary": {
            "metric": "furthest_floor",
            "mean_difference": mean,
            "paired_ci95": [mean / 2, mean + 1],
            "raw_p": 0.01 if eligible else 0.5,
            "holm_adjusted_p": 0.01 if eligible else 0.5,
        },
    }


def gate_report(baseline_id: str, rows: list[dict]) -> dict:
    eligible = [
        (row["primary"]["mean_difference"], row["candidate_id"])
        for row in rows
        if row["eligible"]
    ]
    selected = None
    if eligible:
        best = max(mean for mean, _ in eligible)
        selected = min(candidate_id for mean, candidate_id in eligible if mean == best)
    complete = sum(row["decision"] != "incomplete" for row in rows)
    return {
        "schema_version": "spire-statistical-gate-v1",
        "baseline_id": baseline_id,
        "n_candidates_submitted": len(rows),
        "n_candidates_complete": complete,
        "candidates": rows,
        "selected_candidate": selected,
    }


def make_run(run_id: str, floors: dict[int, int]) -> GateRun:
    return GateRun(
        run_id=run_id,
        floors=tuple(sorted(floors.items())),
        completed=len(floors),
        wins=0,
        decisions=3_000,
        requests=3_100,
        invalid_replies=9,
        fallbacks=3,
        total_tokens=6_000_000,
        total_wall_seconds=30_000.0,
    )


def promoted_chain(path: Path) -> LineageArchive:
    archive = LineageArchive(path, clock=fixed_clock)
    archive.register_root("root", artifact("v0"), "frozen root")
    archive.register_candidate("c1", artifact("v1", "v0"), "clear change")
    report = gate_report("root", [gate_row("c1", eligible=True, mean=2.0)])
    archive.record_promotion("c1", archive.record_gate(report))
    archive.register_candidate("c2", artifact("v2", "v1"), "follow-up change")
    report = gate_report("c1", [gate_row("c2", eligible=True, mean=1.0)])
    archive.record_promotion("c2", archive.record_gate(report))
    return archive


def test_register_and_reload_preserve_snapshot_and_lineage(tmp_path: Path) -> None:
    path = tmp_path / "lineage.jsonl"
    archive = LineageArchive(path, clock=fixed_clock)
    archive.register_root("root", artifact("v0"), "frozen root")
    candidate = archive.register_candidate("c1", artifact("v1", "v0"), "change the note")

    assert candidate["artifact"]["parent"] == "v0"
    assert candidate["rationale"] == "change the note"
    assert candidate["promoted_sequence"] is None
    assert archive.event_count == 2

    reopened = LineageArchive(path, clock=fixed_clock)
    assert reopened.snapshot() == archive.snapshot()
    assert reopened.incumbent_id == "root"
    assert reopened.ancestors("c1") == [reopened.candidate("root"), candidate]
    assert len(path.read_text(encoding="utf-8").splitlines()) == 2


def test_root_must_be_first_and_candidates_need_registered_parent(tmp_path: Path) -> None:
    archive = LineageArchive(tmp_path / "lineage.jsonl", clock=fixed_clock)
    with pytest.raises(LineageError, match="root must be registered"):
        archive.register_candidate("c1", artifact("v1", "v0"), "too early")

    archive.register_root("root", artifact("v0"), "frozen root")
    with pytest.raises(LineageError, match="parent artifact is not registered"):
        archive.register_candidate("c1", artifact("v1", "missing"), "orphan")
    with pytest.raises(LineageError, match="duplicate candidate id"):
        archive.register_candidate("root", artifact("v9", "v0"), "duplicate id")
    with pytest.raises(LineageError, match="artifact version already registered"):
        archive.register_candidate("c9", artifact("v0", "v0"), "duplicate version")
    assert archive.event_count == 1


def test_register_rejects_empty_rationale_and_hidden_content(tmp_path: Path) -> None:
    archive = LineageArchive(tmp_path / "lineage.jsonl", clock=fixed_clock)
    hidden = HarnessArtifact(
        version="v0",
        kind="seed",
        content={"prompt": {"hidden": "x"}},
    )
    with pytest.raises(LineageError, match="invalid artifact"):
        archive.register_root("root", hidden, "not admissible")
    with pytest.raises(LineageError, match="rationale"):
        archive.register_root("root", artifact("v0"), "  ")


def test_unregistered_gate_candidates_and_bad_selection_are_rejected(tmp_path: Path) -> None:
    archive = LineageArchive(tmp_path / "lineage.jsonl", clock=fixed_clock)
    archive.register_root("root", artifact("v0"), "frozen root")
    archive.register_candidate("c1", artifact("v1", "v0"), "change")

    with pytest.raises(LineageError, match="unknown candidate"):
        archive.record_gate(gate_report("root", [gate_row("missing", eligible=True, mean=1.0)]))

    report = gate_report("root", [gate_row("c1", eligible=True, mean=1.0)])
    report["selected_candidate"] = None
    with pytest.raises(LineageError, match="selected_candidate"):
        archive.record_gate(report)

    report = gate_report("root", [gate_row("c1", eligible=True, mean=1.0)])
    report["n_candidates_complete"] = 0
    with pytest.raises(LineageError, match="complete-candidate count"):
        archive.record_gate(report)


def test_actual_gate_report_is_accepted_and_promotes_selected_candidate(tmp_path: Path) -> None:
    archive = LineageArchive(tmp_path / "lineage.jsonl", clock=fixed_clock)
    archive.register_root("incumbent", artifact("v0"), "frozen root")
    archive.register_candidate("candidate", artifact("v1", "v0"), "clear change")
    seeds = tuple(range(2000, 2030))
    base = make_run("incumbent", {seed: 10 + index % 7 for index, seed in enumerate(seeds)})
    candidate = make_run(
        "candidate",
        {seed: floor + 2 for seed, floor in base.floor_map.items()},
    )

    report = evaluate_gate(base, [candidate])
    evaluation_id = archive.record_gate(report)
    promotion = archive.record_promotion("candidate", evaluation_id)

    assert report["selected_candidate"] == "candidate"
    assert promotion["baseline_id"] == "incumbent"
    assert archive.incumbent_id == "candidate"
    assert archive.candidate("candidate")["promoted_sequence"] == 4


def test_promotion_requires_selection_current_parent_and_one_time_use(tmp_path: Path) -> None:
    archive = LineageArchive(tmp_path / "lineage.jsonl", clock=fixed_clock)
    archive.register_root("root", artifact("v0"), "frozen root")
    archive.register_candidate("c1", artifact("v1", "v0"), "change")
    archive.register_candidate("not_ready", artifact("v2", "v0"), "not selected")
    report = gate_report("root", [gate_row("c1", eligible=True, mean=2.0)])
    evaluation_id = archive.record_gate(report)

    with pytest.raises(LineageError, match="not selected"):
        archive.record_promotion("not_ready", evaluation_id)

    archive.register_candidate("wrong_parent", artifact("v3", "v1"), "grandchild")
    wrong_parent_report = gate_report(
        "root", [gate_row("wrong_parent", eligible=True, mean=3.0)]
    )
    wrong_parent_evaluation = archive.record_gate(wrong_parent_report)
    with pytest.raises(LineageError, match="parent must equal"):
        archive.record_promotion("wrong_parent", wrong_parent_evaluation)

    archive.record_promotion("c1", evaluation_id)
    with pytest.raises(LineageError, match="already been promoted"):
        archive.record_promotion("c1", evaluation_id)


def test_promotion_baseline_must_be_current_incumbent(tmp_path: Path) -> None:
    archive = promoted_chain(tmp_path / "lineage.jsonl")
    archive.register_candidate("c3", artifact("v3", "v2"), "next change")
    old_baseline_report = gate_report(
        "root", [gate_row("c3", eligible=True, mean=2.0)]
    )
    old_baseline_evaluation = archive.record_gate(old_baseline_report)

    with pytest.raises(LineageError, match="baseline must be the current incumbent"):
        archive.record_promotion("c3", old_baseline_evaluation)


def test_retest_needs_a_later_promotion_and_a_later_evaluation(tmp_path: Path) -> None:
    path = tmp_path / "lineage.jsonl"
    archive = LineageArchive(path, clock=fixed_clock)
    archive.register_root("root", artifact("v0"), "frozen root")
    archive.register_candidate("c1", artifact("v1", "v0"), "change")
    first = archive.record_gate(gate_report("root", [gate_row("c1", eligible=True, mean=2.0)]))
    archive.record_promotion("c1", first)

    early = archive.record_gate(gate_report("root", [gate_row("c1", eligible=True, mean=2.0)]))
    with pytest.raises(LineageError, match="subsequent promotion"):
        archive.record_retest("c1", early)

    archive.register_candidate("c2", artifact("v2", "v1"), "follow-up")
    second = archive.record_gate(gate_report("c1", [gate_row("c2", eligible=True, mean=1.0)]))
    archive.record_promotion("c2", second)
    with pytest.raises(LineageError, match="recorded after the later promotion"):
        archive.record_retest("c1", early)


def test_retest_records_true_false_and_missing_retention(tmp_path: Path) -> None:
    archive = promoted_chain(tmp_path / "lineage.jsonl")

    retained_report = gate_report("root", [gate_row("c1", eligible=True, mean=2.0)])
    retained_eval = archive.record_gate(retained_report)
    retained = archive.record_retest("c1", retained_eval)
    assert retained["retained"] is True
    assert retained["comparator_id"] == "root"
    assert retained["mean_difference"] == 2.0

    failed_report = gate_report("root", [gate_row("c1", eligible=False, mean=0.5)])
    failed_eval = archive.record_gate(failed_report)
    assert archive.record_retest("c1", failed_eval)["retained"] is False

    missing_report = gate_report("root", [gate_row("c1")])
    missing_eval = archive.record_gate(missing_report)
    missing = archive.record_retest("c1", missing_eval)
    assert missing["retained"] is None
    assert missing["mean_difference"] is None


def test_retest_rejects_unpromoted_candidate_and_duplicate(tmp_path: Path) -> None:
    archive = promoted_chain(tmp_path / "lineage.jsonl")
    report = gate_report("root", [gate_row("c1", eligible=True, mean=2.0)])
    evaluation = archive.record_gate(report)

    with pytest.raises(LineageError, match="previously promoted"):
        archive.record_retest("root", evaluation)

    archive.record_retest("c1", evaluation)
    with pytest.raises(LineageError, match="duplicate retest"):
        archive.record_retest("c1", evaluation)
    with pytest.raises(LineageError, match="does not include"):
        archive.record_retest("c1", archive.record_gate(gate_report("root", [gate_row("c2")])))


def test_retest_cannot_switch_to_an_easier_baseline(tmp_path: Path) -> None:
    archive = promoted_chain(tmp_path / "lineage.jsonl")
    report = gate_report("c2", [gate_row("c1", eligible=True, mean=5.0)])
    evaluation = archive.record_gate(report)

    with pytest.raises(LineageError, match="promotion baseline"):
        archive.record_retest("c1", evaluation)


def test_ledger_replay_rejects_bad_sequence_and_tampered_json(tmp_path: Path) -> None:
    path = tmp_path / "lineage.jsonl"
    archive = LineageArchive(path, clock=fixed_clock)
    archive.register_root("root", artifact("v0"), "frozen root")
    archive.register_candidate("c1", artifact("v1", "v0"), "change")
    events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    path.write_text(json.dumps(events[1]) + "\n", encoding="utf-8")
    with pytest.raises(LineageError, match="contiguous"):
        LineageArchive(path, clock=fixed_clock)

    path.write_text("{not json}\n", encoding="utf-8")
    with pytest.raises(LineageError, match="invalid lineage JSON"):
        LineageArchive(path, clock=fixed_clock)


def test_history_and_snapshot_are_isolated_copies(tmp_path: Path) -> None:
    archive = LineageArchive(tmp_path / "lineage.jsonl", clock=fixed_clock)
    archive.register_root("root", artifact("v0"), "frozen root")
    snapshot = archive.snapshot()
    snapshot["candidates"]["root"]["rationale"] = "tampered"
    history = archive.history()
    history[0]["rationale"] = "tampered"

    assert archive.candidate("root")["rationale"] == "frozen root"
    assert archive.history()[0]["rationale"] == "frozen root"
