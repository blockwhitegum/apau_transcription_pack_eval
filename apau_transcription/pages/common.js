"use strict";
const $=x=>document.getElementById(x);
function el(name,text,cls,parent){
  const n=document.createElement(name);
  if(text!==undefined&&text!==null)n.textContent=text;
  if(cls)n.className=cls;
  if(parent)parent.append(n);
  return n;
}
function button(parent,label,fn,cls=''){
  const b=el('button',label,cls,parent);b.type='button';b.onclick=fn;return b;
}
const sec=n=>Number(n).toFixed(3), win=w=>w[0]+'–'+w[1]+' s';
const snd=$('sound');
let startAt=0,stopAt=0,runToken=0,speed=1,curUrl='',playingName='',activeRow=null;
function rewind(){
  snd.currentTime=stopAt>0?startAt:0;
}
function stopAudio(){
  runToken++;snd.pause();stopAt=0;
}
function setMedia(url,name){
  stopAudio();curUrl=url;playingName=name;
  snd.src=url;snd.defaultPlaybackRate=speed;snd.playbackRate=speed;
  $('playing').textContent=name;
  $('stamp').textContent='0.000 s';
}
async function listen(url,label,span,pre=0,post=0){
  if(curUrl!==url)setMedia(url,label);
  const at=++runToken;
  snd.pause();startAt=span?Math.max(0,span[0]-pre):0;stopAt=span?span[1]+post:0;
  const updated=()=>{
    if(at!==runToken)return;
    if(stopAt>0&&Number.isFinite(snd.duration)&&snd.duration>0)stopAt=Math.min(stopAt,snd.duration);
    $('playing').textContent=label+(span?'  ·  '+sec(startAt)+'–'+sec(stopAt)+' s':'');
  };
  snd.onloadedmetadata=updated;updated();
  snd.currentTime=startAt;snd.playbackRate=speed;
  try{await snd.play();}catch(e){if(at===runToken)$('playing').textContent='播放未启动，请确认完整解压文件后使用本地音频控件。';}
}
snd.onerror=()=>{$('playing').textContent='无法读取 '+playingName+'，请完整解压并保留目录结构。';};
$('rate').onchange=e=>{speed=Number(e.target.value);snd.playbackRate=speed;};
$('stop').onclick=()=>{snd.pause();rewind();};
function progress(){
  $('stamp').textContent=sec(snd.currentTime)+' s';
  if(!snd.paused&&stopAt>0&&snd.currentTime>=Math.min(stopAt,snd.duration||Infinity)-.003){
    if($('loop').checked)rewind();else{snd.pause();snd.currentTime=Math.min(stopAt,snd.duration||stopAt);}
  }
  if(activeRow)activeRow(snd.currentTime);
}
snd.ontimeupdate=progress;
snd.onended=()=>{if($('loop').checked){rewind();snd.play().catch(()=>{});}};
let animating=false;
function update(){
  if(!snd.paused){progress();requestAnimationFrame(update);}
  else animating=false;
}
snd.onplay=()=>{if(!animating){animating=true;requestAnimationFrame(update);}};
function download(name,data,type){
  const a=document.createElement('a'),u=URL.createObjectURL(new Blob([data],{type}));
  a.href=u;a.download=name;document.body.append(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(u),1500);
}
