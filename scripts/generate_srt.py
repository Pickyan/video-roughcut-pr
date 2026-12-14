"""Generate timeline-aligned proofread SRT subtitles for single or multi-file A-roll."""

import argparse
import json
import re
from pathlib import Path


def fmt_srt_time(sec: float) -> str:
    ms = max(0, round(sec * 1000))
    hh = ms // 3600000
    ms %= 3600000
    mm = ms // 60000
    ms %= 60000
    ss = ms // 1000
    ms %= 1000
    return f"{hh:02d}:{mm:02d}:{ss:02d},{ms:03d}"


def get_fps(meta: dict) -> float:
    if "fps_float" in meta:
        return float(meta["fps_float"])
    r = meta.get("r_frame_rate", "60000/1001")
    num, den = (int(x) for x in r.split("/")) if "/" in r else (int(round(float(r))), 1)
    return num / den


def split_clauses(text: str, max_chars: int = 17) -> list[str]:
    raw_parts = [p.strip() for p in re.split(r"[，。？！：；、]+", text) if p.strip()]
    clauses: list[str] = []
    for part in raw_parts:
        while len(part) > max_chars:
            cut = min(max_chars, max(8, len(part) // 2 + 2))
            clauses.append(part[:cut].strip())
            part = part[cut:].strip()
        if part:
            clauses.append(part)
    return clauses


def clip_spoken_span(transcript: dict, src_in: float, src_out: float) -> tuple[float, float]:
    words = []
    for seg in transcript["segments"]:
        for w in seg.get("words", []):
            if w["end"] >= src_in - 0.05 and w["start"] <= src_out + 0.05:
                words.append(w)
    if not words:
        return src_in + 0.05, src_out - 0.05
    first_w = max(src_in, words[0]["start"])
    last_w = min(src_out, words[-1]["end"])
    if last_w - first_w < 0.3:
        return src_in + 0.05, src_out - 0.05
    return first_w, last_w


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate proofread SRT subtitles aligned to edit_plan.json.")
    parser.add_argument("--project-dir", required=True)
    parser.add_argument("--sequence-name", default="roughcut")
    parser.add_argument("--max-chars", type=int, default=17)
    args = parser.parse_args()

    root_dir = Path(args.project_dir).resolve()
    work_dir = root_dir / "work"
    out_dir = root_dir / "output"
    out_dir.mkdir(parents=True, exist_ok=True)

    plan = json.loads((work_dir / "edit_plan.json").read_text(encoding="utf-8"))
    meta_map = {m["id"]: m for m in json.loads((work_dir / "media_meta.json").read_text(encoding="utf-8"))}
    transcript_cache: dict[str, dict] = {}

    srt_entries: list[tuple[float, float, str]] = []
    cur_f = 0
    prev_end = 0.0

    for c in plan["v1_aroll"]:
        src_id = c.get("source_id") or plan["aroll_source"]
        am = meta_map[src_id]
        fps = get_fps(am)
        if src_id not in transcript_cache:
            transcript_cache[src_id] = json.loads((work_dir / f"{src_id}_transcript.json").read_text(encoding="utf-8"))

        in_f = max(0, round(c["in_sec"] * fps))
        out_f = min(am["nb_frames"], round(c["out_sec"] * fps))
        tl_start = cur_f / fps
        tl_end = (cur_f + (out_f - in_f)) / fps
        cur_f += out_f - in_f

        src_in_actual = in_f / fps
        src_out_actual = out_f / fps
        sp_start, sp_end = clip_spoken_span(transcript_cache[src_id], src_in_actual, src_out_actual)
        local_start = max(prev_end, tl_start + max(0.0, sp_start - src_in_actual))
        local_end = min(tl_end, tl_start + max(0.2, sp_end - src_in_actual))
        if local_end <= local_start + 0.2:
            local_start, local_end = max(prev_end, tl_start), tl_end

        clauses = split_clauses(c["text"], max_chars=args.max_chars)
        total_weight = sum(max(1, len(cl)) for cl in clauses)
        span = local_end - local_start
        t_cur = local_start
        for idx, cl in enumerate(clauses):
            w = max(1, len(cl))
            dur = span * (w / total_weight) if idx < len(clauses) - 1 else (local_end - t_cur)
            t_next = min(local_end, t_cur + max(0.25, dur))
            if t_next > t_cur + 0.05:
                srt_entries.append((t_cur, t_next, cl))
                prev_end = t_next
            t_cur = t_next

    lines = [f"{idx}\n{fmt_srt_time(s)} --> {fmt_srt_time(e)}\n{txt}\n" for idx, (s, e, txt) in enumerate(srt_entries, start=1)]
    srt_path = out_dir / f"{args.sequence_name}.srt"
    srt_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"Generated {len(srt_entries)} SRT cues (end={srt_entries[-1][1]:.2f}s) -> {srt_path}")


if __name__ == "__main__":
    main()
