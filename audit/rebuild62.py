"""Reconstruct specified errors using an independent checkout of the public v6.2 key.

This invokes grading code from that checkout. Use only a trusted directory
exported from 54b147037a9ff24be40d64bc0fc21fd10760e03b.
"""
import argparse
import hashlib
import json,sys,shutil,itertools,tempfile
from pathlib import Path
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("v62",type=Path)
parser.add_argument("--output",type=Path)
args=parser.parse_args()
BASE=args.v62.resolve()
parent=BASE/"dist/manifest.json"
if not parent.is_file() or hashlib.sha256(parent.read_bytes()).hexdigest()!="31459a3b057112ecb3f9d87f036d57c679a0804cf0ff5e16a4b0d6ac45d8c558":
    parser.error("v6.2 manifest not found or not the expected version")
manifest=json.loads(parent.read_text("utf8"))
for name,sha in manifest.items():
    if name.endswith(('.py','.mid','.md','.json')) and hashlib.sha256((BASE/name).read_bytes()).hexdigest()!=sha:
        parser.error("unexpected v6.2 content: "+name)
if hashlib.sha256((BASE/"audit/boundaries.py").read_bytes()).hexdigest()!="4d26c6b4bfc583dfd8653d5d2e8e43fb4e5c86f2711f149467ed11b326894d9a":
    parser.error("use the archived v6.2 MIDI writer")
sys.path.insert(0,str(BASE))
from audit.boundaries import score_module,write_midi
data={}
def existing(t):
 p=BASE/"tasks"/t
 d=json.loads((p/"private/rubric.json").read_text("utf8"))
 s=score_module(p/"private")
 return p,d,s
def study(temp):
 for t in ("E01","E03","E04"):
  p,d,s=existing(t)
  draft=s.midicheck(p/"input/draft.mid",d)
  a,b=s.diff(draft,d)
  ref=[tuple(e) for e in d["gold"]]
  q=data[t]={"hits":len(ref)-len(a),"target":len(ref)}
  dest=temp/t;dest.mkdir()
  shutil.copyfile(p/"private/reference/report.md",dest/"report.md")
  def grade(events):
   write_midi(dest/"fixed.mid",d,events)
   res=s.evaluate(dest)
   return {"program":res["program"],"eligible":[k for k,v in res["rows"].items() if v["content_ready"]],"error":[r["submitted_distance"] for r in res["rows"].values()]}
  q["draft"]=grade([e[:3] for e in draft])
  unit={"E01":40,"E03":120,"E04":80}[t]
  q["aligned"]=grade([(r,round(tick/unit)*unit,n) for r,tick,n,z in draft])
  if t=="E03":
   opts=[e for e in ref if e[0]=="Bass" and 19200<=e[1]<38400 and e[2]==24]
   rem=[("Bass",20520,41)]
   add=[("Bass",20640,41),("Bass",28680,41),("Bass",22680,26),("Bass",22800,27),("Bass",22920,28)]
   cases=[grade([e for e in ref if e not in rem and e not in pair]+add) for pair in itertools.combinations(opts,2)]
   q.update(candidate24=len(opts),combos=len(cases),unique_results=[json.loads(z) for z in sorted(set(json.dumps(c) for c in cases))])
  if t=="E04":
   q["A_D_rebuilt"]=grade([e for e in ref if e!=("B",1360,57)]+[("B",1360,55),("B",16240,69)])
   q["context"]=[{"tick":v,"pitch":n,"role":r,"owner":"ABCD"[s.zone(v,d)]} for r,v,n in ref if 7200<=v<8160]
  if t=="E01":
   q["B_C_and_one_D_error_only"]=grade([e for e in ref if e!=("Echo",7320,70)]+[("Echo",7320,65),("Echo",11160,65),("Echo",15000,65)])
 p,d,s=existing("U02")
 f=p/"private/reference/report.md";ans,_,_=s.parse(f,False)
 for line in ans["duets"]["D"].values():
  assert line[-2][1]==39 and line[-1][1]==36
  line.pop(-2);line[-1][1]=40
 new=f.read_text("utf8").split("## 定量结果")[0]+"## 定量结果\n"+chr(96)*3+"json\n"+json.dumps(ans,ensure_ascii=False)+"\n"+chr(96)*3+"\n"
 (temp/"report.md").write_text(new,encoding="utf8")
 row=s.evaluate(temp)["rows"]["D"]
 data["U02"]={"same_error_both_passes":{k:row[k] for k in ("factors","locator","duet_points","content_ready")}}
with tempfile.TemporaryDirectory() as d:study(Path(d))
out=json.dumps(data,ensure_ascii=False,indent=2)+"\n"
if args.output:
    with args.output.open("x",encoding="utf8",newline="\n") as stream:
        stream.write(out)
else:
    print(out,end="")
