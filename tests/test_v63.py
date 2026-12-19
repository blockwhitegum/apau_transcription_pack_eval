"""Release 6.3: regression tests on actual media, independent clocks and votes."""
import copy
import hashlib
import itertools
import json
from pathlib import Path
import re
import shutil
import tempfile
import unittest
import wave

from audit.boundaries import score_module, simulated, write_midi
from apau_transcription.__main__ import ROOT, IDS, VOICES, read, members
from apau_transcription.pages import form, key, desk


def private(t):
    return ROOT/'tasks'/t/'private'


def answers(t):
    p=private(t)
    return score_module(p).parse(p/'reference/report.md',t.startswith('E'))[0]


def change(t,modify):
    p=private(t)
    m=score_module(p);ref=p/'reference'
    with tempfile.TemporaryDirectory() as tmp:
        dest=Path(tmp);shutil.copytree(ref,dest,dirs_exist_ok=True)
        f=dest/'report.md';body=f.read_text(encoding='utf8').split('### not a header')[0].split('## 定量结果')[0]
        obj=answers(t);modify(obj)
        f.write_text(body+'## 定量结果\n\n'+chr(96)*3+'json\n'+json.dumps(obj,ensure_ascii=False)+'\n'+chr(96)*3+'\n',encoding='utf8')
        return m.evaluate(dest)


class Rehearsal(unittest.TestCase):
    def test_windows_measured_samples_pitch_and_continuity(self):
        n=0
        for t in VOICES:
            p=private(t);d=read(p/'rubric.json');meta=read(p/'take_events.json')
            c=read(p.parent/'input/answer_contract.json')
            sr=32000;unit=60/(480*d['take_bpm'])
            with wave.open(str(p.parent/'input/take.wav'),'rb') as f:
                length=f.getnframes()
                self.assertEqual(f.getframerate(),sr)
            for role in VOICES[t]:
                with wave.open(str(p/(role+'_dry.wav')),'rb') as f:
                    self.assertEqual((f.getnframes(),f.getnchannels(),f.getsampwidth()),(length,1,2))
            for r in d['rows']:
                self.assertEqual(d['take_bpm'],c['take']['bpm'])
                self.assertIn(r['focus_card'],[card['id'] for card in r['cards']])
                for card in r['cards']:
                    n+=1
                    public=c['take']['cards'][card['id']]
                    for xy,side in zip('xy',card['sides']):
                        self.assertEqual(public[xy],{k:side[k] for k in ['window','probe','roles']})
                        a,b=side['window'];x,y=side['probe']
                        self.assertTrue(0<=a<=x<y<=b<=length/sr+.000001)
                        for role in side['roles']:
                            events=[e for e in meta if e['role']==role]
                            for u,v in [(a,b),(x,y)]:
                                attacks=[e for e in events if u<=e['sample']/sr<v]
                                self.assertEqual(attacks,[e for e in events if u<=round(e['tick']*unit,6)<v],(t,card['id'],role))
                            state='new' if attacks else ('carry' if any(e['sample']/sr<x and
                                        e['nominal_end']*unit>(x+y)/2 for e in events) else 'rest')
                            self.assertEqual(state,side['states'][role])
                            if state=='carry':
                                self.assertTrue(any(a<=e['sample']/sr<x and
                                                    e['nominal_end']*unit>(x+y)/2 for e in events),
                                                (t,card['id'],xy,role,'carry has no preparatory onset'))
                            gold=sorted((s,pitch)for r1,s,pitch in side['notes']if r1==role)
                            measured=sorted((round(e['tick']*unit,6),e['pitch'])for e in events if a<=e['sample']/sr<b)
                            self.assertEqual(gold,measured)
        self.assertEqual(n,46)

    def test_unambiguous_clock_and_mic_ownership(self):
        p=private("E04");m=score_module(p);d=m.read(p/'rubric.json')
        stage=m.read(p/'stage_events.json');gold=list(map(tuple,d['gold']))
        self.assertEqual(len(d['mic_changes']['stage_only']),12)
        for _,tick,n in gold:
            wanted={e['role'] for e in stage if e['tick']<=tick<e['nominal_end']}
            self.assertEqual(wanted,{role for role,at,v in gold if tick==at and n==v})
        draft={v[:3]for v in m.midicheck(p.parent/'input/draft.mid',d)}
        self.assertIn(('B',1360,57),draft)
        self.assertNotIn(('B',1680,55),draft)
        v=m.evaluate(p/'reference')
        for k in 'BC':
            e=v['rows'][k]['context']
            self.assertEqual(e['tracks'],['A','B'])
            for tick,owner in ((7600,'B'),(7680,'C')):
                event,=[e for e in e['events'] if e['tick']==tick]
                self.assertEqual(event['owner'],owner)
                self.assertEqual(event['context'],k!=owner)
                self.assertEqual(event['pitch'],62)
                self.assertEqual(event['track'],'B')
                self.assertAlmostEqual(event['seconds'],tick*60/82/480,places=6)
        self.assertEqual([e['owner']for e in v['rows']['C']['context_facts']],['B','C'])
        with tempfile.TemporaryDirectory() as tmp:
            subject=Path(tmp)
            shutil.copytree(p/'reference',subject,dirs_exist_ok=True)
            f=subject/'report.md'
            f.write_text(f.read_text(encoding='utf8').replace('对照：B@8800/67','对照：B@7600/62'),encoding='utf8')
            out=m.evaluate(subject)
            self.assertEqual(out['rows']['C']['evidence'],'MISMATCH')
            self.assertIn('C',out['blockers'])
            self.assertEqual(out['raw_upper'],100)

    def test_mic_exceptions_and_protected_articulations(self):
        expectations={
            'E01':[('Echo',7320,70),('Lead',13080,60),('Lead',13200,60),('Lead',13320,58)],
            'E03':[('Bass',20520,41),('Bass',22560,24)],
            'E04':[('B',1360,57),('B',1680,55),('B',7600,62),('B',7680,62),('A',4800,69),('B',10080,71)]}
        for tid,events in expectations.items():
            d=read(private(tid)/'rubric.json')
            for event in events:
                self.assertIn(list(event),d['gold'])
                self.assertTrue(any(list(event) in r['essential'] for r in d['rows']),event)

    def test_card_order_bounds_missing_and_wrong_pitch(self):
        m=score_module(private('E04'))
        sample=dict(roles=['A','B'],states={'A':'new','B':'new'},window=[.5,1.5],
                    notes=[['A',1.,62],['A',1.108,62],['B',1.205,67]])
        def score(a,b,c):
            return m.compare_side({'notes':[['B',c,67],['A',b,62],['A',a,62]],'states':sample['states']},sample)
        self.assertTrue(score(.92,1.188,1.285)['exact'])
        self.assertFalse(score(.919,1.188,1.285)['exact'])
        self.assertFalse(score(1.05,1.05,1.205)['exact'])
        self.assertFalse(score(1.,1.18,1.13)['order_ok'])
        self.assertFalse(score(1.,1.108,1.5)['exact'])
        self.assertFalse(score(False,1.108,1.205)['exact'])
        self.assertFalse(m.compare_side({'notes':[],'states':sample['states']},sample)['exact'])
        for bad in [None, [], False, {}, {'states':{'A':'carry'},'notes':[]}]:
            self.assertEqual(m.compare_side(bad,sample)['status'],'MISSING')
        for t in VOICES:
            v=change(t,lambda o:o.pop('take'))
            self.assertEqual(v['status'],'INCOMPLETE')
            self.assertIsNone(v['total'])
            self.assertLessEqual(v['raw_upper'],30)
            self.assertFalse(any(x['take_points'] for x in v['rows'].values()))

    def test_card_role_credit_is_not_a_blanket_bonus(self):
        def wrong(a):
            a['take']['C1']['x']['states']['Bass']='rest'
        out=change('E03',wrong);cur=out['rows']['C']
        card=cur['cards']['C1']
        self.assertEqual(card['x']['by_role'],{'Bass':False,'Kick':True})
        self.assertEqual(card['ratio'],.375)
        self.assertFalse(cur['review']['hearing']['facts'])
        self.assertFalse(cur['content_ready']);self.assertEqual(cur['joint_points'],0)
        self.assertGreater(cur['take_points'],0)
        self.assertLess(cur['take_points'],7.5)

    def test_reuse_requires_actual_pair_and_keyboard_contrast(self):
        def mirror(a):
            for line in a["duets"]["D"].values():
                line.pop(-2);line[-1][1]=40
        v=change('U02',mirror)
        row=v['rows']['D']
        self.assertEqual(row['factors']['reuse'],0.)
        self.assertEqual(row['pair_decisions'],{'P':False,'Q':True})
        self.assertEqual(row['joint_points'],4.)
        self.assertEqual(row['duet_points'],4.)
        for x in 'xy':
            self.assertEqual(row['bars'][x],{'4':True,'5':True,'6':False})
        for letter in 'ABCD':
            for side in 'xy':
                def error(a):
                    q=a['take'][letter+'1'][side]
                    q['notes'][0][2]+=1
                case=change('U02',error)['rows']['D']
                self.assertEqual(case['pair_decisions'],{'P':True,'Q':False})
                self.assertEqual(case['joint_points'],4)
        def vocal(a):
            a['take']['C2']['y']['notes'][0][2]+=2
        result=change("U02",vocal)['rows']['D']
        self.assertTrue(all(result["pair_decisions"].values()))
        self.assertFalse(result['contrast_established'])
        self.assertEqual(result["joint_points"],8)
        def bar(a):
            a['duets']['D']['x'][3][0]-=.080
        self.assertEqual(change('U02',bar)['rows']['D']['duet_points'],6)
        def outside(a):
            a['duets']['D']['x'][3][0]-=.081
        self.assertFalse(change('U02',outside)['rows']['D']['pair_decisions']['P'])

    def test_missing_report_body_and_duplicate_keys(self):
        for t in IDS:
            m=score_module(private(t));subject=private(t)/'reference'
            with tempfile.TemporaryDirectory() as tmp:
                path=Path(tmp)
                if t[0]=='E':
                    initial=m.evaluate(path)
                    self.assertEqual(initial['status'],'INCOMPLETE');self.assertIsNone(initial['total'])
                    shutil.copyfile(subject/'fixed.mid',path/'fixed.mid')
                f=path/'report.md'
                f.write_text((subject/'report.md').read_text(encoding='utf8').replace('{\n','{\n  "dup":1, "dup":2,\n',1),encoding='utf8')
                v=m.evaluate(path)
                self.assertTrue(v['warnings']);self.assertIsNone(v['total'])
                self.assertEqual(v['status'],'INCOMPLETE')

    def test_review_binding_is_not_a_review(self):
        for tid in IDS:
            p=private(tid);m=score_module(p)
            sub=p/'reference'
            form=simulated(m,p,sub)
            self.assertEqual(m.evaluate(sub,form)['total'],100)
            for setter in ('blank','identity','wrong_key','wrong_submission','reason'):
                q=copy.deepcopy(form)
                if setter=='blank':q=m.make_form(p,sub)
                if setter=='identity':q['votes']['A']['action'][0]['reviewer']=' test-1 '
                if setter=='reason':q['votes']['A']['hearing'][1]['reason']=' '
                if setter=='wrong_key':q['binding']['key']='0'*64
                if setter=='wrong_submission':q['binding']['submission']['report.md']='0'*64
                ans=m.evaluate(sub,q)
                self.assertEqual(ans['status'],'EVAL_ERROR');self.assertIsNone(ans['total'])
            for component,weight in [('hearing',4.),('action',3.5)]:
                q=copy.deepcopy(form)
                q['votes']['B'][component][0]['vote']='FALSE'
                self.assertEqual(m.evaluate(sub,q)['status'],'ADJUDICATION')
                q['votes']['B'][component][1]['vote']='FALSE'
                rejected=m.evaluate(sub,q)
                self.assertEqual(rejected['status'],'REWORK')
                self.assertEqual(rejected['total'],100-weight)
                self.assertFalse(rejected['accepted'])

    def test_output_helpers_rebuild_using_only_input_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            target=Path(tmp)
            for tid in IDS:
                src=ROOT/'tasks'/tid/'input';dst=target/tid/'input'
                dst.mkdir(parents=True)
                for f in src.iterdir():
                    if f.name in ['prompt.md','answer_contract.json']:shutil.copyfile(f,dst/f.name)
                    if f.name.endswith('.wav'):(dst/f.name).touch()
                form(dst.parent)
                self.assertEqual((dst/'填写助手.html').read_bytes(),(src/'填写助手.html').read_bytes())
                txt=(dst/'填写助手.html').read_text(encoding='utf8')
                self.assertNotRegex(txt,r"private/|rubric\.json|_dry\.wav|\.innerHTML|https?://")
            cards=[key(ROOT/'tasks'/tid,f'tasks/{tid}/') for tid in IDS]
            f=target/'desk.html';desk(f,cards)
            self.assertEqual(f.read_bytes(),(ROOT/'听审工作台.html').read_bytes())

    def test_budget_and_no_original_only_inference(self):
        for t in IDS:
            p=private(t);m=score_module(p)
            d=m.read(p/'rubric.json');c=m.read(p.parent/'input/answer_contract.json')
            self.assertEqual(sum(sum(z.values())for z in c['budget'].values()),70)
            self.assertEqual(c['review']['action']+c['review']['hearing'],7.5)
            for r in d['rows']:self.assertEqual(r['budget'],c['budget'][r['letter']])
            if t.startswith("E"):
                for v in ('draft','original_plus_take'):
                    with tempfile.TemporaryDirectory() as tmp:
                        q=Path(tmp);shutil.copyfile(p.parent/'input/draft.mid',q/'fixed.mid')
                        if v!='draft':shutil.copyfile(p/'reference/report.md',q/'report.md')
                        out=m.evaluate(q)
                        self.assertEqual(out['program'],30 if v!='draft' else 0)
                        self.assertEqual(out['raw_upper'],out['program'])
                        self.assertFalse(out['accepted'])
                        self.assertTrue(all(z['preserve_points']==z['blank_points']==z['recover_points']==z['repair_points']==0
                                            for z in out['rows'].values()))

    def test_immutable_candidate_and_review_separation(self):
        for t in IDS:
            base=ROOT/'tasks'/t
            expected=members(t,"evaluator")
            actual=sorted(p.relative_to(base).as_posix() for p in base.rglob('*') if p.is_file() and '__pycache__' not in p.parts)
            self.assertEqual(actual,expected)
            self.assertFalse(any(k.endswith(('_dry.wav','events.json','changes.csv'))for k in members(t,'input')))
            self.assertEqual(read(private(t)/'reviews_template.json')['binding'],None)
