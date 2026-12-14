"""Merge broll_batch_*.json files into work/broll_index.json and validate bounds."""

import argparse
import json
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Merge and validate B-roll batch indexes.")
    parser.add_argument("--project-dir", required=True)
    args = parser.parse_args()

    work = Path(args.project_dir).resolve() / "work"
    meta = {m["id"]: m for m in json.loads((work / "media_meta.json").read_text(encoding="utf-8"))}
    expected_ids = sorted(k for k, v in meta.items() if v["role"] == "broll")

    merged = []
    for p in sorted(work.glob("broll_batch_*.json")):
        merged.extend(json.loads(p.read_text(encoding="utf-8")))

    merged_map = {x["id"]: x for x in merged}
    missing = set(expected_ids) - set(merged_map.keys())
    assert not missing, f"Missing B-roll IDs in batch files: {sorted(missing)}"

    total_segs = 0
    for bid in expected_ids:
        item = merged_map[bid]
        dur = float(meta[bid]["duration"])
        item["duration_sec"] = dur
        for seg in item.get("usable_segments", []):
            seg["start_sec"] = max(0.0, float(seg["start_sec"]))
            seg["end_sec"] = min(round(dur, 3), float(seg["end_sec"]))
            assert 0 <= seg["start_sec"] < seg["end_sec"] <= dur, f"Invalid segment in {bid}: {seg} (dur={dur})"
            total_segs += 1

    ordered = [merged_map[bid] for bid in expected_ids]
    out_path = work / "broll_index.json"
    out_path.write_text(json.dumps(ordered, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"MERGED {len(ordered)} B-roll clips, {total_segs} usable segments -> {out_path}")


if __name__ == "__main__":
    main()
