"""PCM and event measurements. Not a listener study. Usage: python audit/soundcheck.py."""
import argparse
import json
from pathlib import Path
from itertools import combinations
import numpy as np
import soundfile as sf
from scipy import signal


def db(x):
    return round(10*float(np.log10(1.e-12+np.mean(x*x))),2)


def region(x,sr,at,dur):
    return x[max(0,round(at*sr)):round((at+dur)*sr)]


def examine(folder):
    pri=folder/'private'
    def r(n):return json.loads((pri/n).read_text(encoding="utf8"))
    d=r('rubric.json')
    if 'take_bpm' not in d:return None
    events=r('take_events.json')
    mix,sr=sf.read(folder/'input/take.wav')
    assert sr==32000 and mix.shape[1]==2 and np.max(abs(mix))<1.
    stems={role:sf.read(pri/(role+'_dry.wav'))[0] for role in {e['role'] for e in events}}
    assert all(len(y)==len(mix) and np.max(abs(y))<1. for y in stems.values())
    unit=60/(480*d['take_bpm']);out={}
    for row in d['rows']:
        for card in row['cards']:
            for s,xy in zip(card['sides'],'xy'):
                a,b=s['window'];u,v=s['probe'];mid=(u+v)/2
                onset=sorted((e['role'],round(e['tick']*unit,6),e['pitch']) for e in events
                         if e['role'] in s['roles'] and a<=e['sample']/sr<b)
                assert onset==sorted(map(tuple,s['notes']))
                for role in s['roles']:
                    in_probe=[e for e in events if e['role']==role and u<=e['sample']/sr<v]
                    carry=[e for e in events if e['role']==role and e['sample']/sr<u and e['nominal_end']*unit>mid]
                    state='new' if in_probe else ('carry' if carry else 'rest')
                    assert state==s['states'][role]
                    dry=stems[role]
                    signal_level=db(region(dry,sr,mid-.022,.044))
                    if state=='carry':assert signal_level>-42.,(folder,role,mid,signal_level)
                    measurements=[]
                    for r0,t,n in onset:
                        if r0!=role:continue
                        solo=db(region(dry,sr,t,.06));all_parts=db(region(mix.mean(axis=1),sr,t,.06))
                        assert solo>-55.
                        measurements.append([t,n,solo,round(solo-all_parts,2)])
                    out[card['id']+'.'+xy+'.'+role]=dict(state=state,center_dbfs=signal_level,attacks=measurements)
    summary={'frames':len(mix),'peak_dbfs':round(float(20*np.log10(abs(mix).max())),2),
             'notes_rendered':len(events),'scored_notes':sum(len(p['attacks'])for p in out.values()),
             'max_timing_ms':round(max(abs(e['sample']/sr-e['tick']*unit)for e in events)*1000,4),
             'sides_and_roles':len(out),'measurements':out}
    if d['id']=='E03':
        heads=[region(stems['Kick'],sr,e['sample']/sr,.070) for e in events if e['role']=='Kick']
        assert len({q.tobytes() for q in heads})==len(heads)
        corr=[max(abs(signal.correlate(a,b,mode='full')[len(a)-1-96:len(a)+96]))/(np.linalg.norm(a)*np.linalg.norm(b))
              for a,b in combinations(heads,2)]
        summary['kick_templates_70ms']={'hits':len(heads),'pairs':len(corr),
            'correlation_quantiles_0_50_90_100':np.round(np.quantile(corr,[0,.5,.9,1]),5).tolist()}
    return summary


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,help="New JSON file; otherwise print to stdout")
    args=parser.parse_args()
    root=Path(__file__).resolve().parents[1]; data={}
    for path in sorted((root/'tasks').glob('???')):
        result=examine(path)
        if result:
            data[path.name]=result
    out=json.dumps(data,ensure_ascii=False,indent=2)+'\n'
    if args.output:
        with args.output.open('x',encoding='utf8',newline='\n') as handle:
            handle.write(out)
    else:
        print(out,end='')


if __name__=='__main__':main()
