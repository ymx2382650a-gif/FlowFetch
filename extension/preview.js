'use strict';
// Both players are bundled locally. No third-party script URLs are loaded.
const localPlayers=new Map();
function getPlayer(name){
  if(!localPlayers.has(name)){
    const ready=new Promise((resolve,reject)=>{
      const script=document.createElement('script');
      script.src=chrome.runtime.getURL('players/'+name);
      script.onload=resolve;
      script.onerror=()=>reject(Error('无法加载本地预览组件'));
      document.head.append(script);
    });
    localPlayers.set(name,ready);
  }
  return localPlayers.get(name);
}
let playerCleanup=()=>{};
function disposePreview(){
  const fn=playerCleanup;playerCleanup=()=>{};
  try{fn()}catch{}
  document.querySelectorAll('#viewer video, #viewer audio').forEach(v=>{
    v.pause();v.removeAttribute('src');v.load();
  });
  document.getElementById('viewer').replaceChildren();
}
async function readShortText(url,signal){
  const r=await fetch(url,{credentials:'omit',referrerPolicy:'no-referrer',signal});
  if(!r.ok||!r.body)throw Error('来源没有返回可预览的内容');
  const reader=r.body.getReader(),decoder=new TextDecoder();
  let text='',size=0;
  try{
    while(true){
      const {value,done}=await reader.read();
      if(done)break;
      size+=value.length;
      if(size>2500000)throw Error('文件较大，建议交给桌面端处理');
      text+=decoder.decode(value,{stream:true});
    }
  }finally{await reader.cancel().catch(()=>{});}
  return text+decoder.decode();
}
async function startStream(row,container){
  const c=new AbortController();let player,disposed=false;
  const timer=setTimeout(()=>c.abort(),16000);
  function cleanup(){
    disposed=true;clearTimeout(timer);c.abort();
    if(row.fmt==='MPD')player?.reset();
    else player?.destroy();
  }
  playerCleanup=cleanup;
  function fail(msg){
    if(disposed)return;
    cleanup();container.textContent=msg||'浏览器无法播放此资源，请在桌面端检查。';
  }
  container.textContent='正在读取清单…';
  try{
    const body=await readShortText(row.url,c.signal);clearTimeout(timer);
    if(disposed)return;
    if(/<(\w+:)?ContentProtection\b|:pssh\b|:default_KID\b|#EXT-X-(?:SESSION-)?KEY:(?![^\r\n]*METHOD=NONE)/i.test(body)){
      fail('此资源含访问保护，无法预览。');return;
    }
    if(/(?:^|URI=["']?)(?:data|file|crypto|pipe|javascript):/im.test(body)){
      fail('该清单使用不支持的协议。');return;
    }
    if(row.kind==='subtitle'&&!body.trim().startsWith('#EXTM3U')){
      const pre=document.createElement('pre');pre.textContent=body.trim().slice(0,40000);
      if(/^\s*<(!DOCTYPE|html)/i.test(body))throw Error();
      container.replaceChildren(pre);return;
    }
    const v=document.createElement('video');
    v.controls=true;v.playsInline=true;v.preload='metadata';v.muted=true;
    v.addEventListener('error',()=>fail());
    if(row.fmt==='MPD'){
      if(!/<(\w+:)?MPD\b/i.test(body))throw Error();
      await getPlayer('dash.mediaplayer.min.js');
      if(disposed)return;
      container.replaceChildren(v);
      player=dashjs.MediaPlayer().create();
      player.updateSettings({debug:{logLevel:1},streaming:{scheduling:{scheduleWhilePaused:true},buffer:{bufferTimeDefault:8,bufferTimeAtTopQuality:10,bufferTimeAtTopQualityLongForm:10}}});
      player.on(dashjs.MediaPlayer.events.ERROR,()=>fail());
      player.initialize(v,row.url,false);
    }else{
      if(!body.trim().startsWith('#EXTM3U'))throw Error();
      await getPlayer('hls.light.min.js');
      if(disposed)return;
      container.replaceChildren(v);
      if(Hls.isSupported()){
        player=new Hls({enableWorker:false,emeEnabled:false,maxBufferLength:12,backBufferLength:4,lowLatencyMode:false});
        player.on(Hls.Events.ERROR,(_,e)=>{if(e.fatal)fail()});
        player.on(Hls.Events.FRAG_LOADING,(_,data)=>{if(data?.frag?.encrypted)fail('此分段受保护，无法预览。')});
        player.loadSource(row.url);player.attachMedia(v);
      }else if(v.canPlayType('application/vnd.apple.mpegurl'))v.src=row.url;
      else fail();
    }
  }catch{fail()}
}
window.addEventListener('pagehide',disposePreview);
