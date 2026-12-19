const c=lesson.contract, ed=!!c.channels, ctl=new Map(), caption=new Map(), checks=[];
const read=k=>ctl.get(k)?.value.trim()||"";
function field(block,k,label,example,kind='input',choices){
  const box=el('div',null,'stack',block);
  const title=el('label',label,null,box);
  const obj=el(kind,null,kind==='textarea'?'':'entry',box);
  if(kind==='select'){
    for(const item of [''].concat(choices)){let opt=el('option',item||'选择状态',null,obj);opt.value=item;}
  }else{obj.placeholder=example||'';if(kind==='textarea')obj.rows=4;}
  title.htmlFor=obj.id='f'+ctl.size;
  ctl.set(k,obj);caption.set(k,label);
  return obj;
}
function panel(id){
  const p=el('section',null,'box stack',$('editor'));p.id='panel'+id;
  const row=el('div',null,'title',p);
  el('span',id,'tag',row);el('h2',c.sections[id],null,row);return p;
}
function clip(parent,name,w,label,lead=0,tail=0){
  const b=button(parent,'▶ '+label+(w?'  '+win(w):''),()=>listen(name,name,w,lead,tail),'window');
  if(w)b.title='播放窗口'+(lead?'，带前后文':'');
}
function parseList(s){
  if(s==='[]'||!s)return [];
  return s.split(/[\s;,，；]+/).filter(Boolean).map(x=>{
    const match=/^(\d+(?:\.\d+)?)[:：\/](\d{1,3})$/.exec(x);
    if(!match||!Number.isFinite(Number(match[1]))||Number(match[2])>127)throw Error('请用 秒:音高，音高为 0–127 整数');
    return [Number(match[1]),Number(match[2])];
  });
}
function serialize(){
  const obj={},sections=[],issues=[];
  const issue=(k,reason)=>issues.push([k,(caption.get(k)||k)+'：'+reason]);
  function line(k,window,duet){
    let z=[];
    try{z=parseList(read(k));}catch(e){issue(k,e.message);}
    if(!duet)for(const v of z){
      // Allow a millisecond-precision timestamp at the displayed left edge.
      if(v[0]<window[0]&&v[0]===Number(window[0].toFixed(3)))v[0]=window[0];
    }
    if(duet&&(z.length<3||z.length>64))issue(k,'每行 3–64 音');
    if(z.some(([t])=>t<window[0]||t>=window[1]))issue(k,'时点超出 '+win(window)+'，不含右端');
    if(duet&&z.some(([t],i)=>i&&z[i-1][0]>=t))issue(k,'时点必须严格递增');
    if(new Set(z.map(e=>e.join(':'))).size!==z.length)issue(k,'同秒同音不能重复');
    return z;
  }
  for(const [k,v] of Object.entries(c.fields||{})){
    const raw=read(k),parts=raw.split(/[\s,，、;；]+/).filter(Boolean);
    if(!parts.length)issue(k,'请填写');
    if(v.format!=='array'&&parts.length!==1)issue(k,'只填一项');
    const values=parts.map(txt=>{
      if(v.options){
        if(!v.options.includes(txt))issue(k,'可选 '+v.options.join(' / '));
        return txt;
      }
      if(k==='low_s'&&txt==='null')return null;
      if(!Number.isFinite(Number(txt)))issue(k,'需填纯数字');
      return Number(txt);
    });
    obj[k]=v.format==='array'?values:values[0];
  }
  if(!ed)obj.duets={};
  if(c.take)obj.take={};
  if(c.q_reuse){obj.q_reuse=read('q_reuse');if(!obj.q_reuse)issue('q_reuse','请下结论');}
  for(const k of 'ABCD'){
    if(!ed){
      obj.duets[k]={};
      for(const s of 'xy')obj.duets[k][s]=line(k+s,c.duets[k][s].window,true);
    }
    for(const [id,card] of Object.entries(c.take?.cards||{})){
      if(card.section!==k)continue;
      const sides={};
      for(const s of 'xy'){
        const spec=card[s],notes=[],states={};
        for(const role of spec.roles){
          const f=id+s+role;
          const n=line(f,spec.window,false);
          for(const v of n)if(v[0]<spec.probe[0]&&v[0]===Number(spec.probe[0].toFixed(3)))v[0]=spec.probe[0];
          for(const [t,p] of n)notes.push([role,t,p]);
          states[role]=read(f+'State');
          if(!states[role])issue(f+'State','请填判定区状态');
          else if(n.some(([t])=>t>=spec.probe[0]&&t<spec.probe[1])!==(states[role]==='new'))
            issue(f,'请核对判定区内的起音和状态；窗内其他拍不算');
        }
        if(notes.length>64)issue(id+s+spec.roles[0],'一窗最多 64 音');
        sides[s]={notes:notes.sort((a,b)=>a[1]-b[1]||a[0].localeCompare(b[0])||a[2]-b[2]),states};
      }
      obj.take[id]=sides;
    }
    const prose=read(k+'Text'),cites=read(k+'Ref').replace(/^对照[：:]\s*/,'');
    if((prose.match(/[\u3400-\u9fff]/g)||[]).length<12||!/\d/.test(prose))issue(k+'Text','需要数字与至少 12 个汉字');
    if(/^##\s|^对照[：:]|^\x60{3}/m.test(prose))issue(k+'Text','不用另写标题或对照行');
    const focus=c.review.focus_card[k];
    if(focus&&!new RegExp('(^|[^A-Za-z0-9])'+focus+'(?![A-Za-z0-9])').test(prose))issue(k+'Text','请在正文点名 '+focus);
    const re=ed?/^[A-Za-z]+@\d+\/\d+\s*\|\s*[A-Za-z]+@\d+\/\d+$/:/^x@\d+(?:\.\d+)?\/\d+\s*\|\s*y@\d+(?:\.\d+)?\/\d+$/;
    if(!re.test(cites))issue(k+'Ref','检查两个引文，使用半角 @、/ 与 |');
    else for(const token of cites.split('|')){
      const [role,v,n]=token.trim().split(/[@\/]/);
      if(ed&&!Object.hasOwn(c.channels,role))issue(k+'Ref','没有这条轨 '+role);
      if(ed&&cites.split('|')[0].trim()===cites.split('|')[1].trim())issue(k+'Ref','须为两枚不同的保护音');
      if(!ed&&!obj.duets[k][role].some(([t,p])=>t===Number(v)&&p===Number(n)))issue(k+'Ref',token+' 不在所填短谱中');
    }
    sections.push('## '+k+'\n\n'+prose+'\n\n对照：'+cites);
  }
  const fence=String.fromCharCode(96).repeat(3);
  const report=sections.join('\n\n')+'\n\n## 定量结果\n\n'+fence+'json\n'+JSON.stringify(obj,null,2)+'\n'+fence+'\n';
  if(new Blob([report]).size>1048576)issue('AText','报告总大小不得超过 1 MiB');
  return {issues,report};
}
function verify(save){
  const {issues,report}=serialize(),label=$('status');
  for(const box of ctl.values())box.removeAttribute('aria-invalid');
  label.className=issues.length?'warn':'hint';
  if(issues.length){
    for(const [key] of issues)ctl.get(key)?.setAttribute('aria-invalid','true');
    label.textContent='还有 '+issues.length+' 项待核对（列出前 6 项）\n'+issues.slice(0,6).map(x=>x[1]).join('\n');
    $('go').hidden=false;$('go').onclick=()=>ctl.get(issues[0][0])?.focus();
  }else{
    $('go').hidden=true;label.textContent='填写格式初检通过，不代表音乐内容正确。'+(ed?' 别忘了一并交 fixed.mid。':'');
    if(save){download('report.md',report,'text/markdown;charset=utf-8');dirty=false;}
  }
  return !issues.length;
}
const soundRow=$('clips');
for(const name of lesson.media)clip(soundRow,name,null,name);
setMedia('mix.wav','mix.wav');
$('prompt').textContent=lesson.prompt;
for(const [i,k] of Array.from('ABCD').entries()){
  const board=panel(k);
  button($('tabs'),k+' · '+c.sections[k],()=>board.scrollIntoView());
  board.style.scrollMarginTop='130px';
  el('p',lesson.asks[k].split('\n\n**彩排**')[0].split('\n\nx｜')[0],'copy',board);
  const row=el('div',null,'row',board);
  if(k==='A'){
    const notes=lesson.prompt.split('## 工作材料')[1]?.split('## 分段工作单')[0]||'';
    const panel=el('details',null,'box alt',board);
    el('summary','先读：声部、时钟和记谱规则',null,panel);
    el('p',notes.trim()||lesson.prompt.split('## 分段工作单')[0],'copy',panel);
    panel.open=true;
  }
  if(ed){
    const a=Math.max(0,c.ticks[i]-480),b=Math.min(c.ticks[4],c.ticks[i+1]+480);
    const w=[a,b].map(t=>Number((t*60/(480*c.tempo)).toFixed(6)));
    for(const name of lesson.media.filter(n=>['mix.wav','bed.wav','stage.wav'].includes(n)))clip(row,name,w,name+' · 前后各一拍');
  }else{
    const fields=el('div',null,'grid',board);
    for(const name of c.scoring.fields_by_section[k]){
      const f=c.fields[name],choice=f.options&&f.format==='string';
      field(fields,name,name+' · '+f.meaning+(f.options?'（'+f.options.join(' / ')+'）':''),f.format==='array'?'多项用空格隔开':'填数字',choice?'select':'input',f.options);
    }
    if(k==='D'&&c.q_reuse)field(fields,'q_reuse','Q 组 · 贝斯交接决定','','select',c.q_reuse.choices);
    const duet=el('div',null,'grid',board);
    for(const s of 'xy'){
      const spec=c.duets[k][s],box=el('div',null,'box alt stack',duet);
      clip(box,'mix.wav',spec.window,'主录音 '+s);
      el('p',spec.role+'；MIDI '+spec.register.join('–')+'，保护区 '+win(spec.guard),'hint',box);
      field(box,k+s,k+' · '+s+' 短谱','秒:音高  秒:音高 …');
    }
  }
  const focus=c.review.focus_card[k];
  if(focus)el('p',lesson.asks[k].split('**彩排**')[1].trim().split('\n')[0],'notice',board);
  for(const [id,card] of Object.entries(c.take?.cards||{})){
    if(card.section!==k)continue;
    const entry=el('div',null,'stack panel',board);
    el('h3',id+'　'+card.label+(id===focus?'　· 正文听辨卡':''),null,entry);
    const cols=el('div',null,'grid',entry);
    for(const s of 'xy'){
      const z=card[s],box=el('div',null,'box alt stack',cols),row=el('div',null,'row',box);
      clip(row,'take.wav',z.window,s+' · 彩排');
      button(row,'带前后文',()=>listen('take.wav','take.wav',z.window,60/c.take.bpm,30/c.take.bpm),'window');
      el('p','判定区 '+win(z.probe)+'（含左不含右）','hint',box);
      for(const r of z.roles){
        const key=id+s+r;
        field(box,key,id+' '+s+' · '+r,'秒:音高 … 无新起留空');
        field(box,key+'State',r+' · 判定区状态','','select',c.take.states);
      }
    }
  }
  field(board,k+'Text',k+' · 证据与排练决定','主录音：时点、发音者、相反解释、会误导谁做什么。'+(focus?'\n彩排 '+focus+'：再写出 x、y 的实听时点与处理。':''),'textarea');
  field(board,k+'Ref',k+' · 主谱两枚保护音引文',ed?'轨名@tick/MIDI | 轨名@tick/MIDI':'x@秒/MIDI | y@秒/MIDI');
}
let dirty=false;
$('editor').oninput=()=>{dirty=true;$('status').textContent='内容已更改，请重新检查。';};
$('save').onclick=()=>verify(true);$('check').onclick=()=>verify(false);
$('draft').onclick=()=>{
  const packet={task:lesson.id,version:c.version,form:lesson.form,fields:Object.fromEntries(Array.from(ctl,([key,box])=>[key,box.value]))};
  download(lesson.id+'-草稿.json',JSON.stringify(packet,null,2),'application/json');dirty=false;
};
$('open').onchange=async e=>{
  const f=e.target.files[0];if(!f)return;
  try{
    if(f.size>1048576)throw Error('请选小于 1 MiB 的草稿');
    const p=JSON.parse(await f.text());
    if(p.form!==lesson.form||p.version!==c.version||p.task!==lesson.id||
       Array.from(ctl.keys()).some(k=>typeof p.fields?.[k]!=='string'))throw Error('草稿不属于这份题包或格式错误');
    if(dirty&&!confirm('打开草稿将替换当前填写的内容。确定继续？'))return;
    for(const [k,box]of ctl)box.value=p.fields[k];
    dirty=false;$('status').textContent='已导入草稿，请继续填写。';
  }catch(error){$('status').textContent=error.message;}
  e.target.value='';
};
window.onbeforeunload=e=>{if(dirty){e.preventDefault();e.returnValue='';}};
