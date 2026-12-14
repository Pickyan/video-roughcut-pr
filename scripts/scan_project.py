"""Discover A-roll, B-roll, and optional reference script (.docx/.txt/.md) in a project folder."""

import argparse
import json
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".mxf"}
SCRIPT_EXTS = {".docx", ".txt", ".md"}
AROLL_DIR_NAMES = {"口播", "aroll", "a-roll", "a_roll", "主讲"}
BROLL_DIR_NAMES = {"broll", "b-roll", "b_roll", "空镜", "素材", "画面"}
IGNORE_DIRS = {"work", "output", "proxies", "cache", "scripts", ".git", "__pycache__"}


def extract_docx_text(path: Path) -> str:
    """Extract paragraph text from a .docx file using pure Python stdlib."""
    with zipfile.ZipFile(path, "r") as zf:
        xml_bytes = zf.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    paras = []
    for p in root.findall(".//w:p", ns):
        texts = [t.text for t in p.findall(".//w:t", ns) if t.text]
        line = "".join(texts).strip()
        if line:
            paras.append(line)
    return "\n".join(paras)


def read_script_text(path: Path) -> str:
    if path.suffix.lower() == ".docx":
        return extract_docx_text(path)
    return path.read_text(encoding="utf-8", errors="replace").strip()


def find_media_files(directory: Path) -> list[str]:
    return sorted(
        str(p) for p in directory.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXTS
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Scan video project directory for A-roll, B-roll, and scripts.")
    parser.add_argument("--project-dir", required=True, help="Target video project root directory")
    parser.add_argument("--aroll-dir", default=None, help="Optional A-roll subdirectory name or path")
    parser.add_argument("--broll-dir", default=None, help="Optional B-roll subdirectory name or path")
    parser.add_argument("--script-file", default=None, help="Optional explicit reference script file path")
    parser.add_argument("--dry-run", action="store_true", help="Print scan summary without writing to disk")
    args = parser.parse_args()

    root = Path(args.project_dir).resolve()
    assert root.exists() and root.is_dir(), f"Project directory not found: {root}"

    aroll_files: list[str] = []
    broll_files: list[str] = []

    if args.aroll_dir:
        ad = Path(args.aroll_dir)
        ad = ad if ad.is_absolute() else root / ad
        aroll_files = find_media_files(ad)
    if args.broll_dir:
        bd = Path(args.broll_dir)
        bd = bd if bd.is_absolute() else root / bd
        broll_files = find_media_files(bd)

    for sub in sorted(root.iterdir()):
        if not sub.is_dir() or sub.name.lower() in IGNORE_DIRS:
            continue
        lname = sub.name.lower()
        if not aroll_files and lname in AROLL_DIR_NAMES:
            aroll_files = find_media_files(sub)
        elif not broll_files and lname in BROLL_DIR_NAMES:
            broll_files = find_media_files(sub)

    if not aroll_files:
        aroll_files = find_media_files(root)

    script_candidates: list[Path] = []
    if args.script_file:
        sf = Path(args.script_file)
        sf = sf if sf.is_absolute() else root / sf
        if sf.exists():
            script_candidates.append(sf)
    else:
        for p in sorted(root.rglob("*")):
            if any(part.lower() in IGNORE_DIRS for part in p.relative_to(root).parts):
                continue
            if p.is_file() and p.suffix.lower() in SCRIPT_EXTS and not p.name.startswith("~$"):
                script_candidates.append(p)

    chosen_script = script_candidates[0] if script_candidates else None
    script_text = read_script_text(chosen_script) if chosen_script else ""

    summary = {
        "project_dir": str(root),
        "aroll_count": len(aroll_files),
        "aroll_files": aroll_files,
        "broll_count": len(broll_files),
        "broll_files": broll_files,
        "script_candidates": [str(p) for p in script_candidates],
        "selected_script": str(chosen_script) if chosen_script else None,
        "script_char_count": len(script_text),
        "script_preview": script_text[:240],
    }

    if not args.dry_run:
        work_dir = root / "work"
        work_dir.mkdir(parents=True, exist_ok=True)
        (work_dir / "project_scan.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        if script_text:
            (work_dir / "reference_script.txt").write_text(script_text + "\n", encoding="utf-8")

    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
