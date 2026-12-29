import json
import sys

path = sys.argv[1]
rows = [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]
for row in rows:
    kind = str(row.get("kind"))
    label = row.get("label", "")
    obs = row.get("public_observation", "")
    player = next((line for line in obs.splitlines() if line.startswith("PLAYER")), "")
    if kind in {"4", "5"} or label.startswith(("TRAVEL", "CHOOSE_OPTION", "PROCEED")):
        print(row.get("step"), kind, label)
        print("  ", player)
