"""Privileged selection at increasing resolution. No candidate sees these data.

Supply correct original answers (including original MIDI) and let the evaluator
use the key to cherry-pick valid estimates of the new rehearsal. This control
cannot stand in for a single submitted answer. It re-runs the real evaluator.
"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

from boundaries import score_module
from transfer63 import report


def splice(m, d, pool, level):
    result={}
    for row in d['rows']:
        for c in row['cards']:
            cid=c['id']
            pairs=[m.asmap(p.get('take')).get(cid) for p in pool]
            pairs=[p for p in pairs if isinstance(p,dict) and 'x' in p and 'y' in p]
            if not pairs:raise ValueError(cid)
            options=[m.compare_cards({'take':{cid:v}},dict(cards=[c]))[cid] for v in pairs]
            def best(values):
                return pairs[max(range(len(pairs)),key=lambda i:values(options[i]))]
            if level=='card':
                result[cid]=best(lambda v:v['ratio'])
            elif level=='side':
                result[cid]={s:best(lambda v:(v[s]['exact'],v[s]['score']))[s] for s in 'xy'}
            elif level=='role':
                combined=result[cid]={}
                for i,s in enumerate('xy'):
                    spec=c['sides'][i]
                    notes=[];states={}
                    for role in spec['roles']:
                        key=dict(roles=[role],window=spec['window'],probe=spec['probe'],
                                 notes=[e for e in spec['notes'] if e[0]==role],
                                 states={role:spec['states'][role]})
                        source=[dict(notes=[e for e in p[s]['notes'] if e[0]==role],
                                     states={role:p[s]['states'][role]}) for p in pairs]
                        choice=max(source,key=lambda v:m.compare_side(v,key)['exact'])
                        notes.extend(choice['notes']);states.update(choice['states'])
                    combined[s]=dict(notes=sorted(notes,key=lambda e:e[1]),states=states)
            else:raise ValueError(level)
    return result


def run(tasks,folders):
    controls={'protocol':'Correct primary + best prediction per card, side or role using the answer key. '
                        'These are privileged cherry-picked composites, not actual model submissions.',
              'tasks':{}}
    with tempfile.TemporaryDirectory() as tmp:
        sub=Path(tmp)
        for t in ('E01','E02','E03','E04','E05','U01','U02'):
            private=tasks/t/'private';m=score_module(private);d=m.read(private/'rubric.json')
            pool=[]
            for folder in folders:
                path=folder/t/'take.json'
                if path.is_file():pool+=m.read(path)
            data=controls['tasks'][t]={'take_estimates':len(pool)}
            src=m.parse(private/'reference/report.md',False)[0]
            if t.startswith('E'):
                shutil.copyfile(private/'reference/fixed.mid',sub/'fixed.mid')
            for level in ['card','side','role']:
                ans={**src,'take':splice(m,d,pool,level)}
                report(sub/'report.md',ans)
                v=m.evaluate(sub)
                assert 'rows' in v and v['program'] is not None
                data[level]={'raw_upper':v['raw_upper'],'program':v['program'],
                     'complete_cards':[k for r in v['rows'].values() for k,o in r['cards'].items() if o['full']],
                     'eligible':[key+'.'+tag for key,r in v['rows'].items() for tag,x in r['review'].items() if x['facts']]}
            print(t,*(data[level]['raw_upper'] for level in ('card','side','role')),flush=True)
    return controls


if __name__=='__main__':
    obj=run(Path(sys.argv[1]),list(map(Path,sys.argv[2:-1])))
    Path(sys.argv[-1]).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf8',newline='\n')
