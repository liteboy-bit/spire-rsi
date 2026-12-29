import json
import sys

path = sys.argv[1]
rows = [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]
for index, row in enumerate(rows):
    labels = " | ".join(item["label"] for item in row["rows"])
    if "HP 6/" not in labels and "HP 7/" not in labels and "HP 8/" not in labels:
        continue
    print("ROW", index)
    for item in row["rows"]:
        print(f"  {item['score']:.3f} {item['reason']} {item['label']}")
