import json
import sys

path = sys.argv[1]
floor = int(sys.argv[2]) if len(sys.argv) > 2 else 17
start = int(sys.argv[3]) if len(sys.argv) > 3 else 0
limit = int(sys.argv[4]) if len(sys.argv) > 4 else 200
rows = [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]
shown = 0
for row in rows:
    obs = row.get("observation", "")
    if f"floor={floor}/" not in obs:
        continue
    if row.get("kind") != "COMBAT":
        continue
    shown += 1
    if shown <= start:
        continue
    if shown > start + limit:
        break
    player = next((x for x in obs.splitlines() if x.startswith("PLAYER")), "")
    enemies = [x.strip() for x in obs.splitlines() if x.strip().startswith("creature#")]
    hand = []
    lines = obs.splitlines()
    for i, line in enumerate(lines):
        if line.strip() == "HAND":
            for item in lines[i + 1 :]:
                if not item.startswith("  card#"):
                    break
                hand.append(item.strip())
            break
    print(row.get("step"), "T", row.get("teacher_label", "")[:140], "| G", row.get("grid_label", "")[:140])
    print("  ", player)
    for enemy in enemies:
        print("  ", enemy[:200])
    print("   HAND", " || ".join(hand)[:800])
