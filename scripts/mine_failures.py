"""CLI for M2-01 failure-signal extraction from meta-train trajectories."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from spire_rsi.failure_mining import mine_directory


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--split", default="meta-train", choices=["meta-train"])
    parser.add_argument("--splits", default=None)
    args = parser.parse_args()

    report = mine_directory(args.input_dir, split=args.split, splits_path=args.splits)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    aggregate = report["aggregate"]
    print(
        f"episodes={aggregate['n_episodes']} losses={aggregate['n_losses']} "
        f"mean_floor={aggregate['mean_furthest_floor']:.2f} "
        f"invalid_replies={aggregate['invalid_replies']} "
        f"state_evidence={aggregate['episodes_with_state_evidence']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
