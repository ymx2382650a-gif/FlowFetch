"""Pluggable public source resolvers that normalize their result for the UI."""
from __future__ import annotations
import functools, re, logging, os, itertools, threading
from pathlib import Path
from urllib.parse import urlsplit,urljoin,unquote
from .core import Job, Cancelled, Settings, exe, category, ext, safe_name, scrub, BIN, clamp
from .discovery import (Resource,DiscoveryError,Protected,checked,inspect_http,
    make_resource,suffix_of,http_error,req_headers,check_manifest)

class QuietLog:
    def __init__(self):self.last='';self.preview_only=False
    def debug(self,msg): pass
    def info(self,msg):pass
    def warning(self,msg):
        self.last=scrub(msg)
        # yt-dlp can report the *episode* duration even for a restricted preview.
        if 'only preview format is available' in str(msg).casefold():self.preview_only=True
    def error(self,msg):self.last=scrub(msg)

def ydl_opts(cfg,job,playlist=False,limit=100,start=1):
    options={
        'quiet':True,'no_warnings':True,'noprogress':True,'logger':QuietLog(),
        'socket_timeout':13,'retries':2,'fragment_retries':2,'extractor_retries':1,
        'cachedir':False,'noplaylist':not playlist,'playliststart':max(1,start),
        'extract_flat':'in_playlist','playlistend':start+limit-1 if limit else None,
        'ignoreerrors':False,'lazy_playlist':True,'skip_download':True,
        'concurrent_fragment_downloads':3,'overwrites':False,'windowsfilenames':True,
        'ffmpeg_location':str(Path(exe('ffmpeg')).parent),'allow_unplayable_formats':False,
        'compat_opts':set(),'enable_file_urls':False,'remote_components':set()
    }
    try:options['js_runtimes']={'node':{'path':exe('node')}}
    except RuntimeError:pass
    def check(info,*,incomplete=False):
        job.check()
        return None
    options['match_filter']=check
    if cfg.speed_limit: options['ratelimit']=cfg.speed_limit*1024
    proxy=cfg.proxy_value()
    if proxy is not None:options['proxy']=proxy
    return options

def _clip_url(s,default=''):
    try:return checked(s)
    except Exception:return default
def _thumbnail(info):
    value=_clip_url(info.get('thumbnail'))
    if value:return value
    return next((_clip_url(x['url']) for x in reversed(info.get('thumbnails') or []) if x.get('url')),'')

def as_resource(info,url,group='',number=0):
    src=_clip_url(info.get('webpage_url')) or _clip_url(info.get('original_url')) or url
    flat=info.get('_type') in ('url','url_transparent')
    if flat: src=_clip_url(info.get('url'),src)
    if not src:raise DiscoveryError('列表条目没有网址')
    if info.get('has_drm') is True:raise Protected('该内容受到保护，无法保存')
    title=safe_name(info.get('title') or info.get('id') or urlsplit(src).hostname,220)
    item=Resource(src,title,'listing' if flat else 'yt',thumbnail=_thumbnail(info),
                  duration=info.get('duration') or 0,size=info.get('filesize') or 0,
                  live=bool(info.get('is_live')) or info.get('live_status')=='is_live',
                  group=group,number=number,desc=str(info.get('description') or '')[:4000])
    if info.get('ext'):item.suffix=info['ext'].lower()
    if flat:return item
    available=[v for v in info.get('formats',[]) if v.get('has_drm') not in (True,'yes') and v.get('url') and v.get('ext') not in ('mhtml','storyboard') and not (v.get('vcodec')=='none' and v.get('acodec')=='none')]
    if not available and info.get('url'):available=[info]
    if not available:raise DiscoveryError('未发现可使用的音视频格式')
    vs=[];au=[]
    for v in available:
        kind='audio' if v.get('vcodec')=='none' or category(v.get('ext') or '')=='audio' else 'video'
        if v.get('acodec')!='none':
            lang=v.get('language')
            if lang and lang not in item.languages:item.languages.append(lang)
        entry=dict(id=str(v.get('format_id','')),height=v.get('height') or 0,
                   ext=v.get('ext') or '',kind=kind,lang=v.get('language') or '',
                   size=v.get('filesize') or v.get('filesize_approx') or 0,
                   bitrate=int(v.get('abr') or v.get('tbr') or 0),has_audio=v.get('acodec')!='none')
        (au if kind=='audio' else vs).append(entry)
    item.variants=vs+au
    item.has_sound=bool(au or any(v['has_audio'] for v in vs))
    if not vs and au:item.kind='audio';item.suffix=au[-1]['ext'] or 'm4a'
    for lang,resources in (info.get('subtitles') or {}).items():
        if lang!='live_chat' and resources:
            item.captions[lang]=[{'url':v.get('url',''),'ext':v.get('ext','vtt'),'name':v.get('name','')} for v in resources if v.get('url')]
    for lang,resources in (info.get('automatic_captions') or {}).items():
        if lang not in item.captions and lang!='live_chat' and resources:
            item.captions[lang]=[{'url':v.get('url',''),'ext':v.get('ext','vtt'),'auto':True} for v in resources if v.get('url')]
    return item

def yt_inspect(url,cfg,job,playlist,limit,start):
    from yt_dlp import YoutubeDL
    opts=ydl_opts(cfg,job,playlist,limit,start)
    job.report(-1,'提取视频、音轨和字幕',True)
    result=[]
    with YoutubeDL(opts) as y:
        data=y.extract_info(url,download=False)
        job.check()
        if not data:raise DiscoveryError('此网址没有返回媒体信息')
        if data.get('entries') is None:
            item=as_resource(data,url)
            item.preview_only=opts['logger'].preview_only
            return [item]
        name=safe_name(data.get('title') or data.get('playlist_title') or urlsplit(url).hostname)
        for i,part in enumerate(data['entries'],start):
            job.check()
            if not part:continue
            if part.get('entries') is not None:continue
            try:
                obj=as_resource(part,url,name,part.get('playlist_index') or i)
                if obj.engine=='listing' and not (part.get('title') or part.get('id')):
                    obj.title=safe_name(f'{name} · {obj.number:03}')
            except DiscoveryError:continue
            if obj.url==url and obj.engine=='listing' and part.get('url') and not _clip_url(part.get('url')):continue
            result.append(obj)
            job.report(-1,f'读取列表  ·  已发现 {len(result)} 条')
            if limit and len(result)>=limit:break
    return result

_INIT=threading.Lock()
@functools.lru_cache(1)
def yt_list():
    from yt_dlp.extractor import gen_extractor_classes
    return tuple(gen_extractor_classes())

@functools.lru_cache(256)
def yt_matches(url):
    with _INIT:
        return next((c.IE_NAME for c in yt_list() if c.IE_NAME not in ('generic','UnsupportedURL') and c.suitable(url)),'')

def gallery_inspect(url,cfg,job,limit=100,start=1):
    from gallery_dl import extractor
    from gallery_dl.extractor.message import Message
    job.report(-1,'检查网页图集')
    queue=[(url,0)]
    seen=set()
    rows=[];count=0
    # Walk collection -> post -> files, never accept pseudo URLs or external commands.
    while queue:
        endpoint,depth=queue.pop(0)
        if endpoint in seen:continue
        seen.add(endpoint)
        with _INIT:ex=extractor.find(endpoint)
        if not ex:continue
        if getattr(ex,'category','') in ('directlink','recursive','generic','ytdl','url','data'):continue
        default=ex.config
        proxy=cfg.proxy_value()
        custom={'timeout':13,'retries':1,'write-pages':False,'proxy-env':proxy is None,'proxy':proxy or None}
        ex.config=lambda key,fallback=None:custom[key] if key in custom else default(key,fallback)
        try:
            for key,uri,meta in ex:
                job.check()
                if key==Message.Queue and depth<2:
                    if _clip_url(uri) and len(queue)<(limit or 5000):queue.append((uri,depth+1))
                    if limit and len(queue)>=limit+start:break
                    continue
                if key!=Message.Url or not _clip_url(uri):continue
                count+=1
                if count<start:continue
                suffix=meta.get('extension') or suffix_of(uri)
                if category(suffix) not in ('image','video','audio'):continue
                title=meta.get('title') or meta.get('filename') or meta.get('id') or urlsplit(uri).path.rsplit('/',1)[-1]
                ob=make_resource(uri,str(title),origin=endpoint)
                ob.kind=category(suffix);ob.suffix=suffix
                ob.thumbnail=uri if ob.kind=='image' else _clip_url(meta.get('thumbnail'))
                ob.group=safe_name(meta.get('album') or meta.get('title') or urlsplit(url).hostname)
                ob.number=count
                rows.append(ob)
                job.report(-1,f'发现 {len(rows)} 个资源')
                if limit and len(rows)>=limit:return rows
        finally:
            if ex.session is not None:ex.session.close()
    return rows

def stream_session(url,cfg):
    import streamlink
    session=streamlink.Streamlink()
    session.set_option('http-timeout',13)
    session.set_option('stream-timeout',22)
    proxy=cfg.proxy_value()
    if proxy:
        session.set_option('http-proxy',proxy)
        session.set_option('https-proxy',proxy)
    if proxy is not None:session.http.trust_env=False
    plugin,_,_=session.resolve_url(url)
    if plugin is None:raise DiscoveryError('暂未识别到直播流')
    return session

def stream_inspect(url,cfg,job):
    job.report(-1,'检查直播源')
    session=stream_session(url,cfg)
    streams=session.streams(url)
    if not streams:return []
    variants=[]
    for label in streams:
        if label in ('best','worst'):continue
        m=re.search(r'(\d+)p',label)
        variants.append({'id':label,'height':int(m[1]) if m else 0})
    return [Resource(url,safe_name((urlsplit(url).hostname or '')+' 直播 '+urlsplit(url).path.rsplit('/',1)[-1]),'stream','video','ts',live=True,variants=variants)]

def inspect_url(url,cfg,job=None,*,playlist=False,limit=100,start=1,origin='',hint='',name='',mode='auto'):
    job=job or Job()
    job.check();url=checked(url)
    start=max(1,int(start));limit=max(0,int(limit))
    if origin:origin=checked(origin)
    if playlist and mode in ('auto','yt') and (urlsplit(url).hostname or '') in ('www.bilibili.com','bilibili.com','m.bilibili.com'):
        from .public_pages import bili_parts
        try:
            parts=bili_parts(url,cfg,job)
            if parts:return parts[start-1:start-1+limit if limit else None]
        except (Cancelled,Protected):raise
        except Exception:pass
    if mode=='yt':return yt_inspect(url,cfg,job,playlist,limit,start)
    if mode=='gallery':return gallery_inspect(url,cfg,job,limit,start)
    if mode=='stream':return stream_inspect(url,cfg,job)
    errors=[]
    def attempt(fn,*params):
        job.check()
        try:return fn(*params)
        except (Cancelled,Protected):raise
        except Exception as e:
            errors.append(e)
            return []
    host=(urlsplit(url).hostname or '').lower()
    specific=False
    suffix=suffix_of(url,hint)
    if not suffix and mode!='page':
        specific=bool(yt_matches(url))
        if specific:
            items=attempt(yt_inspect,url,cfg,job,playlist,limit,start)
            if items:return items
            if errors and '保护' in http_error(errors[-1]):raise Protected(http_error(errors[-1]))
        if any(host==v or host.endswith('.'+v) for v in ('imgur.com','pinterest.com','flickr.com','instagram.com','pixiv.net','x.com','weibo.com','reddit.com','xiaohongshu.com')):
            items=attempt(gallery_inspect,url,cfg,job,limit,start)
            if items:return items
    ret=attempt(inspect_http,url,cfg,job,origin,hint,name,playlist)
    resources,final_url=ret if ret else ([],url)
    if not specific and final_url!=url and not suffix_of(final_url) and mode!='page' and yt_matches(final_url):
        items=attempt(yt_inspect,final_url,cfg,job,playlist,limit,start)
        if items:return items
        specific=True
    if resources and (mode=='page' or suffix or any(x.kind in ('video','audio') for x in resources)):
        return resources[start-1:start-1+limit if limit else None]
    if not suffix and mode!='page':
        if not specific:
            items=attempt(gallery_inspect,final_url,cfg,job,limit,start)
            if items:return items
            if not resources or playlist:
                items=attempt(yt_inspect,final_url,cfg,job,playlist,limit,start)
                if items:return items
        if not resources:
            items=attempt(stream_inspect,final_url,cfg,job)
            if items:return items
    if resources:return resources[start-1:start-1+limit if limit else None]
    for error in errors:
        if isinstance(error,DiscoveryError) and '失效' in str(error):raise error
    if errors:raise DiscoveryError(http_error(errors[0]))
    raise DiscoveryError('没有发现可下载的媒体，请尝试浏览器插件或其他解析方式')

def expand(item,cfg,job):
    if item.engine!='listing':return item
    full=yt_inspect(item.url,cfg,job,False,1,1)
    if not full or full[0].engine=='listing':raise DiscoveryError('该条目仍为集合，请在播放列表中单独展开')
    data=full[0];data.group=item.group;data.number=item.number
    return data
