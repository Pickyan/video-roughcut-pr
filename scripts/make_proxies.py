"""Probe exact metadata for all source media and batch-compress <100MB proxy videos."""

import argparse
import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

MAX_PROXY_BYTES = 100 * 1024 * 1024


def parse_rate(rate_str: str) -> tuple[int, bool, float]:
    """Return (timebase_int, is_ntsc, fps_float) from ffprobe r_frame_rate."""
    if "/" in rate_str:
        num_s, den_s = rate_str.split("/", 1)
        num, den = int(num_s), int(den_s)
    else:
        num, den = int(round(float(rate_str))), 1
    fps = num / den
    ntsc = den == 1001
    timebase = round(fps) if ntsc else int(round(fps))
    return timebase, ntsc, fps


def parse_ndf_timecode(tc_str: str | None, timebase: int) -> int:
    if not tc_str:
        return 0
    parts = tc_str.replace(";", ":").split(":")
    if len(parts) != 4:
        return 0
    hh, mm, ss, ff = (int(p) for p in parts)
    return ((hh * 3600 + mm * 60 + ss) * timebase) + ff


def probe_file(path: Path) -> dict:
    out = subprocess.check_output(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration:format_tags=timecode:stream=codec_type,width,height,r_frame_rate,nb_frames,sample_rate,channels:stream_tags=timecode",
            "-of", "json", str(path),
        ],
        text=True, encoding="utf-8",
    )
    data = json.loads(out)
    v_stream = next(s for s in data["streams"] if s["codec_type"] == "video")
    a_streams = [s for s in data["streams"] if s["codec_type"] == "audio"]
    dur = float(data["format"]["duration"])
    r_rate = v_stream["r_frame_rate"]
    timebase, ntsc, fps_float = parse_rate(r_rate)
    nb_frames = int(v_stream["nb_frames"]) if v_stream.get("nb_frames") else round(dur * fps_float)
    tc_str = data.get("format", {}).get("tags", {}).get("timecode") or next(
        (s.get("tags", {}).get("timecode") for s in data["streams"] if s.get("tags", {}).get("timecode")),
        "00:00:00:00",
    )
    return {
        "width": int(v_stream["width"]),
        "height": int(v_stream["height"]),
        "r_frame_rate": r_rate,
        "timebase": timebase,
        "ntsc": ntsc,
        "fps_float": fps_float,
        "nb_frames": nb_frames,
        "duration": dur,
        "audio_sample_rate": int(a_streams[0]["sample_rate"]) if a_streams else 48000,
        "audio_channels": int(a_streams[0]["channels"]) if a_streams else 2,
        "timecode_str": tc_str,
        "timecode_frames_ndf": parse_ndf_timecode(tc_str, timebase),
    }


def probe_duration(path: Path) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        text=True, encoding="utf-8",
    )
    return float(out.strip())


def compress_one(item: dict) -> tuple[str, bool, str]:
    src = Path(item["abs_path"])
    dst = Path(item["proxy_path"])
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() and dst.stat().st_size > 0:
        return item["id"], True, "skipped (already exists)"

    is_aroll = item["role"] == "aroll"
    fps = "24" if is_aroll else "15"
    ab = "96k" if is_aroll else "48k"

    base_in = ["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vf", "scale=640:-2", "-r", fps, "-pix_fmt", "yuv420p"]
    audio_out = ["-c:a", "aac", "-b:a", ab, "-ac", "1", "-movflags", "+faststart", str(dst)]

    nvenc_cmd = base_in + ["-c:v", "h264_nvenc", "-preset", "p1", "-rc", "vbr", "-cq", "32", "-maxrate", "800k", "-bufsize", "1600k"] + audio_out
    res = subprocess.run(nvenc_cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode == 0 and dst.exists() and dst.stat().st_size > 0:
        return item["id"], True, f"nvenc ({dst.stat().st_size / (1024*1024):.2f} MB)"

    if dst.exists():
        dst.unlink()
    x264_cmd = base_in + ["-c:v", "libx264", "-preset", "veryfast", "-crf", "30", "-maxrate", "800k", "-bufsize", "1600k"] + audio_out
    res2 = subprocess.run(x264_cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res2.returncode == 0 and dst.exists() and dst.stat().st_size > 0:
        return item["id"], True, f"x264 fallback ({dst.stat().st_size / (1024*1024):.2f} MB)"

    return item["id"], False, f"FAILED: {res.stderr[:200]} | {res2.stderr[:200]}"


def main() -> None:
    parser = argparse.ArgumentParser(description="Probe metadata and compress <100MB proxies.")
    parser.add_argument("--project-dir", required=True)
    parser.add_argument("--skip-broll", action="store_true", help="Only compress A-roll proxies")
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()

    root = Path(args.project_dir).resolve()
    work_dir = root / "work"
    proxies_dir = root / "proxies"
    scan_path = work_dir / "project_scan.json"
    if not scan_path.exists():
        raise FileNotFoundError(f"Missing {scan_path}. Run scan_project.py first.")
    scan = json.loads(scan_path.read_text(encoding="utf-8"))

    items: list[dict] = []
    for role, file_list in [("aroll", scan["aroll_files"]), ("broll", scan["broll_files"])]:
        for f_str in file_list:
            p = Path(f_str)
            meta = probe_file(p)
            proxy_path = proxies_dir / role / f"{p.stem}_proxy.mp4"
            items.append(
                {
                    "id": p.stem,
                    "role": role,
                    "abs_path": str(p),
                    "rel_path": os.path.relpath(p, root),
                    "proxy_path": str(proxy_path),
                    **meta,
                }
            )

    (work_dir / "media_meta.json").write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Probed {len(items)} files -> {work_dir / 'media_meta.json'}")

    to_compress = [it for it in items if not (args.skip_broll and it["role"] == "broll")]
    failures = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futs = {pool.submit(compress_one, it): it for it in to_compress}
        for fut in as_completed(futs):
            vid_id, ok, msg = fut.result()
            print(f"[{vid_id}] {msg}")
            if not ok:
                failures.append((vid_id, msg))
    if failures:
        raise RuntimeError(f"Compression failures: {failures}")

    max_mb, max_diff = 0.0, 0.0
    for it in to_compress:
        p = Path(it["proxy_path"])
        sz = p.stat().st_size
        assert sz < MAX_PROXY_BYTES, f"Proxy exceeds 100MB: {p}"
        max_mb = max(max_mb, sz / (1024 * 1024))
        pdur = probe_duration(p)
        diff = abs(pdur - it["duration"])
        max_diff = max(max_diff, diff)
        assert diff <= 0.5, f"Duration mismatch for {it['id']}: orig={it['duration']} proxy={pdur}"

    print(f"ALL {len(to_compress)} PROXIES VERIFIED: max_size={max_mb:.2f} MB, max_dur_diff={max_diff:.3f}s")


if __name__ == "__main__":
    main()
