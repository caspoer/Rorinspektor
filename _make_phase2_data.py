import json
import random
from pathlib import Path

data_dir = Path(r"C:\rorinspektor-training\data")
lines = [json.loads(l) for l in open(data_dir / "vlm_sft.jsonl", encoding="utf-8")]

report_lines = [l for l in lines if l["images"][0].startswith("images/report_")]
normal_lines = [l for l in lines if l["images"][0].startswith("images/normal_") or l["images"][0].startswith("images/vidnormal_")]

seen = set()
report_unique = []
for l in report_lines:
    if l["images"][0] not in seen:
        seen.add(l["images"][0])
        report_unique.append(l)

seen2 = set()
normal_unique = []
for l in normal_lines:
    if l["images"][0] not in seen2:
        seen2.add(l["images"][0])
        normal_unique.append(l)

random.seed(0)
random.shuffle(normal_unique)
normal_subset = normal_unique[:150]  # scaled up a bit given the larger report set this time

phase2 = report_unique * 4 + normal_subset * 2
random.shuffle(phase2)

out_path = data_dir / "vlm_phase2.jsonl"
with open(out_path, "w", encoding="utf-8") as f:
    for l in phase2:
        f.write(json.dumps(l, ensure_ascii=False) + "\n")

print(f"Phase 2 data: {len(report_unique)} unike rapportfunn x4 + {len(normal_subset)} normal x2 = {len(phase2)} totalt")
print(f"Skrevet til {out_path}")
