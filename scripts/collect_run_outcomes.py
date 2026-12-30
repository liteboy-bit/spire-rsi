"""Join recorded teacher rollouts into outcome-labelled run-state rows.

This is the data bridge for the interpretability mainline.  It does not run
games itself: run ``collect_teacher_all.py --execute-teacher --run-state-log``
first, then join the decision/run-state/episode logs here.  Every row carries
the public run-state summary, candidate labels, chosen action, teacher value,
and the actual final outcome of the game.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any


def _read_jsonl(path: str | Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with Path(path).open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runstate", required=True)
    parser.add_argument("--decisions", required=True)
    parser.add_argument("--episodes", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--summary-out", default=None)
    args = parser.parse_args()

    episodes = {
        int(row["seed"]): row for row in _read_jsonl(args.episodes)
    }
    wins = sum(
        1 for item in episodes.values() if int(item.get("result", 0)) == 1
    )
    decisions = {
        (int(row["seed"]), int(row["step"])): row
        for row in _read_jsonl(args.decisions)
    }

    output: list[dict[str, Any]] = []
    kind_counts: Counter[str] = Counter()
    seed_counts: Counter[int] = Counter()
    seen: set[tuple[int, int]] = set()
    for row in _read_jsonl(args.runstate):
        seed = int(row["seed"])
        step = int(row["step"])
        if (seed, step) in seen:
            continue
        seen.add((seed, step))
        episode = episodes.get(seed)
        if episode is None:
            continue
        decision = decisions.get((seed, step), {})
        result = int(episode.get("result", 0))
        output.append(
            {
                **row,
                "result": result,
                "win": int(result == 1),
                "final_floor": int(episode.get("final_floor", 0)),
                "character": episode.get("character"),
                "action_noise": float(episode.get("action_noise", 0.0)),
                "action_noise_seed": int(
                    episode.get("action_noise_seed", 0)
                ),
                "candidate_labels": decision.get("labels", []),
                "chosen_label": decision.get("student_label"),
                "teacher_label": decision.get("teacher_label"),
                "decision_pwin": decision.get("pwin"),
                "decision_value": decision.get("value"),
            }
        )
        kind_counts[str(row.get("kind"))] += 1
        seed_counts[seed] += 1

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as handle:
        for row in output:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    summary = {
        "games": len(episodes),
        "wins": wins,
        "losses": len(episodes) - wins,
        "rows": len(output),
        "kinds": dict(kind_counts),
        "rows_by_seed": {str(key): value for key, value in seed_counts.items()},
        "mean_decision_pwin": (
            sum(float(row["decision_pwin"]) for row in output if row["decision_pwin"] is not None)
            / max(1, sum(1 for row in output if row["decision_pwin"] is not None))
        ),
    }
    if args.summary_out:
        Path(args.summary_out).write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
