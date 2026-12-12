import json
d = json.load(open("data/rorrapport_video/rorrapport_video_sft.json", encoding="utf-8"))
paths = sorted({v for r in d for v in r["videos"]})
with open("training/pin_rorrapport_video_list.txt", "w", encoding="utf-8") as fh:
    fh.write("\n".join(p.replace("/", "\\") for p in paths))
print("files to pin:", len(paths))
