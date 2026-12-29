"""Merge outcome-labelled run-state JSONL shards."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--inputs", nargs="+", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    rows: dict[tuple[int, int], dict[str, Any]] = {}
    seeds: dict[int, int] = {}
    for path in args.inputs:
        with Path(path).open(encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                row = json.loads(line)
                key = (int(row["seed"]), int(row["step"]))
                rows[key] = row
                seeds[int(row["seed"])] = int(row.get("win", 0))

    ordered = [rows[key] for key in sorted(rows)]
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as handle:
        for row in ordered:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    wins = sum(seeds.values())
    print(
        json.dumps(
            {
                "games": len(seeds),
                "wins": wins,
                "losses": len(seeds) - wins,
                "rows": len(ordered),
                "seeds": sorted(seeds),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
