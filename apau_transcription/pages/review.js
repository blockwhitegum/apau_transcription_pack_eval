let which=0,segment=0,second=false,submission=null,product='submitted',ticksSeen=[];
const ctx=() => tasks[which];
function path(name){
  const d=ctx();
  return d.base+(d.extra.includes(name)?'private/':'input/')+name;
}
function clip(parent,name,w,label,pre=0,post=0){
  button(parent,'▶ '+label+(w?'   '+win(w):''),
    ()=>listen(path(name),name,w,pre,post),'window');
}
function rowEvent(e){
  return e.track+'@'+e.tick+'/'+e.pitch;
}
function listing(d,r,view){
  const sub=submission?.rows?.[r.letter];
  if(view==='submitted')return sub?.context?.events||[];
  if(!d.events)return [];
  const [a,b]=d.ticks.slice(segment,segment+2);
  return d.events[view].filter(([,t])=>t>=Math.max(0,a-480)&&t<Math.min(d.ticks[4],b+480)).map(([ch,t,n])=>{
    const owner='ABCD'[Math.max(0,Math.min(3,d.ticks.filter(q=>q<=t+12).length-1))];
    return {track:d.parts[ch],tick:t,pitch:n,owner,context:owner!==r.letter,seconds:t*60/(480*d.tempo)};
  }).sort((x,y)=>x.tick-y.tick||x.track.localeCompare(y.track)||x.pitch-y.pitch);
}
function showProduct(d,r,box){
  const sub=submission?.rows?.[r.letter];
  const products=el('div',null,'row',box);
  for(const [value,label] of [['submitted','本次实交'],['ref','候选参考'],['draft','原始草稿']]){
    if(value==='draft'&&!d.events)continue;
    const b=button(products,label,()=>{product=value;renderSection();},value===product?'active':'');
    if(value==='submitted'&&!sub)b.disabled=true;
  }
  if(product==='submitted'&&!sub){
    el('p','未导入本题实交结果。不会把候选参考当成考生交稿。','notice',box);return;
  }
  if(product!=='submitted')el('p',product==='draft'?'这里展示的是题给草稿，不是交稿。':'这里展示的是候选参考，未获真人签认，不是实交。','notice',box);
  if(d.events){
    const ev=listing(d,r,product);
    el('p','同一绝对窗：'+win(r.win)+' · '+d.parts.join(' / ')+'　浅橙色只作上下文；以“归段”为准。点击事件听前后各一拍。','hint',box);
    if(product==='submitted'&&sub.context_facts?.length){
      for(const f of sub.context_facts){
        el('p',f.token+(f.within_context?' 在实交中，归 '+f.owner+' 段。':' 在本窗未找到，查完整交稿及否定语境。'),f.within_context?'hint':'notice',box);
      }
    }
    const scroll=el('div',null,'scroll',box),table=el('table',null,'',scroll);
    const head=el('tr',null,'',el('thead',null,'',table));
    for(const name of ['绝对 tick','秒','轨','音高','归段','用途'])el('th',name,'',head);
    const body=el('tbody',null,'',table);
    for(const e of ev){
      const tr=el('tr',null,e.context?'ctx':'',body);
      const td=el('td',null,'',tr),beat=60/d.tempo;
      button(td,String(e.tick),()=>listen(path('mix.wav'),'mix.wav',[e.seconds,e.seconds+beat],beat),'window mono');
      for(const v of [sec(e.seconds),e.track,e.pitch,e.owner,e.context?'只作前后文':'本段'])el('td',String(v),'',tr);
      ticksSeen.push([tr,e.seconds]);
    }
    if(ev.length===0)el('p','这一窗未列出起音。','hint',box);
  }else{
    const data=product==='submitted'?sub.submitted_lines:r.duet;
    // Show the actual submitted fields separately. A missing answer must
    // never silently fall back to a reference value.
    const fields=r.fields?[...r.fields]:[];
    if(r.q_reuse)fields.push({key:'q_reuse',desc:'Q 组复用决定',gt:r.q_reuse});
    const submitted=product==='submitted';
    if(fields.length){
      const tab=el('table',null,'',el('div',null,'scroll',box));
      const head=el('tr',null,'',el('thead',null,'',tab));
      for(const v of ['字段','对象',submitted?'实交值':'候选值',submitted?'得分率':'容差'])el('th',v,null,head);
      const body=el('tbody',null,'',tab);
      for(const f of fields){
        const raw=submitted?sub.submitted_fields?.[f.key]:f.gt;
        const last=submitted?(f.key==='q_reuse'?(sub.pair_decisions?.Q?'Q 决定成立':'Q 未成立'):(sub.factors?.[f.key]??'—')):(f.tol?'±'+f.tol:'精确');
        const tr=el('tr',null,'',body);
        for(const z of [f.key,f.desc,raw==null?'未提交':JSON.stringify(raw),last])el('td',String(z),null,tr);
      }
    }
    if(submitted&&sub.bars){
      for(const xy of 'xy')el('p','P 组 '+xy+'　'+Object.entries(sub.bars[xy]).map(([n,x])=>'第 '+n+' 小节 '+(x?'✓':'未通过')).join(' / '),'hint',box);
      el('p','P 决定 '+(sub.pair_decisions.P?'✓':'未通过')+'　Q 决定 '+(sub.pair_decisions.Q?'✓':'未通过')+'　两组与唱线 C2 '+(sub.contrast_established?'✓':'未通过'),'notice',box);
    }
    for(const line of 'xy'){
      const notes=product==='submitted'?data?.[line]:data[line].events;
      const formatted=Array.isArray(notes)?notes.map(e=>Array.isArray(e)?e.join('/'):'?').join('  ·  '):'未提交';
      el('p',line+'　'+formatted,'copy mono',box);
    }
  }
  if(product==='submitted'){
    const p=el('details',null,'',box);
    el('summary','本段正文与计分引文 · '+sub.evidence,null,p);
    el('p',sub.report_section||'未填写','copy',p);
    if(sub.focus_time_hints){
      const h=sub.focus_time_hints;
      el('p',h.card+' · 待回读原文的时间数字：x '+(h.x.join('、')||'未识别')+'；y '+(h.y.join('、')||'未识别')+'。仅帮助定位，不能据此判对错。','hint',p);
    }
    el('p',sub.evidence_note||'','hint',p);
    el('p','程序 '+sub.program+' 分。听辨：'+sub.review?.hearing?.verdict+'，排练：'+sub.review?.action?.verdict,'hint',box);
  }
}
function renderSection(){
  ticksSeen=[];const d=ctx(),r=d.review[segment];
  const parent=$('section');parent.replaceChildren();
  for(const [i,b] of Array.from($('chapters').children).entries())b.classList.toggle('active',i===segment);
  const heading=el('div',null,'title',parent);
  el('span',r.letter,'tag',heading);el('h2',r.title,null,heading);
  el('p',r.ask.split('\n\n**彩排**')[0],'copy',parent);
  const row=el('div',null,'row',parent);
  clip(row,'mix.wav',r.win,'主录音'+(d.events?' · 含前后拍':''));
  for(const name of ['stage.wav','bed.wav']){
    if(d.media.includes(name))clip(row,name,r.win,name+(d.id==='U05'?' · 同秒未校时':''));
  }
  if(r.duet)for(const s of 'xy'){
    const spec=r.duet[s];clip(row,'mix.wav',spec.window,'短谱 '+s);
  }
  if(second&&r.relisten){
    const revisit=el('div',null,'row',parent);
    for(const w of r.relisten){
      clip(revisit,'mix.wav',w,'对比复听');
      if(d.id==='U05'){
        const moved=w.map(s=>+(s+1.259796).toFixed(6));
        clip(revisit,'bed.wav',moved,'伴奏原时钟 · 按候选偏移');
      }
    }
  }else if(d.id==='U05'&&r.letter==='A'){
    for(const a of [6,80,147])clip(row,'mix.wav',[a,a+3],'校时');
  }
  if(second&&d.id==='E03')for(const file of ['bass.wav','drums.wav']){
    if(d.media.includes(file))clip(row,file,r.win,file);
  }
  if(second&&d.id==='E04')for(const f of ['stage_A_dry.wav','stage_B_dry.wav'])clip(row,f,r.win,f);
  if(second)showProduct(d,r,el('div',null,'box alt stack',parent));
  if(r.cards?.length){
    const cardbox=el('div',null,'stack panel',parent);
    el('h3','彩排对照 · take.wav 的独立时钟',null,cardbox);
    el('p',r.take_goal,'hint',cardbox);
    for(const card of r.cards){
      const item=el('div',null,'box alt stack',cardbox);
      el('h3',card.id+' · '+card.label+(r.focus_card===card.id?'　/ 听辨卡':''),null,item);
      const cols=el('div',null,'grid',item);
      for(const [j,s] of card.sides.entries()){
        const xy='xy'[j],col=el('div',null,'stack',cols),row=el('div',null,'row',col);
        const beat=60/d.take_bpm;
        clip(row,'take.wav',s.window,xy);
        button(row,'带前后文',()=>listen(path('take.wav'),'take.wav',s.window,beat,beat),'window');
        if(s.window[0]!==s.probe[0]||s.window[1]!==s.probe[1])clip(row,'take.wav',s.probe,'仅判定区');
        el('p',s.roles.join(' / ')+'　判定区 '+win(s.probe),'hint',col);
        if(second){
          const stems=el('div',null,'row',col);
          for(const role of s.roles)clip(stems,role+'_dry.wav',s.window,role+' 干轨',beat,beat);
          const pair=product==='submitted'?submission?.rows?.[r.letter]?.submitted_cards?.[card.id]?.[xy]:product==='ref'?s:null;
          if(product==='submitted'&&submission){
            const result=submission.rows[r.letter].cards?.[card.id]?.[xy];
            if(result)el('p',result.status!=='OK'?'缺项或格式需核对':('逐轨起音与状态：'+Object.entries(result.by_role).map(([role,x])=>role+(x?' ✓':' 未通过')).join(' / ')+(result.order_ok?'':' · 先后不符，整边不计分')),'hint',col);
          }
          if(pair){
            const v=Array.isArray(pair.notes)?pair.notes.map(n=>Array.isArray(n)?n.join(' / '):'?').join('；'):'格式待查';
            el('p',(product==='submitted'?'实交':'参考')+'：'+(v||'无新起')+'。'+Object.entries(pair.states||{}).map(([k,state])=>k+' '+state).join('；'),'copy',col);
          }
        }
      }
    }
  }
  if(second){
    const details=el('details',null,'box alt',parent);
    el('summary','展开候选解释与评阅重点（非签认）',null,details);
    el('p',r.gt+r.explain+r.addendum+'\n\n'+(r.take_reference||'')+'\n\n'+r.citation+'\n\n'+r.protection,'copy',details);
    el('p','听辨 4 分 · '+r.focus+' '+r.yes+' '+r.hearing_cue+'\n排练取舍 3.5 分 · '+r.action_example+' 也接受能说明相同后果的其他表述。\n否例：'+r.no,'copy',details);
  }
}
let voteDirty=false;
const tickets=new Map();
function abandon(){
  if(voteDirty&&!confirm('此操作会清空尚未保存的独立票。仍要继续吗？'))return false;
  voteDirty=false;
  return true;
}
window.onbeforeunload=e=>{if(voteDirty){e.preventDefault();e.returnValue='';}};
$('reviewBox').oninput=()=>{voteDirty=true;$('voteStatus').textContent='内容已更改，切换前请另存或导出。';};
function ballots(){
  tickets.clear();
  $('reviewName').value='';$('voteStatus').textContent='';
  const box=$('ballots');box.replaceChildren();$('reviewBox').hidden=true;
  if(!submission||!second||!['PENDING_REVIEW','REWORK'].includes(submission.status))return;
  for(const k of 'ABCD'){
    const z=submission.rows[k];
    if(!z.report_section)continue;
    const todo=[['hearing','听辨 · 4 分'],['action','排练 · 3.5 分']].filter(([n])=>z.review?.[n]?.verdict==='PENDING');
    if(!todo.length)continue;
    const panel=el('div',null,'box alt stack',box),row=el('div',null,'row',panel);
    el('h3',k+'　'+ctx().review['ABCD'.indexOf(k)].title,'',row);
    button(row,'回听本段',()=>{segment='ABCD'.indexOf(k);product='submitted';renderSection();$('section').scrollIntoView();});
    el('p',z.report_section,'copy',panel);
    const lines=el('div',null,'grid',panel);
    for(const [n,title] of todo){
      const area=el('div',null,'stack',lines);
      const label=el('label',title,null,area);
      const pick=el('select',null,null,area);
      for(const [value,name]of [['','待选择'],['TRUE','TRUE · 同意'],['FALSE','FALSE · 不同意'],['UNKNOWN','UNKNOWN · 需仲裁']]){
        const op=el('option',name,null,pick);op.value=value;
      }
      label.htmlFor=pick.id='vote'+k+n;
      const why=el('textarea',null,null,area);why.placeholder=n==='hearing'?'实交引文、时点与可复听差别':'实交引文、排练影响与反例';
      why.setAttribute('aria-label',k+' '+title+' 的理由');why.rows=3;why.maxLength=3000;
      tickets.set(k+n,{k,n,pick,why});
    }
  }
  $('reviewBox').hidden=!tickets.size;
}
function voteForm(draft=false){
  if(!tickets.size||!submission)throw Error('先导入未评的本次评分结果。');
  const name=$('reviewName').value.trim();
  if(!draft&&!name)throw Error('请填写自己的评阅代号。');
  const votes={};
  for(const {k,n,pick,why}of tickets.values()){
    const vote=pick.value,reason=why.value.trim();
    if(!draft&&(!['TRUE','FALSE','UNKNOWN'].includes(vote)||!reason))throw Error(k+' 段 '+(n==='hearing'?'听辨':'排练')+' 尚缺票或理由。');
    if(!votes[k])votes[k]={};
    votes[k][n]={vote,reason};
  }
  return {kind:'APAU-6.3-'+(draft?'draft':'independent'),binding:submission.binding,reviewer:name,votes};
}
function storeVote(draft){
  try{
    const obj=voteForm(draft),slug=obj.reviewer.replace(/[^A-Za-z0-9_-]/g,'').slice(0,40)||'review';
    const file=ctx().id+'-'+slug+'-'+(draft?'草稿':'独立票')+'.json';
    download(file,JSON.stringify(obj,null,2),'application/json');
    $('voteStatus').textContent=draft?'已请求下载草稿。不能拿草稿直接计分。':'已请求下载本次独立票。交给组织者保存原票，不要发给另一位评阅人。';
    voteDirty=false;
  }catch(e){$('voteStatus').textContent=e.message;}
}
$('exportVote').onclick=()=>storeVote(false);
$('saveVote').onclick=()=>storeVote(true);
$('loadVote').onchange=async e=>{
  const file=e.target.files[0];if(!file)return;
  try{
    if(file.size>1048576)throw Error('草稿文件过大。');
    const obj=JSON.parse(await file.text());
    if(!submission||obj.kind!=='APAU-6.3-draft'||JSON.stringify(obj.binding)!==JSON.stringify(submission.binding)||
       typeof obj.reviewer!=='string'||Array.from(tickets.values()).some(({k,n})=>{
          const r=obj.votes?.[k]?.[n];return typeof r?.reason!=='string'||!['','TRUE','FALSE','UNKNOWN'].includes(r.vote);
       }))throw Error('草稿与本次评分键或交稿不匹配。');
    if(!abandon())return;
    $('reviewName').value=obj.reviewer;
    for(const {k,n,pick,why}of tickets.values()){
      const entry=obj.votes[k][n];pick.value=entry.vote;why.value=entry.reason;
    }
    $('voteStatus').textContent='已恢复。完成后请导出正式独立票。';
  }catch(error){$('voteStatus').textContent=error.message;}
  e.target.value='';
};


function refresh(){
  stopAudio();
  const d=ctx();
  $('task').value=d.id;$('title').textContent=d.title;
  $('mission').textContent=d.mission;
  $('badge').textContent=d.id+' · '+d.level;
  $('notes').textContent=d.notes+(d.take_notes?'　彩排：'+d.take_notes:'');
  $('phase').textContent=second?'对照阶段 · 请各自保留未改动的初录。回看实交谱和必要干轨。':'首轮请单发不含答案的 listener 包。这一工作台含候选答案；首听记录锁定前只打开独立首听页。';
  $('toggle').textContent=second?'返回独立核听':'两份记录已锁定，进入对照';
  $('results').hidden=!second;$('status').textContent=submission?'已导入 '+d.id+' · '+submission.status+' · 报告指纹 '+submission.binding.submission['report.md']?.slice(0,12):'未导入实交';
  $('clips').replaceChildren();$('chapters').replaceChildren();$('links').replaceChildren();
  for(const name of d.media)if(!d.extra.includes(name))clip($('clips'),name,null,name);
  for(const [i,r] of d.review.entries())button($('chapters'),r.letter+' · '+r.title,()=>{stopAudio();segment=i;renderSection();});
  const links=[[d.base+'input/prompt.md','完整题面'],[d.base+'private/混音首听.html','独立首听页'],[d.base+'private/独立核听.csv','本题空白核听表']];
  if(second)links.push([d.base+'private/验收.md','验收手册'],[d.base+'private/复核记录.csv','评阅记录']);
  for(const [href,title]of links){
    const a=el('a',title,'', $('links'));a.href=href;a.target='_blank';a.rel='noopener';
  }
  setMedia(path('mix.wav'),'mix.wav');
  renderSection();ballots();
}
activeRow=time=>{
  const main=/^(mix|stage|stage_A_dry|stage_B_dry|bass|drums)\.wav$/.test(playingName);
  for(const [tr,t] of ticksSeen)tr.classList.toggle('now',main&&time>=t&&time<t+.09);
};
for(const t of tasks){
  const opt=el('option',t.id+' · '+t.title,null,$('task'));opt.value=t.id;
}
$('task').onchange=e=>{
  if(!abandon()){$('task').value=ctx().id;return;}
  which=tasks.findIndex(t=>t.id===e.target.value);segment=0;second=false;submission=null;product='submitted';refresh();
};
$('toggle').onclick=()=>{if(!abandon())return;second=!second;product='submitted';refresh();};
$('clear').onclick=()=>{if(!abandon())return;submission=null;product='submitted';refresh();};
function acceptResult(obj){
  const d=ctx();
  if(obj?.id!==d.id||obj.version!=='6.3'||obj.binding?.key!==d.hash||!obj.binding?.submission||
     Array.from('ABCD').some(k=>!obj.rows?.[k]||(d.events&&!Array.isArray(obj.rows[k]?.context?.events))))
    throw Error('题号、评分键指纹或事件表不匹配。请使用当前版本的 --out 结果。');
  if(!abandon())return;
  submission=obj;product='submitted';refresh();
}
$('load').onchange=async e=>{
  const file=e.target.files[0];if(!file)return;
  try{
    if(file.size>10*1024*1024)throw Error('结果过大，请检查文件。');
    acceptResult(JSON.parse((await file.text()).replace(/^\uFEFF/,'')));
  }catch(error){$('status').textContent=error.message+(submission?' 仍显示上一次导入的交稿。':'');}
  e.target.value='';
};
refresh();
