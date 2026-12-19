"""Targeted, audio-only rehearsal hypotheses, no reference score or stem access."""
from pathlib import Path
import json, sys
from scipy import signal
import numpy as np
from measure import load
from probe63 import cut, power, f0, contract


def rhythm(x,sr,info):
    a,b=info['probe'];time=np.arange(a,b,.0025)
    # Compare one or two bass-band attacks with broadband pick transients.
    lo=signal.sosfiltfilt(signal.butter(4,[24,121],fs=sr,output='sos',btype='band'),x)
    hi=signal.sosfiltfilt(signal.butter(3,[150,900],fs=sr,output='sos',btype='band'),x)
    top=signal.sosfiltfilt(signal.butter(2,[1200,4250],fs=sr,output='sos',btype='band'),x)
    def energy(z,offset,length):
        return np.array([power(cut(z,sr,t+offset,length))for t in time])
    strength=energy(lo,.008,.048)-energy(lo,-.046,.042)
    pick=energy(hi,.004,.052)-energy(hi,-.034,.030)
    thump=energy(top,.001,.014)-energy(top,-.019,.014)
    ki=np.argmax(strength+.35*energy(lo,.008,.048)+.15*thump)
    kick=round(float(time[ki]),6)
    start=power(cut(lo,sr,a-.080,.080))
    over=power(cut(lo,sr,(a+b)*.5-.020,.052))
    prior=power(cut(hi,sr,a-.045,.045))
    stats=[]
    for lev in range(6):
        peaks=signal.find_peaks(pick+.5*thump,distance=[32,40][lev%2],
                    prominence=[.012,.018,.023,.03,.041,.054][lev])[0]
        bass=[]
        for i in peaks:
            t=float(time[i])
            if abs(kick-t)<.024 and pick[i]<.014:continue
            if power(cut(lo,sr,t+.022,.064))<.018:continue
            spec=cut(x,sr,t+.01,.118)
            nn=np.arange(23,46);hz=440*2**((nn-69)/12)
            X=np.abs(np.fft.rfft(spec*np.hanning(len(spec)),32768))
            k=np.arange(1,12)[:,None];bins=np.minimum(len(X)-1,np.rint(k*hz*32768/sr).astype(int))
            w=X[bins]**.58/(k**.38)
            if abs(t-kick)<.060:w[0]*=.28
            pitch=int(nn[np.argmax(w.sum(0))])
            bass.append(['Bass',round(t,6),pitch])
        stats.append(bass)
    # Estimate the new lead-in as well as the isolated probe.
    pre=info['window'][0]
    t2=np.arange(pre,a-.04,.004)
    def premeasure(z,offset,d):
        return np.array([power(cut(z,sr,t+offset,d))for t in t2])
    lowrise=premeasure(lo,.008,.041)-premeasure(lo,-.047,.042)
    strings=premeasure(hi,.008,.052)-premeasure(hi,-.043,.04)
    snap=premeasure(top,.002,.016)-premeasure(top,-.025,.023)
    score=lowrise+.28*snap
    pk=t2[score.argmax()]
    lead=[]
    for mode in range(7):
        st=strings+.30*snap
        pks=signal.find_peaks(st,distance=25,prominence=.008+.004*(mode%3))[0]
        if not len(pks):pks=[st.argmax()]
        if len(pks)>1 and mode%2==0:pks=[max(pks,key=lambda i:st[i])]
        partial=[]
        for j in pks:
            t=float(t2[j])
            pitch=f0(x,sr,t+.010,min(a+.043,t+.148),24,46,[1,5,9][mode%3])
            partial.append(['Bass',round(t,6),pitch])
        if max(score)>[.086,.112,.136][mode%3]:partial.append(['Kick',round(float(pk),6),36])
        lead.append(partial)
    return kick,start,prior,over,stats,lead,float(max(strength))


def drum_bag(p):
    x,s=load(p,'take');c=contract(p)
    stats={(key,side):rhythm(x,s,data[side]) for key,data in c['take']['cards'].items() for side in 'xy'}
    results=[]
    for lev in range(7):
        for decision in range(10):
            cards={}
            for (key,side),(kt,start,prior,after,options,lead,hit) in stats.items():
                bass=[] if lev==6 else options[lev]
                held=[start>.024,start>.039,prior>.014,after>.045 and start>.015,False][decision%5]
                state='new' if bass else 'carry' if held else 'rest'
                hit_list=[['Kick',kt,36]] if decision<5 or hit>.087 else []
                cards.setdefault(key,{})[side]=dict(notes=[*lead[lev],*hit_list,*bass],
                    states={'Kick':'new' if hit_list else 'rest','Bass':state})
            results.append({'take':cards})
    return results


def wood_bag(p):
    # Transient-specific mallet/wood versus sustained sung vowels.
    x,s=load(p,'take');c=contract(p)
    def guess(side,mode):
        a,b=side['window'];roles=side['roles']
        instrument=next(r for r in roles if r!='Lead')
        start=max(0.,a-.10)
        chunk=cut(x,s,start,b+.12-start)
        X,T,z=signal.stft(chunk,s,nperseg=1280,noverlap=1152,nfft=4096)
        z=abs(z);T+=start;energy=z[(X>1050)&(X<6900)].sum(0)
        attacks=signal.find_peaks(energy,distance=17,prominence=np.max(energy)*[.12,.20,.27,.33,.42][mode%5])[0]
        notes=[]
        for i in attacks:
            at=T[i]-.013
            if not a-.007<=at<b:continue
            at=round(max(float(at),a),6)
            q=cut(x,s,at,.068)
            spec=np.abs(np.fft.rfft(q*np.hanning(len(q)),16384))
            nn=np.arange(54,80)
            bins=np.rint(440*2**((nn-69)/12)*np.array([1.,3.96,8.9])[:,None]*16384/s).astype(int)
            z1,z2,z3=spec[bins]
            wood=z1**.55*z2**.65*z3**.26
            if 'Lead' in roles and mode>=5 and np.max(z2)/max(np.max(z1),1.e-9)<.20:
                notes.append(['Lead',at,f0(x,s,at+.005,at+.088,45,73,6)])
            else:
                pitches=signal.find_peaks(wood,distance=2,height=wood.max()*.41)[0]
                if not len(pitches):pitches=[int(wood.argmax())]
                for j in sorted(pitches,key=lambda j:wood[j],reverse=True)[:(3 if mode%2 and instrument=='Mallet' else 1)]:
                    notes.append([instrument,at,int(nn[j])])
        states={r:('new' if any(n[0]==r and side['probe'][0]<=n[1]<side['probe'][1] for n in notes) else
                   'carry' if r=='Lead' or (r=='Mallet' and 'Echo' in roles) else 'rest') for r in roles}
        return dict(notes=notes,states=states)
    return [{'take':{k:{q:guess(rec[q],mode)for q in 'xy'}for k,rec in c['take']['cards'].items()}}
            for mode in range(10)]


def vocal_bag(p):
    x,s=load(p,'take');c=contract(p)
    def model(side,mode):
        a,b=side['window']
        start=max(0.,a-.14)
        chunk=cut(x,s,start,b+.15-start)
        f,t,X=signal.stft(chunk,s,nperseg=2304,noverlap=2176,nfft=4096)
        t=t+start;X=abs(X)
        flux=np.maximum(0,X-np.roll(X,6,1))[f<5600].sum(0)
        idx=signal.find_peaks(flux,prominence=max(flux)*[.12,.17,.22,.33][mode%4],distance=20)[0]
        notes=[]
        for j in idx:
            at=t[j]-.010
            if not a-.008<=at<b:continue
            at=round(max(float(at),a),6)
            pitch=f0(x,s,at+.006,at+.088,53,72,12)
            zz=abs(np.fft.rfft(cut(x,s,at+.010,.070)*np.hanning(len(cut(x,s,at+.010,.070))),16384))
            bins=np.rint(440*2**((pitch-69)/12)*np.arange(1,12)*16384/s).astype(int)
            peaks=zz[bins]
            a_ratio=np.sum(peaks[(bins*s/16384>736)&(bins*s/16384<1000)])/(.02+np.sum(peaks))
            part='A' if a_ratio>[.11,.19,.24][mode//4] else 'B'
            notes.append([part,at,pitch])
        return dict(notes=notes,states={r:'new' if any(n[0]==r and side['probe'][0]<=n[1]<side['probe'][1] for n in notes) else
                                'carry' if mode%2 else 'rest' for r in 'AB'})
    return [{'take':{k:{side:model(v[side],m) for side in 'xy'}for k,v in c['take']['cards'].items()}}
              for m in range(12)]


def run(inputs,out):
    for tid,builder in [('E01',wood_bag),('E03',drum_bag),('E04',vocal_bag)]:
        src=inputs/tid/'input'
        data=builder(src);dest=out/tid
        dest.mkdir(exist_ok=True,parents=True)
        (dest/'take.json').write_text(json.dumps(data,indent=1,ensure_ascii=False)+'\n',encoding='utf8')
        print(tid,len(data))


if __name__=='__main__':run(*map(Path,sys.argv[1:3]))
