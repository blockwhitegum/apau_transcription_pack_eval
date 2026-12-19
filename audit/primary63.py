"""Review-side cross-checks of frozen project event exports against PCM and cue sheets.

Not a listener study and not a reconstruction of the full original RPPs.
Usage: python -B audit/primary63.py --output work/primary63.json
"""
import argparse
import csv
import json
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import signal

TASKS = Path(__file__).resolve().parents[1] / "tasks"
# In Ax, Ay, Bx, By, Cx, Cy, Dx, Dy order. These are project track labels,
# NOT an inference from the audio, and deliberately not used by estimators.
LINES = {
    "U01": ["A05  VIOLIN 1", "A07  VIOLA", "A05  VIOLIN 1", "A06  VIOLIN 2",
            "A03  A.PIANO", "A06  VIOLIN 2", "A03  A.PIANO", "A08  CELLO"],
    "U02": ["A04  VOCAL", "A16  CHOIR", "A04  VOCAL", "A08  E.P",
            "A04  VOCAL", "A08  E.P", "A02  BASS", "A02  BASS"],
    "U03": ["B09-MELODY", "A04-CELLO", "B03-FLUTE", "A02-VIOLINS 2",
            "B01-BASS", "B02-A.PIANO", "A13-GLOCK", "B09-MELODY"],
    "U04": ["B09-MELODY", "B06-CHOIRS ST F", "B09-MELODY", "B09-MELODY",
            "B01-BASS", "B06-CHOIRS ST F", "B06-CHOIRS ST F", "B06-CHOIRS ST F"],
    "U05": ["B09-MELODY", "B04-A.PIANO", "B09-MELODY", "A15-RESO CLAV. R",
            "A01-SEQUENCESAW", "B07-CHOIRS  ST", ["A02-BASS LEAD 1", "A03-BASS LEAD 2"], "B09-MELODY"],
}


def mono(path):
    x, rate = sf.read(path, always_2d=True)
    return x.mean(axis=1), rate


def section(x, sr, start, duration):
    a, n = round(start*sr), round(duration*sr)
    assert 0 <= a < a+n <= len(x)
    return x[a:a+n]


def rms(x):
    return round(10 * np.log10(max(1e-12, float(x @ x) / len(x))).item(), 2)


def load(folder):
    return json.loads((folder / "private/rubric.json").read_text(encoding="utf8"))


def check_source(folder, d):
    tid = folder.name
    with (folder / "private/source_notes.csv").open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.reader(handle))[1:]
    out = {"source_rows": len(rows)}
    if tid.startswith("E"):
        primary = {(r[0], int(r[2]), int(r[3])) for r in rows}
        assert len(primary) == len(rows)
        if tid == "E04":
            old = set(map(tuple, d["mic_changes"]["old_only"]))
            new = set(map(tuple, d["mic_changes"]["stage_only"]))
            assert len(old) == len(new) == 12
            assert old <= primary and not (new & primary)
            assert sorted(z[1:] for z in old) == sorted(z[1:] for z in new)
            primary = (primary - old) | new
            out["reassigned"] = len(new)
        assert primary == set(map(tuple, d["gold"]))
        out["checked"] = len(primary)
        return out

    details = {}
    for i, row in enumerate(d["rows"]):
        for j, key in enumerate("xy"):
            staff = row["duet"][key]
            track = LINES[tid][2*i+j]
            allowed = track if isinstance(track, list) else [track]
            pool = [(float(v[1]), int(v[3])) for v in rows if v[0] in allowed]
            err = []
            for at, pitch in staff["events"]:
                best = min((p for p in pool if p[1] == pitch), key=lambda p: abs(p[0]-at))
                delta = abs(at-best[0])
                assert delta <= .000501, (tid, row["letter"], key, at, pitch, best)
                err.append(delta)
                pool.remove(best)
            details[row["letter"]+key] = {"tracks": allowed, "onsets": len(err),
                                          "max_error_ms": round(max(err)*1000, 4)}
    out.update(lines=details, checked=sum(x["onsets"] for x in details.values()))
    if tid == "U02":
        passes = []
        for t in (25.029582, 95.938673):
            notes = [(float(r[1]), float(r[2]), int(r[3])) for r in rows
                     if r[0] == "A02  BASS" and t-.02 <= float(r[1]) < t+24*60/88-.02
                     and 36 <= int(r[3]) <= 47]
            attacks = [[round((a-t)*88/60, 3), n] for a, _, n in notes]
            assert len(attacks) == 16 and abs((notes[-1][1]-t)*88/60-23) < .0001
            passes.append({"start": t, "beats_from_zero_and_midi": attacks, "release_on_beat_from_zero": 23})
        assert passes[0]["beats_from_zero_and_midi"] == passes[1]["beats_from_zero_and_midi"]
        out["P"] = passes
    return out


def stage(folder, d):
    dry = {name: mono(folder / f"private/stage_{name}_dry.wav")[0] for name in "AB"}
    mixed, sr = mono(folder / "input/stage.wav")
    assert len(mixed) == len(dry["A"]) == len(dry["B"])
    table = []
    for tick in sorted({z[1] for z in d["gold"]}):
        wanted = sorted(role for role, t, _ in d["gold"] if t == tick)
        t0 = tick * 60 / d["tempo"] / 480
        levels = {name: rms(section(y, sr, t0+.020, .060)) for name, y in dry.items()}
        # Threshold only checks whether the expected guide channel is present
        # on its dry print. It does not classify the mixed guide by ear.
        assert sorted(k for k, level in levels.items() if level > -30) == wanted, (tick, levels)
        table.append({"tick": tick, "roles": wanted, "dry_dbfs": levels,
                      "mix_dbfs": rms(section(mixed, sr, t0+.020, .060))})
    return {"unique_ticks": len(table), "both": [r["tick"] for r in table if len(r["roles"]) == 2],
            "measurement_ms_after_onset": [20, 80], "events": table}


def kick(folder, d):
    levels = {}
    for file in ("input/mix.wav", "private/drums.wav", "private/bass.wav"):
        y, sr = mono(folder/file)
        levels[file] = {str(t): rms(section(y, sr, t*60/d["tempo"]/480, .065))
                        for t in (40080, 40800, 41520)}
    return levels


def vowel(folder):
    y, sr = mono(folder/"input/mix.wav")
    cut = section(y, sr, 47.005+.075, .168)
    amp = abs(np.fft.rfft(cut*np.hanning(len(cut)), 65536))
    freq = np.fft.rfftfreq(65536, 1/sr)
    peak = amp[(freq >= 180) & (freq < 1000)].max()
    return {str(k): round(float(20*np.log10(amp[abs(freq-440*2**((k-69)/12)) <= 6].max()/peak)), 2)
            for k in (59, 66, 71)}


def offset(folder):
    mix, sr = mono(folder/"input/mix.wav")
    backing, br = mono(folder/"input/bed.wav")
    assert sr == br
    result = {}
    for a in (6, 80, 147):
        x, y = section(mix, sr, a, 3), section(backing, sr, a-2, 7)
        corr = signal.correlate(y, x, mode="valid", method="fft")
        # At lag d, use the energy of this exact three-second bed window.
        # The brief specifies no mean subtraction, and accepts inverted polarity.
        cumulative = np.r_[0.0, np.cumsum(y*y)]
        energy = cumulative[len(x):] - cumulative[:-len(x)]
        assert len(corr) == 4*sr+1 and np.all(energy > 0) and x @ x > 0
        normalized = np.abs(corr) / np.sqrt(energy * (x @ x))
        lag = (int(np.argmax(normalized))-2*sr)*1000/sr
        result[str(a)] = round(lag, 4)
        assert abs(lag-1259.796) < 2
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    checks = {}
    for folder in sorted(TASKS.glob("[UE]0[1-5]")):
        d = load(folder)
        record = checks[folder.name] = check_source(folder, d)
        mix, sr = mono(folder/"input/mix.wav")
        record["mix_dbfs"] = rms(mix)
        for row in d["rows"]:
            for a, b in row.get("relisten", [row["win"]]):
                assert 0 <= a < b <= len(mix)/sr + 1/sr
                assert rms(mix[round(sr*a):round(sr*b)]) > -65
        if folder.name == "E03":
            record["end_65ms_dbfs"] = kick(folder, d)
        if folder.name == "E04":
            record["stage"] = stage(folder, d)
        if folder.name == "U04":
            record["vowel_peak_dbr"] = vowel(folder)
        if folder.name == "U05":
            record["backing_minus_mix_ms"] = offset(folder)
    assert len(checks) == 10
    out = json.dumps(checks, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf8", newline="\n") as handle:
            handle.write(out)
    else:
        print(out, end="")


if __name__ == "__main__":
    main()
