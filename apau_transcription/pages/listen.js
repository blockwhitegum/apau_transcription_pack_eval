// Standalone, mix-only entry sheet. No scoring data or playback of stems.
let dirty=false;
const inputs=[], clips=sheet.media, path=n=>'../input/'+n;
const nums=(x)=>x.split('–').map(Number);
function error(txt){$('status').textContent=txt;$('status').className='warn';}
function hint(txt){$('status').textContent=txt;$('status').className='hint';}
function pick(row,label,type='input',opts=null){
  const box=el('label',label,'stack',row);
  const ctl=el(type,null,'entry',box);
  if(opts)for(const v of ['',...opts]){
    const tag=el('option',v||'请选择',null,ctl);tag.value=v;
  }
  return ctl;
}
function addClip(box,url,w,title,lead=0,post=0){
  button(box,'▶ '+title,()=>listen(path(url),url,w,lead,post),'window');
}
for(const n of clips)addClip($('clips'),n,null,n);
const shown=new Map();
function entered(q){
  if(!q.flag.value||!q.why.value.trim())return false;
  if(q.flag.value==='存疑')return true;
  return !!q.line.value.trim()&&(!q.state||!!q.state.value);
}
function filter(key,missing=false){
  for(const x of inputs)x.box.hidden=!!(key&&x.name!==key)||!!(missing&&entered(x));
  for(const [name,tab] of shown)tab.classList.toggle('active',key===name);
}
shown.set('',button($('filter'),'全部',()=>filter(''),'active'));
for(const [id,file,goal] of sheet.rows){
  const [name,scope]=file.split(' '),take=name==='take.wav',window=nums(scope);
  const probe=take?nums(goal.split('判定区 ')[1].split('。')[0]):null;
  if(!shown.has(name))shown.set(name,button($('filter'),name,()=>filter(name)));
  const box=el('section',null,'stack box',$('records'));box.id='q'+inputs.length;
  const heading=el('div',null,'title',box);el('span',id,'tag',heading);el('h2',file+' s',null,heading);
  el('p',goal,'copy',box);
  const bar=el('div',null,'row',box);
  const beat=60/(take?sheet.takeTempo:sheet.tempo||80);
  addClip(bar,name,window,'整窗');
  addClip(bar,name,window,'含前后文',beat,beat);
  if(probe&&(probe[0]!==window[0]||probe[1]!==window[1]))addClip(bar,name,probe,'只听判定区');
  if(!take)for(const z of ['stage.wav','bed.wav'])if(clips.includes(z))addClip(bar,z,window,'同秒窗 '+z,beat,beat);
  const line=pick(box,'新起音　绝对秒:MIDI（多音空格分开，无新起填 -）','textarea');line.rows=2;
  const fields=el('div',null,'grid',box);
  const flag=pick(fields,'可辨性','select',['明确','存疑']);
  const state=take?pick(fields,'仅判定区内的状态','select',['new','carry','rest']):null;
  const why=pick(box,'声音依据、排除的听法或存疑原因','textarea');why.rows=2;
  inputs.push({id,file,name,box,line,flag,state,why,probe,window,goal});
  for(const e of [flag,why,line,state])if(e)e.oninput=()=>{dirty=true;summary();};
}
button($('filter'),'未填完',()=>filter('',true));
function summary(){
  const n=inputs.filter(entered).length;
  const k=inputs.filter(x=>x.flag.value==='存疑').length;
  $('count').textContent=n+'/'+inputs.length+' 已记　·　'+k+' 存疑';
}
function check(q){
  const raw=q.line.value.trim(),state=q.state?.value||'',mark=q.flag.value;
  const reason=q.why.value.trim().replace(/[\r\n]+/g,' ');
  if(!mark||!reason)throw Error('请选择可辨性并说明依据');
  const records=[];
  if(!raw&&mark==='明确')throw Error('没有新起请写 -');
  if(raw&&raw!=='-')for(const e of raw.split(/[\s;,，；]+/).filter(Boolean)){
    const m=/^(\d+(?:\.\d+)?)[:：\/](\d{1,3})$/.exec(e);
    if(!m||+m[2]>127)throw Error('请用 秒:MIDI，音高应为 0–127 的整数');
    let at=+m[1];const pitch=+m[2];
    for(const v of (q.probe?[q.window[0],q.probe[0]]:[q.window[0]]))if(at<v&&at===Number(sec(v)))at=v;
    if(at<q.window[0]||at>=q.window[1])throw Error('音头应在整窗内，含左不含右');
    if(records.length&&records.at(-1)[0]>at)throw Error('请按时间排序');
    if(records.some(r=>r[0]===at&&r[1]===pitch))throw Error('同音同刻不能重复');
    records.push([at,pitch]);
  }
  if(mark==='明确'&&q.probe){
    if(!state)throw Error('请填写判定区状态');
    const fresh=records.some(([t])=>q.probe[0]<=t&&t<q.probe[1]);
    if((state==='new')!==fresh)throw Error('判定区内的起音与状态不一致');
  }
  const vals=i=>records.length?records.map(r=>r[i]).join(';'):raw==='-'?'-':'';
  const safe=/^[=+@\-\t]/.test(reason)?"'"+reason:reason;
  return [q.id,q.file,q.goal,vals(0),vals(1),mark,safe,$('name').value.trim(),$('date').value,state];
}
function exportCSV(){
  const reviewer=$('name').value.trim();
  if(!/^[A-Za-z0-9\u3400-\u9fff][A-Za-z0-9_\-\u3400-\u9fff]{0,47}$/.test(reviewer)||!$('date').value)throw Error('请填写评阅代号与锁定日期；代号仅用字母、数字、汉字、下划线与连字符，首字为文字或数字');
  const data=[sheet.head];
  for(const q of inputs){
    try{data.push(check(q));}
    catch(e){filter('');q.box.scrollIntoView?.({block:'center'});throw Error(q.id+'：'+e.message);}
  }
  const quote=t=>'"'+String(t).replaceAll('"','""')+'"';
  return '\uFEFF'+data.map(r=>r.map(quote).join(',')).join('\r\n')+'\r\n';
}
function collect(){
  return {form:sheet.form,reviewer:$('name').value,date:$('date').value,
    rows:inputs.map(q=>[q.id,q.line.value,q.flag.value,q.state?.value||'',q.why.value])};
}
function restore(data){
  if(data.form!==sheet.form||!Array.isArray(data.rows)||data.rows.length!==inputs.length||
      data.rows.some((r,i)=>!Array.isArray(r)||r[0]!==inputs[i].id||r.length!==5||r.some(x=>typeof x!=='string')))throw Error('不是本次首听表的工作副本');
  $('name').value=data.reviewer;$('date').value=data.date;
  inputs.forEach((q,i)=>{
    const [,line,flag,state,why]=data.rows[i];
    q.line.value=line;q.flag.value=flag;q.why.value=why;
    if(q.state)q.state.value=state;
  });summary();
}
$('draft').onclick=()=>{download(sheet.id+'-listen-draft.json',JSON.stringify(collect(),null,2),'application/json');dirty=false;};
$('load').onchange=async e=>{
  try{const f=e.target.files[0];if(!f)return;if(f.size>1048576)throw Error('文件过大');if(dirty&&!confirm('用工作副本替换当前记录？'))return;restore(JSON.parse(await f.text()));dirty=false;hint('已恢复本题记录。');}
  catch(err){error(err.message);}finally{e.target.value='';}
};
$('finish').onclick=()=>{
  try{const s=exportCSV();download(sheet.id+'-listening-'+$('name').value.trim()+'.csv',s,'text/csv;charset=utf-8');dirty=false;hint('已导出。请交组织者单独封存，勿在分轨核对后覆盖原表。');}
  catch(e){error(e.message);}
};
window.onbeforeunload=e=>{if(dirty){e.preventDefault();e.returnValue='';}};
$('brief').textContent=sheet.brief;
summary();
