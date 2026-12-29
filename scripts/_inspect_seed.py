import json
import sys

path = sys.argv[1]
rows = [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]
for row in rows[-70:]:
    obs = row.get("public_observation", "")
    player = next((line for line in obs.splitlines() if line.startswith("PLAYER")), "")
    enemy = next((line for line in obs.splitlines() if line.strip().startswith("creature#")), "")
    print(row.get("step"), row.get("kind"), row.get("label"))
    print("  ", player)
    print("  ", enemy)
