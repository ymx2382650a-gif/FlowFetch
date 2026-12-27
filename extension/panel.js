'use strict';
const $=id=>document.getElementById(id), params=new URLSearchParams(location.search);
const isSide=params.has('side'),isFloating=params.has('tab');
document.body.classList.toggle('popup',!isSide&&!isFloating);
const names={image:'图片',video:'视频',audio:'音频',stream:'分段流',subtitle:'字幕',page:'作品'};
let id=isFloating?Number(params.get('tab')):null;
let rows=[],active=[],chosen=new Set(),kind='',win=null,gen=0;
let timer,updateTimer;
const msg=async(action,data={})=>chrome.runtime.sendMessage({action,id,...data});
async function ping(explain=false){
  const b=$('host');
  b.dataset.state='checking';b.querySelector('span').textContent='检测中';
  const response=await msg('ping').catch(()=>null);
  b.dataset.state=response?.ok?'ready':'off';
  b.querySelector('span').textContent=response?.ok?'已连接':'未连接';
  b.title=response?.ok?'桌面通信已就绪 · '+response.version+' · 点击复查':'点击重试连接';
  if(explain)notice(response?.ok?'已连接本机拾流 '+response.version:'请在拾流的「浏览器插件」页连接桌面端，再点此处复查。',!response?.ok);
}
$('host').onclick=()=>ping(true);
ping();
function notice(text,err=false){
  clearTimeout(timer);$('message').hidden=false;
  $('message').classList.toggle('error',err);
  $('message').textContent=text;
  timer=setTimeout(()=>$('message').hidden=true,err?8200:3600);
}
const size=n=>!n?'未知大小':n>=1048576?(n/1048576).toFixed(1)+' MB':Math.ceil(n/1024)+' KB';
function format(i){return [i.fmt||names[i.kind],i.width?i.width+' × '+i.height:'',size(i.size)].filter(Boolean).join('  ·  ')}
function preview(i){
  disposePreview();
  prepareBrowserSave(i);
  const v=$('viewer');
  if(['audio','image','video'].includes(i.kind)){
    const media=document.createElement(i.kind==='image'?'img':i.kind);
    media.referrerPolicy='no-referrer';
    if(i.kind!=='image'){media.controls=true;media.preload='metadata'}
    media.addEventListener('error',()=>{v.textContent='当前浏览器无法直接预览，可发送到桌面端检查。'});
    media.src=i.url;v.append(media);
  }else if(i.kind==='page'){
    const a=document.createElement('a');a.href=i.url;a.textContent='在浏览器中打开此作品';a.target='_blank';a.rel='noreferrer noopener';v.append(a);
  }else startStream(i,v);
  $('info').textContent=i.name+'  ·  '+format(i);$('modal').showModal();
}
function counts(){
  const n=active.filter(i=>chosen.has(i.url)).length;
  $('all').checked=active.length>0&&n===active.length;
  $('all').indeterminate=n>0&&n<active.length;
  $('count').textContent=active.length+' 项';
  $('send').disabled=!chosen.size;
  $('send').textContent='发送到拾流'+(chosen.size?' ('+chosen.size+')':'');
}
function render(){
  const term=$('q').value.trim().toLowerCase(),min=Number($('size').value);
  active=rows.filter(i=>(!kind||kind===i.kind)&&i.size>=min&&[i.name,i.url,i.fmt].join(' ').toLowerCase().includes(term));
  const method=$('sort').value;
  if(method==='new')active.reverse();
  else if(method==='type')active.sort((a,b)=>a.fmt.localeCompare(b.fmt));
  else active.sort((a,b)=>(method==='small'?1:-1)*(a.size-b.size));
  const frag=document.createDocumentFragment();
  for(const item of active){
    const el=$('card').content.firstElementChild.cloneNode(true);
    const box=el.querySelector('input');box.checked=chosen.has(item.url);
    box.onchange=()=>{
      if(box.checked&&chosen.size>=30){box.checked=false;notice('每次最多发送 30 项。',true);return}
      if(box.checked)chosen.add(item.url);else chosen.delete(item.url);counts();
    };
    const thumb=el.querySelector('.preview');
    thumb.querySelector('span').textContent=item.fmt||names[item.kind];
    const src=item.kind==='image'?item.url:item.poster;
    if(src){
      const im=document.createElement('img');im.loading='lazy';im.referrerPolicy='no-referrer';im.alt='';
      im.onload=()=>{const label=thumb.querySelector('span');if(label)label.hidden=true};
      im.onerror=()=>im.remove();im.src=src;thumb.append(im);
    }
    thumb.onclick=()=>preview(item);
    el.querySelector('b').textContent=item.name;
    el.querySelector('b').title=item.url;
    el.querySelector('small').textContent=format(item);
    el.querySelector('.copy').onclick=async()=>{try{await navigator.clipboard.writeText(item.url);notice('链接已复制')}catch{notice('复制失败，请确保窗口处于前台',true)}};
    el.querySelector('.go').onclick=()=>send([item.url]);
    frag.append(el);
  }
  if(!active.length){
    const empty=document.createElement('div');empty.className='empty';
    const b=document.createElement('strong');b.textContent=rows.length?'没有符合条件的资源':'还没有识别到媒体';
    empty.append(b,rows.length?'试试清除搜索词或更换筛选条件。':'播放页面中的视频后点右上角刷新，或直接用下方按钮提取当前网页。');
    frag.append(empty);
  }
  $('rows').replaceChildren(frag);counts();
}
async function send(urls,page=false){
  try{
    if(!page && (urls.length===0||urls.length>30))throw Error('请选中 1 至 30 个资源');
    const r=await msg('send',{urls,page});
    if(!r?.ok)throw Error(r?.error||'无法发送');
    notice('已将 '+r.count+' 项交给拾流，请到桌面端选择保存方式。');
    for(const url of urls)chosen.delete(url);
    render();
  }catch(e){notice(e.message,true)}
}
async function refresh(){
  const request=++gen;
  try{
    if(!isFloating){
      const tabs=await chrome.tabs.query({active:true,currentWindow:true});
      if(!tabs[0])throw Error('请切换到原网页');
      if(id!==tabs[0].id)chosen.clear();
      id=tabs[0].id;win=tabs[0].windowId;
    }else win=(await chrome.tabs.get(id)).windowId;
    const data=await msg('scan');
    if(request!==gen)return;
    if(data.error)throw Error(data.error);
    rows=data.items;
    chosen=new Set([...chosen].filter(url=>rows.some(i=>i.url===url)));
    $('site').textContent=new URL(data.url).hostname.replace(/^www\./,'');
    if(data.title)$('site').title=data.title;
    $('page').disabled=false;
  }catch(e){rows=[];chosen.clear();$('page').disabled=true;notice(e.message,true)}
  render();
}
$('fresh').onclick=refresh;
$('side').hidden=isSide||!chrome.sidePanel;
$('float').hidden=isFloating;
$('side').onclick=()=>chrome.sidePanel.open({windowId:win}).then(()=>window.close()).catch(e=>notice(e.message,true));
$('float').onclick=()=>chrome.windows.create({url:chrome.runtime.getURL('panel.html?tab='+id),type:'popup',width:458,height:635,focused:true});
$('q').oninput=render;$('size').onchange=render;$('sort').onchange=render;
$('all').onchange=()=>{
  for(const item of active){
    if(!$('all').checked)chosen.delete(item.url);
    else if(chosen.size<30)chosen.add(item.url);
  }
  if($('all').checked&&active.length>30)notice('已选前 30 项，剩余可分批发送。');
  render();
};
$('send').onclick=()=>send([...chosen]);$('page').onclick=()=>send([],true);
$('clear').onclick=async()=>{await msg('clear');rows=[];chosen.clear();render()};
$('close').onclick=()=>$('modal').close();
$('modal').onclose=disposePreview;
for(const b of document.querySelectorAll('[data-kind]'))b.onclick=()=>{
  document.querySelector('nav .active').classList.remove('active');b.classList.add('active');kind=b.dataset.kind;render();
};
if(isSide)chrome.tabs.onActivated.addListener(()=>refresh());
chrome.storage.onChanged.addListener((changes,area)=>{
  const key='media:'+id;
  if(area!=='session'||!changes[key])return;
  const next=changes[key].newValue||[];
  clearTimeout(updateTimer);updateTimer=setTimeout(()=>{
    if(key!=='media:'+id)return;
    rows=next;
    chosen=new Set([...chosen].filter(url=>rows.some(i=>i.url===url)));
    render();
  },150);
});
if(params.has('disconnected'))notice('未连接桌面端。请在拾流的「浏览器插件」页注册连接。',true);
refresh();
