"""Multi-pitch and stereo estimators; no key, stem or rendering event data.

New guesses are written before scoring. The original-listening attempts inherit
only the old answer priors from trials.py; they are not fresh model responses.
"""
import json
import sys
from pathlib import Path

import numpy as np
from scipy import signal, ndimage
import soundfile as sf
import mido

from ensemble63 import read, save, hz, waveform, issued, group_near, midi_file, band
from trials import guesses


def frame(x, width, top=100, low=22, kind='harm'):
    # 10 ms hop; estimate harmonic stacks and changes in attack colour.
    # Bandwise normalisation prevents a strong single partial choosing octaves.
    size=4096
    f,t,z=signal.stft(x,12000,nperseg=width,noverlap=width-120,nfft=size)
    a=abs(z);del z
    midi=np.arange(low,top+1)
    fundamental=hz(midi)
    partials=(np.arange(1,13) if kind=='harm' else
              np.array([1.,3.956,8.86 if kind=='wood' else 7.92]))
    bins=np.rint(fundamental[:,None]*partials[None,:]/f[1]).astype(int)
    small=ndimage.maximum_filter1d(a,size=3,axis=0)
    amp=small[np.minimum(len(a)-1,bins)]
    amp[bins>=len(a)]=0
    form=amp[:,0]
    if kind=='harm':
        mid=amp[:,1:6].mean(1)
        high=amp[:,6:].mean(1)
        val=(np.sum(amp**.65/partials[None,:,None]**.38,axis=1)*
             np.maximum(.0001,form)**.25)
        # Penalise subharmonic interpretations with an absent odd series.
        val*=np.minimum(1.,(.001+amp[:,::2].sum(1))/(.005+amp[:,1::2].sum(1))+.15)
    else:
        val=form**.55*amp[:,1]**.69*(amp[:,2]+.001)**.35
        mid,high=amp[:,1],amp[:,2]
    flux=lambda u,v: np.maximum(0,a[(f>u)&(f<v)]-np.roll(a[(f>u)&(f<v)],3,axis=1)).sum(0)
    return dict(t=t,m=midi,base=form,mid=mid,top=high,score=val,
                attack=flux(550,4850),body=flux(38,660),amplitude=np.linalg.norm(a,axis=0))


def extract(F,scope,region,method,pitch_weight=0.):
    t=F['t'];low,high=region
    ids=np.flatnonzero((F['m']>=low)&(F['m']<=high))
    a,b=scope
    at=np.flatnonzero((t>=a-.06)&(t<=b+.06))
    val=F['score'][ids,:]
    rise=np.maximum(0,val-np.roll(val,6,axis=1))
    first=ndimage.gaussian_filter1d(rise.max(0),1.)
    v=np.maximum(0,F['attack']+.22*F['body'])
    strength=first/(1e-8+first[at].max())+v/(1e-8+v[at].max())*[.2,.5,1.,1.8][method%4]
    res=signal.find_peaks(strength[at],distance=[8,9,11,14][method%4],
                          prominence=strength[at].max()*[.13,.22,.32][method//4%3])[0]
    for j in at[res]:
        s=t[j]-.019
        if not a-.012<=s<b:continue
        start=round(max(float(s),a),6)
        if start>=b:continue
        sl=slice(j,min(j+7,len(t)))
        weight=(val[:,sl].mean(1)+rise[:,sl].mean(1)*[0.,.4,1.4,2.][method%4])
        weight*=np.exp(pitch_weight*(F['m'][ids]-low))
        k=ids[weight.argmax()]
        lo=F['base'][k,sl].mean();mid=F['mid'][k,sl].mean();hi=F['top'][k,sl].mean()
        yield start,int(F['m'][k]),float(lo),float(mid),float(hi),int(j),float(strength[j])


def bowed_or_plucked(tid,F,sp,mode):
    a,b=sp['window'];u,v=sp['probe']
    roles=sp['roles'];notes=[]
    if 'Bass' in roles:
        for t,p,base,mid,hi,j,val in extract(F,(a,b),(23,47),mode):
            if base>.022 and mid>.004:notes.append(['Bass',t,p])
    if 'Mallet' in roles or 'Echo' in roles:
        # Identify which mallet has the dominant non-harmonic higher mode.
        for r in ('Mallet','Echo'):
            if r not in roles:continue
            Q=F[r]
            for t,p,base,mid,hi,j,val in extract(Q,(a,b),(52,83),mode):
                if base<.015 or mid<.012 or mid/base<.18:continue
                w=Q['score'][:,j:j+5].mean(1);w[Q['m']<52]=0
                peaks=signal.find_peaks(w,distance=2,height=.28*w.max())[0]
                for k in sorted(peaks,key=lambda k:-w[k])[:3 if r=='Mallet' else 1]:
                    if Q['base'][k,j:j+5].mean()>.01 and Q['mid'][k,j:j+5].mean()>.011:
                        notes.append([r,t,int(Q['m'][k])])
    for t,p,base,mid,hi,j,val in extract(F,(a,b),(61,85) if tid=='U01' else (47,76),mode):
        if base<.012 or mid<.0028:continue
        brightness=(hi+.001)/(mid+.001)
        colour=mid/(base+.002)
        harmony=F['score'][:,j:j+6].mean(1)
        if tid=='U01':
            r='Outer' if brightness>[.31,.42,.54][mode//4] else 'Inner'
            if mode%4==0:r='Outer' if p>72 else 'Inner'
        elif tid=='E04':
            # Two voices produce different spectral envelopes. The strongest
            # melodic band need not be the fundamental of the underlying vowel.
            ratio=F['timbre'][j:j+6].mean()
            r='A' if ratio>[.05,.18,.32][mode//4] else 'B'
            if mode%4==1 and F['amplitude'][j:j+5].mean()>.162:
                notes.append(['A' if r=='B' else 'B',t,p])
        elif tid=='E01':
            if 'Lead' not in roles or p>70 or colour<.38:continue
            r='Lead'
        else:
            r='Gtr' if colour<[.20,.29,.40][mode//4] else 'Voice'
            if 'Gtr' in roles and r=='Gtr' and mode%2:
                upper=np.flatnonzero((F['m']>p+1)&(F['m']<p+14))
                if len(upper) and max(harmony[upper])>harmony.max()*.65:
                    notes.append(['Gtr',t,int(F['m'][upper[harmony[upper].argmax()]])])
        if r in roles:notes.append([r,t,p])
    states={}
    for r in roles:
        prior=[(t,n) for role,t,n in notes if role==r and t<u]
        if prior:
            at,n=prior[-1];q=int(round((u+v)*50));k=int(n-F['m'][0])
            before=F['base'][k,int(at*100):int(at*100)+9].max()
            states[r]=F['base'][k,q-3:q+4].mean()>[.15,.28,.48][mode//4]*before
        else:states[r]=False
    return issued(sp,notes,states)


def ratio(x):
    f,t,z=signal.stft(x,12000,nperseg=840,noverlap=720,nfft=4096)
    w=np.abs(z)
    def av(lo,hi):return np.linalg.norm(w[(f>=lo)&(f<hi)],axis=0)
    return (av(740,1040)+.15*av(1460,1720)-av(415,675))/(.01+av(135,1125))


def kit(F,sp,mode):
    a,b=sp['window'];u,v=sp['probe']
    selected=[]
    t=F['t'];idx=np.flatnonzero((t>=a-.038)&(t<b+.035))
    # A drum is an independent sweep: positive low-band step with an early
    # high-frequency snap, and no requirement for a simultaneous string.
    peaks=signal.find_peaks(F['drum'][idx],distance=[10,12,15,9][mode%4],
                        prominence=[.028,.046,.08][mode//4])[0]
    for j in idx[peaks]:
        when=t[j]-.014
        if a-.015<=when<b and F['drum'][j]>.032:selected.append(['Kick',when,36])
    for when,p,base,mid,hi,j,val in extract(F,(a,b),(23,48),mode):
        if mid<[.005,.008,.011][mode//4] or base<.009:continue
        k=p-F['m'][0]
        if j>8 and (F['mid'][k,j+1:j+5].mean()<[.9,1.4,2.,2.4][mode%4]*F['mid'][k,j-7:j-2].mean()):continue
        selected.append(['Bass',when,p])
    k=int((u+v)*50)
    held=F['mid'][:26,k-4:k+5].mean(1).max()>.0064
    return issued(sp,selected,{'Bass':held})


def keyboard(F,sp,mode):
    a,b=sp['window'];u,v=sp['probe']
    notes=[]
    if 'Bass' in sp['roles']:
        for t,p,base,mid,hi,j,val in extract(F,(a,b),(30,44),mode):
            if base>.011 and mid>.004 and hi>.0016:
                notes.append(['Bass',t,p])
        for t,p,base,mid,hi,j,val in extract(F,(a,b),(36,52),mode,.09):
            if base>.014 and .003<mid<.032 and hi<.0065 and p>=36:
                notes.append(['Keys',t,p])
    else:
        for t,p,base,mid,hi,j,val in extract(F,(a,b),(53,72),mode):
            if base>.013 and mid>.006:notes.append(['Top',t,p])
    j=int((u+v)*50)
    return issued(sp,notes,{'Bass':F['base'][:19,j-6:j+6].mean(1).max()>.025})


def take(path,tid,c):
    if 'take' not in c:return [{}]
    x=waveform(path,'take')
    F=frame(x,1200 if tid in ['U02','E03'] else 840,86)
    if tid=='E01':
        for name,kind in [('Mallet','wood'),('Echo','echo')]:
            F[name]=frame(x,720,84,50,kind)
    if tid=='E04':F['timbre']=ratio(x)
    if tid=='E03':
        low=band(x,29,122);snap=band(x,1300,3900)
        env=lambda y:np.sqrt(np.maximum(0.,ndimage.uniform_filter1d(y.astype(float)**2,470)))[::120]
        a,z=env(low),env(snap)
        F['drum']=a-np.roll(a,5)+.17*a+.75*(z-np.roll(z,3))
    out=[]
    for mode in range(12):
        row={}
        for cid,v in c['take']['cards'].items():
            obj=row[cid]={}
            for s in 'xy':
                if tid=='E03':obj[s]=kit(F,v[s],mode)
                elif tid=='U02':obj[s]=keyboard(F,v[s],mode)
                else:obj[s]=bowed_or_plucked(tid,F,v[s],mode)
        ans={'take':row}
        if tid=='U02':
            sig=lambda s:([e[2]for e in s['notes']if e[0]=='Bass'],s['states'].get('Bass'))
            ans['q_reuse']='重写' if any(sig(z['x'])!=sig(z['y']) for z in row.values()) else '复用'
        out.append(ans)
    return out


def report(dest,data):
    dest.mkdir(parents=True,exist_ok=True)
    f=chr(96)*3
    (dest/'report.md').write_text('## 定量结果\n\n'+f+'json\n'+json.dumps(data,ensure_ascii=False)+'\n'+f+'\n',encoding='utf8',newline='\n')


def voice_stage(path,dest,c):
    # Simulate the stereo mid/side residual with a per-bin music estimate,
    # then route the proposed syllables by the separately audible mic slate.
    stereo,sr=sf.read(path/'mix.wav',dtype='float32')
    mid=signal.resample_poly(stereo.mean(1),12000,sr)
    side=signal.resample_poly(stereo[:,0]-stereo[:,1],12000,sr)
    def stft(x):return signal.stft(x,12000,nperseg=1440,noverlap=1200,nfft=2048)[2]
    A=stft(mid);B=stft(side)
    est=A*np.clip(1-abs(B)*.68/(abs(A)+1.e-8),.03,1)
    voice=signal.istft(est,12000,nperseg=1440,noverlap=1200,nfft=2048)[1]
    stage=waveform(path,'stage')
    duty=ratio(stage)
    F=frame(voice,960,80,49)
    grid=c['write_grid_ticks'];rate=c['tempo']*8
    draft=set()
    for tr in mido.MidiFile(path/'draft.mid').tracks:
        t=0
        for e in tr:
            t+=e.time
            if e.type=='note_on' and e.velocity:draft.add((t,e.note))
    for mode in range(12):
        candidates=set(draft) if mode%3 else set()
        output=set()
        for t,p,lo,m,h,j,st in extract(F,(0.,c['ticks'][-1]/rate),(53,77),mode):
            tick=round(t*rate/grid)*grid
            if tick>=c['ticks'][-1]:continue
            if lo+m<.003:continue
            old=[(a,n) for a,n in candidates if abs(tick-a)<grid and abs(p-n)<5]
            if mode%3==1:candidates.difference_update(old)
            candidates.add((tick,p))
        for tick,n in sorted(candidates):
            j=round(tick*100/rate)+2
            position=np.median(duty[j:j+9])
            role='A' if position>[0,.11,.2][mode//4] else 'B'
            output.add((role,tick,n))
            if mode%4==1 and abs(position)<.11:output.add(('B' if role=='A' else 'A',tick,n))
        if len(set(e[0]for e in output))<2:continue
        sub=dest/f'stage_{mode:02}';report(sub,{})
        midi_file(sub/'fixed.mid',c,group_near(output))


def source_lines(path,tid,dest,c,priors):
    stereo,sr=sf.read(path/'mix.wav',dtype='float32')
    mid=stereo.mean(1);side=(stereo[:,0]-stereo[:,1])/2
    if tid=='U05':
        offset=round(priors[1]['lag_ms'][1]*sr/1000)
        bed=np.roll(sf.read(path/'bed.wav',dtype='float32')[0].mean(1),-offset)
        side=mid-bed*(bed@mid)/(bed@bed)
    elif tid in ('U04','U02'):side=mid-.84*side
    sig=[signal.resample_poly(y,12000,sr)for y in (mid,side)]
    lines=[{} for i in range(12)]
    for letter,d in c['duets'].items():
        for xy,info in d.items():
            a,b=info['window'];low,high=info['register'];start=max(0.,a-.35)
            for i,y in enumerate(sig):
                F=frame(y[round(start*12000):round((b+.4)*12000)],1440 if low<50 else 1080,
                        high,low)
                for mode in range(i,12,2):
                    line=[]
                    for t,p,lo,m,h,j,v in extract(F,(a-start,b-start),(low,high),mode,
                               (.052 if '上' in info['role'] else -.032 if '低' in info['role'] else 0.)):
                        at=round(t+start,6)
                        if not a<=at<b:continue
                        if line and abs(at-line[-1][0])<.068:continue
                        line.append([at,p])
                    lines[mode].setdefault(letter,{})[xy]=line[:64]
    for mode,z in enumerate(lines):
        report(dest/f'pitch_{mode:02}',dict(priors[1+mode%3],duets=z))


def run(inputs,out):
    opts=guesses(inputs) if (inputs/'U05/input').is_dir() else {}
    for path in sorted(inputs.glob('???/input')):
        tid=path.parent.name;c=read(path/'answer_contract.json')
        dest=out/tid
        if tid=='E04':voice_stage(path,dest,c)
        if tid.startswith('U'):source_lines(path,tid,dest,c,opts[tid])
        bag=take(path,tid,c)
        save(dest/'take.json',bag)
        print(tid,len(bag),flush=True)


if __name__=='__main__':
    run(*map(Path,sys.argv[1:3]))
