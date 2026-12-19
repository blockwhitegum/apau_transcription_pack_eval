"""Verify the frozen release and create one ZIP per task and audience."""
import argparse
import hashlib
import json
import sys
import tempfile
import wave
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IDS = tuple(f"{kind}{n:02}" for kind in "UE" for n in range(1, 6))
MANIFEST = ROOT / "dist" / "manifest.json"
DOCS = {"听审工作台.html", "docs/APAU_扒谱任务书_v6.xlsx"}


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


VOICES = {
    "E01": ("Mallet", "Echo", "Lead"), "E02": ("Gtr", "Voice"),
    "E03": ("Kick", "Bass"), "E04": ("A", "B"),
    "E05": ("Gtr", "Bass", "Voice"), "U01": ("Inner", "Outer"), "U02": ("Bass", "Keys", "Top"),
}


def members(tid, audience):
    """No directory globbing: never ship submissions or filled review forms."""
    if tid not in IDS or audience not in ("input", "listener", "evaluator"):
        raise ValueError("Unknown task or audience")
    public = {"prompt.md", "answer_contract.json", "report_template.md", "mix.wav", "填写助手.html"}
    if tid in ("U05", "E02"):
        public.add("bed.wav")
    private = {"reference/report.md", "reviews_template.json", "rubric.json", "score.py",
               "selftest.json", "sources.json", "source_notes.csv", "复核记录.csv", "验收.md",
               "听审工作台.html", "独立核听.csv"}
    if tid in VOICES:
        public.add("take.wav")
        private.add("take_events.json")
        private.update(name + "_dry.wav" for name in VOICES[tid])
    if tid in ("E01", "E04", "U01", "U02"):
        public.add("roles.wav")
    if tid == "E04":
        public.add("stage.wav")
        private.update(["stage_A_dry.wav", "stage_B_dry.wav", "stage_events.json", "mic_changes.json"])
    if tid == "E03":
        private.update(["bass.wav", "drums.wav"])
    if tid.startswith("E"):
        public.update(["check_midi.py", "draft.mid"])
        private.update(["changes.csv", "reference/fixed.mid"])
    first = {"private/独立核听.csv", "private/混音首听.html"}
    if audience == "listener":
        return sorted(first | {f"input/{name}" for name in public if name.endswith(".wav")})
    files = {f"input/{name}" for name in public}
    if audience == "evaluator":
        files.update(f"private/{name}" for name in private)
        files.update(first)
    return sorted(files)


def verify():
    hashes = read(MANIFEST)
    expected = DOCS | {f"tasks/{t}/{n}" for t in IDS for n in members(t, "evaluator")}
    if set(hashes) != expected:
        raise ValueError(f"Manifest file set mismatch: {set(hashes) ^ expected}")
    for name, sha in hashes.items():
        path = ROOT / name
        if path.resolve() != path or not path.is_file() or digest(path) != sha:
            raise ValueError(f"Missing, redirected or modified: {name}")
    for t in IDS:
        base = ROOT / "tasks" / t
        info = read(base / "private" / "sources.json")
        rubric = read(base / "private" / "rubric.json")
        audio = {n for n in members(t, "evaluator") if n.endswith(".wav")}
        if rubric["id"] != t or rubric["sources"] != info["assets"]:
            raise ValueError(f"Source mismatch: {t}")
        def asset_path(item):
            prefix = "private/" if item["file"] in rubric.get("review_only", []) else "input/"
            return prefix + item["file"]
        if {asset_path(item) for item in info["assets"]} != audio:
            raise ValueError(f"Audio list mismatch: {t}")
        for item in info["assets"]:
            rel = f"tasks/{t}/{asset_path(item)}"
            with wave.open(str(ROOT / rel), "rb") as wav:
                fmt = (wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getnframes())
            if fmt != (item.get("channels", 2), item.get("bits", 24)//8, item["sr"], item["frames"]) or hashes[rel] != item["output_sha256"]:
                raise ValueError(f"Wrong PCM format, frame count or SHA-256: {rel}")
    print(f"OK: {len(hashes)} files | {len(IDS)} tasks | {sum(p.endswith('.wav') for p in hashes)} WAV | {sum(p.endswith('.mid') for p in hashes)} MIDI | 1 XLSX | {sum(p.endswith('.html') for p in hashes)} HTML")
    return hashes


def pack(tid, audience, hashes, output):
    names = members(tid, audience)
    prefix = f"tasks/{tid}/"
    target = output / f"{tid}-{audience}.zip"
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        temp = Path(tmp) / target.name
        with zipfile.ZipFile(temp, "w") as archive:
            for name in names:
                entry = zipfile.ZipInfo(name, (2026, 12, 19, 0, 0, 0))
                entry.create_system = 3
                entry.external_attr = 0o100644 << 16
                archive.writestr(entry, (ROOT / prefix / name).read_bytes(),
                                 compress_type=zipfile.ZIP_DEFLATED, compresslevel=3)
        with zipfile.ZipFile(temp) as archive:
            if archive.namelist() != names:
                raise ValueError(f"Wrong archive members: {target.name}")
            for name in names:
                # A complete read also verifies each ZIP member's CRC.
                with archive.open(name) as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() != hashes[prefix + name]:
                        raise ValueError(f"Digest mismatch: {tid} / {name}")
        temp.replace(target)
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="command", required=True)
    actions.add_parser("verify", help="Check file integrity and PCM parameters")
    export = actions.add_parser("pack", help="Build separate task archives in dist/")
    export.add_argument("--audience", choices=["input", "listener", "evaluator"], required=True)
    export.add_argument("--task", choices=IDS, help="One ID; default: all ten")
    args = parser.parse_args()
    hashes = verify()
    if args.command == "pack":
        output = ROOT / "dist" / args.audience
        if args.audience == "evaluator":
            print("PRIVATE: includes answers and scoring keys. Do not send to candidates.")
        elif args.audience == "listener":
            print("LISTENING ONLY: mixes, sound examples, listening form and blank log. No drafts or answers.")
        for tid in ([args.task] if args.task else IDS):
            path = pack(tid, args.audience, hashes, output)
            line = f"{digest(path)}  {path.name}\n"
            path.with_suffix(".zip.sha256").write_text(line, encoding="ascii", newline="\n")
            print(line, end="")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, zipfile.BadZipFile, wave.Error, EOFError) as exc:
        sys.exit(f"Verification failed: {exc}")
