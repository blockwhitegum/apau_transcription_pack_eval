"""Compare two sealed, mix-only listening sheets. No answer key or marks are used."""
import argparse
import csv
import math
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[1]/'docs/独立核听.csv'


def entries(path):
    with path.open(encoding='utf-8-sig',newline='') as src:
        rows=list(csv.reader(src))[1:]
    if any(len(r)!=10 for r in rows) or len({r[0] for r in rows})!=len(rows):
        raise ValueError('列数错误或重复编号')
    return {r[0]:r for r in rows}


def unpack(row):
    if row[5].strip()!='明确' or not row[6].strip() or not row[7].strip() or not row[8].strip():
        return None
    if not row[3].strip() or not row[4].strip():
        return None
    state=row[9].strip()
    clip=row[1].startswith('take.wav')
    if clip and state not in ('new','carry','rest'):return None
    if not clip and state:return None
    try:
        a,b=map(float,row[1].split(' ',1)[1].split('–'))
        if not (0<=a<b<math.inf):return None
    except (ValueError,IndexError):return None
    if row[3].strip()=='-' and row[4].strip()=='-':
        if state=='new':return None
        return [],[],state
    try:
        ts=list(map(float,row[3].split(';'))); ps=list(map(int,row[4].split(';')))
        if len(ts)!=len(ps) or any(not math.isfinite(t) or t<0 for t in ts):return None
        if any(not 0<=n<128 for n in ps) or any(a>b for a,b in zip(ts,ts[1:])):return None
        if len(set(zip(ts,ps)))!=len(ts) or any(not a<=t<b for t in ts):return None
        if clip:
            lo,hi=map(float,row[2].split('判定区 ',1)[1].split('。',1)[0].split('–'))
            if (state=='new') != any(lo<=t<hi for t in ts):return None
        # A chord may be entered in a different order. Compare the ordered
        # occurrences of each pitch within a single role, rather than sorting
        # unequal performances by time and pairing adjacent chord members.
        order=sorted(range(len(ts)),key=lambda i:(ps[i],ts[i]))
        return [ts[i] for i in order],[ps[i] for i in order],state
    except (ValueError,IndexError):
        return None


def compare(first,second,form=TEMPLATE):
    template=entries(form);a,b=entries(first),entries(second)
    if set(a)!=set(b) or set(a)!=set(template):raise ValueError('核听项目不完整')
    names=[{z[7].strip().casefold() for z in tab.values() if z[7].strip()} for tab in (a,b)]
    if any(len(x)>1 for x in names) or names[0]&names[1]:raise ValueError('两张表分别由不同的单一评阅人填写')
    checks={}
    for key,original in template.items():
        if a[key][:3]!=original[:3] or b[key][:3]!=original[:3]:raise ValueError('核听项目被更改：'+key)
        x,y=unpack(a[key]),unpack(b[key])
        if x is None or y is None:
            checks[key]='暂缓：缺项、格式错误或有歧义'
        elif x[2]!=y[2]:
            checks[key]='仲裁：判定区状态不一致'
        elif x[1]!=y[1] or len(x[0])!=len(y[0]):
            checks[key]='仲裁：音高、归属或数量不同'
        else:
            error=max((abs(s-t) for s,t in zip(x[0],y[0])),default=0.)
            disagree=any(s2-s1>=.080-1e-9 and t2<=t1 or t2-t1>=.080-1e-9 and s2<=s1
                         for s1,t1 in zip(x[0],y[0]) for s2,t2 in zip(x[0],y[0]))
            if disagree:
                checks[key]='仲裁：起音先后不一致'
            else:
                checks[key]=('待查证据' if error<=.080000001 else '仲裁')+f'：最大时差 {error:.3f} 秒'
    return checks


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('first',type=Path);p.add_argument('second',type=Path)
    p.add_argument('--template',type=Path,default=TEMPLATE)
    args=p.parse_args()
    for key,result in compare(args.first,args.second,args.template).items():print(key,result)
    print('不自动签认。时差是两人定位差异，不是 MIDI 的 ±12 ticks 验收容差。')
