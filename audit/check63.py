"""Apply the official v6.3 scorer after candidate-side generation has finished.

No prose or vote simulations. raw_upper includes every factually eligible
component, even if prose, citations or other material are missing.
"""
import importlib.util
import json
import shutil
import sys
import tempfile
from pathlib import Path


def scorer(private):
    spec=importlib.util.spec_from_file_location("score",private/"score.py")
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def harvest(base,primary,extras):
    record={"version":"6.3","definition":"program plus all factually eligible review points, ignoring prose quality and completeness; not a formal score or model bound","tasks":{}}
    with tempfile.TemporaryDirectory() as td:
        sub=Path(td)
        for file in sorted(extras.glob('???/take.json')):
            tid=file.parent.name;priv=base/tid/"private";m=scorer(priv)
            bag=m.read(file)
            candidates=sorted((primary/tid).glob('*/report.md'))+sorted(file.parent.glob('*/report.md'))
            total=0;reject=0
            winners={}
            for src in candidates:
                isedit=tid.startswith("E")
                vals,*_=m.parse(src,isedit)
                if isedit:
                    shutil.copyfile(src.with_name("fixed.mid"),sub/"fixed.mid")
                for i,sup in enumerate(bag):
                    combined={**vals,**sup}
                    fence=chr(96)*3
                    (sub/"report.md").write_text("## 定量结果\n\n"+fence+"json\n"+
                        json.dumps(combined,ensure_ascii=False)+"\n"+fence+"\n",encoding="utf8")
                    r=m.evaluate(sub)
                    total+=1
                    if r['status']=='HARD_FAIL':
                        reject+=1;continue
                    if r['status']=='EVAL_ERROR':raise ValueError(r)
                    scores={k:r[k] for k in ('program','raw_upper')}
                    scores['cards']=round(sum(x['take_points'] for x in r['rows'].values()),4)
                    scores['source']=round(sum(x['program']-x['take_points']-x['joint_points'] for x in r['rows'].values()),4)
                    for metric,value in scores.items():
                        if metric not in winners or winners[metric][metric]<value:
                            winners[metric]=dict(prior=src.parent.name,supplement=i,**scores,
                                 joint=round(sum(x['joint_points'] for x in r['rows'].values()),4),
                                 eligible=[k+'.'+q for k,v in r['rows'].items() for q,e in v['review'].items() if e['facts']],
                                 pairs=[name for v in r['rows'].values() for name,c in v['cards'].items() if c['full']])
            record['tasks'][tid]=dict(primary=len(candidates),variants=len(bag),combinations=total,
                                       rejected_midi=reject,best=winners)
            print(tid,total,'invalid',reject,winners['raw_upper'],flush=True)
    return record


if __name__=="__main__":
    result=harvest(*map(Path,sys.argv[1:4]))
    Path(sys.argv[4]).write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf8",newline="\n")
