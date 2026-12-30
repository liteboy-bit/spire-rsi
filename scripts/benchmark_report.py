"""Produce an AIow-style benchmark report from outcome JSONL data.

Fields mirror the public sts2bench report: runs, wins, win rate with 95% CI,
average floor, act survival, loss floors, and per-card offer/pick/win-rate-lift
statistics.  Death room / killer IDs are reported as null when the source log
does not contain them, rather than being invented.
"""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


def _wilson(wins: int, runs: int) -> list[float] | None:
    if runs == 0:
        return None
    z = 1.959963984540054
    p = wins / runs
    denominator = 1 + z * z / runs
    center = (p + z * z / (2 * runs)) / denominator
    margin = z * math.sqrt(p * (1 - p) / runs + z * z / (4 * runs * runs)) / denominator
    return [max(0.0, center - margin), min(1.0, center + margin)]


def _card_name(label: str) -> str | None:
    if not label.startswith("PICK_OFFER_CARD "):
        return None
    name = label[len("PICK_OFFER_CARD ") :].split(" [", 1)[0].strip()
    return name[:-1].strip() if name.endswith("+") else name


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    games: dict[tuple[int, float, int], dict[str, Any]] = {}
    characters: set[str] = set()
    card_offered: Counter[str] = Counter()
    card_picked: Counter[str] = Counter()
    picked_wins: Counter[str] = Counter()
    picked_n: Counter[str] = Counter()
    not_picked_wins: Counter[str] = Counter()
    not_picked_n: Counter[str] = Counter()
    max_act_by_game: dict[tuple[int, float, int], int] = defaultdict(int)

    with Path(args.data).open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            characters.add(str(row.get("character") or "IRONCLAD"))
            key = (
                int(row["seed"]),
                float(row.get("action_noise", 0.0)),
                int(row.get("action_noise_seed", 0)),
            )
            win = int(row.get("win", 0))
            games[key] = {
                "win": win,
                "final_floor": int(row.get("final_floor", 0)),
            }
            act = int(row.get("summary", {}).get("act_index", 0))
            max_act_by_game[key] = max(max_act_by_game[key], act)
            if row.get("kind") != "CARD_REWARD":
                continue
            labels = list(row.get("candidate_labels") or [])
            teacher = str(row.get("teacher_label") or "")
            for label in labels:
                name = _card_name(label)
                if name is None:
                    continue
                card_offered[name] += 1
                if label == teacher:
                    card_picked[name] += 1
                    picked_wins[name] += win
                    picked_n[name] += 1
                else:
                    not_picked_wins[name] += win
                    not_picked_n[name] += 1

    wins = sum(item["win"] for item in games.values())
    runs = len(games)
    floors = [item["final_floor"] for item in games.values()]
    act1_clear = sum(
        1
        for key, item in games.items()
        if item["win"] or max_act_by_game[key] >= 1
    )
    act2_clear = sum(
        1
        for key, item in games.items()
        if item["win"] or max_act_by_game[key] >= 2
    )
    loss_acts = Counter(
        max_act_by_game[key] + 1
        for key, item in games.items()
        if not item["win"]
    )
    loss_floors = Counter(
        item["final_floor"] for item in games.values() if not item["win"]
    )

    cards = []
    for name, offered in card_offered.items():
        picked = card_picked[name]
        picked_rate = picked / offered if offered else None
        picked_wr = picked_wins[name] / picked_n[name] if picked_n[name] else None
        not_picked_wr = (
            not_picked_wins[name] / not_picked_n[name]
            if not_picked_n[name]
            else None
        )
        cards.append(
            {
                "card": name,
                "offered": offered,
                "picked": picked,
                "pick_rate": picked_rate,
                "picked_win_rate": picked_wr,
                "not_picked_win_rate": not_picked_wr,
                "win_rate_lift": (
                    picked_wr - not_picked_wr
                    if picked_wr is not None and not_picked_wr is not None
                    else None
                ),
            }
        )
    cards.sort(key=lambda item: item["offered"], reverse=True)

    report = {
        "schema": "aiow-style-benchmark-v1",
        "characters": sorted(characters),
        "runs": runs,
        "wins": wins,
        "losses": runs - wins,
        "win_rate": wins / runs if runs else None,
        "ci95": _wilson(wins, runs),
        "avg_floor": sum(floors) / len(floors) if floors else None,
        "act_survival": {
            "act1_clear_rate": act1_clear / runs if runs else None,
            "act2_clear_rate": act2_clear / runs if runs else None,
            "win_rate": wins / runs if runs else None,
        },
        "deaths": {
            "by_act": {str(key): value for key, value in sorted(loss_acts.items())},
            "by_floor": {str(key): value for key, value in sorted(loss_floors.items())},
            "by_room": None,
            "top_killers": None,
        },
        "cards": cards,
        "notes": [
            "Death room/killer IDs are null because the current episode logs do not record them.",
            "Card win_rate_lift is row-level picked vs not-picked outcome difference, "
            "not a causal effect.",
        ],
    }
    text = json.dumps(report, ensure_ascii=False, indent=2)
    out = Path(args.out) if args.out else Path("artifacts/llm-eval/aiow-style-report.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "runs": runs,
                "wins": wins,
                "win_rate": report["win_rate"],
                "ci95": report["ci95"],
                "avg_floor": report["avg_floor"],
                "act_survival": report["act_survival"],
                "top_cards": cards[:5],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
