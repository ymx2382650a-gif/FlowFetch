'use strict';
// Browser-managed downloads of a single ordinary media URL only.
// No cookie API, no access to the downloads list, no background saving.
const saveTypes={
  video:new Set(['mp4','mov','webm','m4v','ogv','mkv','avi','flv','wmv','mpeg','mpg']),
  audio:new Set(['mp3','m4a','aac','wav','opus','ogg','oga','flac','wma','weba']),
  image:new Set(['png','jpg','jpeg','webp','avif','heic','heif','bmp','gif','tiff']),
  subtitle:new Set(['vtt','srt','ass','lrc'])
};
function browserTarget(item){
  const types=saveTypes[item.kind],ext=String(item.fmt||'').toLowerCase();
  if(!types?.has(ext))return null;
  let url;
  try{url=new URL(item.url)}catch{return null}
  if(!['http:','https:'].includes(url.protocol)||url.username||url.password)return null;
  if(/\.(?:html?|svg|js|exe|msi|sys|dll|com|cmd|bat|scr|ps1|zip|m3u8|mpd|key|m4s|ts)$/i.test(url.pathname))return null;
  let name=String(item.name||'').normalize('NFC').replace(/[\\/:*?"<>|\x00-\x1f\u202a-\u202e\u2066-\u2069]/g,'_');
  name=name.replace(/\s+/g,' ').replace(/^[\s.]+|[\s.]+$/g,'');
  const dot=name.lastIndexOf('.');
  if(dot>0&&types.has(name.slice(dot+1).toLowerCase()))name=name.slice(0,dot);
  // Never use a name supplied by a webpage as a path or an executable suffix.
  name=Array.from(name).slice(0,76).join('').replace(/[. ]+$/g,'');
  if(/^(?:con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³]|conin\$|conout\$)(?:\.|$)/i.test(name))name='_'+name;
  return {url:url.href,filename:(name||'拾流媒体')+'.'+ext,conflictAction:'uniquify',saveAs:true};
}
function prepareBrowserSave(item){
  const target=browserTarget(item),row=document.getElementById('saveRow');
  const button=document.getElementById('saveBrowser'),hint=document.getElementById('saveHint');
  row.hidden=!target;button.disabled=false;button.onclick=null;
  if(!target)return;
  hint.textContent='普通直链可由浏览器单独保存。';
  button.onclick=async()=>{
    button.disabled=true;
    try{
      const ok=await chrome.permissions.request({permissions:['downloads']});
      if(!ok){hint.textContent='没有授予下载权限，可继续使用桌面端。';return}
      const downloadId=await chrome.downloads.download(target);
      hint.textContent=Number.isInteger(downloadId)?'已交给浏览器，请在浏览器下载记录核对。':'请查看浏览器下载记录。';
    } catch(e) {
      hint.textContent='未启动或已取消。可检查浏览器设置，或使用桌面端。';
    } finally{button.disabled=false}
  };
}
