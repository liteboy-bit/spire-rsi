"""Merge teacher-decision NPZ shards without mixing evaluation seeds.

All rows must come from meta-train.  This guard exists because an earlier
combat MLP was accidentally trained on meta-val seeds 2000-2004, which made
its validation/eval accuracy a leak rather than evidence.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np

from spire_rsi.splits import load_data_splits


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--inputs", nargs="+", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    allowed = set(load_data_splits().seeds("meta_train"))
    shards = [np.load(path) for path in args.inputs]
    keys = ("feature", "mask", "chosen", "probs", "seeds", "steps")
    for path, data in zip(args.inputs, shards, strict=True):
        if missing := [key for key in keys if key not in data.files]:
            raise SystemExit(f"{path}: missing arrays {missing}")
        seeds = {int(value) for value in np.unique(data["seeds"])}
        if outside := sorted(seeds - allowed):
            raise SystemExit(f"{path}: non-meta-train seeds {outside}")
    feature_width = max(int(data["feature"].shape[1]) for data in shards)
    dim = shards[0]["feature"].shape[2]
    for path, data in zip(args.inputs, shards, strict=True):
        if data["feature"].shape[2] != dim:
            raise SystemExit(f"{path}: feature dimension mismatch")
        if data["feature"].shape[1] > feature_width:
            raise SystemExit(f"{path}: invalid action width")
    for optional in ("value", "pwin", "state", "entity"):
        present = [optional in data.files for data in shards]
        if any(present) and not all(present):
            raise SystemExit(f"optional array {optional} present in only some shards")
    rows = sum(int(data["feature"].shape[0]) for data in shards)
    merged = {
        "feature": np.zeros((rows, feature_width, dim), dtype=np.float32),
        "mask": np.zeros((rows, feature_width), dtype=np.bool_),
        "chosen": np.concatenate([data["chosen"] for data in shards], axis=0),
        "probs": np.zeros((rows, feature_width), dtype=np.float32),
        "seeds": np.concatenate([data["seeds"] for data in shards], axis=0),
        "steps": np.concatenate([data["steps"] for data in shards], axis=0),
    }
    for optional in ("value", "pwin"):
        if all(optional in data.files for data in shards):
            merged[optional] = np.concatenate(
                [data[optional] for data in shards], axis=0
            )
    if all("state" in data.files for data in shards):
        merged["state"] = np.concatenate([data["state"] for data in shards], axis=0)
    if all("entity" in data.files for data in shards):
        merged["entity"] = np.concatenate(
            [data["entity"] for data in shards], axis=0
        )
    for scalar in ("feature_version", "kind", "entity_features"):
        values = {str(data[scalar].item()) for data in shards if scalar in data.files}
        if len(values) == 1 and all(scalar in data.files for data in shards):
            merged[scalar] = np.asarray(next(iter(values)))
    offset = 0
    for data in shards:
        count = int(data["feature"].shape[0])
        width = int(data["feature"].shape[1])
        merged["feature"][offset : offset + count, :width] = data["feature"]
        merged["mask"][offset : offset + count, :width] = data["mask"]
        merged["probs"][offset : offset + count, :width] = data["probs"]
        offset += count
    np.savez_compressed(Path(args.out), **merged)
    print(
        f"merged {len(shards)} shards -> {len(merged['seeds'])} decisions, "
        f"seeds={sorted({int(v) for v in np.unique(merged['seeds'])})}, "
        f"shape=({merged['feature'].shape})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
