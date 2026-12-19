"""Reopen all 30 release ZIPs and test each isolated evaluator with simulated votes.

From the repository root: python -B -m audit.verify_archives [dist]
Requires Python 3.11 and requirements.lock. Only byte-identical release files
are extracted or run; ballots and submissions stay in a temporary directory.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

from apau_transcription.__main__ import IDS, ROOT, digest, members, read, verify


def require(condition, context):
    if not condition:
        raise ValueError(context)


def extract(archives, tid, audience, target, hashes):
    name = f"{tid}-{audience}.zip"
    package = archives / audience / name
    checksum = package.with_suffix(".zip.sha256").read_text(encoding="ascii").split()
    require(checksum == [digest(package), name], f"Archive checksum mismatch: {name}")
    allowed = members(tid, audience)
    with zipfile.ZipFile(package) as z:
        require(z.namelist() == allowed, f"Unexpected members: {name}")
        for f in allowed:
            expected = f"tasks/{tid}/{f}"
            require(z.getinfo(f).file_size == (ROOT / expected).stat().st_size, expected)
            data = z.read(f)
            require(hashlib.sha256(data).hexdigest() == hashes[expected], expected)
            dest = target / f
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as out:
                out.write(data)
    return len(allowed)


def run(folder, *cmd):
    result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", *cmd],
                            cwd=folder, capture_output=True, text=True, encoding="utf8", timeout=60)
    if result.returncode:
        raise ValueError(f"{cmd}: {result.stderr[-500:]} {result.stdout[-500:]}")
    return result.stdout


def check_scoring(folder, tid):
    def score(sub, *options):
        d = json.loads(run(folder, "private/score.py", sub, *options))
        require(d["id"] == tid, tid)
        return d

    if tid.startswith("E"):
        run(folder, "input/check_midi.py", "private/reference/fixed.mid")
    for sample in ("positive", "negative"):
        shutil.copytree(ROOT / "examples" / tid / sample, folder / sample)
    pos = score("positive", "--out", "result.json", "--form", "blank.json")
    require(pos == read(folder / "result.json"), tid + " exported result")
    require(pos["status"] == "PENDING_REVIEW" and pos["program"] == 70 and
            pos["total"] is None and not pos["accepted"], tid + " positive")
    blank = read(folder / "blank.json")
    require(pos["binding"] == blank["binding"], tid + " ballot mismatch")

    # Synthetic votes exercise the export/merge format only, never real sign-off.
    for label in ("one", "two"):
        ballot = {"kind": "APAU-6.3-independent", "reviewer": "simulated-" + label,
                  "binding": blank["binding"], "votes": {
                      k: {item: {"vote": "TRUE", "reason": "Synthetic arithmetic check only"}
                          for item in ("hearing", "action")} for k in "ABCD"}}
        (folder / f"{label}.json").write_text(json.dumps(ballot), encoding="utf8")
    paired = score("positive", "--pair", "one.json", "two.json")
    require(paired["status"] == "SCORED" and paired["total"] == 100 and
            paired["review_awarded"] == 30 and paired["accepted"], tid + " simulated pair")
    neg = score("negative")
    require(neg["status"] == "REWORK" and neg["blockers"] and not neg["accepted"], tid + " negative")
    print(f"{tid}: 3 ZIPs OK | reference 70 pending | simulated 100 | negative {neg['program']} rework")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", type=Path, nargs="?", default=ROOT / "dist")
    args = parser.parse_args()
    hashes = verify()
    counts = dict(input=0, listener=0, evaluator=0)
    for tid in IDS:
        with tempfile.TemporaryDirectory() as tmp:
            for audience in counts:
                counts[audience] += extract(args.archives, tid, audience, Path(tmp) / audience, hashes)
            check_scoring(Path(tmp) / "evaluator", tid)
    require(counts == {"input": 74, "listener": 44, "evaluator": 234}, counts)
    print("OK: 30 archives. Members by audience:", counts)


if __name__ == "__main__":
    main()
