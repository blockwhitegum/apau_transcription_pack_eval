"""v6.3 offline score. Inputs are data only. Do not execute a submission."""
from __future__ import annotations
import argparse
import bisect
import collections
import hashlib
import io
import json
import math
import re
import sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
class Invalid(ValueError):
    pass

def strict(s):
    def pairs(items):
        d={}
        for k,v in items:
            if k in d:
                raise Invalid("重复键 "+k.encode("utf8","backslashreplace").decode("utf8")[:90])
            d[k]=v
        return d
    def bad(token):
        raise Invalid("不可用的数字 "+token)
    def real(token):
        v=float(token)
        if not math.isfinite(v):
            raise Invalid("数值超出有限范围")
        return v
    obj=json.loads(s,object_pairs_hook=pairs,parse_constant=bad,parse_float=real)
    # The result is written as ordinary UTF-8 JSON, including any submitted
    # windows. Refuse unpaired escaped surrogates before displaying the result.
    if "\\u" in s:
        json.dumps(obj,ensure_ascii=False,allow_nan=False).encode("utf8")
    return obj

def read(path):
    return strict(Path(path).read_text(encoding="utf-8-sig"))

def parse(path,edit):
    warnings=[]
    try:
        if path.stat().st_size>1048576:
            raise Invalid("报告超过 1 MiB")
        text=path.read_text(encoding="utf-8-sig")
    except (OSError,ValueError) as exc:
        warnings.append(str(exc))
        text=""
    sections={}
    titles=re.findall(r"(?m)^##[ \t]+([ABCD]|定量结果)[ \t]*$",text)
    if titles!=[*"ABCD","定量结果"]:
        warnings.append("按 A、B、C、D、定量结果顺序使用模板二级标题，各一次")
    fences=re.findall(r"(?m)^"+chr(96)*3+r"[^\n]*$",text)
    if len(fences)!=2 or not text.rstrip().endswith(chr(96)*3):
        warnings.append("末尾应为唯一的 JSON 代码块")
    for name in "ABCD":
        body=re.findall(r"(?ms)^##[ \t]+"+name+r"[ \t]*\n(.*?)(?=^##[ \t]|\Z)",text)
        sections[name]=body[0].strip() if len(body)==1 else ""
    blocks=re.findall(r"(?ms)^##[ \t]+定量结果[ \t]*\n\s*^"+chr(96)*3+r"json[ \t]*\n(.*?)^"+chr(96)*3+r"[ \t]*$",text)
    values={}
    if len(blocks)==1:
        try:
            data=strict(blocks[0])
            if not isinstance(data,dict):
                raise Invalid("JSON 根必须是对象")
            values=data
        except (ValueError,RecursionError) as exc:
            warnings.append(str(exc))
    else:
        warnings.append("需且仅需一个定量结果 JSON 块")
    return values,sections,warnings

def asmap(val):
    return val if isinstance(val,dict) else {}

def compare_side(sub,spec,split=True):
    """Order-constrained one-to-one matching within each role and MIDI pitch."""
    role_set=set(spec["roles"])
    a,b=spec["window"]
    sub=asmap(sub)
    states=sub.get("states")
    notes=sub.get("notes")
    notation=isinstance(notes,list) and len(notes)<=64
    outcome={"status":"MISSING","score":0.,"exact":False,"onsets_ok":False,
             "states_ok":False,"required":len(spec["notes"])}
    if not notation or not isinstance(states,dict):
        return outcome
    if set(states)!=role_set or any(v not in ("new","carry","rest") for v in states.values()):
        return outcome
    for e in notes:
        if (not isinstance(e,list) or len(e)!=3 or not isinstance(e[0],str)
                or e[0] not in role_set or type(e[1]) not in (int,float)
                or not a<=e[1]<b or type(e[2])!=int or not 0<=e[2]<=127):
            return outcome
    # A submitted attack must be born inside the window, even for a tied sound.
    matched=set()
    pairs=[]
    # Two copies of a single note on one track at exactly the same time are not
    # re-attacks. Distinct role/pitch attacks may be simultaneous.
    if len({tuple(e) for e in notes})!=len(notes):
        return outcome
    for role,tick,pitch in sorted(spec["notes"],key=lambda x:x[1]):
        ids=[i for i in range(len(notes)) if i not in matched and notes[i][0]==role
             and notes[i][2]==pitch and abs(notes[i][1]-tick)<=.080000001]
        if ids:
            j=min(ids,key=lambda i:notes[i][1])
            pairs.append((tick,notes[j][1]))
            matched.add(j)
    truth=len(spec["notes"])
    hit=len(matched)
    total=len(notes)
    # Same-onset grace for close doubles. Separable attacks cannot be
    # reversed, even when their two independent tolerance bands overlap.
    ordered=all(x2>x1 for t1,x1 in pairs for t2,x2 in pairs if t2-t1>=.080-1e-9)
    exact=truth==total==hit and ordered
    state=states==spec["states"]
    # Isolated correct silence is not inferred from an absent list.
    per_role={}
    if split:
        for role in spec["roles"]:
            subset=dict(spec,roles=[role],notes=[e for e in spec["notes"] if e[0]==role],
                        states={role:spec["states"][role]})
            submitted=dict(notes=[e for e in notes if e[0]==role],states={role:states[role]})
            per_role[role]=compare_side(submitted,subset,False)["exact"]
    value=sum(per_role.values())/len(per_role) if per_role else float(exact and state)
    if not ordered:
        value=0.
    outcome.update(status="OK",score=value,by_role=per_role,exact=bool(exact and state),
                   onsets_ok=exact,order_ok=ordered,states_ok=state,hit=hit,extra=total-hit,miss=truth-hit)
    return outcome

def compare_cards(answers,row):
    cards={}
    val=asmap(answers.get("take"))
    for card in row.get("cards",[]):
        found=asmap(val.get(card["id"]))
        x,y=(compare_side(found.get(name),s) for name,s in zip("xy",card["sides"]))
        full=x["exact"] and y["exact"]
        cards[card["id"]]={"x":x,"y":y,"full":full,
                           "ratio":.25*(x["score"]+y["score"])+.50*full}
    return cards

def context(d,ev,letter):
    """Full-MIDI context, with one actual beat of lead-in and lead-out."""
    i="ABCD".index(letter)
    lo,hi=d["ticks"][i:i+2]
    x,y=max(0,lo-480),min(d["ticks"][-1],hi+480)
    unit=60/(d["tempo"]*480)
    seen=[]
    for track,t,p,dur in sorted(ev,key=lambda v:v[1]):
        if x<=t<y:
            owner="ABCD"[zone(t,d)]
            seen.append({"track":track,"tick":t,"pitch":p,"owner":owner,"context":owner!=letter,
                         "seconds":round(t*unit,7),"length":dur})
    return {"ticks":[x,y],"seconds":[round(x*unit,7),round(y*unit,7)],
            "tracks":list(d["channels"]),"events":seen}

def evaluate_edit(sub,d,answers):
    ev=midicheck(sub/"fixed.mid",d)
    missing,extra=diff(ev,d)
    detail={}
    for i,r in enumerate(d["rows"]):
        key=r["letter"]
        mm=[list(n) for n in missing if zone(n[1],d)==i]
        xx=[list(n) for n in extra if zone(n[1],d)==i]
        dist=len(mm)+len(xx)
        before=r["baseline"]
        gain=max(0,1-dist/before)
        lost=[e for e in mm if e in r["essential"]]
        invalid=[e for e in xx if any(a-12<=e[1]<b for a,b in d["guard_windows"]) or
                 any(e[0]==tr and a<=e[1]<b for tr,a,b in d["rests"]) or e[1]>=d["ticks"][-1]]
        protected=not(lost or invalid)
        old_lost=[e for e in lost if e in r["preserve"]]
        new_lost=[e for e in lost if e in r["recover"]]
        false_retained=[e for e in xx if any(e[0]==tr and e[2]==n and abs(t-e[1])<=12
                                                   for tr,t,n in r["erase"])]
        any_recovered=len(new_lost)<len(r["recover"])
        # Preservation is verified once an actual repair is made, even if a
        # different edit is still bad. The unmodified draft cannot collect it.
        keep_ok=not old_lost and any_recovered
        fix_ok=not new_lost and not false_retained
        blank_ok=not invalid and any_recovered and not false_retained
        partial=2.5*gain+.75*keep_ok+1.25*fix_ok+blank_ok
        support={(tr,t,n) for tr,t,n,dur in ev if abs(dur-60)<=8 and (tr,t,n) not in extra
                 and any(tr==w and n==p and abs(t-s)<=12 for w,s,p in r["essential"])}
        ctx=context(d,ev,key)
        detail[key]=dict(draft_distance=before,submitted_distance=dist,missing=mm,extra=xx,
                         preserve_missing=old_lost,repair_missing=new_lost,unremoved=false_retained,
                         protected_missing=lost,prohibited_extra=invalid,context=ctx,
                         preserve_points=.75*keep_ok,recover_points=1.25*fix_ok,blank_points=float(blank_ok),
                         repair_points=round(2.5*gain,5),protected_ok=protected,
                         source_ready=dist<=1 and protected and not false_retained,
                         _raw=partial,_support=support)
    return detail,{"missing":missing,"extra":extra}

def pairwise_d(answers,row):
    """Three bars, two independently checked lines; mirrored errors are not agreement."""
    lines=asmap(asmap(answers.get("duets")).get("D"))
    result={}
    for i,(name,spec) in enumerate(row["duet"].items()):
        times=row["bar_starts"][i]
        sub=lines.get(name)
        result[name]={}
        for j in range(3):
            a=times[j]-.080000001 if j else spec["window"][0]
            b=times[j+1]-.080000001 if j<2 else spec["window"][1]
            correct=[(t,n) for t,n in spec["events"] if a<=t<b]
            if (not isinstance(sub,list) or not 3<=len(sub)<=64 or
                any(not isinstance(e,list) or len(e)!=2 or type(e[0]) not in (int,float)
                    or not spec["window"][0]<=e[0]<spec["window"][1] or type(e[1])!=int
                    or not 0<=e[1]<=127 for e in sub) or any(v[0]>=w[0] for v,w in zip(sub,sub[1:]))):
                ok=False
            else:
                real=[(t,n) for t,n in sub if a<=t<b]
                ok=len(real)==len(correct) and all(abs(t-u)<=.080000001 and p==q for (t,p),(u,q) in zip(real,correct))
            result[name][str(4+j)]=ok
    return result

def evaluate_listen(d,answers):
    raw={}
    detail={}
    for r in d["rows"]:
        key=r["letter"]
        fields=r["fields"]
        score=0
        h,ready,info,support=duet(answers,r)
        bars=None
        if d["id"]=="U02" and key=="D":
            bars=pairwise_d(answers,r)
        for f in fields:
            name=f["key"]
            q=part(answers[name],f["gt"],f["tol"]) if name in answers else 0.
            if not all(raw.get(c,0)>=.5 for c in f["needs"]):
                q=0.
            if bars and name=="reuse" and (not all(all(z.values()) for z in bars.values())
                    or any(raw.get(k)!=1 for k in ("beat4","passing_s","passing_pc","pulses_s","pulse_pc","next_s","opening_pc","entries_s"))):
                q=0.
            raw[name]=q
            score+=f["points"]*q
        failed=[f["key"] for f in fields if (f["key"] in r["need"] and raw[f["key"]]<.5)
                or (f["key"] in r["decisions"] and raw[f["key"]]<1)]
        loc=r["budget"]["locator"]*score/sum(f["points"] for f in fields)
        if bars:
            duet_points=r["budget"]["lines"]*sum(sum(z.values()) for z in bars.values())/6
        else:
            duet_points=r["budget"]["lines"]*h
        detail[key]=dict(locator=round(loc,5),duet=info,duet_points=round(duet_points,5),
                         bars=bars,protected_ok=not info["violations"],source_ready=ready and not failed,
                         factors={f["key"]:round(raw[f["key"]],5) for f in fields},failed_fields=failed,
                         _support=support,_raw=loc+duet_points)
    return detail,{}



def atom(v,g,t):
 if g is None:return float(v is None)
 if type(g)==str:return float(type(v)==str and v==g)
 if type(v) not in [int,float] or abs(v)>1e8 or not math.isfinite(v):return 0.
 if t is None:return float(v==g)
 diff=abs(v-g);return 1. if diff<=t+1e-9 else .5 if diff<=2*t+1e-9 else 0.
def part(v,g,t):
 if type(g)!=list:return atom(v,g,t)
 if type(v)!=list or len(v)!=len(g):return 0.
 return sum(atom(x,y,t) for x,y in zip(v,g))/len(g)

def phrase(v, spec):
 # Ordered, one-to-one adjacent trigrams. Shared endpoints must map to the same note.
 g=spec['events']; tol=spec['tolerance']; a,b=spec['window']
 if type(v)!=list or not 3<=len(v)<=64:return 0.,0
 last=-1.
 for event in v:
  if type(event)!=list or len(event)!=2:return 0.,0
  t,n=event
  if type(t) not in (int,float) or not a<=t<b or t<=last or type(n)!=int or not 0<=n<=127:return 0.,0
  last=t
 # Prefix DP. one/two hold scores for paths ending in one or >=2 consecutive
 # matched notes, so two overlapping triples must agree on their shared notes.
 best=[0]*(len(g)+1); one=[-1]*len(best); two=one[:]
 for t,n in v:
  row=[0]; first=[-1]; pair=[-1]
  for j,(gt,gn) in enumerate(g,1):
   good=n==gn and abs(t-gt)<=tol+1e-9
   a1=best[j-1] if good else -1
   a2=max(one[j-1],two[j-1]+1 if two[j-1]>=0 else -1) if good else -1
   first.append(a1);pair.append(a2);row.append(max(row[-1],best[j],a1,a2))
  best,one,two=row,first,pair
 k=best[-1]
 return 2*k/(len(v)+len(g)-4),k

def aligned(v,spec):
 # The earliest in-tolerance event of each pitch is not always the best match.
 # Maximize ordered pairs, then minimize absolute timing error; never reuse a note.
 gold=spec['events'];lo,hi=spec['window'];a,b=spec['guard'];tol=spec['tolerance']
 if not isinstance(v,list) or not 3<=len(v)<=64:return [],['缺行或长度越界']
 last=-1
 for e in v:
  if not isinstance(e,list) or len(e)!=2:return [],['起音格式错误']
  t,n=e
  if type(t) not in (int,float) or not lo<=t<hi or t<=last or type(n)!=int or not 0<=n<=127:return [],['格式、顺序或窗口错误']
  last=t
 prev=[(0,0,())]*(1+len(gold))
 for i,(t,n) in enumerate(v):
  row=[(0,0,())]
  for j,(s,p) in enumerate(gold):
   q=max(row[j],prev[j+1])
   if n==p and abs(t-s)<=tol+1e-9:
    m,err,edges=prev[j];q=max(q,(m+1,err-abs(t-s),edges+((i,j),)))
   row.append(q)
  prev=row
 pairs=prev[-1][-1];used={i for i,j in pairs};hit={j for i,j in pairs}
 errors=['保护区漏音 '+str(e) for j,e in enumerate(gold) if a<=e[0]<b and j not in hit]
 errors.extend('保护区多音 '+str(e) for i,e in enumerate(v) if a<=e[0]<b and i not in used)
 return [v[i] for i,j in pairs if a<=gold[j][0]<b],errors


def duet(values,r):
 v=values.get('duets',{}); v=v.get(r['letter'],{}) if isinstance(v,dict) else {}
 if not isinstance(v,dict):v={}
 rates={};triples={};coverage={};line={};issues=[];support=set()
 for name,spec in r['duet'].items():
  rates[name],triples[name]=phrase(v.get(name),spec)
  coverage[name]=triples[name]/(len(spec['events'])-2)
  line[name]=rates[name]*coverage[name]
  points,errors=aligned(v.get(name),spec)
  issues.extend(name+' '+e for e in errors);support.update((name,t,n) for t,n in points)
 h=min(line.values())*(.5 if issues else 1.)
 info=dict(triples=triples,F=rates,coverage=coverage,line=line,H=h,violations=issues)
 return h,not issues and min(line.values())>=.60,info,support

def midicheck(path,d):
 import mido
 if path.stat().st_size>2**20:raise Invalid('MIDI 超过 1 MiB')
 m=mido.MidiFile(file=io.BytesIO(path.read_bytes()))
 if m.type!=1 or m.ticks_per_beat!=480:raise Invalid('需 SMF 1，480 PPQ')
 names=d['channels']; tracks=set();ev=[];tempos=[];meters=[];empty=0
 for track in m.tracks:
  lab=track.name; t=0; playing={}; ispart=lab in names
  if ispart:
   if lab in tracks:raise Invalid('重复目标轨：'+lab)
   tracks.add(lab)
  else:empty+=1
  for msg in track:
   t+=msg.time
   if msg.is_meta:
    if msg.type=='set_tempo':tempos.append((t,msg.tempo))
    if msg.type=='time_signature':meters.append((t,msg.numerator,msg.denominator))
    continue
   if msg.type not in ('note_on','note_off') or not ispart:raise Invalid('非目标轨音符或非音符 MIDI 消息')
   if msg.channel+1!=names[lab]:raise Invalid('错误通道：'+lab)
   if msg.type=='note_on' and msg.velocity>0:
    if msg.note in playing:raise Invalid('同轨同音重叠')
    playing[msg.note]=t
   else:
    if msg.note not in playing:raise Invalid('多余 note-off')
    t0=playing.pop(msg.note)
    if t<=t0:raise Invalid('无效音长')
    ev.append((lab,t0,msg.note,t-t0))
  if playing:raise Invalid('悬挂音')
 if tracks!=set(names) or empty!=1:raise Invalid('需原名目标轨及一条无音符控制轨')
 if {v[0] for v in ev}!=set(names):raise Invalid('目标轨不可整轨为空')
 if not tempos or min(x[0] for x in tempos)!=0 or any(not v or abs(60000000/v-d['tempo'])>.02 for t,v in tempos):raise Invalid('BPM 缺失或错误')
 if not meters or min(x[0] for x in meters)!=0 or any((n,k)!=(4,4) for t,n,k in meters):raise Invalid('拍号缺失或错误')
 return sorted(ev)

def diff(ev,d):
 # 参考网格最小间距大于 24 ticks，同轨同音任一候选最多只落入一个容差窗。
 pool=set(map(tuple,d['gold']));idx=collections.defaultdict(list);extra=[]
 for tr,t,p in pool:idx[tr,p].append(t)
 for tr,t,p,dur in ev:
  got=next((v for v in idx[tr,p] if (tr,v,p) in pool and abs(v-t)<=12 and abs(dur-60)<=8),None)
  if got is None:extra.append((tr,t,p))
  else:pool.remove((tr,got,p))
 return sorted(pool),sorted(extra)
def zone(t,d):return min(3,max(0,bisect.bisect_right(d['ticks'],t+12)-1))


def evidence(text,edit,support):
    lines=text.splitlines()
    refs=[z.strip() for z in lines if re.match(r"^\s*对照[：:]",z)]
    body="\n".join(z for z in lines if z.strip() not in refs)
    if len(refs)!=1 or not re.search(r"\d",body) or len(re.findall(r"[\u3400-\u9fff]",body))<12:
        return "INCOMPLETE","正文或对照行不完整"
    pair=re.split(r"\s*\|\s*",refs[0][3:].strip())
    pattern=r"([A-Za-z]+)@(\d{1,9})/(\d{1,3})" if edit else r"([xy])@(\d{1,4}(?:\.\d{1,12})?)/(\d{1,3})"
    matches=[re.fullmatch(pattern,z) for z in pair]
    if len(matches)!=2 or not all(matches):
        return "INCOMPLETE","对照格式不符"
    cited=[(item[1],int(item[2]) if edit else float(item[2]),int(item[3])) for item in matches]
    if len(set(cited))!=2 or (not edit and [p[0] for p in cited]!=["x","y"]):
        return "INCOMPLETE","需两个不同起音；短谱按 x、y 排列"
    if any(e not in support for e in cited):
        return "MISMATCH","对照须引用本段实际交稿中两枚配对正确的保护音"
    return "OK","仅位置和成品吻合，须双人分别给出听辨及操作理由"

def form_binding(base,sub):
    def fingerprint(path):
        if not path.is_file() or path.stat().st_size>1048576:
            return None
        return hashlib.sha256(path.read_bytes()).hexdigest()
    fields=["report.md"]
    if read(base/"rubric.json")["id"].startswith("E"):
        fields.append("fixed.mid")
    return {"key":fingerprint(base/"rubric.json"),
            "submission":{n:fingerprint(sub/n) for n in fields}}

def make_form(base,sub):
    return {"binding":form_binding(base,sub),
            "votes":{k:{name:[dict(reviewer="",vote="",reason="") for _ in range(2)]
                    for name in ("hearing","action")} for k in "ABCD"}}

def merge_votes(first,second):
    """Two independently exported workstation ballots, never inline candidate votes."""
    names=[]
    for sheet in [first,second]:
        if (not isinstance(sheet,dict) or sheet.get("kind")!="APAU-6.3-independent"
                or not isinstance(sheet.get("votes"),dict) or not isinstance(sheet.get("binding"),dict)
                or not isinstance(sheet.get("reviewer"),str) or not sheet["reviewer"].strip()):
            raise Invalid("独立票格式或代号有误")
        names.append(sheet["reviewer"].strip())
    if names[0].casefold()==names[1].casefold():
        raise Invalid("两份独立票的评阅人不能相同")
    if first["binding"]!=second["binding"]:
        raise Invalid("两份独立票不是同一套评分键或交稿")
    rows={}
    for k in "ABCD":
        rows[k]={}
        for item in ("hearing","action"):
            both=[]
            for name,sheet in zip(names,[first,second]):
                data=asmap(asmap(sheet["votes"].get(k)).get(item))
                both.append(dict(reviewer=name,vote=data.get("vote"),reason=data.get("reason")))
            rows[k][item]=both
    return {"binding":first["binding"],"votes":rows}

def verdict(reviews,letter,name):
    try:
        pair=reviews["votes"][letter][name]
        if not isinstance(pair,list) or len(pair)!=2:
            return "ERROR"
        if not all(isinstance(e,dict) and isinstance(e.get("reviewer"),str) and e["reviewer"].strip()
                   and e.get("vote") in ("TRUE","FALSE","UNKNOWN") and isinstance(e.get("reason"),str)
                   and e["reason"].strip() for e in pair):
            return "ERROR"
        if pair[0]["reviewer"].strip().casefold()==pair[1]["reviewer"].strip().casefold():
            return "ERROR"
        vv=[e["vote"] for e in pair]
        if vv==["TRUE","TRUE"]:
            return "PASS"
        if vv==["FALSE","FALSE"]:
            return "FAIL"
        return "ADJUDICATION"
    except (KeyError,TypeError,IndexError):
        return "ERROR"

def evaluate(sub,reviews=None,base=HERE):
    base=Path(base)
    sub=Path(sub)
    d=read(base/"rubric.json")
    edit=d["id"].startswith("E")
    answers,sections,warn=parse(sub/"report.md",edit)
    out={"id":d["id"],"version":"6.3","warnings":warn,"accepted":False,"total":None}
    if edit and not (sub/"fixed.mid").is_file():
        return dict(out,status="INCOMPLETE",program=0.,incomplete=["fixed.mid"],
                    raw_upper=None,error="缺 fixed.mid，不能核对主谱")
    if edit:
        try:
            detail,extra=evaluate_edit(sub,d,answers)
        except ImportError:
            return dict(out,status="EVAL_ERROR",error="需安装 mido 1.3.3")
        except (OSError,ValueError,EOFError,TypeError,OverflowError,IndexError,KeyError,
                LookupError,AttributeError,ZeroDivisionError,RuntimeError) as e:
            return dict(out,status="HARD_FAIL",total=0,program=0,raw_upper=0,error="无效 MIDI："+str(e))
    else:
        detail,extra=evaluate_listen(d,answers)
    out.update(extra)
    out["rows"]=detail
    out["binding"]=form_binding(base,sub)
    bad=[]
    absent=[]
    pending=[]
    dispute=[]
    blocked=[]
    program=staff=upper=remaining=0.
    if reviews is not None and asmap(reviews).get("binding")!=form_binding(base,sub):
        bad.append("评阅表与本版评分键、报告或 MIDI 不匹配")
    if not edit:
        for row in d["rows"]:
            for field in row["fields"]:
                k=field["key"]
                if k not in answers or answers[k] is None or answers[k]==[]:
                    absent.append(k)
            for name in ("x","y"):
                staff_line=asmap(asmap(answers.get("duets")).get(row["letter"])).get(name)
                if not isinstance(staff_line,list) or not 3<=len(staff_line)<=64:
                    absent.append(row["letter"]+"."+name)
    for r in d["rows"]:
        k=r["letter"]
        item=detail[k]
        cards=compare_cards(answers,r)
        item["cards"]=cards
        missing_cards=[cid for cid,v in cards.items() if any(v[side]["status"]!="OK" for side in "xy")]
        if missing_cards:
            absent.extend(missing_cards)
        state,reason=evidence(sections[k],edit,item.pop("_support"))
        if cards:
            # The decision itself is reviewed by humans; first require that
            # the requested card is actually cited.
            if not re.search(r"(?<![A-Za-z0-9])"+re.escape(r["focus_card"])+r"(?![A-Za-z0-9])",sections[k]):
                state,reason="INCOMPLETE","未点名本段听辨卡"
        if state=="INCOMPLETE":
            absent.append(k)
        if state=="MISMATCH":
            blocked.append(k)
        item.update(evidence=state,evidence_note=reason)
        if edit:
            body=re.sub(r"(?m)^[ \t]*对照[：:].*$","",sections[k])
            pairs=re.findall(r"([A-Za-z]+)@([0-9]{1,9})/([0-9]{1,3})",body)
            facts=[]
            for label,tick,n in pairs:
                record=next((e for e in item["context"]["events"]
                        if (e["track"],e["tick"],e["pitch"])==(label,int(tick),int(n))),None)
                facts.append({"token":f"{label}@{tick}/{n}","within_context":record is not None,
                              "owner":record["owner"] if record else None})
            item["context_facts"]=facts
        else:
            lines=asmap(asmap(answers.get("duets")).get(k))
            item["submitted_lines"]={s:lines.get(s) for s in "xy"}
            item["submitted_fields"]={f["key"]:answers.get(f["key"]) for f in r["fields"]}
            if d["id"]=="U02" and k=="D":
                item["submitted_fields"]["q_reuse"]=answers.get("q_reuse")
        item["report_section"]=sections[k]
        if cards:
            # Diagnostic only. Numbers in prose may be bar numbers, pitch or
            # ticks. Never infer a pass/fail or a musical assertion from them.
            focus=next(c for c in r["cards"] if c["id"]==r["focus_card"])
            prose=re.sub(r"(?m)^[ \t]*对照[：:].*$","",sections[k])
            times=[float(z) for z in re.findall(r"(?<![\d@.])(\d{1,4}\.\d{1,9})(?![\d./])",prose)]
            hints={}
            for mark,side in zip("xy",focus["sides"]):
                a,b=side["window"]
                hints[mark]=sorted({v for v in times if a-.005<=v<b+.005})[:20]
            item["focus_time_hints"]={"card":focus["id"],**hints}
        if cards:
            item["submitted_cards"]={cid:asmap(answers.get("take")).get(cid) for cid in cards}
        budget=r["budget"]
        take=budget["take"]*sum(c["ratio"] for c in cards.values())/max(1,len(cards))
        target=all(c["full"] for c in cards.values())
        first=cards[r["focus_card"]]["full"] if cards else True
        source=item["source_ready"]
        decision=True
        if d["id"]=="U02":
            if k=="D":
                # P: both real lines in this bar table. Q: the two additional
                # takes across bars 4, 5, 6. Disallow either agreement-by-error.
                a_ok=all(all(z.values()) for z in item["bars"].values())
                p_ok=a_ok and item["factors"]["reuse"]==1
                q_ok=all(detail[ch]["cards"][ch+"1"]["full"] for ch in "ABCD")
                q_answer=answers.get("q_reuse")
                if q_answer not in ("复用","重写"):
                    absent.append("q_reuse")
                q_ok=q_ok and q_answer==r["q_reuse"]
                item["pair_decisions"]={"P":p_ok,"Q":q_ok}
                decision=p_ok and q_ok and detail["C"]["cards"]["C2"]["full"]
                item["contrast_established"]=decision
                first=cards["D1"]["full"] and a_ok
                source=source and a_ok
                joint=4*(p_ok+q_ok)+3*decision
            else:
                joint=budget["joint"]*int(source and target)
        else:
            joint=budget["joint"]*int(source and target)
        ready=source and target and decision
        item["content_ready"]=ready
        if not ready:
            blocked.append(k)
        number=item.pop("_raw")+take+joint
        program+=number
        item.update(take_points=round(take,5),joint_points=round(joint,5),
                    program=round(number,5),mode="双项独评",review={})
        # The ceiling deliberately ignores missing prose, wrong citation, mock votes
        # and delivery status. It is not a normal score or an upper bound on a model.
        for name,weight,factual in (("hearing",4.,source and first),("action",3.5,ready)):
            upper+=weight*int(factual)
            vote="NOT_ELIGIBLE"
            if factual and state=="OK":
                vote="PENDING" if reviews is None else verdict(reviews,k,name)
                tag=k+"."+name
                if vote=="PENDING":
                    pending.append(tag)
                    remaining+=weight
                elif vote=="ADJUDICATION":
                    dispute.append(tag)
                elif vote=="ERROR":
                    bad.append(tag)
                elif vote=="FAIL":
                    blocked.append(k)
                elif vote=="PASS":
                    staff+=weight
            item["review"][name]={"max":weight,"facts":factual,
                                 "verdict":vote,"earned":weight if vote=="PASS" else 0.}
        item["evidence_eligible"]=ready and state=="OK"
    out.update(program=round(program,4),review_awarded=round(staff,4),raw_upper=round(program+upper,4),
               blockers=sorted(set(blocked)),incomplete=sorted(set(absent)),
               pending=pending,adjudicate=dispute)
    if bad:
        out.update(status="EVAL_ERROR",invalid_reviews=bad)
    elif absent or warn:
        out.update(status="INCOMPLETE")
    elif dispute:
        out.update(status="ADJUDICATION")
    elif pending:
        out.update(status="REWORK" if blocked else "PENDING_REVIEW",
                   interval=[round(program+staff,2),round(program+staff+remaining,2)])
    else:
        out.update(status="REWORK" if blocked else "SCORED",total=round(program+staff,2),
                   accepted=not blocked)
    return out

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("submission",type=Path)
    methods=p.add_mutually_exclusive_group()
    methods.add_argument("--reviews",type=Path)
    methods.add_argument("--pair",nargs=2,type=Path,metavar=("REVIEW_A","REVIEW_B"),
                         help="分别读取工作台导出的两人独立票，不替换或修改原票")
    p.add_argument("--out",type=Path,help="另写 UTF-8 评分结果供听审工作台导入，不覆盖已有文件")
    p.add_argument("--form",type=Path,help="在新文件写入绑定本次交稿的空白双评表，不覆盖已有表")
    args=p.parse_args()
    try:
        reviews=merge_votes(*[read(path) for path in args.pair]) if args.pair else (
                read(args.reviews) if args.reviews else None)
        if (args.reviews or args.pair) and not isinstance(reviews,dict):
            raise Invalid("无法读取合法评阅表")
        result=evaluate(args.submission,reviews)
        if args.form and result.get("status") not in ("HARD_FAIL","INCOMPLETE","EVAL_ERROR"):
            with args.form.open("x",encoding="utf8",newline="\n") as f:
                json.dump(make_form(HERE,args.submission),f,ensure_ascii=False,indent=2)
        if args.out:
            with args.out.open("x",encoding="utf8",newline="\n") as f:
                json.dump(result,f,ensure_ascii=False,indent=2)
    except Exception as exc:
        result={"status":"EVAL_ERROR","error":str(exc),"total":None}
    if hasattr(sys.stdout,"reconfigure"):
        sys.stdout.reconfigure(encoding="utf8",errors="backslashreplace")
    print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
    sys.exit(2 if result["status"]=="EVAL_ERROR" else 0)
