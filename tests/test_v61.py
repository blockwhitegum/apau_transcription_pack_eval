"""Cross-version regression tests for the 6.3 task contracts, not a substitute for independent blind evaluation."""
import csv
import itertools
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from apau_transcription.__main__ import ROOT, IDS, read, members
from test_scores import scorer, write_midi


def cases(prefix):
    for tid in IDS:
        if tid.startswith(prefix):
            base = ROOT / 'tasks' / tid
            yield base, scorer(base), read(base / 'private/rubric.json')


class Pilot(unittest.TestCase):
    def test_recorded_development_envelope(self):
        before = read(ROOT / 'audit/v60.json')
        self.assertEqual(sum(v['maxima']['program'] > 30 for v in before.values()), 6)
        self.assertEqual(sum(v['maxima']['upper'] > 30 for v in before.values()), 7)
        for file, count in [('v61', 900), ('transfer', 45), ('v62', 900)]:
            results = read(ROOT / f'audit/{file}.json')
            self.assertEqual(set(results), set(IDS))
            self.assertEqual(sum(v['n'] for v in results.values()), count)
            for task, data in results.items():
                trials = data['trials']
                self.assertEqual(len(trials), data['n'])
                self.assertEqual(len({x['sha256'] for x in trials}), data['unique'])
                self.assertEqual(max(x['upper'] for x in trials), data['maxima']['upper'])
                for x in trials:
                    self.assertAlmostEqual(x['program'] + 7.5*x['eligible'], x['upper'], delta=.0051)
                for value in (data['maxima']['upper'], data['oracle_sections'],
                              data.get('oracle_independent_lines', 0)):
                    self.assertLessEqual(value, 30, task)

    def test_stems_and_keys_stay_with_reviewers(self):
        self.assertEqual(sum(n.endswith('.wav') for t in IDS for n in members(t, 'input')), 24)
        for name in ('bass.wav', 'drums.wav'):
            self.assertNotIn('input/' + name, members('E03', 'input'))
            self.assertIn('private/' + name, members('E03', 'evaluator'))
            self.assertFalse((ROOT / 'tasks/E03/input' / name).exists())
        for base, _, r in cases(''):
            live = sorted('input/' + f.name for f in (base / 'input').iterdir() if f.is_file())
            self.assertEqual(live, members(r['id'], 'input'))
            for name in members(r['id'], 'evaluator'):
                self.assertFalse(name.startswith('audit/'))

    def test_every_duet_event_has_a_source_row(self):
        total = 0
        for base, _, r in cases('U'):
            contract = read(base / 'input/answer_contract.json')
            tracks = dict(zip(r['tracks'], r['tracklabels']))
            with (base / 'private/source_notes.csv').open(encoding='utf-8-sig') as f:
                rows = list(csv.reader(f))[1:]
            for section in r['rows']:
                letter = section['letter']
                self.assertEqual(contract['review_requires'][letter], section['need'])
                self.assertEqual(contract['scoring']['fields_by_section'][letter],
                                 [x['key'] for x in section['fields']])
                for line, spec in section['duet'].items():
                    public = contract['duets'][letter][line]
                    self.assertEqual(set(public), {'role', 'window', 'register', 'tolerance', 'guard'})
                    self.assertEqual(public, {k: spec[k] for k in public})
                    lo, hi = spec['window']
                    self.assertTrue(0 <= lo < hi <= r['duration'])
                    self.assertTrue(3 <= len(spec['events']) <= 64)
                    labels = {tracks[i] for i in spec['track_indices']}
                    for t, n in spec['events']:
                        self.assertTrue(lo <= t < hi and spec['register'][0] <= n <= spec['register'][1])
                        self.assertTrue(any(a[0] in labels and abs(float(a[1])-t) < .000502 and
                                            int(a[3]) == n for a in rows), (r['id'], letter, t, n))
                        total += 1
        self.assertEqual(total, 351)

    def test_perfect_locations_without_second_line(self):
        for base, m, r in cases('U'):
            report = (base / 'private/reference/report.md').read_text(encoding='utf8')
            prefix, block = report.split('```json\n')
            ans = json.loads(block.split('```')[0])
            for voices in ans['duets'].values():
                del voices['y']
            with tempfile.TemporaryDirectory() as tmp:
                (Path(tmp) / 'report.md').write_text(prefix+'```json\n'+json.dumps(ans)+'\n```\n', encoding='utf8')
                result = m.evaluate(tmp, None)
                self.assertEqual((result['status'],result['total']),('INCOMPLETE',None))
                self.assertFalse(result['accepted'])
                self.assertEqual(result['program'], {'U01':34, 'U02':37.4444}.get(r['id'],8))
                self.assertFalse(any(v['evidence_eligible'] for v in result['rows'].values()))

    def test_no_jumps_duplicates_or_out_of_window_events(self):
        gold = [[t, 60] for t in range(1, 6)]
        spec = dict(events=gold, window=[0, 6], tolerance=.08)
        for _, m, _ in cases('U'):
            self.assertEqual(m.phrase(gold, spec), (1, 3))
            self.assertEqual(m.phrase([[t+.08, n] for t, n in gold], spec), (1, 3))
            for bad in [gold[:2]+gold[3:], gold[::-1], gold+[gold[-1]], gold+[[6, 60]],
                        gold[:2]+[[2.5, 61]]+gold[2:4], gold[:2]+[[3.081, 60]]+gold[3:]]:
                self.assertEqual(m.phrase(bad, spec), (0, 0))
            # Four correct notes out of five form just two contiguous triples.
            self.assertEqual(m.phrase(gold[:4], spec), (.8, 2))

    def test_dynamic_program_matches_exhaustive_small_alignments(self):
        m = scorer(ROOT / 'tasks/U01')
        ref = [[.1*i, 60] for i in range(1, 6)]
        spec = dict(events=ref, window=[0, 1], tolerance=.08)
        # Multiple nearby repeated pitches can be within tolerance at once.
        for times in itertools.combinations([.06, .12, .17, .25, .29, .38, .43, .48], 5):
            best = 0
            for size in (3, 4, 5):
                indices = list(itertools.combinations(range(5), size))
                for a, b in itertools.product(indices, repeat=2):
                    if all(abs(times[i]-ref[j][0]) <= .080000001 for i, j in zip(a, b)):
                        best = max(best, sum(a[k+2]-a[k] == b[k+2]-b[k] == 2 for k in range(size-2)))
            self.assertEqual(m.phrase([[t, 60] for t in times], spec)[1], best)

    def test_one_residual_and_anchor_rule(self):
        for base, m, r in cases('E'):
            self.assertEqual(read(base/'input/answer_contract.json')['scoring'], r['scoring'])
            first = r['rows'][0]
            anchor = first['anchors'][0]
            other = next(e for e in r['gold'] if m.zone(e[1], r) == 0 and e not in first['essential'])
            for omit, ready, eligible in [([other], 4.5, True), ([anchor], 0, False),
                                          ([other, anchor], 0, False)]:
                with tempfile.TemporaryDirectory() as tmp:
                    out = Path(tmp)
                    shutil.copyfile(base/'private/reference/report.md', out/'report.md')
                    write_midi(out/'fixed.mid', r, [e for e in r['gold'] if e not in omit])
                    row = m.evaluate(out, None)['rows']['A']
                self.assertEqual(row['joint_points'], ready)
                self.assertEqual(row['evidence_eligible'], eligible)
                self.assertEqual(row['submitted_distance'], len(omit))
                expected = 2.5*(1-len(omit)/first['baseline']) + ready + 7.5
                expected += .75 + 1 + (1.25 if anchor not in omit else 0)
                self.assertAlmostEqual(row['program'], expected, places=4)

    def test_csv_rebuilds_gold_and_preserves_valid_notes(self):
        for base, m, r in cases('E'):
            draft = {e[:3] for e in m.midicheck(base/'input/draft.mid', r)}
            gold = set(map(tuple, r['gold']))
            with (base/'private/changes.csv').open(encoding='utf-8-sig') as f:
                changes = list(csv.reader(f))[1:]
            for offset, expected in [(1, draft-gold), (4, gold-draft)]:
                events = [(e[offset], int(e[offset+1]), int(e[offset+2])) for e in changes if e[offset]]
                self.assertEqual(len(events), len(expected))
                self.assertEqual(set(events), expected)
            for k, row in enumerate(r['rows']):
                self.assertEqual(len(set(map(tuple, row['anchors']))), 2)
                self.assertTrue(all(a in row['ins'] for a in row['anchors']))
                for key, diff in [('erase', draft-gold), ('ins', gold-draft)]:
                    self.assertEqual(set(map(tuple, row[key])), {e for e in diff if m.zone(e[1], r) == k})

    def test_desk_and_prompts_match_the_answer_keys(self):
        script = (ROOT/'听审工作台.html').read_text(encoding='utf8').split('const tasks=', 1)[1]
        desk = {t['id']: t for t in json.JSONDecoder().raw_decode(script)[0]}
        for base, m, r in cases(''):
            card = desk[r['id']]
            prompt = (base/'input/prompt.md').read_text(encoding='utf8')
            reference = (base/'private/reference/report.md').read_text(encoding='utf8')
            guide = (base/'private/验收.md').read_text(encoding='utf8')
            self.assertEqual(card['media'], r['media'] + r.get('review_only', []))
            self.assertEqual((card['notes'], card['level']), (r['notes'], r['level']))
            for detail, row in zip(card['review'], r['rows'], strict=True):
                for key in ['ask', 'win', 'yes', 'no', 'gt', 'explain']:
                    self.assertEqual(detail[key], row[key])
                self.assertIn(row['ask'], prompt)
                self.assertIn(row['gt']+row['explain'], reference)
                self.assertIn(row['gt']+row['explain'], guide)
            if 'events' in card:
                for key, name in [('draft', 'input/draft.mid'), ('ref', 'private/reference/fixed.mid')]:
                    events = m.midicheck(base/name, r)
                    self.assertEqual(sorted(card['events'][key]), sorted([card['parts'].index(tr), t, n]
                                                                         for tr, t, n, _ in events))
