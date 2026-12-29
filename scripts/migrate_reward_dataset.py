"""Migrate the first card-reward teacher dataset to the corrected verb layout.

The original collector used four reward verbs and did not recognise the
``CHOOSE_OPTION Skip`` label as a skip.  This keeps the saved feature arrays
usable for a quick baseline: insert the CHOOSE_OPTION one-hot, repair the
skip flag and recompute the deterministic skip heuristic from deck_count.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    data = np.load(args.data)
    old = data["feature"].astype(np.float32)
    n, w, d = old.shape
    if d != 153:
        raise ValueError(f"expected old width 153, got {d}")
    new = np.zeros((n, w, d + 1), dtype=np.float32)
    is_skip = (old[:, :, 0:4].sum(axis=2) == 0).astype(bool)
    new[:, :, 0] = old[:, :, 0]
    new[:, :, 1] = is_skip.astype(np.float32)
    new[:, :, 2:5] = old[:, :, 1:4]
    # numeric starts at 4 in old, 5 in new
    new[:, :, 5:26] = old[:, :, 4:25]
    deck_count = np.round(old[:, :, 17] * 30.0)
    skip_heuristic = np.where(
        deck_count >= 20.0,
        (0.6 + 15.0) / 20.0,
        np.where(deck_count >= 18.0, (0.6 + 4.0) / 20.0, 0.6 / 20.0),
    )
    # numeric indices: is_skip=18, heuristic=12 (new offset starts at 5)
    new[:, :, 5 + 12] = np.where(is_skip, skip_heuristic, old[:, :, 4 + 12])
    new[:, :, 5 + 18] = np.where(is_skip, 1.0, old[:, :, 4 + 18])
    # bucket block shifts by one; all other numeric values are unchanged
    new[:, :, 26:] = old[:, :, 25:]
    np.savez_compressed(
        args.out,
        feature=new,
        mask=data["mask"],
        chosen=data["chosen"],
        probs=data["probs"],
        seeds=data["seeds"],
        steps=data["steps"],
    )
    print(f"converted {n} groups to width {d+1} -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
