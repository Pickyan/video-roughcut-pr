"""Transcribe all A-roll videos using locally cached faster-whisper + 20ms RMS silence map."""

import argparse
import json
import subprocess
import wave
from pathlib import Path

import numpy as np
from faster_whisper import WhisperModel


def extract_wav(src_mp4: Path, wav_path: Path) -> None:
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(src_mp4), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav_path)],
        check=True,
    )


def compute_quiet_spans(wav_path: Path, frame_ms: int = 20, threshold_db: float = -42.0) -> list[list[float]]:
    with wave.open(str(wav_path), "rb") as wf:
        sr = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    step = int(sr * frame_ms / 1000)
    quiet_spans: list[list[float]] = []
    in_quiet = False
    q_start = 0.0
    for idx in range(0, len(samples), step):
        chunk = samples[idx : idx + step]
        if len(chunk) == 0:
            continue
        rms = float(np.sqrt(np.mean(chunk * chunk)))
        db = float(20.0 * np.log10(max(rms, 1e-6)))
        t0 = round(idx / sr, 3)
        if db < threshold_db:
            if not in_quiet:
                in_quiet = True
                q_start = t0
        else:
            if in_quiet:
                if t0 - q_start >= 0.15:
                    quiet_spans.append([round(q_start, 3), round(t0, 3)])
                in_quiet = False
    return quiet_spans


def load_whisper_model() -> tuple[WhisperModel, str]:
    candidates = [
        ("mobiuslabsgmbh/faster-whisper-large-v3-turbo", "cuda", "float16"),
        ("Systran/faster-whisper-small", "cuda", "float16"),
        ("Systran/faster-whisper-small", "cpu", "int8"),
    ]
    last_err = None
    for model_id, device, compute_type in candidates:
        try:
            model = WhisperModel(model_id, device=device, compute_type=compute_type, local_files_only=True)
            return model, f"{model_id} ({device}/{compute_type})"
        except Exception as exc:
            last_err = exc
    raise RuntimeError(f"Failed to load local faster-whisper model: {last_err}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Transcribe all A-roll files in media_meta.json.")
    parser.add_argument("--project-dir", required=True)
    parser.add_argument("--language", default="zh")
    args = parser.parse_args()

    work_dir = Path(args.project_dir).resolve() / "work"
    meta_list = json.loads((work_dir / "media_meta.json").read_text(encoding="utf-8"))
    arolls = [m for m in meta_list if m["role"] == "aroll"]
    assert arolls, "No A-roll files found in media_meta.json"

    model, model_desc = load_whisper_model()
    print(f"Loaded model: {model_desc}")

    for m in arolls:
        vid_id = m["id"]
        wav_path = work_dir / f"{vid_id}_audio.wav"
        extract_wav(Path(m["abs_path"]), wav_path)
        quiet_spans = compute_quiet_spans(wav_path)

        segments_gen, info = model.transcribe(
            str(wav_path),
            language=args.language,
            word_timestamps=True,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 300},
        )
        segments = []
        readable = []
        for idx, seg in enumerate(segments_gen, start=1):
            words = [
                {"word": w.word, "start": round(float(w.start), 3), "end": round(float(w.end), 3), "prob": round(float(w.probability), 3)}
                for w in (seg.words or [])
            ]
            entry = {"id": idx, "start": round(float(seg.start), 3), "end": round(float(seg.end), 3), "text": seg.text.strip(), "words": words}
            segments.append(entry)
            readable.append(f"[{entry['start']:06.2f} - {entry['end']:06.2f}] (#{idx}) {entry['text']}")

        (work_dir / f"{vid_id}_transcript.json").write_text(
            json.dumps({"source_id": vid_id, "model": model_desc, "duration": round(float(info.duration), 3), "segments": segments, "quiet_spans_below_42db": quiet_spans}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        (work_dir / f"{vid_id}_transcript_readable.txt").write_text("\n".join(readable) + "\n", encoding="utf-8")
        print(f"[{vid_id}] transcribed {len(segments)} segments")


if __name__ == "__main__":
    main()
