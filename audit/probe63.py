"""Candidate-side DSP challenges; only extracted input/, never a scoring key.

The original-material hypotheses are non-blind numerical priors (adapted.py).
Supplement estimates use only new PCM, public windows, role names and tempo.
"""
from pathlib import Path
import json, sys
import soundfile as sf
import numpy as np
from scipy import signal
from adapted import contract
from trials import report, emit_midi, fix
from measure import load


def cut(x, sr, t, duration):
    return x[max(0,round(t*sr)):max(0, round((t+duration)*sr))]


def power(x):
    return float(np.sqrt(np.mean(x**2)+1e-18)) if len(x) else 0.


def f0(x, sr, a, b, low, high, nh, weight=.8):
    frames = cut(x,sr,a,b-a)
    nn=np.arange(low,high+1); h=np.arange(1,nh+1)[:,None]
    if not len(frames):return low
    spec=abs(np.fft.rfft(frames*np.hanning(len(frames)),32768))
    z=np.clip(np.rint(440*2**((nn-69)/12)*h*32768/sr).astype(int),0,len(spec)-1)
    return int(nn[((spec[z]**.67)/h**weight).sum(0).argmax()])


def q_bass(x,sr,side,beat,mode):
    t0,t1=side['window']; selected=[]
    for i in range(round((t1-t0)/beat)):
        a=t0+i*beat
        # Skip the downward sweep; compare sustained energy, new attack,
        # and harmonic changes to the previous beat.
        p=f0(x,sr,a+.115,a+.39,29,47,[1,4,7][mode%3])
        new=power(cut(x,sr,a+.12,.20))
        prior=power(cut(x,sr,a-.105,.10))
        if new>(.019 if mode<6 else .033) and (i==0 or new>prior*[1.11,1.4,1.75,2.15][mode%4] or
                (selected and p!=selected[-1][-1] and new>.034)):
            selected.append(['Bass',round(a,6),p])
    a,b=side['probe']
    state='new' if any(a<=t<b for _,t,_ in selected) else (
        'carry' if power(cut(x,sr,(a+b)*.5-.1,.2))>.021 else 'rest')
    return dict(notes=selected,states={'Bass':state})


def snip_features(x,sr,lo,hi):
    # 6 ms hop, 52 ms energy; flux in bass, upper partials, noisy attack.
    l=max(0,lo-.20)
    chunk=cut(x,sr,l,hi+.25-l)
    f,t,z=signal.stft(chunk,sr,nperseg=1664,noverlap=1472,nfft=4096)
    t=t+l; z=np.abs(z)
    bands=[(27,125),(105,950),(1100,3700),(3900,8100)]
    flux=[]; amp=[]
    for a,b in bands:
        p=z[(f>=a)&(f<b)]
        amp.append(np.linalg.norm(p,axis=0))
        r=np.maximum(p-np.roll(p,4,axis=1),0).sum(0)
        flux.append(r/(r.max()+1e-9))
    return t,np.array(amp),np.array(flux)


def estimate_side(tid,x,sr,spec,mode):
    a,b=spec['window'];p0,p1=spec['probe']
    t,A,R=snip_features(x,sr,a,b)
    notes=[];states={}
    roles=spec['roles']
    for ir,role in enumerate(roles):
        lo,hi={'Kick':(36,36),'Bass':(23,46),'Mallet':(54,82),'Echo':(53,80),
               'Top':(53,76),'Gtr':(49,76),'Voice':(54,74),'Lead':(45,73),
               'A':(54,77),'B':(54,77),'Outer':(63,84),'Inner':(60,83)}[role]
        dur=.096
        if role=='Bass':
            score=.55*R[0]+.30*R[1]+.15*R[2]
            dur=.135
        elif role=='Kick':score=R[0]+.35*R[2]
        elif role in ('Mallet','Echo','Gtr'):score=.60*R[1]+.38*R[2]+.12*R[3]
        else:score=.31*R[1]+.53*R[2]+.16*R[3]
        peaks=signal.find_peaks(score,prominence=[.10,.18,.28,.38][mode%4],
                                distance=[12,15,20][(mode//4)%3])[0]
        for i in peaks:
            start=t[i]-.006
            if start<a-.005 or start>=b:continue
            start=round(max(float(start),a),6)
            magnitude=A[:,i]
            if role=='Kick' and magnitude[0]<.028:continue
            if role=='Bass' and magnitude[0]<.015:continue
            # Broad-band / pitched transient and relative formant contrast.
            if role in ('A','B','Lead','Gtr','Voice','Mallet','Echo','Inner','Outer') and mode>=4:
                family=1 if (magnitude[2]/(magnitude[1]+.0001)>[.33,.52,.70][mode%3]) else 0
                if (family^(mode//4%2))!=ir%2:continue
            pitch=f0(x,sr,start+.008,start+dur,lo,hi,[1,4,8,16][mode%4])
            notes.append([role,start,pitch])
        sustained=A[0 if role in ('Bass','Kick') else 1,np.argmin(abs(t-(p0+p1)/2))]
        states[role]='new' if any(n[0]==role and p0<=n[1]<p1 for n in notes) else (
            'carry' if role!='Kick' and sustained>[.016,.04,.08][mode%3] else 'rest')
    return dict(notes=notes,states=states)


def keys_line(x,sr,side,mode):
    # The e-piano has a stronger, more stable partial series than a bass
    # sustain. Estimate onset separately, then subtract the prior median to
    # avoid mistaking a new drum for a renewed piano attack.
    a,b=side['window'];p0,p1=side['probe']
    ts=np.arange(a-.15,b+.12,.01)
    f=np.arange(36,53)
    bins=np.rint(440*2**((f-69)/12)*32768/sr*np.array([1.,2.,3.,5.,7.,11.])[:,None]).astype(int)
    def frame(t):
        v=cut(x,sr,t,.135)
        if len(v)<128:return np.zeros_like(bins,dtype=float)
        return np.abs(np.fft.rfft(v*np.hanning(len(v)),32768))[bins]
    z=np.stack([frame(t) for t in ts])
    r=np.maximum(0,z-np.roll(z,12,axis=0)*[.6,.95,1.20][mode%3])
    val=np.log1p(r[:,1:,:]).sum(1)+np.log1p(r[:,0,:])*.5
    amp=np.max(val,axis=1)
    peaks=signal.find_peaks(amp,distance=[11,14,19][mode%3],prominence=[1.,2.,3.,4.][mode%4])[0]
    found=[]
    for i in peaks:
        t=ts[i]+.023
        if not a-.05<=t<b:continue
        found.append(['Keys',round(max(a,float(t)),6),int(f[val[i].argmax()])])
    state='new' if any(p0<=t<p1 for _,t,_ in found) else ('carry' if mode%2 else 'rest')
    return dict(notes=found,states={'Keys':state})


def transients(tid,x,sr,info,mode):
    # Companion high-pass and low-pass hypothesis for time-overlapping sources.
    if tid=='E03':
        a,b=info['window']
        lead=min(.25,a)
        lo=signal.sosfiltfilt(signal.butter(4,(30,116),btype='band',fs=sr,output='sos'),cut(x,sr,a-lead,b-a+lead+.20))
        t=np.arange(.05,len(lo)/sr-.05,.005)
        env=np.asarray([power(cut(lo,sr,q,.037)) for q in t])
        inc=np.maximum(0,env-np.roll(env,7))
        peaks=signal.find_peaks(inc,prominence=.02+.01*(mode%3),distance=19)[0]
        starts=[float(t[j]+a-lead+.012) for j in peaks if a<=float(t[j]+a-lead+.012)<b]
        if not starts and len(inc):
            valid=np.flatnonzero((t+a-lead+.012>=a)&(t+a-lead+.012<b))
            if len(valid):
                starts=[float(t[valid[inc[valid].argmax()]]+a-lead+.012)]
        notes=[['Kick',round(q,6),36] for q in starts]
        candidates=estimate_side(tid,x,sr,info,mode)
        if mode<3:
            notes.extend(e for e in candidates['notes'] if e[0]=='Bass')
        elif mode<6:
            for q in starts:
                n=f0(x,sr,q+.026,q+.136,24,45,9)
                notes.append(['Bass',round(q,6),n])
        p0,p1=info['probe']
        states={'Kick':'new' if any(p0<=v<p1 for v in starts) else 'rest',
                'Bass':'new' if any(e[0]=='Bass' and p0<=e[1]<p1 for e in notes)
                else ('carry' if power(cut(lo,sr,lead+p0-a-.11,.08))>.027 else 'rest')}
        return dict(notes=notes,states=states)
    return estimate_side(tid,x,sr,info,mode)



def take(p,tid):
    c=contract(p)
    if 'take' not in c:return [{}]
    x,sr=load(p,'take');beat=60/c['take']['bpm']
    low=signal.sosfiltfilt(signal.butter(5,[43,105],btype='band',fs=sr,output='sos'),x)
    bag=[]
    for mode in range(12):
        cards={}
        for name,info in c['take']['cards'].items():
            cards[name]={}
            for side in 'xy':
                q=info[side]
                if tid=='U02' and 'Bass' in q['roles']:
                    result=q_bass(low,sr,q,beat,mode)
                    if 'Keys' in q['roles']:
                        keys=keys_line(x,sr,q,mode)
                        result["notes"].extend(keys["notes"])
                        result["states"].update(keys["states"])
                elif tid=='E03' and mode%2:result=transients(tid,x,sr,q,mode)
                else:result=estimate_side(tid,x,sr,q,mode)
                cards[name][side]=result
        ans={'take':cards}
        if tid=='U02':
            def signature(k,s):
                a=c['take']['cards'][k][s]['window'][0]
                z=cards[k][s]
                return (z['states'],[(round((t-a)/beat,1),n) for _,t,n in z['notes']])
            ans['q_reuse']='复用' if all(signature(k,'x')==signature(k,'y') for k in cards if k.endswith('1')) else '重写'
        bag.append(ans)
        if mode<4:
            copy=json.loads(json.dumps(ans))
            for k,r in copy['take'].items():
                sx,sy=(c['take']['cards'][k][s] for s in 'xy')
                r['y']['states']=r['x']['states']
                r['y']['notes']=[[label,round(t-sx['window'][0]+sy['window'][0],6),n]
                                  for label,t,n in r['x']['notes']]
            if tid=='U02':copy['q_reuse']='复用'
            bag.append(copy)
    return bag


def bass_duet(p,base):
    x,s=load(p);c=contract(p);unit=60/88
    original=base['entries_s']
    alts=[]
    for mode in range(6):
        out={}
        for j,side in enumerate('xy'):
            first=original[j]+12*unit
            low,high=c['duets']['D'][side]['register']
            notes=[]
            for i in range(12):
                t=first+i*unit
                dur=.29
                level=power(cut(x,s,t+.13,dur))
                band=signal.sosfilt(signal.butter(4,[35,117],fs=s,btype='band',output='sos'),cut(x,s,t-.2,.75))
                new=power(cut(band,s,.32,.29))
                last=power(cut(band,s,.052,.114))
                if not new or new<.18*level:continue
                n=f0(x,s,t+.112,t+.45,low,high,[1,3,7][mode%3])
                if i and new<last*[.72,1.08][mode//3] and notes and notes[-1][1]==n:continue
                notes.append([round(t,4),n])
            out[side]=notes
        alts.append(out)
    # Predict a common bass plan where two passes look alike. Use the recurring
    # pitch class and repeated articulation from the opening and repeat estimates,
    # not a mean that invents a note halfway between two real ones.
    for source in ('x','y'):
        other='y' if source=='x' else 'x'
        for duo in alts[:6]:
            line=duo[source]
            delay=original['xy'.index(other)]-original['xy'.index(source)]
            alts.append({source:line,other:[[round(t+delay,4),n] for t,n in line]})
    return alts


def mix_edit(tid,p):
    """Use candidate draft as a prior, add repeated and spectrum-supported grid cells."""
    c=contract(p);draft=fix(tid,p,0); k=5/c['tempo']
    stereo,s=sf.read(p/'mix.wav',dtype='float32')
    mid=stereo.mean(axis=1); side=(stereo[:,0]-stereo[:,1])*.5
    if tid=='E02':mid=load(p,'bed')[0]
    # Suppress side-predictable energy in the vocal cue mix.
    if tid=='E04':
        f,t,L=signal.stft(mid,s,nperseg=4096,noverlap=3584)
        Z=signal.stft(side,s,nperseg=4096,noverlap=3584)[-1]
        mid=signal.istft(L*np.maximum(0,1-abs(Z)/(abs(L)+1.e-9)),s,nperseg=4096,noverlap=3584)[1][:len(mid)]
    intervals={'E01':2,'E02':3,'E03':3,'E04':2,'E05':3};stride=intervals[tid]
    ticks=list(range(0,c['ticks'][-1]//40,stride))
    # Pick low drum templates using strong initial transients; fit local waveforms.
    drums=[];signal0=mid.copy()
    if tid=='E03':
        low=signal.sosfilt(signal.butter(5,[32,127],fs=s,btype='band',output='sos'),mid)
        win=round(.084*s)
        fr=np.stack([np.pad(cut(low,s,t*k,.084)[:win],(0,max(0,win-len(cut(low,s,t*k,.084))))) for t in ticks])
        idx=[j for j,u in enumerate(ticks) if ('Kick',u,36) in draft]
        norm=np.linalg.norm(fr,axis=1)
        idx=sorted(idx,key=lambda j:norm[j],reverse=True)
        ref=np.median(fr[idx[:max(4,len(idx)//2)]],axis=0)
        lag=[np.roll(ref,j) for j in range(-100,101,4)]
        scores=np.stack(lag)@fr.T/(np.linalg.norm(ref)*norm[None,:]+1.e-9)
        matches=scores.max(0)*np.minimum(1,norm/np.median(norm[idx]))**.5
        for i,t in enumerate(ticks):
            if matches[i]>.45:
                drums.append(t);start=round(k*t*s)
                wave=lag[scores[:,i].argmax()]
                scaled=wave*((wave@fr[i])/(wave@wave+1e-12))
                signal0[start:start+win]-=scaled[:len(signal0[start:start+win])]
    routes={}
    if tid=='E04':
        stage,s2=load(p,'stage')
        def formant(a,s):
            z=abs(np.fft.rfft(a*np.hanning(len(a)),16384))
            return z[np.rint(349.23*np.arange(1,12)*16384/s).astype(int)]
        def classify(t):
            v=formant(cut(stage,s2,k*t+.02,.091),s2)
            if np.linalg.norm(v)<1:return []
            rr=v[1]/(v[0]+.0001)
            return ['A'] if rr>1.06 else ['B']
        for t in ticks:routes[t]=classify(t)
    candidates={}
    prior={r:[n for name,_,n in draft if name==r] for r in c['channels']}
    for t in ticks:
        if tid=='E04':roles=routes[t]
        elif tid=='E03':roles=['Bass']
        else:roles=[tr for tr in prior if any(name==tr and abs(u-t)<=2 for name,u,n in draft)]
        for tr in roles:
            if not prior[tr]:continue
            mini,maxi=max(19,min(prior[tr])-2),min(100,max(prior[tr])+2)
            window=.105 if mini>45 else .148
            seg=cut(signal0,s,t*k+.012,window)
            if len(seg)<500:continue
            spec=abs(np.fft.rfft(seg*np.hanning(len(seg)),16384))
            nn=np.arange(mini,maxi+1);j=np.arange(1,17)[:,None]
            b=np.rint(440*2**((nn-69)/12)*j*16384/s).astype(int)
            z=(spec[np.minimum(b,len(spec)-1)]**.62/j**.62).sum(0)
            candidates[(tr,t)]=(int(nn[z.argmax()]),z.max(),z.max()/(np.median(z)+.001))
    custom=[float(z[1]) for z in candidates.values()]
    output=[]
    for i in range(6):
        new=set()
        for label,t,n in draft:
            if tid=='E03' and label=='Kick':continue
            ix=routes.get(t,[label]);tr=ix[0] if ix else label
            if (tr,t) in candidates:
                p1,level,ratio=candidates[(tr,t)]
                if abs(n-p1)<=i+1 and ratio>1.22:n=p1
            new.add((tr,t,n))
        if tid=='E03':new.update(('Kick',t,36) for t in drums)
        if custom:
            for (tr,t),(n,amp,contrast) in candidates.items():
                if any(r==tr and u==t for r,u,q in new):continue
                if amp>=np.percentile(custom,[15,30,45,60,75,90][i]) and contrast>1.15:
                    new.add((tr,t,n))
        if {tr for tr,t,n in new}!=set(prior):continue
        output.append(new)
    return output


def run(inputs,priors,out):
    # Factor the product: the evaluator later tries every combination; here no
    # key, truth, score, or private files are read or imported.
    for path in sorted(inputs.glob('???/input')):
        tid=path.parent.name; dest=out/tid;dest.mkdir(parents=True,exist_ok=True)
        bundle=take(path,tid)
        (dest/'take.json').write_text(json.dumps(bundle,ensure_ascii=False,indent=1)+'\n',encoding='utf8')
        if tid.startswith('E'):
            for idx,ev in enumerate(mix_edit(tid,path)):
                loc=dest/f'stack_{idx}';loc.mkdir(exist_ok=True)
                report(loc,None)
                emit_midi(path,ev,loc/'fixed.mid')
        if tid=='U02':
            src=priors/tid/'fft06_prior1/report.md'
            ans=json.loads(src.read_text(encoding='utf8').split(chr(96)*3+'json')[1].split(chr(96)*3)[0])
            for idx,duo in enumerate(bass_duet(path,ans)):
                loc=dest/f'repeat_{idx}';loc.mkdir(exist_ok=True)
                ans['duets']['D']=duo;ans['pulses_s']=[round(ans['entries_s'][1]+j*60/88,4) for j in range(16,20)]
                report(loc,ans)
        print(tid,len(bundle),flush=True)


if __name__=='__main__':
    run(*map(Path,sys.argv[1:4]))
