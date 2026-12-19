"""Replay all 80 frozen scoring cases. Mock review votes test arithmetic only."""
import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import mido

from apau_transcription.__main__ import IDS, ROOT, read


def scorer(base):
    path = base / "private" / "score.py"
    spec = importlib.util.spec_from_file_location(f"score_{base.name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_midi(path, rubric, notes):
    """Build a controlled partial repair or missing-voice submission."""
    midi = mido.MidiFile(type=1, ticks_per_beat=480)
    control = midi.add_track("Tempo")
    control.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(rubric["tempo"])))
    control.append(mido.MetaMessage("time_signature", numerator=4, denominator=4))
    for name, channel in rubric["channels"].items():
        track = midi.add_track(name)
        events = []
        for label, start, pitch in notes:
            if label == name:
                events.extend([(start, pitch, 96), (start + 60, pitch, 0)])
        last = 0
        for tick, pitch, velocity in sorted(events):
            track.append(mido.Message("note_on" if velocity else "note_off", note=pitch,
                                      channel=channel - 1, velocity=velocity, time=tick - last))
            last = tick
    midi.save(path)


def prepare_edit(case, folder, base, rubric, module):
    shutil.copyfile(base / "private/reference/report.md", folder / "report.md")
    draft, result = base / "input/draft.mid", folder / "fixed.mid"
    if case == "draft_with_perfect_report":
        shutil.copyfile(draft, result)
    elif case == "only_A_repaired":
        notes = [e[:3] for e in module.midicheck(draft, rubric) if module.zone(e[1], rubric) != 0]
        notes.extend(e for e in rubric["gold"] if module.zone(e[1], rubric) == 0)
        write_midi(result, rubric, notes)
    elif case == "drop_other_voices":
        first = next(iter(rubric["channels"]))
        write_midi(result, rubric, [e for e in rubric["gold"] if e[0] == first])
    elif case == "invalid_mid":
        result.write_bytes(b"")
    else:
        raise ValueError(case)


def prepare_listening(case, folder, base, rubric):
    path = folder / "report.md"
    if case == "blank_template":
        shutil.copyfile(base / "input/report_template.md", path)
        return
    report = (base / "private/reference/report.md").read_text(encoding="utf8")
    answers = {f["key"]: f["gt"] for row in rubric["rows"] for f in row["fields"]}
    if case == "duplicate_key":
        block = '{"x":1,"x":0}'
    elif case == "zero_and_hedge":
        block = json.dumps({key: (["保留", "改写"] if isinstance(v, str) else
                                   [0] * len(v) if isinstance(v, list) else 0)
                            for key, v in answers.items()})
    elif case == "no_locations":
        block = json.dumps({k: v for k, v in answers.items() if not k.endswith(("_s", "_ms"))})
    else:
        raise ValueError(case)
    before, tail = report.split("```json\n")
    _, after = tail.split("```", 1)
    path.write_text(f"{before}```json\n{block}\n```{after}", encoding="utf8")


from audit.boundaries import simulated


class Scoring(unittest.TestCase):
    def replay(self, tid, case, expected):
        base = ROOT / "tasks" / tid
        module = scorer(base)
        rubric = read(base / "private/rubric.json")
        reviews = {row["letter"]: ["TRUE", "TRUE"]
                   for row in rubric["rows"]}
        with tempfile.TemporaryDirectory() as tmp:
            submission = base / "private/reference"
            if case == "reference_pending":
                reviews = None
            elif case == "judge_missing":
                reviews = {}
            elif case == "one_uncertain":
                key = "A"
                reviews[key] = ["TRUE", "UNKNOWN"]
            elif case != "reference_simulated":
                submission = Path(tmp)
                if tid.startswith("U"):
                    prepare_listening(case, submission, base, rubric)
                else:
                    prepare_edit(case, submission, base, rubric, module)
            if reviews:
                reviews=simulated(module,base/"private",submission,reviews)
            actual = module.evaluate(submission, reviews)
        self.assertEqual({k: v for k, v in actual.items()
                          if k in ("status", "total", "program", "interval")}, expected)


for task in IDS:
    cases = read(ROOT / "tasks" / task / "private/selftest.json")["tests"]
    if len(cases) != 8:
        raise ValueError(f"Expected eight cases for {task}")
    for name, result in cases.items():
        setattr(Scoring, f"test_{task}_{name}",
                lambda self, t=task, k=name, v=result: self.replay(t, k, v))
