"""Handover, partial credit, review and musical boundary tests, with no human votes."""
import json
from pathlib import Path
import tempfile
import unittest
from audit.boundaries import run, score_module, IDS, write_midi, simulated
from apau_transcription.__main__ import ROOT, read


class Rehearsal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            cls.cases = run(Path(tmp))

    def test_frozen_cases(self):
        self.assertEqual(self.cases,read(ROOT/'audit/boundaries.json'))
        self.assertEqual(sum(map(len,self.cases.values())),132)

    def test_usable_vs_unusable(self):
        for tid,samples in self.cases.items():
            for name,case in samples.items():
                with self.subTest(tid=tid, name=name):
                    if name in ('equivalent','reference','boundary_-12','boundary_+12'):
                        self.assertEqual(case['before_review'],'PENDING_REVIEW')
                        self.assertEqual(case['simulated_total'],100)
                    elif name in ('auxiliary_loss','peripheral_extra'):
                        self.assertEqual(case['before_review'],'PENDING_REVIEW')
                        self.assertTrue(59 < case['simulated_total'] < 100)
                    elif name in ('missing_all','missing_A','no_reason','no_rehearsal'):
                        self.assertEqual(case['before_review'],'INCOMPLETE')
                        self.assertIsNone(case['simulated_total'])
                        if name!='no_rehearsal':self.assertEqual(case['program'],70)
                    elif name=='disagreement':
                        self.assertEqual(case['simulated_status'],'ADJUDICATION')
                        self.assertIsNone(case['simulated_total'])
                    else:
                        self.assertEqual(case['simulated_status'],'REWORK')
                        self.assertLess(case['simulated_total'],100)
                        if name!='false_prose':
                            self.assertLess(len(case['eligible']),4)
                        if name=='heads_only':
                            self.assertLess(case['program'],55)
                            self.assertFalse(case['eligible'])

    def test_every_designated_event_or_rest_has_a_source(self):
        count=0
        for tid in IDS:
            base=ROOT/'tasks'/tid
            r=read(base/'private/rubric.json'); c=read(base/'input/answer_contract.json')
            m=score_module(base/'private')
            for i,row in enumerate(r['rows']):
                if tid.startswith('U'):
                    for spec in row['duet'].values():
                        a,b=spec['guard'];lo,hi=spec['window']
                        self.assertTrue(lo<=a<b<=hi)
                        self.assertTrue(any(a<=t<b for t,n in spec['events']))
                        self.assertEqual(m.aligned(spec['events'],spec)[1],[])
                    self.assertEqual(row['decisions'],c['decisions'][row['letter']])
                else:
                    self.assertEqual(c['guard_windows'],r['guard_windows'])
                    self.assertNotIn('check_ticks',c); self.assertNotIn('protected_ticks',c)
                    self.assertTrue(all(a%480==b%480==0 and a<b for a,b in c['guard_windows']))
                    self.assertTrue(all(e in row['essential'] for e in row['anchors']))
                    self.assertEqual(row['essential'],[e for e in r['gold'] if any(a<=e[1]<b for a,b in c['guard_windows']) and m.zone(e[1],r)==i])
                    count+=len(row['essential'])
            if tid.startswith('E'):
                for tr,a,b in r['rests']:
                    self.assertFalse(any(x==tr and a<=t<b for x,t,n in r['gold']))
                for tick in range(0,c['ticks'][-1],480):
                    for tr in c['channels']:
                        if not any(x==tr and tick<=t<tick+480 for x,t,n in r['gold']):
                            self.assertTrue(any(x==tr and l<=tick and tick+480<=h for x,l,h in r['rests']))
        self.assertEqual(count,343)

    def test_reject_every_missing_essential_note_even_with_perfect_votes(self):
        for tid in IDS[5:]:
            base=ROOT/'tasks'/tid/'private'; m=score_module(base); r=read(base/'rubric.json')
            with tempfile.TemporaryDirectory() as dst:
                path=Path(dst); (path/'report.md').write_bytes((base/'reference/report.md').read_bytes())
                for row in r['rows']:
                    for e in row['essential']:
                        write_midi(path/'fixed.mid',r,[n for n in r['gold'] if n!=e])
                        q=m.evaluate(path,simulated(m,base,path))
                        self.assertFalse(q['accepted']); self.assertIn(row['letter'],q['blockers'])
                        self.assertLess(q['total'],100)
                        self.assertEqual(q['rows'][row['letter']]['joint_points'],0)

    def test_disagreement_and_missing_votes_do_not_become_scores(self):
        for tid in IDS:
            base=ROOT/'tasks'/tid/'private'; m=score_module(base)
            for k in 'ABCD':
                for value,status in [('TRUE','EVAL_ERROR'),(['TRUE'],'EVAL_ERROR'),(['FALSE','TRUE'],'ADJUDICATION'),
                                     (['UNKNOWN','UNKNOWN'],'ADJUDICATION'),(['FALSE','FALSE'],'REWORK')]:
                    votes=simulated(m,base,base/'reference')
                    v=votes['votes'][k]
                    if isinstance(value,list) and len(value)==2:
                        for i,z in enumerate(value):v['hearing'][i]['vote']=z
                    else:v['hearing']=value
                    out=m.evaluate(base/'reference',votes)
                    self.assertEqual(out['status'],status);self.assertFalse(out['accepted'])
                    if status!='REWORK': self.assertIsNone(out['total'])

    def test_removed_bodies_leave_citations_but_no_grade(self):
        for tid in IDS:
            base=ROOT/'tasks'/tid/'private'; m=score_module(base)
            report=(base/'reference/report.md').read_text(encoding='utf8')
            with tempfile.TemporaryDirectory() as tmp:
                path=Path(tmp)
                if tid[0]=='E':(path/'fixed.mid').write_bytes((base/'reference/fixed.mid').read_bytes())
                import re
                (path/'report.md').write_text(re.sub(r'(?ms)^## ([A-D])\n.*?对照：',r'## \1\n对照：',report),encoding='utf8')
                q=m.evaluate(path)
                self.assertEqual(q['incomplete'],list('ABCD')); self.assertEqual(q['program'],70)
                self.assertEqual(q['status'],'INCOMPLETE');self.assertIsNone(q['total'])

    def test_privileged_grid_control(self):
        grid=read(ROOT/'audit/grid_hints.json')
        self.assertEqual(set(grid),set(IDS[5:]))
        self.assertEqual(sum(v['n'] for v in grid.values()),528)
        for t,v in grid.items():
            self.assertEqual(len(v['trials']),v['n'])
            self.assertEqual(max(t['upper'] for t in v['trials']),v['maxima']['upper'])
            self.assertLessEqual(max(v['maxima']['upper'],v['oracle_sections']),30)
            for answer in v['trials']:
                self.assertAlmostEqual(answer['program']+7.5*answer['eligible'],answer['upper'],places=3)

    def test_published_pairs(self):
        for t in IDS:
            m=score_module(ROOT/'tasks'/t/'private')
            good=m.evaluate(ROOT/'examples'/t/'positive')
            bad=m.evaluate(ROOT/'examples'/t/'negative')
            self.assertEqual(good['interval'],[70,100]);self.assertIsNone(good['total'])
            self.assertEqual(bad['status'],'REWORK');self.assertTrue(bad['blockers'])
            self.assertFalse(bad['accepted'])

    def test_equality_is_not_signoff(self):
        import csv
        from audit.compare_reviews import compare, TEMPLATE
        with tempfile.TemporaryDirectory() as temp:
            paths=[Path(temp)/'one.csv',Path(temp)/'two.csv']
            with TEMPLATE.open(encoding='utf-8-sig') as src: rows=list(csv.reader(src))
            for k,path in enumerate(paths):
                for i,row in enumerate(rows[1:]):
                    start=float(row[1].split(' ',1)[1].split('–')[0])
                    row[3:]=[f'{start+.02};{start+(.12 if not k or i!=1 else .23)}','61;62','明确','模拟记录',str(k),'TEST','']
                    if i==2:row[5]='存疑'
                with path.open('w',encoding='utf8',newline='') as fp:csv.writer(fp).writerows(rows)
            checks=list(compare(*paths).values())
            self.assertEqual([x[:2] for x in checks[:3]],['待查','仲裁','暂缓'])
            self.assertRaises(ValueError,compare,paths[0],paths[0])
