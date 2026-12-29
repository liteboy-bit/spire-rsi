"""Small LLM-usability probe for concept explanations.

Pairs a winning and a losing run state from the validation seeds, then asks the
LLM which state is more likely to win, once with only the raw public summary and
once with the concept model's top concept signals.  This is a proxy for whether
the explanation is usable by an LLM, not a full strategic-plan evaluation.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

import numpy as np

from spire_rsi.baselines.spirenet import resolve_runtime_paths
from spire_rsi.config import load_config
from spire_rsi.llm.client import OpenAIChatClient
from spire_rsi.llm.run_concepts import encode_concepts
from spire_rsi.llm.run_state import run_state_from_summary
from spire_rsi.llm.spire_obs import PublicFrameRenderer


def _summary_text(summary: dict[str, Any]) -> str:
    cards = ", ".join(
        f"{item.get('name')} x{item.get('count', 1)}"
        for item in summary.get("cards", [])
    )
    relics = ", ".join(
        str(item.get("name")) for item in summary.get("relics", [])
    )
    potions = ", ".join(
        str(item.get("name")) for item in summary.get("potions", [])
    )
    return (
        f"HP {summary.get('hp')}/{summary.get('max_hp')}; "
        f"gold {summary.get('gold')}; act {summary.get('act_index')}; "
        f"floor {summary.get('total_floor')}; "
        f"deck {summary.get('deck_count')}; "
        f"relics: {relics or 'none'}; potions: {potions or 'none'}; "
        f"cards: {cards or 'none'}"
    )


def _top_concepts(
    row: dict[str, Any],
    payload: dict[str, Any],
    renderer: PublicFrameRenderer,
    top: int,
) -> str:
    state = run_state_from_summary(row["summary"])
    vector = encode_concepts(state, renderer)[0]
    mean = np.asarray(payload["mean"], dtype=np.float64)
    std = np.asarray(payload["std"], dtype=np.float64)
    weights = np.asarray(payload["weights"], dtype=np.float64)
    contributions = ((vector - mean) / std) * weights
    order = np.argsort(np.abs(contributions))[::-1][:top]
    names = payload["feature_names"]
    return ", ".join(
        f"{names[index]}={contributions[index]:+.3f}" for index in order
    )


def _choose(client: OpenAIChatClient, prompt: str) -> tuple[str | None, str]:
    text = ""
    for _attempt in range(2):
        response = client.chat(
            [
                {
                    "role": "system",
                    "content": (
                        "You compare two Slay the Spire 2 run states. One eventually "
                        "won, one eventually lost. Answer exactly A or B."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            max_tokens=1024,
            temperature=0.0,
            reasoning_effort="low",
        )
        text = response.text.strip()
        match = re.search(r"\b([AB])\b", text.upper())
        if match:
            return match.group(1), text
    return None, text


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--data", required=True)
    parser.add_argument("--val-seeds", nargs="+", type=int, required=True)
    parser.add_argument("--pairs", type=int, default=10)
    parser.add_argument("--top", type=int, default=5)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    payload = json.loads(Path(args.model).read_text(encoding="utf-8"))
    paths = resolve_runtime_paths(load_config())
    renderer = PublicFrameRenderer(paths)
    config = load_config()
    client = OpenAIChatClient(config.llm)

    rows_by_seed: dict[int, list[dict[str, Any]]] = {}
    with Path(args.data).open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            seed = int(row["seed"])
            if seed in set(args.val_seeds):
                rows_by_seed.setdefault(seed, []).append(row)

    wins = [
        seed for seed, rows in rows_by_seed.items() if int(rows[0]["win"]) == 1
    ]
    losses = [
        seed for seed, rows in rows_by_seed.items() if int(rows[0]["win"]) == 0
    ]
    pairs = []
    used_wins: set[int] = set()
    for loss_seed in sorted(losses):
        loss_row = rows_by_seed[loss_seed][-1]
        loss_floor = int(loss_row["summary"]["total_floor"])
        candidates = [seed for seed in wins if seed not in used_wins]
        if not candidates:
            break
        win_seed = min(
            candidates,
            key=lambda seed: abs(
                int(rows_by_seed[seed][-1]["summary"]["total_floor"])
                - loss_floor
            ),
        )
        used_wins.add(win_seed)
        pairs.append((win_seed, loss_seed))
        if len(pairs) >= args.pairs:
            break

    results = []
    without_correct = 0
    with_correct = 0
    for win_seed, loss_seed in pairs:
        win_row = rows_by_seed[win_seed][-1]
        loss_row = rows_by_seed[loss_seed][-1]
        raw_a = _summary_text(win_row["summary"])
        raw_b = _summary_text(loss_row["summary"])
        base_prompt = (
            "State A:\n"
            + raw_a
            + "\n\nState B:\n"
            + raw_b
            + "\n\nWhich state is more likely to be the winning run? "
            "Answer A or B."
        )
        base_choice, base_text = _choose(client, base_prompt)
        explanation_a = _top_concepts(win_row, payload, renderer, args.top)
        explanation_b = _top_concepts(loss_row, payload, renderer, args.top)
        explained_prompt = (
            "State A:\n"
            + raw_a
            + "\nModel concept signals A: "
            + explanation_a
            + "\n\nState B:\n"
            + raw_b
            + "\nModel concept signals B: "
            + explanation_b
            + "\n\nPositive concept signals are associated with higher win "
            "probability by the value model. Which state is more likely to be "
            "the winning run? Answer A or B."
        )
        explained_choice, explained_text = _choose(
            client, explained_prompt
        )
        without_correct += int(base_choice == "A")
        with_correct += int(explained_choice == "A")
        results.append(
            {
                "win_seed": win_seed,
                "loss_seed": loss_seed,
                "without_explanation": {
                    "choice": base_choice,
                    "correct": base_choice == "A",
                    "text": base_text,
                },
                "with_explanation": {
                    "choice": explained_choice,
                    "correct": explained_choice == "A",
                    "text": explained_text,
                },
            }
        )

    summary = {
        "pairs": len(results),
        "without_explanation_accuracy": (
            without_correct / len(results) if results else None
        ),
        "with_explanation_accuracy": (
            with_correct / len(results) if results else None
        ),
        "results": results,
        "note": (
            "This pairs final-ish validation states and is a usability proxy, "
            "not a full strategic-plan or win-rate evaluation."
        ),
    }
    text = json.dumps(summary, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
