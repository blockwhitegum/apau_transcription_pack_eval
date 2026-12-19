"""Additional candidate-side diagnostics. Run without a key, using extracted input files.

Uses stable upper partials, changes of spectral colour and repeat alignment.
No source scores, evaluation modules, private stems or render metadata are used.
This is an in-development heuristic, not an independent model.
"""
import json
from pathlib import Path
import sys

import mido
import numpy as np
import soundfile as sf
from scipy import signal, ndimage


def read(p):
    return json.loads(p.read_text(encoding="utf8"))


def save(p,x):
    p.parent.mkdir(exist_ok=True,parents=True)
    p.write_text(json.dumps(x,ensure_ascii=False,indent=1)+"\n",encoding="utf8",newline="\n")


def waveform(p,name):
    a,s=sf.read(p/(name+'.wav'),dtype='float32',always_2d=True)
    return signal.resample_poly(a.mean(1),12000,s)


def cut(x,t,d):
    return x[max(0,round(t*12000)):max(0,round((t+d)*12000))]


def rms(x):
    return float(np.sqrt(np.mean(x*x)+1.e-15)) if len(x) else 0.


def hz(p):
    return 440*2.**((p-69)/12)


def band(x,lo,hi):
    return signal.sosfiltfilt(signal.butter(4,(lo,hi),fs=12000,btype='bandpass',output='sos'),x)


def energy(x,t,d):
    z=np.r_[0.,np.cumsum(x.astype(float)**2)]
    n=round(d*12000)
    starts=np.rint(t*12000).astype(int)
    a=np.clip(starts,0,len(x))
    b=np.clip(starts+n,0,len(x))
    return np.sqrt((z[b]-z[a])/n)


def harmonics(y,midi,parts):
    z=abs(np.fft.rfft(y*np.hanning(len(y)),16384))
    bins=(hz(midi)*parts[:,None]*16384/12000).round().astype(int)
    return z[np.minimum(bins,len(z)-1)]/max(1,len(y)) * 4


def pitched(x,t,lo,hi,d=.11,k=9,prefer=None,subtracted=False):
    midi=np.arange(lo,hi+1)
    parts=np.arange(1,k+1)
    z=harmonics(cut(x,t+.005,d),midi,parts)
    if subtracted:
        old=harmonics(cut(x,t-d,d),midi,parts)
        z=np.maximum(0,z-.7*old)
    salience=(z**.8/parts[:,None]**.41).sum(0)
    if prefer is not None:
        salience*=np.exp(-.017*abs(midi-prefer))
    return int(midi[salience.argmax()]),float(salience.max())


def issued(info,notes,states):
    # Use physical attack times in each window. Estimate sustain only when
    # the queried subinterval has no independent onset for that role.
    a,b=info["window"];u,v=info["probe"]
    events=[]
    for tr,t,n in sorted(notes,key=lambda e:e[1]):
        if tr not in info['roles'] or not a-.014<=t<b:continue
        el=[tr,round(max(a,float(t)),6),int(n)]
        if el not in events and el[1]<b:events.append(el)
    status={r:('new' if any(tr==r and u<=t<v for tr,t,n in events) else
              'carry' if states.get(r) else 'rest') for r in info['roles']}
    return dict(notes=events,states=status)


def rhythm(x):
    # Isolate the downward-sweeping drum, then require the bass to also
    # create partials *above* the moving drum fundamental.
    t=np.arange(0,len(x)/12000,.003)
    lo=band(x,27,113);mid=band(x,131,860);top=band(x,900,4200)
    bw=energy(lo,t+.009,.052)-energy(lo,t-.049,.044)
    pluck=energy(mid,t+.010,.055)-energy(mid,t-.043,.039)
    burst=energy(top,t+.002,.012)-energy(top,t-.019,.017)
    transient=ndimage.gaussian_filter1d(np.maximum(0,burst)+np.maximum(0,pluck),1.)
    body=ndimage.gaussian_filter1d(bw+.24*burst-.1*pluck,1.4)
    def side(info,mode):
        a,b=info['window'];u,v=info['probe']
        q=np.flatnonzero((t>=a-.012)&(t<b))
        drums=signal.find_peaks(body[q],distance=31,prominence=[.029,.047,.073,.095][mode%4])[0]
        picks=signal.find_peaks(transient[q],distance=[24,33,39][mode%3],
                   prominence=[.009,.016,.024,.038][mode//4%4])[0]
        events=[]
        for j in q[drums]:
            if body[j]>.021:events.append(['Kick',t[j]+.008,36])
        for j in q[picks]:
            when=t[j]+.006
            bass=energy(lo,np.array([when+.029]),.076)[0]
            if bass<.019:continue
            if pluck[j]<.007 and any(abs(when-v[1])<.022 for v in events):continue
            note,score=pitched(x,when,22,48,d=[.085,.135][mode%2],
                           k=[5,10][mode//2%2],subtracted=bool(mode//8%2))
            if score>.051:events.append(['Bass',when,note])
        held=rms(cut(mid,(u+v)/2-.044,.088))>[.012,.019,.028][mode%3]
        return issued(info,events,{'Bass':held})
    return side


def timbre_profile(x,groups):
    # Sample nonempty harmonic plateaus from each calibration phrase, using
    # spectral envelopes in frequency bands (not the reference pitch).
    f,t,z=signal.stft(x,12000,nperseg=960,noverlap=840,nfft=2048)
    z=abs(z);power=np.linalg.norm(z,axis=0)
    activity=t[power>.28*power.max()]
    spans=np.split(activity,np.flatnonzero(np.diff(activity)>.38)+1)
    if len(spans)!=groups:
        spans=np.array_split(activity,groups)
    def colour(z):
        val=np.stack([np.linalg.norm(z[(f>=u)&(f<v)],axis=0) for u,v in
                    ((90,520),(520,755),(755,1050),(1050,1440),(1440,2010),(2010,3050),(3050,4700))])
        return val/(np.linalg.norm(val,axis=0)+1.e-9)
    templates=np.stack([np.median(colour(z[:,np.isin(t,span)]),axis=1) for span in spans])
    def identify(x):
        y=np.abs(np.fft.rfft(x*np.hanning(len(x)),2048))
        return int((templates@colour(y)).argmax())
    return identify


def melodic(x,path,tid):
    roles={'E04':['A','B'],'U01':['Outer','Inner']}[tid]
    recognize=timbre_profile(waveform(path,'roles'),2)
    f,t,z=signal.stft(x,12000,nperseg=660,noverlap=612,nfft=2048)
    z=abs(z)
    attacks=ndimage.gaussian_filter1d(np.maximum(z-np.roll(z,6,axis=1),0)[(f>=255)&(f<=4800)].sum(0),1)
    def side(info,mode):
        a,b=info['window'];q=np.flatnonzero((t>=a-.048)&(t<b+.018))
        peaks=signal.find_peaks(attacks[q],distance=[17,23,30,38][mode%4],
                    prominence=[.125,.20,.3,.45][mode//4]*attacks[q].max())[0]
        events=[]
        for i in q[peaks]:
            start=t[i]-.011
            if start<a-.021 or start>=b:continue
            n,amp=pitched(x,start,61 if tid=='U01' else 53,85 if tid=='U01' else 76,
                           .082,10,subtracted=bool(mode%2))
            if amp<.049:continue
            voice=roles[recognize(cut(x,start+.009,.078))]
            if mode%4==1 and tid=='U01':voice=roles[int(n<72)]
            if mode%4==2:voice=roles[int(len(events)%2==1)]
            events.append([voice,start,n])
            if mode%4==3 and amp>.45:events.append([roles[1-roles.index(voice)],start,n])
        sustained=rms(cut(x,a-.062,.06))>.04
        return issued(info,events,{role:(sustained if mode%4!=1 else tid=='U01') for role in roles})
    return side


def piano_bass(x,c):
    # U02: subtract a time-locked copy before harmonic analysis. Trial both
    # channels of evidence: raw low-frequency onset and the non-repeated residue.
    beat=60/c['take']['bpm']
    offset=round((c["take"]["cards"]["A1"]["y"]["window"][0]-
                  c["take"]["cards"]["A1"]["x"]["window"][0])*12000)
    diff=x.copy()
    diff[:offset]-=x[offset:2*offset];diff[offset:2*offset]-=x[:offset]
    low=band(x,40,98);upper=band(x,100,650)
    t=np.arange(.01,len(x)/12000,.006)
    rise=energy(upper,t+.014,.054)-energy(upper,t-.046,.038)
    def side(info,mode):
        a,b=info['window'];u,v=info['probe']
        events=[]
        if 'Bass' in info['roles']:
            y=diff if mode%2 else x
            for j in range(round((b-a)/beat)):
                t0=a+j*beat
                n,q=pitched(y,t0+.095,33,46,.29,[1,3,7,10][mode%4])
                vol=rms(cut(low,t0+.138,.23))
                prior=rms(cut(low,t0-.166,.13))
                new=rms(cut(upper,t0+.013,.063))
                if vol>.015 and (not j or vol>[.65,.90,1.4,1.8][mode//4]*prior or new>.051):
                    events.append(['Bass',t0,n])
        role='Keys' if 'Keys'in info['roles'] else 'Top'
        q=np.flatnonzero((t>=max(0,a-.025))&(t<b))
        peaks=signal.find_peaks(rise[q],prominence=[.012,.020,.026,.033][mode%4],
                     distance=[22,36,49,62][mode//4])[0]
        for j in q[peaks]:
            v0=t[j]+.014
            if role=='Top':n,amp=pitched(x,v0,54,72,.122,7,subtracted=True)
            else:n,amp=pitched(x,v0,36,52,.168,6,subtracted=True)
            if amp>.08:events.append([role,v0,n])
        return issued(info,events,{'Bass':rms(cut(low,(u+v)/2-.10,.20))>.022})
    return side


def wood(x):
    f,t,z=signal.stft(x,12000,nperseg=480,noverlap=444,nfft=2048)
    z=abs(z)
    rise=ndimage.gaussian_filter1d(np.maximum(0,z-np.roll(z,5,axis=1))[f>950].sum(0),1.5)
    def side(info,mode):
        a,b=info['window'];roles=info['roles'];events=[]
        q=np.flatnonzero((t>=a-.025)&(t<b+.012))
        instrument=next(r for r in roles if r in ('Mallet','Echo'))
        peaks=signal.find_peaks(rise[q],prominence=[.11,.19,.29,.41][mode//4]*max(rise[q]),distance=25)[0]
        for j in q[peaks]:
            at=t[j]-.006
            midi=np.arange(53,83);hs=np.array([1,3.96,8.9 if instrument=='Mallet' else 7.9])
            hit=harmonics(cut(x,at,.069),midi,hs)
            old=harmonics(cut(x,at-.069,.069),midi,hs)
            z=np.maximum(0,hit-old*.74)
            weight=z[0]**.69*z[1]**.92*(.008+z[2])**.21
            ix=[h for h in np.argsort(weight)[::-1] if weight[h]>.26*weight.max() and
                       z[0,h]>.011 and z[1,h]>.009][:3 if instrument=='Mallet' else 1]
            if ix and (mode%2 or weight.max()>.002):
                events.extend([instrument,at,int(midi[h])] for h in ix)
            elif 'Lead' in roles:
                p,pwr=pitched(x,at,49,70,.096,9,subtracted=True)
                if pwr>.12:events.append(['Lead',at,p])
        sustained=rms(cut(x,a-.065,.058))>.024
        return issued(info,events,{'Mallet':sustained,'Lead':True,'Echo':mode%4==0})
    return side


def generate(p,tid):
    c=read(p/'answer_contract.json')
    x=waveform(p,"take")
    if tid=='E03':predict=rhythm(x)
    elif tid in ['E04','U01']:predict=melodic(x,p,tid)
    elif tid=='U02':predict=piano_bass(x,c)
    elif tid=='E01':predict=wood(x)
    else:raise ValueError(tid)
    variants=[]
    for mode in range(16):
        data={k:{xy:predict(z[xy],mode)for xy in 'xy'} for k,z in c['take']['cards'].items()}
        answer={'take':data}
        if tid=='U02':
            bass=lambda g:([p for role,t,p in g['notes'] if role=='Bass'],g['states'].get('Bass'))
            answer['q_reuse']='重写' if any(bass(z['x'])!=bass(z['y']) for z in data.values()) else '复用'
        variants.append(answer)
    return variants


def midi_file(path,c,events):
    m=mido.MidiFile(type=1,ticks_per_beat=480)
    track=m.add_track("Tempo")
    track.append(mido.MetaMessage('set_tempo',tempo=mido.bpm2tempo(c['tempo'])))
    track.append(mido.MetaMessage('time_signature',numerator=4,denominator=4))
    for role,ch in c['channels'].items():
        track=m.add_track(role);at=0
        for t,v,n in sorted((t+lag,v,n)for tr,t,n in events if role==tr for lag,v in [(0,95),(60,0)]):
            track.append(mido.Message("note_on" if v else "note_off",time=t-at,note=n,velocity=v,channel=ch-1))
            at=t
    m.save(path)


def group_near(notes):
    # Resolve overlaps introduced by the finer public grid.
    seen={}
    safe=set()
    for tr,t,p in sorted(notes):
        if t>=seen.get((tr,p),-100)+60:
            seen[tr,p]=t;safe.add((tr,t,p))
    return safe


def source_e03(p,dest):
    c=read(p/'answer_contract.json')
    grid=c['write_grid_ticks'];unit=60/(480*c['tempo'])
    x=waveform(p,'mix')
    ticks=np.arange(0,c['ticks'][-1],grid)
    secs=ticks*unit
    draft=set()
    for track in mido.MidiFile(p/'draft.mid').tracks:
        at=0
        for msg in track:
            at+=msg.time
            if msg.type=='note_on' and msg.velocity:draft.add((track.name,at,msg.note))
    lo=band(x,27,127);amp=energy(lo,secs+.008,.074)
    mid=band(x,115,680);rise=energy(mid,secs+.011,.057)-energy(mid,secs-.047,.039)
    starts=np.flatnonzero([('Kick',t,36) in draft for t in ticks])
    frames=np.stack([np.pad(cut(lo,s,.074),(0,888-len(cut(lo,s,.074))))[::4]for s in secs])
    norms=np.linalg.norm(frames,axis=1)
    waves=frames/(norms[:,None]+1.e-10)
    # Locate coherent subgroups instead of choosing the first draft drum as truth.
    affinity=waves[starts]@waves[starts].T
    centers=starts[np.argsort(np.median(affinity,axis=1))[-max(3,len(starts)//4):]]
    template=waves[centers].mean(0)
    template/=np.linalg.norm(template)+1.e-10
    models=np.stack([np.roll(template,j)for j in range(-17,18)])
    fit=waves@models.T
    sim=np.max(fit,axis=1)*np.minimum(1.,amp/(np.median(amp[starts])+1e-8))**.61
    # Remove only the estimated common drum waveform, then try several
    # re-articulation and octave hypotheses at the public resolution.
    residual=x.copy()
    best=signal.find_peaks(sim,distance=max(1,int(.074/(unit*grid))),height=.43)[0]
    for j in best:
        start=round(secs[j]*12000)
        w=signal.resample_poly(models[fit[j].argmax()],4,1)
        y=residual[start:start+len(w)]
        w=w[:len(y)]
        y-=w*(w@y)/(w@w+1.e-9)
    take_guess=[]
    for k in [3,7,12]:
        data=[pitched(residual,t+.009,23,51,.139 if k==3 else .096,k)for t in secs]
        take_guess.append(data)
    for mode in range(18):
        matches=signal.find_peaks(sim,distance=max(1,int(.071/(unit*grid))),
                     height=[.3,.45,.6,.72,.8,.9][mode%6])[0].tolist()
        if sim[0]>.5:matches.insert(0,0)
        events={('Kick',int(ticks[j]),36)for j in matches}
        if mode%3==1:events.update(e for e in draft if e[0]=='Kick')
        pred=take_guess[mode//6]
        score=np.array([q for _,q in pred])
        diff=score-np.roll(score,1)
        accept=diff+.48*score+1.3*rise
        hits=signal.find_peaks(accept,distance=max(1,int(.070/(unit*grid))),
                   height=np.percentile(accept,[45,57,68,78,87,94][mode%6]))[0]
        original={t:p for role,t,p in draft if role=='Bass'}
        for j,t in enumerate(ticks):
            n,confidence=pred[j]
            if int(t) in original:
                old=original[int(t)]
                if abs(old-n)<=2 or mode%3==0:events.add(('Bass',int(t),n))
                else:events.add(('Bass',int(t),old))
            elif j in hits:events.add(('Bass',int(t),n))
        if len({tr for tr,t,n in events})!=2:continue
        dest1=dest/f'wave_{mode:02}'
        dest1.mkdir(exist_ok=True,parents=True)
        midi_file(dest1/'fixed.mid',c,group_near(events))
        fence=chr(96)*3
        (dest1/'report.md').write_text('## 定量结果\n\n'+fence+'json\n{}\n'+fence+'\n',encoding='utf8',newline='\n')


def run(inputs,output):
    for tid in ('E03','E04','E01','U01','U02'):
        folder=inputs/tid/'input'
        if not folder.is_dir():continue
        data=generate(folder,tid)
        dest=output/tid
        save(dest/'take.json',data)
        if tid=='E03':source_e03(folder,dest)
        print(tid,len(data),flush=True)


if __name__=='__main__':
    run(*map(Path,sys.argv[1:3]))
