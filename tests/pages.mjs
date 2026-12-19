/** Offline form and review-page behavior; no browser or listening simulation. */
import {readFileSync as read,writeFileSync,mkdtempSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import vm from 'node:vm';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import path from 'node:path';

const file=f=>read(f,'utf8');
class Element{
  constructor(tag){this.tag=tag;this.style={};this.children=[];this.classList={toggle(){}};this.value='';this.paused=true;this.currentTime=0;}
  append(...args){this.children.push(...args);}
  replaceChildren(...args){this.children=args;}
  pause(){this.paused=true;}
  play(){this.paused=false;return Promise.resolve();}
  removeAttribute(){}
  setAttribute(){}
}
function html(name){
  const page=file(name),nodes={};
  for(const [,id] of page.matchAll(/ id="([a-zA-Z]+)"/g))nodes[id]=new Element(id);
  const document={createElement:tag=>new Element(tag),getElementById:id=>nodes[id]};
  const context=vm.createContext({window:{},document,console,Blob});
  function run(s){return vm.runInContext(s,context,{timeout:3000});}
  run(page.split('<script>')[1].split('</script>')[0]);
  return {nodes,run,context};
}
function example(base,tid){
  const {run,context}=html(path.join(base,'input/填写助手.html'));
  const report=file(path.join(base,'private/reference/report.md'));
  assert.equal(run('verify(false)'),false,'empty fields must fail');
  const fmt=ar=>ar.map(([t,p])=>t+':'+p).join(' ');
  const fence=String.fromCharCode(96).repeat(3);
  const answers=JSON.parse(report.split(fence+'json')[1].split(fence)[0]),fields={};
  for(const [k,v]of Object.entries(answers)){
    if(k==='duets'){
      for(const [letter,lines] of Object.entries(v)){
        for(const [nm,events]of Object.entries(lines))fields[letter+nm]=fmt(events);
      }
    }else if(k==='take'){
      for(const [card,sides]of Object.entries(v)){
        for(const [side,obj]of Object.entries(sides)){
          for(const [name,state] of Object.entries(obj.states)){
            fields[card+side+name]=fmt(obj.notes.filter(n=>n[0]===name).map(n=>n.slice(1)));
            fields[card+side+name+'State']=state;
          }
        }
      }
    }else fields[k]=Array.isArray(v)?v.map(x=>String(x)).join(' '):String(v);
  }
  for(const k of 'ABCD'){
    const body=report.split('## '+k+'\n')[1].split('## ')[0].trim();
    fields[k+'Text']=body.split('对照：')[0].trim();fields[k+'Ref']=body.split('对照：')[1].trim();
  }
  context.fields=fields;
  run('for(const [k,v]of Object.entries(fields))ctl.get(k).value=v');
  assert.equal(run('verify(false)'),true,tid+': '+JSON.stringify(run('serialize().issues')));
  const exported=run('serialize().report');
  assert.deepEqual(JSON.parse(exported.split(fence+'json')[1].split(fence)[0]),answers);
  assert.equal(exported.split('## 定量结果')[0],report.split('## 定量结果')[0]);
  if(tid[0]==='U'){
    run('ctl.get("Ax").value="not a note"');
    assert.equal(run('verify(false)'),false);
  }
  if(tid==='U02'){
    run('ctl.get("Ax").value=fields.Ax;ctl.get("C1xBass").value=fields.C1xBass.replace("10.909091:","10.909:")');
    assert.equal(run('verify(false)'),true);
  }
  run('snd.duration=1.1;listen("mix.wav","mix.wav",[0.3,1],0.3,0.25)');
  assert.equal(run('stopAt'),1.1);
  assert.equal(run('startAt'),0);
}
function first(base){
  const fn=path.join(base,'private/混音首听.html');
  assert.doesNotMatch(file(fn),/rubric\.json|_dry\.wav|stage_events|take_events|fixed\.mid|draft\.mid|音源来源|https?:\/\/|\.innerHTML/);
  const {run,context}=html(fn);
  assert.throws(()=>run('exportCSV()'));
  const tmp=mkdtempSync(path.join(tmpdir(),'apau-listen-'));
  try{
    const fields=run('sheet.rows.length');
    run('$("date").value="2026-12-16";$("name").value="TEST-1";');
    run('for (const q of inputs){ q.line.value=(q.window[0]+.014)+":61"; q.why.value="TEST: 排除重拍, 同位";q.flag.value="明确"; if(q.state)q.state.value=q.window[0]+.014>=q.probe[0]?"new":"rest"; }');
    const saved=run('collect()');
    run('inputs[0].line.value="99999:50"');assert.throws(()=>run('exportCSV()'));
    context.saved=saved;
    run('restore(saved);summary()');
    assert.equal(run('collect().rows[0][1]'),saved.rows[0][1]);
    assert.throws(()=>run('restore({...saved,form:"wrong"})'));
    const files=['a','b'].map(e=>path.join(tmp,e+'.csv'));
    writeFileSync(files[0],run('exportCSV()'),'utf8');
    run('$("name").value="TEST-2";inputs[0].flag.value="存疑";inputs[0].line.value="";');
    writeFileSync(files[1],run('exportCSV()'),'utf8');
    const cmd=['-B','audit/compare_reviews.py',...files,'--template',path.join(base,'private/独立核听.csv')];
    const rows=execFileSync(process.env.PYTHON||'python',cmd,{encoding:'utf8',env:{...process.env,PYTHONUTF8:'1'}}).trim().split(/\r?\n/);
    assert.equal(rows.length,fields+1);assert.match(rows[0],/暂缓/);
    for(const r of rows.slice(1,-1))assert.match(r,/待查证据/);
  }finally{rmSync(tmp,{recursive:true,force:true});}
}
function review(filename,root,ids){
  const {run,context}=html(filename);
  for(const [i,tid] of ids.entries()){
    run('which='+i+';second=false;submission=null;segment=0;refresh()');
    assert.equal(run('$("results").hidden'),true);
    for(let j=0;j<4;j++)run('segment='+j+';renderSection()');
    const base=path.join(root,tid);
    const result=execFileSync(process.env.PYTHON||'python',[path.join(base,'private/score.py'),path.join(base,'private/reference')],
                      {encoding:'utf8',env:{...process.env,PYTHONUTF8:'1'}});
    context.sample=JSON.parse(result);
    assert.equal(context.sample.status,'PENDING_REVIEW');
    run('second=true;acceptResult(sample)');
    for(let j=0;j<4;j++)run('segment='+j+';for (const v of (ctx().events?["ref","draft","submitted"]:["ref","submitted"])){product=v;renderSection()}');
    assert.equal(run('tickets.size'),8);
    assert.throws(()=>run('voteForm()'));
    assert.equal(run('voteForm(true).kind'),'APAU-6.3-draft');
    const tmp=mkdtempSync(path.join(tmpdir(),'apau-votes-'));
    try{
      const files=['A','B'].map(n=>path.join(tmp,n+'.json'));
      function write(i){
        context.identity='TEST-'+i;
        run('$("reviewName").value=identity; for (const p of tickets.values()){p.pick.value="TRUE";p.why.value="TEST ONLY / arithmetic";}');
        writeFileSync(files[i],run('JSON.stringify(voteForm())'),'utf8');
      }
      write(0);write(1);
      const once=()=>JSON.parse(execFileSync(process.env.PYTHON||'python',['-I',path.join(base,'private/score.py'),path.join(base,'private/reference'),'--pair',...files],
                     {encoding:'utf8',env:{...process.env,PYTHONUTF8:'1'}}));
      assert.equal(once().total,100);
      run('tickets.get("Ahearing").pick.value="UNKNOWN";');
      writeFileSync(files[1],run('JSON.stringify(voteForm())'),'utf8');
      assert.equal(once().status,'ADJUDICATION');
    }finally{rmSync(tmp,{recursive:true,force:true});}
    if(tid==='E04'){
      for(const section of ['B','C']){
        const z=context.sample.rows[section].context.events.filter(e=>e.tick===7600||e.tick===7680);
        assert.deepEqual(z.map(e=>[e.tick,e.owner,e.context]),[[7600,'B',section==='C'],[7680,'C',section==='B']]);
      }
    }
    context.sample.binding.key='mismatch';
    assert.throws(()=>run('acceptResult(sample)'));
    console.log(tid,'PASS: round-tripped report; review stages + binding');
  }
}
const ids=['U01','U02','U03','U04','U05','E01','E02','E03','E04','E05'];
if(process.argv[2]){
  example(path.join(process.argv[2],'E03'),'E03');first(path.join(process.argv[2],'E03'));
  review(path.join(process.argv[2],'听审工作台.html'),process.argv[2],['E03']);
}else{
  for(const tid of ids){example('tasks/'+tid,tid);first('tasks/'+tid);}
  review('听审工作台.html','tasks',ids);
  for(const tid of ids)review(path.join('tasks',tid,'private/听审工作台.html'),'tasks',[tid]);
}
