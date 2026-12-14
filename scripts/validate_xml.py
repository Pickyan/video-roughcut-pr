"""Validate Premiere Pro FCP7 XML timeline integrity, media paths, frame bounds, proxies, and optional SRT."""

import argparse
import re
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path

MAX_PROXY_BYTES = 100 * 1024 * 1024


def unquote_file_url(url: str) -> Path:
    assert url.startswith("file://localhost/"), f"Unexpected pathurl format: {url}"
    return Path(urllib.parse.unquote(url[len("file://localhost/") :]))


def validate_srt(path: Path, expected_max_sec: float) -> int:
    assert path.exists(), f"Missing SRT file: {path}"
    txt = path.read_text(encoding="utf-8")
    blocks = [b.strip() for b in re.split(r"\r?\n\r?\n", txt.strip()) if b.strip()]
    assert len(blocks) > 0, f"Empty SRT: {path}"
    prev_end = -1.0
    for idx, blk in enumerate(blocks, start=1):
        lines = blk.splitlines()
        assert int(lines[0].strip()) == idx, f"SRT index mismatch at {idx}"
        m = re.match(r"(\d{2}):(\d{2}):(\d{2}),(\d{3}) --> (\d{2}):(\d{2}):(\d{2}),(\d{3})", lines[1].strip())
        assert m, f"Invalid SRT timestamp at #{idx}: {lines[1]}"
        h1, m1, s1, ms1, h2, m2, s2, ms2 = map(int, m.groups())
        t1 = h1 * 3600 + m1 * 60 + s1 + ms1 / 1000.0
        t2 = h2 * 3600 + m2 * 60 + s2 + ms2 / 1000.0
        assert prev_end <= t1 < t2, f"SRT overlap/order error at #{idx}: {t1}..{t2} after {prev_end}"
        prev_end = t2
    assert prev_end <= expected_max_sec + 1.0, f"SRT exceeds timeline end: {prev_end} > {expected_max_sec}"
    return len(blocks)


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate exported Premiere XML and optional SRT.")
    parser.add_argument("--project-dir", required=True)
    parser.add_argument("--media-root", default=None, help="Optional raw media root directory when project-dir is an isolated cache folder")
    parser.add_argument("--sequence-name", default="roughcut")
    parser.add_argument("--check-srt", action="store_true")
    parser.add_argument("--check-zero-jump-cuts", action="store_true", help="Assert that every V1 cut boundary is covered or aligned by V2 B-roll")
    parser.add_argument("--skip-proxy-check", action="store_true")
    args = parser.parse_args()

    root_dir = Path(args.project_dir).resolve()
    media_root = Path(args.media_root).resolve() if args.media_root else root_dir
    xml_path = root_dir / "output" / f"{args.sequence_name}_pr.xml"
    assert xml_path.exists(), f"Missing XML: {xml_path}"

    tree = ET.parse(xml_path)
    root = tree.getroot()
    assert root.tag == "xmeml", f"Root tag is {root.tag}"

    seq = root.find("sequence")
    assert seq is not None
    seq_dur = int(seq.findtext("duration"))
    tb = int(seq.findtext("rate/timebase"))
    ntsc = seq.findtext("rate/ntsc") == "TRUE"
    fps = (tb * 1000 / 1001.0) if ntsc else float(tb)

    file_defs: dict[str, dict] = {}
    for f_el in root.findall(".//file"):
        fid = f_el.get("id")
        assert fid, "Missing file id"
        pathurl = f_el.findtext("pathurl")
        if pathurl is not None:
            assert fid not in file_defs, f"Duplicate full <file id='{fid}'>"
            disk_path = unquote_file_url(pathurl)
            assert disk_path.exists(), f"Missing source file on disk: {disk_path}"
            assert str(disk_path.resolve()).lower().startswith(str(media_root).lower()), f"File outside media_root: {disk_path}"
            f_tb = int(f_el.findtext("rate/timebase"))
            f_ntsc = f_el.findtext("rate/ntsc") == "TRUE"
            f_fps = (f_tb * 1000 / 1001.0) if f_ntsc else float(f_tb)
            f_dur = int(f_el.findtext("duration"))
            file_defs[fid] = {"path": disk_path, "duration": f_dur, "dur_sec": f_dur / f_fps}

    for f_el in root.findall(".//file"):
        assert f_el.get("id") in file_defs, f"Undefined file id: {f_el.get('id')}"

    v_tracks = seq.findall("media/video/track")
    a_tracks = seq.findall("media/audio/track")
    assert len(v_tracks) in (1, 2), f"Expected 1 or 2 video tracks, got {len(v_tracks)}"
    assert len(a_tracks) == 2, f"Expected 2 audio tracks, got {len(a_tracks)}"

    all_clip_ids: set[str] = set()

    def parse_track(tr: ET.Element) -> list[dict]:
        items = []
        for ci in tr.findall("clipitem"):
            cid = ci.get("id")
            assert cid and cid not in all_clip_ids, f"Duplicate or missing clipitem id: {cid}"
            all_clip_ids.add(cid)
            fid = ci.find("file").get("id")
            ci_tb = int(ci.findtext("rate/timebase"))
            ci_ntsc = ci.findtext("rate/ntsc") == "TRUE"
            ci_fps = (ci_tb * 1000 / 1001.0) if ci_ntsc else float(ci_tb)
            c_dur = int(ci.findtext("duration"))
            s_f, e_f = int(ci.findtext("start")), int(ci.findtext("end"))
            i_f, o_f = int(ci.findtext("in")), int(ci.findtext("out"))
            assert 0 <= i_f < o_f <= c_dur, f"{cid}: in/out ({i_f},{o_f}) out of clip dur {c_dur}"
            assert (o_f / ci_fps) <= file_defs[fid]["dur_sec"] + 0.05, f"{cid}: real-time out {o_f/ci_fps:.2f}s exceeds file dur {file_defs[fid]['dur_sec']:.2f}s"
            assert 0 <= s_f < e_f <= seq_dur, f"{cid}: start/end ({s_f},{e_f}) out of seq dur {seq_dur}"
            assert (o_f - i_f) == (e_f - s_f) > 0, f"{cid}: duration mismatch"
            items.append({"id": cid, "fid": fid, "start": s_f, "end": e_f, "in": i_f, "out": o_f})
        return items

    v1 = parse_track(v_tracks[0])
    v2 = parse_track(v_tracks[1]) if len(v_tracks) == 2 else []
    a1 = parse_track(a_tracks[0])
    a2 = parse_track(a_tracks[1])

    cur = 0
    for c in v1:
        assert c["start"] == cur, f"V1 gap/overlap at {c['id']}: expected {cur}, got {c['start']}"
        cur = c["end"]
    assert cur == seq_dur, f"V1 end {cur} != seq duration {seq_dur}"

    prev_end = 0
    for c in v2:
        assert c["start"] >= prev_end, f"V2 overlap at {c['id']}: {c['start']} < {prev_end}"
        prev_end = c["end"]

    assert len(v1) == len(a1) == len(a2)
    for vc, a1c, a2c in zip(v1, a1, a2):
        for k in ("start", "end", "in", "out"):
            assert vc[k] == a1c[k] == a2c[k], f"AV mismatch on {vc['id']} field {k}"

    for ref in root.findall(".//link/linkclipref"):
        assert ref.text in all_clip_ids, f"Broken linkclipref: {ref.text}"

    if not args.skip_proxy_check:
        proxies = list((root_dir / "proxies").rglob("*.mp4"))
        assert proxies, f"No proxies found under {root_dir / 'proxies'}"
        for p in proxies:
            assert p.stat().st_size < MAX_PROXY_BYTES, f"Proxy >= 100MB: {p}"

    srt_msg = ""
    if args.check_srt:
        srt_cnt = validate_srt(root_dir / "output" / f"{args.sequence_name}.srt", seq_dur / fps)
        srt_msg = f" | SRT cues={srt_cnt}"

    v2_frames = sum(c["end"] - c["start"] for c in v2)
    unique_broll = len(set(c["fid"] for c in v2))
    exposed_msg = ""
    if args.check_zero_jump_cuts:
        v1_boundaries = [c["end"] for c in v1[:-1]]
        exposed = [bf for bf in v1_boundaries if not any(b["start"] - 1 <= bf <= b["end"] + 1 for b in v2)]
        assert not exposed, f"Exposed V1 jump cuts found at frames: {exposed}"
        exposed_msg = f"\nExposed V1 jumps  : 0 / {len(v1_boundaries)}"
    print("VALIDATION PASSED")
    print(f"Sequence duration : {seq_dur / fps:.2f}s ({seq_dur} frames @ {fps:.2f}fps){srt_msg}")
    print(f"V1 A-roll clips   : {len(v1)}")
    print(f"V2 B-roll clips   : {len(v2)} (unique B-roll files used: {unique_broll})")
    print(f"B-roll coverage   : {v2_frames / seq_dur * 100:.1f}%{exposed_msg}")


if __name__ == "__main__":
    main()
