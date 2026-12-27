"""Extract evidence-backed failure signals from meta-train decision logs.

M2-01 consumes existing trajectories without changing the evaluated harness.
The current decision log stores the chosen action and protocol/usage metadata,
but not the public observation that justified it.  This module therefore
reports observable signals (terminal outcomes, protocol repairs, floor stalls,
action mix, and whether state evidence exists) rather than inventing semantic
diagnoses such as "wrong target" that the logs cannot prove.
"""

from __future__ import annotations

import json
import statistics
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from spire_rsi.splits import load_data_splits

SCHEMA_VERSION = "spire-failure-mining-v1"
COMBAT_ACTION_PREFIXES = frozenset({"PLAY_CARD", "END_TURN"})
STATE_EVIDENCE_FIELDS = frozenset(
    {"observation", "public_observation", "prompt", "public_state", "state", "legal_actions"}
)


@dataclass(frozen=True)
class EpisodeFailureProfile:
    seed: int
    result: str
    completed: bool
    truncated: bool
    has_error: bool
    furthest_floor: int
    final_floor: int
    max_act: int
    decisions: int
    requests: int
    invalid_replies: int
    repair_requests: int
    fallbacks: int
    repaired_decisions: int
    max_invalid_attempts: int
    combat_decisions: int
    noncombat_decisions: int
    end_turn_count: int
    longest_same_floor_decisions: int
    longest_same_floor_value: int | None
    longest_floor_total_decisions: int
    longest_floor_combat_decisions: int
    longest_floor_action_counts: dict[str, int]
    furthest_floor_decisions: int
    action_counts: dict[str, int]
    state_evidence_present: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _action_prefix(label: Any) -> str:
    text = str(label or "").strip()
    return text.split(" ", 1)[0] if text else "<missing>"


def profile_episode(
    summary: dict[str, Any], decisions: list[dict[str, Any]]
) -> EpisodeFailureProfile:
    """Build one profile from an episode summary and its decision rows."""

    if not decisions:
        raise ValueError("episode has no decision rows")
    seed = int(summary["seed"])
    if not any(isinstance(row, dict) for row in decisions):
        raise ValueError("decision rows must be objects")

    action_counts: Counter[str] = Counter()
    combat = 0
    end_turn = 0
    longest_run = 0
    longest_floor: int | None = None
    current_floor: int | None = None
    current_run = 0
    acts: set[int] = set()
    state_evidence = False
    repaired_decisions = 0
    max_invalid_attempts = 0

    for row in decisions:
        label = row.get("label")
        prefix = _action_prefix(label)
        action_counts[prefix] += 1
        if prefix in COMBAT_ACTION_PREFIXES:
            combat += 1
        if prefix == "END_TURN":
            end_turn += 1
        if any(field in row for field in STATE_EVIDENCE_FIELDS):
            state_evidence = True

        try:
            act = int(row.get("act"))
        except (TypeError, ValueError):
            pass
        else:
            acts.add(act)

        try:
            invalid_attempts = max(0, int(row.get("invalid_attempts", 0) or 0))
        except (TypeError, ValueError):
            invalid_attempts = 0
        if invalid_attempts:
            repaired_decisions += 1
        max_invalid_attempts = max(max_invalid_attempts, invalid_attempts)

        floor_value = row.get("total_floor")
        if isinstance(floor_value, bool):
            continue
        try:
            floor = int(floor_value)
        except (TypeError, ValueError):
            current_floor = None
            current_run = 0
            continue
        if floor == current_floor:
            current_run += 1
        else:
            current_floor = floor
            current_run = 1
        if current_run > longest_run:
            longest_run = current_run
            longest_floor = floor

    furthest_floor = int(summary.get("furthest_floor", 0))
    final_floor = int(summary.get("final_floor", furthest_floor))
    longest_floor_action_counts: Counter[str] = Counter()
    longest_floor_combat = 0
    longest_floor_total = 0
    for row in decisions:
        floor_value = row.get("total_floor")
        if not isinstance(floor_value, int) or isinstance(floor_value, bool):
            continue
        if floor_value != longest_floor:
            continue
        longest_floor_total += 1
        prefix = _action_prefix(row.get("label"))
        longest_floor_action_counts[prefix] += 1
        if prefix in COMBAT_ACTION_PREFIXES:
            longest_floor_combat += 1
    furthest_floor_decisions = sum(
        1
        for row in decisions
        if isinstance(row.get("total_floor"), int)
        and not isinstance(row.get("total_floor"), bool)
        and int(row["total_floor"]) == furthest_floor
    )
    return EpisodeFailureProfile(
        seed=seed,
        result=str(summary.get("result_name", "UNKNOWN")),
        completed=bool(summary.get("completed", False)),
        truncated=bool(summary.get("truncated", False)),
        has_error=bool(summary.get("error")),
        furthest_floor=furthest_floor,
        final_floor=final_floor,
        max_act=max(acts) if acts else 0,
        decisions=len(decisions),
        requests=int(summary.get("usage", {}).get("requests", 0) or 0),
        invalid_replies=int(summary.get("invalid_replies", 0) or 0),
        repair_requests=int(summary.get("repair_requests", 0) or 0),
        fallbacks=int(summary.get("fallbacks", 0) or 0),
        repaired_decisions=repaired_decisions,
        max_invalid_attempts=max_invalid_attempts,
        combat_decisions=combat,
        noncombat_decisions=len(decisions) - combat,
        end_turn_count=end_turn,
        longest_same_floor_decisions=longest_run,
        longest_same_floor_value=longest_floor,
        longest_floor_total_decisions=longest_floor_total,
        longest_floor_combat_decisions=longest_floor_combat,
        longest_floor_action_counts=dict(sorted(longest_floor_action_counts.items())),
        furthest_floor_decisions=furthest_floor_decisions,
        action_counts=dict(sorted(action_counts.items())),
        state_evidence_present=state_evidence,
    )


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line_number, line in enumerate(
        path.read_text(encoding="utf-8-sig").splitlines(), start=1
    ):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid decision JSON in {path}:{line_number}: {exc}") from exc
        if not isinstance(row, dict):
            raise ValueError(f"decision row is not an object in {path}:{line_number}")
        rows.append(row)
    return rows


def _episode_summary_paths(directory: Path) -> list[Path]:
    return sorted(
        path
        for path in directory.glob("seed-*.json")
        if not path.name.endswith(".jsonl")
    )


def mine_directory(
    input_dir: str | Path,
    *,
    split: str = "meta-train",
    splits_path: str | Path | None = None,
) -> dict[str, Any]:
    """Mine one episode directory; only the training split is accepted."""

    if split != "meta-train":
        raise ValueError("M2-01 failure mining reads only the meta-train split")
    directory = Path(input_dir)
    paths = _episode_summary_paths(directory)
    if not paths:
        raise FileNotFoundError(f"no seed-*.json episode summaries in {directory}")
    manifest = load_data_splits(splits_path)
    allowed_seeds = set(manifest.seeds("meta-train"))

    profiles: list[EpisodeFailureProfile] = []
    for summary_path in paths:
        try:
            seed = int(summary_path.stem.removeprefix("seed-"))
        except ValueError as exc:
            raise ValueError(f"unexpected episode filename: {summary_path.name}") from exc
        if seed not in allowed_seeds:
            raise ValueError(f"seed {seed} is outside meta-train; refusing to mine it")
        summary = json.loads(summary_path.read_text(encoding="utf-8-sig"))
        if not isinstance(summary, dict) or int(summary.get("seed", -1)) != seed:
            raise ValueError(f"summary seed mismatch in {summary_path}")
        decision_path = summary_path.with_suffix(".jsonl")
        if not decision_path.exists():
            raise FileNotFoundError(f"missing decision log for seed {seed}: {decision_path}")
        profiles.append(profile_episode(summary, _read_jsonl(decision_path)))

    seeds = [profile.seed for profile in profiles]
    if len(seeds) != len(set(seeds)):
        raise ValueError("duplicate episode seeds in input directory")

    total_decisions = sum(profile.decisions for profile in profiles)
    total_requests = sum(profile.requests for profile in profiles)
    total_invalid = sum(profile.invalid_replies for profile in profiles)
    total_fallbacks = sum(profile.fallbacks for profile in profiles)
    furthest = [profile.furthest_floor for profile in profiles]
    action_totals: Counter[str] = Counter()
    for profile in profiles:
        action_totals.update(profile.action_counts)
    top_stalls = sorted(
        profiles,
        key=lambda profile: (-profile.longest_same_floor_decisions, profile.seed),
    )[:5]

    aggregate = {
        "n_episodes": len(profiles),
        "n_completed": sum(profile.completed for profile in profiles),
        "n_wins": sum(profile.result == "WIN" for profile in profiles),
        "n_losses": sum(profile.result == "LOSS" for profile in profiles),
        "n_truncated": sum(profile.truncated for profile in profiles),
        "n_errors": sum(profile.has_error for profile in profiles),
        "mean_furthest_floor": statistics.fmean(furthest),
        "median_furthest_floor": statistics.median(furthest),
        "min_furthest_floor": min(furthest),
        "max_furthest_floor": max(furthest),
        "total_decisions": total_decisions,
        "total_requests": total_requests,
        "invalid_replies": total_invalid,
        "invalid_reply_rate": total_invalid / total_requests if total_requests else 0.0,
        "repair_requests": sum(profile.repair_requests for profile in profiles),
        "repaired_decisions": sum(profile.repaired_decisions for profile in profiles),
        "episodes_with_invalid_replies": sum(
            profile.invalid_replies > 0 for profile in profiles
        ),
        "fallbacks": total_fallbacks,
        "fallback_rate": total_fallbacks / total_requests if total_requests else 0.0,
        "episodes_with_fallbacks": sum(profile.fallbacks > 0 for profile in profiles),
        "combat_decisions": sum(profile.combat_decisions for profile in profiles),
        "noncombat_decisions": sum(profile.noncombat_decisions for profile in profiles),
        "combat_decision_share": (
            sum(profile.combat_decisions for profile in profiles) / total_decisions
            if total_decisions
            else 0.0
        ),
        "end_turn_count": sum(profile.end_turn_count for profile in profiles),
        "action_totals": dict(sorted(action_totals.items())),
        "max_act_histogram": {
            str(act): count
            for act, count in sorted(Counter(profile.max_act for profile in profiles).items())
        },
        "furthest_floor_histogram": {
            str(floor): count
            for floor, count in sorted(Counter(furthest).items())
        },
        "episodes_with_state_evidence": sum(
            profile.state_evidence_present for profile in profiles
        ),
        "top_stall_seeds": [profile.seed for profile in top_stalls],
    }
    return {
        "schema_version": SCHEMA_VERSION,
        "split": split,
        "split_id": manifest.split_id,
        "input_dir": str(directory),
        "seeds": seeds,
        "aggregate": aggregate,
        "episodes": [profile.to_dict() for profile in profiles],
    }
