"""Summarize episode JSONL files: wins, losses, floors, and seed lists."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--inputs", nargs="+", required=True)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    episodes: dict[int, dict[str, Any]] = {}
    for path in args.inputs:
        with Path(path).open(encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                row = json.loads(line)
                episodes[int(row["seed"])] = row

    wins = sorted(
        seed for seed, row in episodes.items() if int(row.get("result", 0)) == 1
    )
    losses = sorted(
        seed for seed, row in episodes.items() if int(row.get("result", 0)) != 1
    )
    floors = [int(row.get("final_floor", 0)) for row in episodes.values()]
    result = {
        "games": len(episodes),
        "wins": len(wins),
        "losses": len(losses),
        "win_seeds": wins,
        "loss_seeds": losses,
        "mean_final_floor": sum(floors) / len(floors) if floors else None,
        "max_final_floor": max(floors) if floors else None,
    }
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
