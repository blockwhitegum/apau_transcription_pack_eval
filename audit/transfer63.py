"""Privileged replay controls: not submissions, not independent blind tests.

The candidate-only numeric predictions must already have been created. The
control loads privileged original answers on purpose and applies documented
v6.2 errors. Do not give this module or these inputs to a candidate.
"""
from pathlib import Path
from itertools import combinations
import json,sys,tempfile
from boundaries import score_module,write_midi


def data(tid,d):
    gold=set(map(tuple,d['gold']))
    if tid=='E03':
        group=sorted(e for e in gold if e[0]=='Bass' and 19200<=e[1]<38400 and e[2]==24)
        for pair in combinations(group,2):
            changes={('Bass',20640,41),('Bass',28680,41),('Bass',22680,26),('Bass',22800,27),('Bass',22920,28)}
            yield 'v62_C_eight_differences',(gold-{('Bass',20520,41)}-set(pair))|changes
    if tid=='E04':
        saved=d['mic_changes']
        old=(gold-set(map(tuple,saved['stage_only'])))|set(map(tuple,saved['old_only']))
        patch={('B',1360,55),('B',16240,69)}
        yield 'v62_old_routing',(old-{('B',1360,57)})|patch
        yield 'v62_plus_correct_new_routing',(gold-{('B',1360,57)})|patch
    if tid=='E01':
        yield 'v62_only_named_mistakes',(gold-{('Echo',7320,70)})|{('Echo',7320,65),('Echo',11160,65),('Echo',15000,65)}
    yield 'current_perfect_source',gold


def report(dst,obj):
    fence=chr(96)*3
    dst.write_text("## 定量结果\n\n"+fence+"json\n"+json.dumps(obj,ensure_ascii=False)+"\n"+fence+"\n",encoding='utf8')


def run(tasks,first,*others):
    results={}
    with tempfile.TemporaryDirectory() as x:
        temp=Path(x)
        for tid in ['E01','E02','E03','E04','E05','U01','U02']:
            p=tasks/tid/'private';m=score_module(p)
            d=m.read(p/'rubric.json')
            pool=m.read(first/tid/'take.json')
            for other in others:
                later=other/tid/'take.json'
                if later.exists():pool+=m.read(later)
            control=results[tid]={}
            def test(label,base):
                if label not in control:control[label]={'combinations':0,'max':0,'min':101}
                best=control[label]
                for i,method in enumerate(pool):
                    report(temp/'report.md',{**base,**method})
                    v=m.evaluate(temp)
                    best['combinations']+=1
                    best['min']=min(v['raw_upper'],best['min'])
                    if v['raw_upper']>best['max']:
                        best.update(max=v['raw_upper'],method=i,program=v['program'],
                                    source=sum(round(r['program']-r['joint_points']-r['take_points'],4) for r in v['rows'].values()),
                                    eligible=[k+'.'+tag for k,r in v['rows'].items() for tag,z in r['review'].items() if z['facts']],
                                    full_pairs=[key for row in v['rows'].values() for key,z in row['cards'].items() if z['full']])
                        best['source']=round(best['source'],4)
            if tid.startswith("E"):
                for label,changes in data(tid,d):
                    write_midi(temp/'fixed.mid',d,changes)
                    test(label,{})
            else:
                base=m.parse(p/'reference/report.md',False)[0]
                test('current_perfect_source',base)
                if tid=='U02':
                    for line in base['duets']['D'].values():
                        line.pop(-2);line[-1][1]=40
                    base["duets"]["C"]={"x":[],"y":[]}
                    base["duets"]["B"]={"x":[],"y":[]}
                    test("v62_full_A_no_BC_lines_mirrored_D",base)
            print(tid,{k:v["max"] for k,v in control.items()},flush=True)
    return results


if __name__=='__main__':
    out=run(*map(Path,sys.argv[1:-1]))
    Path(sys.argv[-1]).write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n",encoding="utf8",newline="\n")
