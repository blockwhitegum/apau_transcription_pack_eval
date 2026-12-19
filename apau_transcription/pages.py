"""Rebuild offline candidate forms and the evaluator listening desk. No network."""
import csv
import io
import hashlib
import html
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = Path(__file__).with_name('pages')
IDS = [f"{kind}0{i}" for kind in "UE" for i in range(1,6)]
SOUND = """
<div class="player"><div class="wrap stack">
 <div class="row">
 <audio id="sound" controls preload="metadata"></audio>
 <output id="stamp"></output>
 <label>速度 <select id="rate"><option value="1">1 ×</option><option value=".85">0.85 ×</option><option value=".75">0.75 ×</option><option value=".5">0.5 ×</option></select></label>
 <label><input type="checkbox" id="loop" checked> 循环窗</label><button id="stop">暂停并回窗首</button>
 </div><div id="playing"></div></div></div>
"""
FORM = """
<section class="stack box">
<div class="split"><h2>材料与填法</h2><a href="prompt.md" target="_blank" rel="noopener">题面原文 ↗</a></div>
<div id="clips" class="row"></div>
<p class="hint">每份 WAV 从自己的第 0 秒起算。短谱写成“秒:音高”，可按空格或逗号分隔。例如 1.235:60 1.520:62。这里的数字只示范格式。原版短谱用混音时间，彩排用 take.wav 时间。</p>
<p id="stateHint" class="hint">彩排每轨单填。整窗内没有新起，音符框留空；判定区有新起选 new，否则前音持续至判定区中点选 carry，其余选 rest。注意区间含左不含右，紧邻窗首请用精确的开始秒数。仅在助手内，若窗首或判定区左端四舍五入到毫秒后略早，按该左端写出；手写报告请直接填精确左端。</p>
<details><summary>展开完整题面、交付及验收标准</summary><p id="prompt" class="copy"></p></details>
<div class="row" id="tabs"></div>
</section>
<section class="stack box">
<div class="row"><button id="draft">保存草稿 JSON</button><label>恢复草稿 <input type="file" accept=".json" id="open"></label></div>
<p class="hint">离线填写，不自动上传或保存。草稿用于续写，不是提交文件。请只导入同一题包生成的草稿。下方按钮导出 report.md。</p>
</section>
<div class="stack" id="editor"></div>
<section class="stack box">
<div class="row"><button id="check">检查格式</button><button class="strong" id="save">导出 report.md</button><button id="go" hidden>定位第一处问题</button></div>
<div id="status" role="status" class="hint">这里只检查常见填写问题。程序、实交谱和证据的最终核验另行进行。</div>
</section>"""
DESK = """
<section class="stack box">
<div class="split"><label>选择工单　<select id="task"></select></label><span class="tag" id="badge"></span></div>
<h2 id="title"></h2>
<p id="mission"></p><p id="notes" class="hint"></p>
<div class="row" id="clips"></div>
<div class="row" id="links"></div>
</section>
<section class="stack box">
<div id="phase" class="notice"></div><div><button id="toggle" class="strong"></button></div>
<div id="results" class="stack" hidden>
<div class="row"><label>导入实交评分 JSON <input id="load" type="file" accept=".json"></label><button id="clear">清除交稿</button></div>
<div id="status" class="hint" role="status"></div>
<p class="hint">在本题解压目录运行 <code>python private/score.py submission --out result.json</code>，选择该结果。表格和高亮使用同一绝对时钟。结果中的考生正文只在本机显示。只导入评阅组自己生成的结果。</p></div>
</section>
<nav id="chapters" class="row"></nav>
<section id="section" class="box stack"></section>
<section class="box stack" id="reviewBox" hidden>
<h2>我的独立票</h2>
<p class="hint">只填写下面开放的项目。听辨要说明一对能听到的差别，排练要指出谁在何处会做错什么。每项写明考生引文及判断依据。不能稳定复现时选 UNKNOWN，不要猜。与另一位评阅人分别填写，不要交换意见。</p>
<label>我的评阅代号 <input id="reviewName" type="text" autocomplete="off" maxlength="50" placeholder="使用不含姓名的唯一代号"></label>
<div id="ballots" class="stack"></div>
<div class="row"><button id="exportVote" class="strong">导出我的独立票</button>
<button id="saveVote">另存草稿</button><label>恢复我的草稿 <input type="file" accept=".json" id="loadVote"></label></div>
<div id="voteStatus" class="hint" role="status"></div>
<p class="hint">代号和票只在本机使用。交给组织者核对两个文件，不上传到公开仓库。改稿后必须重新评阅。组织者本地运行 <code>python private/score.py submission --pair first.json second.json</code>。</p>
</section>"""


def txt(f):
    return f.read_text(encoding="utf-8-sig")


def read(f):
    return json.loads(txt(f))


def write(f,s):
    f.write_text(s.rstrip()+"\n",encoding="utf8",newline="\n")


def page(group,title,mission,body,variable,payload,js):
    data=json.dumps(payload,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
    content=f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<title>{html.escape(title)} · APAU 6.3</title>
<style>{txt(ASSETS/'common.css')}</style></head><body>
<header><div class="wrap">
<div class="eyebrow">APAU　/　扒谱　　6.3　 ·　{group}</div>
<h1>{html.escape(title)}</h1><p>{html.escape(mission)}</p></div></header>
{SOUND}
<main class="wrap stack">{body}</main>
<script>
{txt(ASSETS/'common.js')}
const {variable}={data};
{txt(ASSETS/js)}
</script></body></html>"""
    return content


def form(folder):
    """By design, the sole data sources are the files in input/."""
    public=folder/'input'
    prompt=txt(public/'prompt.md')
    c=read(public/'answer_contract.json')
    title=prompt.splitlines()[0].lstrip('# ')
    mission=prompt.splitlines()[2]
    asks={k:prompt.split('## '+k+'　',1)[1].split('\n',1)[1].split('\n## ',1)[0].strip() for k in 'ABCD'}
    tid=title[:3]
    data=dict(id=tid,contract=c,asks=asks,prompt=prompt,form=hashlib.sha256(prompt.encode()).hexdigest()[:16],
              media=[s for s in ('mix.wav','bed.wav','roles.wav','stage.wav','take.wav') if (public/s).is_file()])
    text=page("考生填写助手",title,mission,FORM,"lesson",data,'input.js')
    if 'take' not in c:
        text=text.replace('<p id="stateHint"','<p hidden id="stateHint"').replace('，彩排用 take.wav 时间','')
    write(public/'填写助手.html',text)


def key(folder,base):
    pri=folder/'private'
    d=read(pri/'rubric.json')
    data={k:d[k] for k in ('id','level','title','notes','mission','take_bpm','take_notes','ticks','tempo') if k in d}
    data.update(base=base,hash=hashlib.sha256((pri/'rubric.json').read_bytes()).hexdigest(),
                extra=d.get('review_only',[]),media=d['media']+d.get('review_only',[]))
    fields='letter title ask mode win gt explain focus yes no protection citation duet take_reference take_goal cards focus_card addendum relisten fields q_reuse hearing_cue action_example'.split()
    data['review']=[{k:r[k] for k in fields if k in r} for r in d['rows']]
    if d['id'].startswith('E'):
        spec=importlib.util.spec_from_file_location("judge",pri/'score.py')
        judge=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(judge)
        data['parts']=list(d['channels'])
        data['events']={name:[[data['parts'].index(tr),t,n] for tr,t,n,_ in judge.midicheck(path,d)]
                        for name,path in [('draft',folder/'input/draft.mid'),('ref',pri/'reference/fixed.mid')]}
    return data


def desk(target,rows):
    write(target,page('评阅组专用　·　含候选答案','听审工作台','先独立记录，再对照实交成品。带前后文的播放窗只帮助定位，边界外的事件不在本段重复计分。页面不代替双人复核。',
                       DESK,'tasks',rows,'review.js'))


FIRST = """
<section class="stack box">
<h2>只听混音，独立记录</h2>
<p>给两位乐手各发一份相同的首听包。先不交流，也不查工程。只写实际能辨出的音头，听不清选“存疑”，不要猜。分别导出 CSV 交给组织者封存，再核对分轨。</p>
<div id="clips" class="row"></div>
<p class="copy hint" id="brief"></p>
<p class="hint">整窗含左不含右。每行只抄指定声部，多个起音按时序写成 秒:MIDI，例如 1.125:60 1.375:62；和弦可写同秒不同音。不要用能量峰、滑音终点或混响代替新起音。起音不在整窗内就不记。</p>
<p id="takeHint" class="hint">彩排和主曲使用各自的绝对秒。整窗内所有音头都要写，判定区只判状态。区内有新起选 new，否则有前音持续到区间中点选 carry，其余选 rest。边界优先写完整数字；若左端舍入到毫秒后略早，导出时按该左端校正。</p>
</section>
<section class="stack box">
<div class="grid"><label>评阅代号（不填姓名）<input id="name" type="text" autocomplete="off" maxlength="48"></label><label>锁定日期 <input id="date" type="date"></label></div>
<div class="row"><button id="draft">保存工作副本</button><label>恢复工作副本 <input id="load" type="file" accept=".json"></label></div>
<p class="hint">只在本机填写，不会自动保存。中途可用工作副本续填，勿将副本交作首听结果。未辨清的项目可留空音符框，选择存疑并写明原因。</p>
<div class="row" id="filter"></div>
<div class="split"><span class="tag" id="count"></span><button class="strong" id="finish">导出独立首听 CSV</button></div>
<div id="status" role="status"></div>
</section>
<div id="records" class="stack"></div>"""


def listener(folder):
    """Only public role directions and the blank template, never the reference, draft or stems."""
    src=folder/'input'
    blank=folder/'private/独立核听.csv'
    with blank.open(encoding="utf-8-sig",newline="") as handle:
        head,*rows=csv.reader(handle)
    if not rows or any(len(row)!=10 or any(row[3:]) for row in rows):
        raise ValueError("Only untouched listening templates may be embedded")
    prompt=txt(src/'prompt.md')
    public=read(src/'answer_contract.json')
    tempo=public.get("tempo")
    tid=folder.name
    media=[s for s in ('mix.wav','bed.wav','roles.wav','stage.wav','take.wav') if (src/s).is_file()]
    roles='；'.join(f'{label} 通道 {ch}' for label,ch in public.get('channels',{}).items())
    details=[]
    if tempo:
        details.append('主曲 '+str(tempo)+' BPM。'+roles+'。')
    directions={
        'E01':'Mallet 是木琴前景与和弦，Echo 是后到的单音应答，Lead 是导唱。请分开跟踪三条线。',
        'E02':'Gtr 记吉他实际拨出的单音或双音，Voice 只跟主唱。伴奏版用于对照。',
        'E03':'只抄低鼓和贝斯，Kick 用固定键 36，Bass 用实际音高；两条线独立起动。',
        'E04':'先听角色示范。主曲的字头及音高来自 mix.wav，A / B 值班角色来自同钟的 stage.wav。临界处按刚接手的音色。计入两支麦真正同唱的字头，不要抄总线的固定音高。',
        'E05':'Voice、Gtr、Bass 分别跟主唱、前景吉他与贝斯。换轨不是改音高。',
        'U05':'以 mix.wav 为主时钟；伴奏对比前先测同一事件在两份文件的时间差。同秒窗不是自动校时。'
    }
    details.append(directions.get(tid,'根据行内指定的声部和音区独立记谱，不折算音级。'))
    if 'take' in public:
        details.append(prompt.split('## 彩排复核',1)[1].strip().split('\n\n')[0])
    text=FIRST if 'take' in public else FIRST.replace('<p id="takeHint"','<p hidden id="takeHint"')
    fingerprint=hashlib.sha256(blank.read_bytes()+prompt.encode()).hexdigest()
    payload=dict(id=tid,head=head,rows=[r[:3] for r in rows],form=fingerprint,media=media,
                 tempo=tempo,takeTempo=public.get('take',{}).get('bpm'),brief='\n'.join(details))
    target=folder/'private/混音首听.html'
    write(target,page('乐手独立首听',prompt.splitlines()[0].lstrip('# '),
                      '这一步只记录能从混音稳定复现的事实。不评卷，不看候选答案。',text,'sheet',payload,'listen.js'))


def build():
    cards=[]
    with (ROOT/'docs/独立核听.csv').open('r',encoding='utf-8-sig',newline='') as f:
        header,*listening=csv.reader(f)
    for tid in IDS:
        folder=ROOT/'tasks'/tid
        form(folder)
        item=key(folder,f'tasks/{tid}/')
        cards.append(item)
        solo=dict(item,base='../',worksheet='独立核听.csv')
        desk(folder/'private/听审工作台.html',[solo])
        sheet=io.StringIO()
        csv.writer(sheet,lineterminator='\n').writerows([header]+[r for r in listening if r[0].startswith(tid+'-')])
        write(folder/'private/独立核听.csv','\ufeff'+sheet.getvalue())
        listener(folder)
    desk(ROOT/'听审工作台.html',cards)


if __name__=='__main__':
    build()
