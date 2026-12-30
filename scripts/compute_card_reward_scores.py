"""Compute per-card average scores for the CARD_REWARD ranking model.

The model scores candidates in context, so there is no single global card
score.  This script averages each card's model logit over every recorded offer
where the card appears.  It also computes the teacher pick rate and maps card
names to our numeric card IDs via normalized names.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

from spire_rsi.llm.distilled_policy import CandidateModel


def _norm(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", name.upper()).strip("_")


def _card_name(label: str) -> str | None:
    if not label.startswith("PICK_OFFER_CARD "):
        return None
    rest = label[len("PICK_OFFER_CARD ") :]
    name = rest.split(" [", 1)[0].strip()
    if name.endswith("+"):
        name = name[:-1].strip()
    return name


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--data", required=True)
    parser.add_argument("--decisions", nargs="+", required=True)
    parser.add_argument("--card-names", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    labels_by_step: dict[tuple[int, int], list[str]] = {}
    for path in args.decisions:
        with Path(path).open(encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                row = json.loads(line)
                if row.get("kind") == "CARD_REWARD":
                    labels_by_step[(int(row["seed"]), int(row["step"]))] = list(
                        row.get("labels") or []
                    )

    name_rows = json.loads(Path(args.card_names).read_text(encoding="utf-8"))
    by_norm: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in name_rows:
        by_norm[row["norm"]].append(row)

    payload = json.loads(Path(args.model).read_text(encoding="utf-8"))
    model = CandidateModel(payload)
    data = np.load(args.data, allow_pickle=True)
    features = data["feature"]
    states = data["state"]
    entities = data["entity"]
    masks = data["mask"]
    seeds = data["seeds"]
    steps = data["steps"]
    chosen = data["chosen"]

    offered: dict[str, int] = defaultdict(int)
    picked: dict[str, int] = defaultdict(int)
    logits: dict[str, list[float]] = defaultdict(list)
    probabilities: dict[str, list[float]] = defaultdict(list)
    names: dict[str, str] = {}
    for index in range(len(features)):
        key = (int(seeds[index]), int(steps[index]))
        labels = labels_by_step.get(key)
        if labels is None:
            continue
        matrix = np.concatenate(
            [
                features[index],
                np.repeat(
                    states[index][None, :],
                    len(features[index]),
                    axis=0,
                ),
                np.repeat(
                    entities[index][None, :],
                    len(features[index]),
                    axis=0,
                ),
            ],
            axis=1,
        )
        logit = model.score(matrix)
        masked_logits = np.where(masks[index], logit, -1e9)
        shifted = masked_logits - np.max(masked_logits)
        exp = np.exp(shifted) * masks[index]
        prob = exp / max(1e-12, float(np.sum(exp)))
        for position, label in enumerate(labels):
            if not masks[index, position]:
                continue
            name = _card_name(label)
            if name is None:
                continue
            norm = _norm(name)
            names[norm] = name
            offered[norm] += 1
            logits[norm].append(float(logit[position]))
            probabilities[norm].append(float(prob[position]))
            if int(chosen[index]) == position:
                picked[norm] += 1

    rows = []
    for norm, count in sorted(offered.items(), key=lambda item: (-item[1], item[0])):
        matches = by_norm.get(norm, [])
        rows.append(
            {
                "norm": norm,
                "name": names[norm],
                "our_ids": [item["id"] for item in matches],
                "our_names": [item["name"] for item in matches],
                "offered": count,
                "picked": picked[norm],
                "teacher_pick_rate": picked[norm] / count,
                "model_mean_logit": float(np.mean(logits[norm])),
                "model_mean_probability": float(
                    np.mean(probabilities[norm])
                ),
            }
        )
    out = {"cards": rows, "card_count": len(rows)}
    Path(args.out).write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"card_count": len(rows), "top": rows[:10]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
