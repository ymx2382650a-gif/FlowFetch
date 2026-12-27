"use strict";
// Only selected URLs are sent through Native Messaging. No cookies, page HTML or request bodies.
const HOST = "app.flowfetch.desktop";
const storage = chrome.storage.session;
const tabkey = id => 'media:'+id;
const queues = new Map();
const LIMIT = 220;
function serial(tab, fn) {
  const next=(queues.get(tab)||Promise.resolve()).catch(()=>{}).then(fn);
  queues.set(tab,next);
  next.finally(()=>{if(queues.get(tab)===next)queues.delete(tab)}).catch(()=>{});
  return next;
}
function cleanURL(value) {
  try {
    const u=new URL(value);
    if (!['http:','https:'].includes(u.protocol)||u.username||u.password||value.length>16384) return "";
    u.hash="";
    return u.href;
  } catch {return ""}
}
function classify(url,mime,hint="") {
  const path=new URL(url).pathname;
  let fmt=path.match(/\.([a-z0-9]{1,8})$/i)?.[1].toLowerCase()||'';
  if (/^(ts|m4s|m4f|cmfv|cmfa|m4a[a-z]|vttfrag|key)$/i.test(fmt)||/mp2t|iso\.segment/.test(mime))return;
  let kind=hint;
  if (/mpegurl/.test(mime)||fmt==='m3u8'){kind='stream';fmt='m3u8'}
  else if (/dash\+xml/.test(mime)||fmt==='mpd'){kind='stream';fmt='mpd'}
  else if (/^video\//.test(mime)||/^(mp4|mpg|mov|webm|wmv|avi|mkv|flv|m4v|ogv)$/.test(fmt))kind='video';
  else if (/^audio\//.test(mime)||/^(mp3|m4a|ogg|wav|flac|aac|opus|wma)$/.test(fmt))kind='audio';
  else if ((/^image\//.test(mime)||/^(jpeg|jpg|png|gif|bmp|webp|avif|heic)$/.test(fmt))&&!/svg|icon/.test(mime)) kind='image';
  else if (/^text\/vtt/.test(mime)||/^(srt|vtt|ass)$/.test(fmt))kind='subtitle';
  if (!kind||mime==='text/html')return;
  if(kind==='page')return {kind:'page',fmt:'作品'};
  if (!fmt || !/^(mp4|mov|webm|avi|mkv|flv|wmv|m4v|m3u8|mpd|mp3|m4a|ogg|wav|flac|aac|opus|wma|jpe?g|png|gif|bmp|webp|avif|heic|srt|vtt|ass)$/.test(fmt))
    fmt=(mime.split('/')[1]||'').replace('mpeg','mp3').slice(0,10);
  return {kind,fmt:fmt.toUpperCase()};
}
function pack(it){
  const url=cleanURL(it.url);
  if(!url)return;
  const mime=(it.mime||'').split(';')[0].toLowerCase();
  const tags=classify(url,mime,it.kind);
  if(!tags)return;
  const file=new URL(url).pathname.split('/').pop();
  let name=it.name || file || new URL(url).hostname;
  try{name=decodeURIComponent(name)}catch{}
  if(tags.kind==='image' && ((it.size && it.size<4096 && !it.width) || (it.width&&it.width<80)))return;
  return {...tags,url,mime,size:Number(it.size)||0,name:name.slice(0,140),poster:cleanURL(it.poster||''),width:it.width||0,height:it.height||0};
}
async function read(id) {return (await storage.get(tabkey(id)))[tabkey(id)]||[]}
async function badge(id,items){
  try{
    const n=items.filter(x=>x.kind!=='image').length;
    await chrome.action.setBadgeBackgroundColor({tabId:id,color:'#1a63da'});
    await chrome.action.setBadgeText({tabId:id,text:n?String(n):''});
  }catch{}
}
function update(id,additions) {
  if(id<0||!additions.length)return Promise.resolve([]);
  return serial(id,async()=>{
    let rows=await read(id);
    for (const it of additions){
      const index=rows.findIndex(r=>r.url===it.url);
      if(index!==-1){
        const r=rows[index];
        for(const [k,v] of Object.entries(it)) if(v)r[k]=v;
      } else rows.push(it);
    }
    if(rows.length>LIMIT){
      const av=rows.filter(x=>x.kind!=='image').slice(-LIMIT);
      const pics=rows.filter(x=>x.kind==='image');
      rows=av.concat(pics.slice(Math.max(0,pics.length-(LIMIT-av.length))));
    }
    await storage.set({[tabkey(id)]:rows});
    await badge(id,rows);
    return rows;
  });
}
function reset(id){
  return serial(id,async()=>{await storage.remove(tabkey(id));await badge(id,[])});
}
chrome.tabs.onRemoved.addListener(id=>reset(id));
chrome.webRequest.onBeforeRequest.addListener(d=>{if(d.tabId>=0)reset(d.tabId)}, {urls:['http://*/*','https://*/*'],types:['main_frame']});
chrome.webRequest.onHeadersReceived.addListener(d=>{
  if(d.tabId<0 || d.statusCode<200 || d.statusCode>=300||d.method!=='GET')return;
  const h={};
  for(const k of d.responseHeaders||[])h[k.name.toLowerCase()]=k.value;
  const size=Number((h['content-range']||'').split('/')[1]||h['content-length'])||0;
  const row=pack({url:d.url,mime:h['content-type'],size});
  if(row)update(d.tabId,[row]).catch(()=>{});
},{urls:['https://*/*','http://*/*'],types:['media','image','xmlhttprequest','other','main_frame','sub_frame']},['responseHeaders']);

function collectVisible(){
  const list=[];
  for (const n of document.querySelectorAll('video,audio,video source,audio source,img,track')){
    if(list.length>=220)break;
    const tag=n.tagName.toLowerCase(), parent=tag==='source'?n.parentElement:n;
    if(tag==='img'&&(n.naturalWidth<80 || n.naturalHeight<60))continue;
    const url=n.currentSrc||n.src||'';
    if (!/^https?:\/\//i.test(url))continue;
    list.push({url,kind:tag==='img'?'image':tag==='track'?'subtitle':parent.tagName.toLowerCase(),
      width:parent.videoWidth||n.naturalWidth||0,height:parent.videoHeight||n.naturalHeight||0,
      mime:n.type||'',poster:parent.poster||'',name:n.alt||n.title||parent.title||(tag!=='img'?document.title:'')});
  }
  const seenLinks=new Set(),posts=[];
  function postLink(link){
    let a;
    try{a=new URL(link)}catch{return}
    if(a.protocol!=='https:'&&a.protocol!=='http:')return;
    const host=a.hostname.toLowerCase(),path=a.pathname;
    const site=domain=>host===domain||host.endsWith('.'+domain);
    const isPost=(site('bilibili.com')&&/^\/video\/(?:bv|av)\w+/i.test(path))||
       (site('youtube.com')&&((path==='/watch'&&a.searchParams.get('v'))||/^\/(?:shorts|live)\/[\w-]+/.test(path)))||
       (site('youtu.be')&&/^\/[\w-]{8,}/.test(path))||
       (site('douyin.com')&&/^\/(?:video|note)\/\d{8,}/.test(path))||
       (site('kuaishou.com')&&/^\/short-video\/[A-Za-z0-9_-]+/.test(path))||
       (site('xiaohongshu.com')&&/^\/(?:explore|discovery\/item|user\/profile\/[^/]+)\/[0-9a-f]{20,}/i.test(path))||
       (site('instagram.com')&&/^\/(?:[^/]+\/)?(?:reel|p|tv)\/[\w-]+/.test(path))||
       (site('tiktok.com')&&/\/(?:photo|video)\/\d+/.test(path))||
       ((site('x.com')||site('twitter.com'))&&/^\/[^/]+\/status\/\d+\/?$/.test(path))||
       (site('weibo.com')&&/^\/\d+\/\w{7,}/.test(path))||
       (site('twitch.tv')&&/^\/videos\/\d+/.test(path))||
       (site('vimeo.com')&&/^\/\d+/.test(path))||
       (site('facebook.com')&&/\/(?:videos|reel)\/\d+/.test(path));
    if(!isPost||a.href===location.href)return;
    a.hash='';
    const key=host+path+(a.searchParams.get('v')||'')+'#'+(a.searchParams.get('p')||'');
    if(seenLinks.has(key))return;
    seenLinks.add(key);return a.href;
  }
  for(const a of document.querySelectorAll('a[href]')){
    if(posts.length>=220)break;
    const url=postLink(a.href);
    if(url){
      const im=a.querySelector('img');
      posts.push({kind:'page',url,name:(a.title||a.getAttribute('aria-label')||im?.alt||a.innerText||'').trim().slice(0,110),poster:im?.currentSrc||''});
      continue;
    }
    if (/\.(mp4|mkv|webm|mov|flv|mp3|m4a|flac|m3u8|mpd|srt|vtt|wav|opus)(?:$|[?#])/i.test(a.href))list.push({url:a.href,name:a.textContent?.trim().slice(0,100)});
  }
  const important=list.filter(item=>item.kind!=='image');
  const photos=list.filter(item=>item.kind==='image');
  const available=Math.max(0,220-important.length-posts.length);
  return important.concat(photos.slice(0,available),posts).slice(0,220);
}
async function scan(id) {
  const tab=await chrome.tabs.get(id);
  if (!cleanURL(tab.url||''))return {items:[],error:'请切换到普通网页后再试'};
  let items=[];
  try {
    const frames=await chrome.scripting.executeScript({target:{tabId:id,allFrames:true},func:collectVisible});
    items=frames.flatMap(f=>(f.result||[]).map(pack).filter(Boolean));
  }catch{}
  if(items.length)await update(id,items);
  if(queues.has(id))await queues.get(id).catch(()=>{});
  return {items:await read(id),title:tab.title,url:tab.url};
}
async function native(data){
  try {return await chrome.runtime.sendNativeMessage(HOST,data)}
  catch(e){return {ok:false,error:'未连接桌面端。请在拾流的「浏览器插件」页注册连接，再重新打开扩展。'}}
}
async function serve(msg) {
  const id=msg.id;
  if (msg.action==='ping')return native({action:'ping'});
  if (!Number.isInteger(id)||id<0)throw Error('请在要识别的网页上打开扩展');
  if(msg.action==='scan')return scan(id);
  if(msg.action==='clear'){await reset(id);return {ok:true}}
  if(msg.action==='send'){
    const tab=await chrome.tabs.get(id);
    const src=cleanURL(tab.url||'');
    if(!src)throw Error('原网页已关闭');
    const list=await read(id);
    let items=msg.page?[{url:src}]:list.filter(x=>msg.urls.includes(x.url));
    if(!items.length || items.length>30)throw Error('请选中 1 至 30 个资源');
    return native({action:'send',items:items.map(x=>({url:x.url,origin:new URL(src).origin+'/',title:x.name||tab.title,mime:x.mime||''}))});
  }
  throw Error('不支持的操作');
}
chrome.runtime.onMessage.addListener((msg,sender,respond)=>{
  if(sender.id!==chrome.runtime.id || !sender.url?.startsWith(chrome.runtime.getURL('panel.html')))return false;
  serve(msg).then(respond).catch(e=>respond({ok:false,error:e.message||'无法获取当前页面'}));return true;
});
chrome.runtime.onInstalled.addListener(()=>{
  chrome.contextMenus.removeAll(()=>{
    chrome.contextMenus.create({id:'flowfetch',title:'用拾流提取此链接',contexts:['page','link','video','audio','image'],documentUrlPatterns:['https://*/*','http://*/*']});
  });
});
chrome.contextMenus.onClicked.addListener(async(info,tab)=>{
  if(info.menuItemId!=='flowfetch')return;
  const url=cleanURL(info.linkUrl||info.srcUrl||info.pageUrl);
  if(!url)return;
  const r=await native({action:'send',items:[{url,origin:new URL(info.pageUrl).origin+'/',title:tab.title}]});
  if(!r?.ok)chrome.windows.create({type:'popup',width:440,height:630,url:chrome.runtime.getURL('panel.html?tab='+tab.id+'&disconnected=1')});
});
