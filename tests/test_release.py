"""Cross-check the release independently of the task scores."""
import csv
import tempfile
import unittest
import zipfile
from pathlib import Path

from apau_transcription.__main__ import IDS, ROOT, MANIFEST, VOICES, digest, members, pack, read, verify


class Release(unittest.TestCase):
    def test_release_hashes_and_wave_formats(self):
        self.assertEqual(len(verify()), 2+sum(len(members(t,"evaluator")) for t in IDS))

    def test_input_boundary(self):
        for tid in IDS:
            with self.subTest(task=tid):
                public = set(members(tid, "input"))
                self.assertTrue(public < set(members(tid, "evaluator")))
                self.assertTrue(all(n.startswith("input/") for n in public))
                base = ROOT / "tasks" / tid
                for name in public:
                    f = base / name
                    if f.suffix in (".json", ".md", ".py", ".html"):
                        text = f.read_text(encoding="utf8")
                        for term in ('"gold"', '"gt"', '"anchors"', 'private/', 'rubric.json', 'reference/'):
                            self.assertNotIn(term, text)

    def test_contracts(self):
        fields = segments = reviews = 0
        for tid in IDS:
            base = ROOT / "tasks" / tid
            r = read(base / "private/rubric.json")
            c = read(base / "input/answer_contract.json")
            self.assertEqual(c["sections"], {item["letter"]: item["title"] for item in r["rows"]})
            self.assertEqual(c["review_mode"], {item["letter"]: item["mode"] for item in r["rows"]})
            self.assertEqual(set(c["deliverables"]), {n.split("/")[-1] for n in members(tid, "evaluator")
                                                      if n.startswith("private/reference/")})
            reviews += len(r["rows"])
            if tid.startswith("E"):
                segments += len(r["rows"])
                for key in ["channels", "ticks", "tempo"]:
                    self.assertEqual(r[key], c[key])
                self.assertEqual(sum(row["baseline"] for row in r["rows"]),
                                 r["draft_n"] + r["gold_n"] - 2 * r["protected"])
            else:
                fs = [f for row in r["rows"] for f in row["fields"]]
                fields += len(fs)
                self.assertEqual(sum(f["points"] for f in fs), 70)
                self.assertEqual([f["key"] for f in fs], list(c["fields"]))
                for f in fs:
                    self.assertEqual(f["needs"], c["fields"][f["key"]]["requires"])
        self.assertEqual((fields, segments, reviews), (59, 20, 40))

    def test_selective_pack(self):
        with tempfile.TemporaryDirectory() as tmp:
            for audience in ["input", "listener", "evaluator"]:
                path = pack("U01", audience, read(MANIFEST), Path(tmp))
                with zipfile.ZipFile(path) as archive:
                    self.assertEqual(archive.namelist(), members("U01", audience))
                    self.assertIn("input/mix.wav", archive.namelist())
                    self.assertEqual("private/reference/report.md" in archive.namelist(), audience == "evaluator")
                    self.assertNotIn("reviews.json", archive.namelist())

    def test_listener_has_only_public_audio_and_unfilled_log(self):
        count = 0
        for tid in IDS:
            with self.subTest(task=tid):
                audio = {f for f in members(tid, "input") if f.endswith(".wav")}
                allowed = audio | {"private/混音首听.html", "private/独立核听.csv"}
                self.assertEqual(set(members(tid, "listener")), allowed)
                self.assertLess(allowed, set(members(tid, "evaluator")))
                private = ROOT / "tasks" / tid / "private"
                with (private / "独立核听.csv").open(encoding="utf-8-sig", newline="") as f:
                    rows = list(csv.reader(f))
                    self.assertEqual(len(rows[0]), 10)
                    self.assertGreater(len(rows), 1)
                    for row in rows[1:]:
                        self.assertTrue(all(row[:3]))
                        self.assertEqual(row[3:], [""]*7)
                    count += len(rows)-1
                html = (private / "混音首听.html").read_text(encoding="utf8")
                for key in ("rubric.json", "reference/", "draft.mid", "_dry.wav", "take_events.json",
                            "drums.wav", "bass.wav", '"gold"', '"anchors"'):
                    self.assertNotIn(key, html)
        self.assertEqual(count, 282)

    def test_frozen_audit_and_reverse_controls(self):
        status = read(ROOT / "dist/release_status.json")
        self.assertEqual(status["manifest_sha256"], digest(MANIFEST))
        for path, checksum in status["audit_files"].items():
            self.assertEqual(checksum, digest(ROOT / path), path)
        self.assertEqual(set(status["tasks"]), set(IDS))
        stats = status["numeric_development"]
        self.assertEqual(stats["attempts"], sum(stats["screen_breakdown"].values()))
        self.assertEqual((stats["attempts"], stats["invalid_midi_attempts"]), (29418, 80))
        self.assertFalse(stats["verified_model_bound"])
        self.assertTrue(stats["not_a_blind_test"])
        reverse = read(ROOT / "audit/controls63.json")["tasks"]
        self.assertEqual(stats["privileged_raw_upper"], {t: reverse[t]["privileged_raw_upper"] for t in IDS})
        for tid in VOICES:
            self.assertGreater(reverse[tid]["privileged_raw_upper"]["perfect_rehearsal_with_program_primary"], 30)
        self.assertEqual(reverse["U05"]["privileged_raw_upper"]["perfect_locators_and_true_x_best_other_lines"], 34.956)
        primary = read(ROOT / "audit/primary63.json")
        for kind, key in (("E", "matched_main_midi_onsets"), ("U", "matched_short_score_onsets")):
            self.assertEqual(status["primary_checks"][key], sum(primary[t]["checked"] for t in IDS if t[0] == kind))

    def test_unknown_audience_rejected(self):
        with self.assertRaises(ValueError):
            members("U01", "all")
