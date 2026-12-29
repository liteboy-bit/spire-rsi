import json
import sys

path = sys.argv[1]
rows = [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]
count = 0
for row in rows:
    if row.get("kind") != "COMBAT":
        continue
    t = row.get("teacher_label", "")
    g = row.get("grid_label", "")
    if t.startswith("PLAY_CARD") and g.startswith("PLAY_CARD") and ("[Attack]" in t) and ("[Skill]" in g):
        count += 1
        if count > 40:
            break
        obs = row.get("observation", "")
        player = next((x for x in obs.splitlines() if x.startswith("PLAYER")), "")
        enemies = [x.strip() for x in obs.splitlines() if x.strip().startswith("creature#")]
        print(row.get("step"), "T:", t[:120], "| G:", g[:120], "| score", round(row.get("grid_score", 0), 2))
        print("  ", player)
        for enemy in enemies:
            print("  ", enemy[:180])
print("attack-vs-skill disagreements", count)
