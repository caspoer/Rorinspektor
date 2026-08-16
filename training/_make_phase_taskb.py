import json
import random
from pathlib import Path

data_dir = Path(r"C:\rorinspektor-training\data")

task_b = [json.loads(l) for l in open(data_dir / "report_examples.jsonl", encoding="utf-8")]
task_a = [json.loads(l) for l in open(data_dir / "vlm_phase2.jsonl", encoding="utf-8")]

# Dedup task_a (it was already oversampled)
seen = set()
task_a_unique = []
for l in task_a:
    key = l["images"][0] if l["images"] else None
    if key and key not in seen:
        seen.add(key)
        task_a_unique.append(l)

random.seed(0)
combined = task_b * 3 + task_a_unique  # keep Task A skill alive while teaching Task B
random.shuffle(combined)

out_path = data_dir / "vlm_taskb.jsonl"
with open(out_path, "w", encoding="utf-8") as f:
    for l in combined:
        f.write(json.dumps(l, ensure_ascii=False) + "\n")

print(f"Task B: {len(task_b)} x3 = {len(task_b)*3}  +  Task A (repeat): {len(task_a_unique)}  =  {len(combined)} totalt")
print(f"Skrevet til {out_path}")
