"""Build Adobe Premiere Pro FCP7 XML (xmeml v4) and edit_summary.md from edit_plan.json."""

import argparse
import json
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.dom import minidom


def to_premiere_pathurl(win_path: str) -> str:
    posix = Path(win_path).as_posix()
    if len(posix) >= 2 and posix[1] == ":":
        drive = posix[0]
        rest = posix[2:]
        return f"file://localhost/{drive}%3a{urllib.parse.quote(rest, safe='/')}"
    return "file://localhost/" + urllib.parse.quote(posix.lstrip("/"), safe="/")


def sec_to_tc(sec: float) -> str:
    m = int(sec // 60)
    s = sec - m * 60
    return f"{m:02d}:{s:05.2f}"


def get_rate_tuple(meta: dict) -> tuple[str, str, float]:
    if "timebase" in meta and "ntsc" in meta and "fps_float" in meta:
        return str(meta["timebase"]), ("TRUE" if meta["ntsc"] else "FALSE"), float(meta["fps_float"])
    r = meta.get("r_frame_rate", "60000/1001")
    num, den = (int(x) for x in r.split("/")) if "/" in r else (int(round(float(r))), 1)
    fps = num / den
    ntsc = den == 1001
    tb = round(fps)
    return str(tb), ("TRUE" if ntsc else "FALSE"), fps


def add_rate(parent: ET.Element, timebase: str, ntsc: str) -> ET.Element:
    r = ET.SubElement(parent, "rate")
    ET.SubElement(r, "timebase").text = timebase
    ET.SubElement(r, "ntsc").text = ntsc
    return r


def add_file_element(parent: ET.Element, meta: dict, seen_files: set[str], include_audio: bool = True) -> None:
    fid = f"file-{meta['id']}"
    if fid in seen_files:
        ET.SubElement(parent, "file", {"id": fid})
        return
    seen_files.add(fid)

    tb, ntsc, _ = get_rate_tuple(meta)
    f_el = ET.SubElement(parent, "file", {"id": fid})
    ET.SubElement(f_el, "name").text = Path(meta["abs_path"]).name
    ET.SubElement(f_el, "pathurl").text = to_premiere_pathurl(meta["abs_path"])
    add_rate(f_el, tb, ntsc)
    ET.SubElement(f_el, "duration").text = str(meta["nb_frames"])

    tc = ET.SubElement(f_el, "timecode")
    add_rate(tc, tb, ntsc)
    ET.SubElement(tc, "string").text = meta.get("timecode_str", "00:00:00:00")
    ET.SubElement(tc, "frame").text = str(meta.get("timecode_frames_ndf", 0))
    ET.SubElement(tc, "displayformat").text = "NDF"

    media = ET.SubElement(f_el, "media")
    vid = ET.SubElement(media, "video")
    v_sc = ET.SubElement(vid, "samplecharacteristics")
    add_rate(v_sc, tb, ntsc)
    ET.SubElement(v_sc, "width").text = str(meta["width"])
    ET.SubElement(v_sc, "height").text = str(meta["height"])
    ET.SubElement(v_sc, "anamorphic").text = "FALSE"
    ET.SubElement(v_sc, "pixelaspectratio").text = "square"
    ET.SubElement(v_sc, "fielddominance").text = "none"

    if include_audio:
        aud = ET.SubElement(media, "audio")
        a_sc = ET.SubElement(aud, "samplecharacteristics")
        ET.SubElement(a_sc, "depth").text = "16"
        ET.SubElement(a_sc, "samplerate").text = str(meta.get("audio_sample_rate", 48000))
        ET.SubElement(aud, "channelcount").text = str(meta.get("audio_channels", 2))


def add_link(parent: ET.Element, v_id: str, a1_id: str, a2_id: str, clip_idx_str: str) -> None:
    for clip_id, mtype, t_idx, g_idx in [
        (v_id, "video", 1, 1),
        (a1_id, "audio", 1, 1),
        (a2_id, "audio", 2, 2),
    ]:
        lnk = ET.SubElement(parent, "link")
        ET.SubElement(lnk, "linkclipref").text = clip_id
        ET.SubElement(lnk, "mediatype").text = mtype
        ET.SubElement(lnk, "trackindex").text = str(t_idx)
        ET.SubElement(lnk, "clipindex").text = clip_idx_str
        ET.SubElement(lnk, "groupindex").text = str(g_idx)


def add_scale_filter(parent: ET.Element, scale_pct: float) -> None:
    flt = ET.SubElement(parent, "filter")
    eff = ET.SubElement(flt, "effect")
    ET.SubElement(eff, "name").text = "Basic Motion"
    ET.SubElement(eff, "effectid").text = "basic"
    ET.SubElement(eff, "effectcategory").text = "motion"
    ET.SubElement(eff, "effecttype").text = "motion"
    ET.SubElement(eff, "mediatype").text = "video"
    param = ET.SubElement(eff, "parameter")
    ET.SubElement(param, "parameterid").text = "scale"
    ET.SubElement(param, "name").text = "Scale"
    ET.SubElement(param, "valuemin").text = "0"
    ET.SubElement(param, "valuemax").text = "1000"
    ET.SubElement(param, "value").text = str(round(scale_pct, 2))


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Premiere Pro FCP7 XML from edit_plan.json.")
    parser.add_argument("--project-dir", required=True)
    parser.add_argument("--sequence-name", default="roughcut")
    parser.add_argument("--auto-scale", action="store_true", help="Attach Basic Motion scale filter when B-roll width differs from sequence width")
    args = parser.parse_args()

    root_dir = Path(args.project_dir).resolve()
    work_dir = root_dir / "work"
    out_dir = root_dir / "output"
    out_dir.mkdir(parents=True, exist_ok=True)

    meta_map = {m["id"]: m for m in json.loads((work_dir / "media_meta.json").read_text(encoding="utf-8"))}
    plan = json.loads((work_dir / "edit_plan.json").read_text(encoding="utf-8"))

    first_src_id = plan["v1_aroll"][0].get("source_id") or plan["aroll_source"]
    primary_meta = meta_map[first_src_id]
    seq_tb, seq_ntsc, fps = get_rate_tuple(primary_meta)
    seq_w = int(plan.get("width", primary_meta["width"]))
    seq_h = int(plan.get("height", primary_meta["height"]))

    v1_clips = []
    cur_f = 0
    for c in plan["v1_aroll"]:
        src_id = c.get("source_id") or plan["aroll_source"]
        am = meta_map[src_id]
        _, _, clip_fps = get_rate_tuple(am)
        in_f = max(0, round(c["in_sec"] * clip_fps))
        out_f = min(am["nb_frames"], round(c["out_sec"] * clip_fps))
        assert in_f < out_f, f"Invalid V1 cut #{c['index']}: {in_f} >= {out_f}"
        dur_f = out_f - in_f
        v1_clips.append(
            {
                "index": c["index"],
                "meta": am,
                "in_f": in_f,
                "out_f": out_f,
                "start_f": cur_f,
                "end_f": cur_f + dur_f,
                "text": c["text"],
            }
        )
        cur_f += dur_f
    total_seq_frames = cur_f

    v2_clips = []
    prev_v2_end = 0
    for b in plan.get("v2_broll", []):
        bm = meta_map[b["source_id"]]
        b_tb, b_ntsc, _ = get_rate_tuple(bm)
        same_rate = (b_tb == seq_tb and b_ntsc == seq_ntsc)
        clip_dur_seq_f = bm["nb_frames"] if same_rate else round(float(bm["duration"]) * fps)
        start_f = max(prev_v2_end, round(b["timeline_start_sec"] * fps))
        end_f = min(total_seq_frames, round(b["timeline_end_sec"] * fps))
        in_f = max(0, round(b["source_in_sec"] * fps))
        dur_f = end_f - start_f
        if dur_f <= 0:
            continue
        if in_f + dur_f > clip_dur_seq_f:
            dur_f = clip_dur_seq_f - in_f
            end_f = start_f + dur_f
        assert 0 <= in_f < in_f + dur_f <= clip_dur_seq_f, f"B-roll #{b['index']} out of bounds"
        prev_v2_end = end_f
        scale_pct = (seq_w / bm["width"]) * 100.0 if (args.auto_scale and bm["width"] != seq_w) else None
        v2_clips.append(
            {
                "index": b["index"],
                "source_id": b["source_id"],
                "meta": bm,
                "clip_dur_seq_f": clip_dur_seq_f,
                "in_f": in_f,
                "out_f": in_f + dur_f,
                "start_f": start_f,
                "end_f": end_f,
                "scale_pct": scale_pct,
                "reason": b.get("reason", ""),
            }
        )

    xmeml = ET.Element("xmeml", {"version": "4"})
    seq = ET.SubElement(xmeml, "sequence", {"id": "sequence-1"})
    ET.SubElement(seq, "name").text = args.sequence_name
    ET.SubElement(seq, "duration").text = str(total_seq_frames)
    add_rate(seq, seq_tb, seq_ntsc)

    tc = ET.SubElement(seq, "timecode")
    add_rate(tc, seq_tb, seq_ntsc)
    ET.SubElement(tc, "string").text = "00:00:00:00"
    ET.SubElement(tc, "frame").text = "0"
    ET.SubElement(tc, "displayformat").text = "NDF"

    media = ET.SubElement(seq, "media")
    video = ET.SubElement(media, "video")
    v_fmt = ET.SubElement(video, "format")
    v_sc = ET.SubElement(v_fmt, "samplecharacteristics")
    add_rate(v_sc, seq_tb, seq_ntsc)
    ET.SubElement(v_sc, "width").text = str(seq_w)
    ET.SubElement(v_sc, "height").text = str(seq_h)
    ET.SubElement(v_sc, "anamorphic").text = "FALSE"
    ET.SubElement(v_sc, "pixelaspectratio").text = "square"
    ET.SubElement(v_sc, "fielddominance").text = "none"

    seen_files: set[str] = set()

    # V1: A-roll
    track_v1 = ET.SubElement(video, "track")
    ET.SubElement(track_v1, "enabled").text = "TRUE"
    ET.SubElement(track_v1, "locked").text = "FALSE"
    for vc in v1_clips:
        idx = vc["index"]
        am = vc["meta"]
        tb, ntsc, _ = get_rate_tuple(am)
        v_id, a1_id, a2_id = f"clipitem-v1-{idx}", f"clipitem-a1-{idx}", f"clipitem-a2-{idx}"
        ci = ET.SubElement(track_v1, "clipitem", {"id": v_id})
        ET.SubElement(ci, "name").text = f"{am['id']}_{idx:02d}"
        ET.SubElement(ci, "enabled").text = "TRUE"
        ET.SubElement(ci, "duration").text = str(am["nb_frames"])
        add_rate(ci, tb, ntsc)
        ET.SubElement(ci, "start").text = str(vc["start_f"])
        ET.SubElement(ci, "end").text = str(vc["end_f"])
        ET.SubElement(ci, "in").text = str(vc["in_f"])
        ET.SubElement(ci, "out").text = str(vc["out_f"])
        add_file_element(ci, am, seen_files, include_audio=True)
        add_link(ci, v_id, a1_id, a2_id, str(idx))

    # V2: B-roll (video-only, if any)
    if v2_clips:
        track_v2 = ET.SubElement(video, "track")
        ET.SubElement(track_v2, "enabled").text = "TRUE"
        ET.SubElement(track_v2, "locked").text = "FALSE"
        for bc in v2_clips:
            idx = bc["index"]
            bm = bc["meta"]
            ci = ET.SubElement(track_v2, "clipitem", {"id": f"clipitem-v2-{idx}"})
            ET.SubElement(ci, "name").text = f"{bc['source_id']}_B{idx:02d}"
            ET.SubElement(ci, "enabled").text = "TRUE"
            ET.SubElement(ci, "duration").text = str(bc["clip_dur_seq_f"])
            add_rate(ci, seq_tb, seq_ntsc)
            ET.SubElement(ci, "start").text = str(bc["start_f"])
            ET.SubElement(ci, "end").text = str(bc["end_f"])
            ET.SubElement(ci, "in").text = str(bc["in_f"])
            ET.SubElement(ci, "out").text = str(bc["out_f"])
            add_file_element(ci, bm, seen_files, include_audio=True)
            if bc["scale_pct"] is not None:
                add_scale_filter(ci, bc["scale_pct"])

    # Audio A1/A2 Stereo linked to V1
    audio = ET.SubElement(media, "audio")
    ET.SubElement(audio, "numOutputChannels").text = "2"
    a_fmt = ET.SubElement(audio, "format")
    a_sc = ET.SubElement(a_fmt, "samplecharacteristics")
    ET.SubElement(a_sc, "depth").text = "16"
    ET.SubElement(a_sc, "samplerate").text = str(primary_meta.get("audio_sample_rate", 48000))

    for ch_idx, exploded_idx in [(1, 0), (2, 1)]:
        tr = ET.SubElement(
            audio, "track",
            {"currentExplodedTrackIndex": str(exploded_idx), "totalExplodedTrackCount": "2", "premiereTrackType": "Stereo"},
        )
        ET.SubElement(tr, "enabled").text = "TRUE"
        ET.SubElement(tr, "locked").text = "FALSE"
        ET.SubElement(tr, "outputchannelindex").text = str(ch_idx)
        for vc in v1_clips:
            idx = vc["index"]
            am = vc["meta"]
            tb, ntsc, _ = get_rate_tuple(am)
            v_id, a1_id, a2_id = f"clipitem-v1-{idx}", f"clipitem-a1-{idx}", f"clipitem-a2-{idx}"
            my_id = a1_id if ch_idx == 1 else a2_id
            ci = ET.SubElement(tr, "clipitem", {"id": my_id})
            ET.SubElement(ci, "name").text = f"{am['id']}_{idx:02d}"
            ET.SubElement(ci, "enabled").text = "TRUE"
            ET.SubElement(ci, "duration").text = str(am["nb_frames"])
            add_rate(ci, tb, ntsc)
            ET.SubElement(ci, "start").text = str(vc["start_f"])
            ET.SubElement(ci, "end").text = str(vc["end_f"])
            ET.SubElement(ci, "in").text = str(vc["in_f"])
            ET.SubElement(ci, "out").text = str(vc["out_f"])
            add_file_element(ci, am, seen_files, include_audio=True)
            st = ET.SubElement(ci, "sourcetrack")
            ET.SubElement(st, "mediatype").text = "audio"
            ET.SubElement(st, "trackindex").text = str(ch_idx)
            add_link(ci, v_id, a1_id, a2_id, str(idx))

    raw_xml = ET.tostring(xmeml, encoding="utf-8")
    pretty_xml = minidom.parseString(raw_xml).toprettyxml(indent="  ", encoding="utf-8").decode("utf-8")
    lines = pretty_xml.splitlines()
    if lines and lines[0].startswith("<?xml"):
        lines.insert(1, "<!DOCTYPE xmeml>")

    xml_path = out_dir / f"{args.sequence_name}_pr.xml"
    xml_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    md = [
        f"# {plan.get('topic', args.sequence_name)} — 粗剪时间线说明",
        "",
        f"- **工程文件**: `{xml_path.name}` ({fps:.2f} fps / {seq_w}×{seq_h})",
        f"- **总时长**: {total_seq_frames / fps:.2f}s ({total_seq_frames} frames)",
        f"- **V1 口播片段**: {len(v1_clips)} 段",
        f"- **V2 空镜片段**: {len(v2_clips)} 段（独立使用 {len(set(b['source_id'] for b in v2_clips))} 个不同空镜文件）",
        "",
        "## V1 口播精剪片段",
        "",
        "| # | 源文件 | 时间线区间 | 源素材 IN–OUT | 口播台词 |",
        "|---|---|---|---|---|",
    ]
    for vc in v1_clips:
        _, _, clip_fps = get_rate_tuple(vc["meta"])
        md.append(
            f"| {vc['index']:02d} | `{vc['meta']['id']}` | {sec_to_tc(vc['start_f']/fps)} – {sec_to_tc(vc['end_f']/fps)} | "
            f"{sec_to_tc(vc['in_f']/clip_fps)} – {sec_to_tc(vc['out_f']/clip_fps)} | {vc['text']} |"
        )
    if v2_clips:
        md.extend(["", "## V2 空镜落位表", "", "| # | 时间线区间 | 空镜素材 | 源素材 IN–OUT | 落位依据 |", "|---|---|---|---|---|"])
        for bc in v2_clips:
            md.append(
                f"| {bc['index']:02d} | {sec_to_tc(bc['start_f']/fps)} – {sec_to_tc(bc['end_f']/fps)} | "
                f"`{bc['source_id']}` | {sec_to_tc(bc['in_f']/fps)} – {sec_to_tc(bc['out_f']/fps)} | {bc['reason']} |"
            )
    summary_path = out_dir / "edit_summary.md"
    summary_path.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Generated {xml_path} and {summary_path}")


if __name__ == "__main__":
    main()
