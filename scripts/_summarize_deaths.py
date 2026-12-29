import json
import re
import sys
from collections import Counter
from pathlib import Path

directory = Path(sys.argv[1])
rows_by_seed = {}
for path in sorted(directory.glob("seed-*.jsonl")):
    rows = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if rows:
        rows_by_seed[path.stem] = rows

for seed, rows in rows_by_seed.items():
    last = rows[-1]
    obs = last.get("public_observation", "")
    player = next((x for x in obs.splitlines() if x.startswith("PLAYER")), "")
    enemies = [x.strip() for x in obs.splitlines() if x.strip().startswith("creature#")]
    print(seed, "floor", last.get("total_floor"), "step", last.get("step"), "kind", last.get("kind"))
    print("  action:", last.get("label", "")[:160])
    print("  ", player)
    print("  ", " | ".join(enemies)[:300])

print()
print("last action verb counts", Counter(str(r[-1].get("label", "")).split()[0] for r in rows_by_seed.values()))
