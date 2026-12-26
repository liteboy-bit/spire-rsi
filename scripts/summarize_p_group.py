"""Aggregate P-group run directories and optional baseline pairing."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from spire_rsi.p_group.aggregate import (
    aggregate_p_group_runs,
    find_p_group_run_dirs,
    load_p_group_run,
)


def _parse_seeds(value: str | None, seed_range: str | None) -> list[int] | None:
    seeds: set[int] = set()
    if value:
        seeds.update(int(part.strip()) for part in value.split(",") if part.strip())
    if seed_range:
        start_text, end_text = seed_range.split("-", 1)
        seeds.update(range(int(start_text), int(end_text) + 1))
    return sorted(seeds) if seeds else None


def _load_baseline_rows(directory: str | Path) -> list[dict]:
    rows: list[dict] = []
    for path in sorted(Path(directory).glob("seed-*.json")):
        if path.name.endswith(".jsonl"):
            continue
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict):
            rows.append(data)
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--output")
    parser.add_argument("--seeds")
    parser.add_argument("--seed-range")
    parser.add_argument("--baseline-dir")
    args = parser.parse_args()

    runs = [
        load_p_group_run(path)
        for path in find_p_group_run_dirs(args.input_dir)
    ]
    expected = _parse_seeds(args.seeds, args.seed_range)
    baseline_rows = _load_baseline_rows(args.baseline_dir) if args.baseline_dir else None
    aggregate = aggregate_p_group_runs(
        runs,
        expected_seeds=expected,
        baseline_rows=baseline_rows,
    )
    text = json.dumps(aggregate, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
