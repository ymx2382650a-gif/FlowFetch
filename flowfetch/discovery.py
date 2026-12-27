"""URL discovery and public media inspection. Browsers hand off individual links only."""
from __future__ import annotations
from dataclasses import dataclass,field,replace
from pathlib import Path
from html.parser import HTMLParser
from html import unescape
import functools, itertools, mimetypes, re, os, json, threading, time, ssl, logging
from urllib.parse import urlsplit,urljoin,unquote,urlunsplit
from urllib.request import getproxies
import requests

from .core import (Job, Settings, Cancelled, BIN, VIDEO, AUDIO, PICTURE, SUBS, LABELS, ext,
                   category, safe_name, scrub, exe, fmt_size, fmt_time, QUALITIES)

class DiscoveryError(Exception): pass
class Protected(DiscoveryError): pass

@dataclass
class Resource:
    url:str
    title:str=''
    engine:str='direct' # direct, yt, listing, manifest, stream
    kind:str='video'
    suffix:str='mp4'
    thumbnail:str=''
    size:int=0
    duration:float=0
    live:bool=False
    group:str=''
    number:int=0
    origin:str=''
    desc:str=''
    variants:list=field(default_factory=list)
    languages:list=field(default_factory=list)
    captions:dict=field(default_factory=dict)
    headers:dict=field(default_factory=dict)
    has_sound:bool=True
    audio_tracks:list=field(default_factory=list)
    preview_only:bool=False
    @property
    def site(self):
        return (urlsplit(self.origin or self.url).hostname or '').removeprefix('www.')
    @property
    def text(self):
        info=[self.site,'直播中' if self.live else LABELS.get(self.kind,self.kind)]
        if self.preview_only:info.insert(0,'仅限试看')
        if self.engine=='listing':info.append('待选画质')
        elif self.suffix:info.append(self.suffix.upper())
        heights=sorted({int(v.get('height') or 0) for v in self.variants if v.get('height')})
        if heights:info.append(f'最高 {heights[-1]}p')
        # Preview sources may advertise the duration of the full episode.
        if self.duration and not self.preview_only:info.append(fmt_time(self.duration))
        if self.size:info.append(fmt_size(self.size))
        if self.captions:info.append(f'{len(self.captions)} 种字幕')
        return '  ·  '.join(v for v in info if v)

def checked(url):
    if not isinstance(url,str) or len(url)>24000 or any(ord(c)<32 for c in url) or '\\' in url:
        raise DiscoveryError('链接格式不正确，请使用 HTTP 或 HTTPS 网页地址')
    try:
        u=urlsplit(url)
        if u.scheme not in ('http','https') or not u.hostname or u.username is not None or u.password is not None or any(c.isspace() for c in u.netloc):raise ValueError()
        _=u.port
        return urlunsplit((u.scheme,u.netloc,u.path or '/',u.query,u.fragment))
    except (ValueError,IndexError):raise DiscoveryError('请使用不含账号或密码的 HTTP 或 HTTPS 链接')

def split_links(text,limit=30):
    # Accept Chinese share snippets and several URLs copied at once.
    links=[]
    for match in re.findall(r'https?://[^\s<>"「」『』【】、，。；！…“”]+',text,flags=re.I):
        url=match.rstrip(";,!?'）]}>")
        if url.endswith(')') and url.count(')')>url.count('('):url=url[:-1]
        url=checked(url)
        if url not in links:links.append(url)
    if not links:raise DiscoveryError('没有发现网址。请粘贴一条完整的分享链接')
    if len(links)>limit:raise DiscoveryError(f'一次最多接受 {limit} 条不同链接，请分批提交')
    return links

def http_error(err):
    if isinstance(err,Protected):return str(err)
    if isinstance(err,DiscoveryError):return str(err)
    msg=str(err)
    code=getattr(getattr(err,'response',None),'status_code',None)
    s=msg.lower()
    if any(x in s for x in ('drm protected','drm-protected','copyright-protected','encrypted media','this video is drm')):return '资源有内容保护，无法保存。请使用来源网站提供的离线功能'
    if 'ip address' in s and 'block' in s or 'not available in your country' in s or 'geo-restricted' in s:return '当前网络或地区无法访问该来源，请在来源网站检查可用性'
    if 'video unavailable' in s or 'video is unavailable' in s or 'video has been removed' in s:return '视频已下架、不可见或链接已失效，请检查原网页'
    if 'no video could be found' in s or 'no video in' in s:return '该页面未提供可读取的视频，请确认分享内容或检查浏览器插件'
    if 'requested format is not available' in s:return '来源未提供所选格式，请重新解析链接或换用其他可用格式'
    if 'blocked by server (412)' in s:return '来源站暂时拒绝访问（412），请稍后重试或使用浏览器插件'
    if code==429 or 'http error 429' in s:return '请求过于频繁，请稍后重试'
    if code in (401,403,412,444,451) or any(x in s for x in ('login','sign in','cookies','please log','forbidden','http error 403','http error 412','permission denied')):
        return '来源站限制访问或需要登录。请在浏览器核实权限后，用插件选择可下载的资源'
    if code in (404,410) or '404: not found' in s:return '链接不存在或已失效，请更新网址'
    if 'ssl' in s or 'certificate' in s or 'tls' in s:return '无法建立安全连接，请检查系统时间和网络代理'
    if isinstance(err,(requests.Timeout,TimeoutError)) or 'timed out' in s:return '访问来源超时，请检查网络和代理设置'
    if any(x in s for x in ('proxyerror','connectionerror','failed to establish','nameresolution','getaddrinfo failed','could not resolve','network is unreachable')):
        return '无法连接来源网站，请检查网络或“设置 → 网络”'
    if 'is not a valid url' in s or 'unsupported url' in s or 'no video formats' in s:return '未发现可下载媒体。请在浏览器播放后，用扩展检查页面资源'
    if code:return f'来源服务器返回 HTTP {code}，请检查链接或稍后再试'
    return scrub(msg or '未发现可下载媒体')[:460]

def suffix_of(url,mime=''):
    mime=mime.split(';')[0].lower().strip()
    m={'application/vnd.apple.mpegurl':'m3u8','application/x-mpegurl':'m3u8','audio/mpegurl':'m3u8','audio/x-mpegurl':'m3u8',
       'application/dash+xml':'mpd','video/mp2t':'ts','video/quicktime':'mov','image/jpeg':'jpg','image/webp':'webp',
       'audio/mpeg':'mp3','audio/mp4':'m4a','application/ogg':'ogg','text/vtt':'vtt','application/x-subrip':'srt',
       'audio/aac':'aac','video/x-matroska':'mkv','audio/opus':'opus','audio/x-wav':'wav','image/heif':'heif','image/avif':'avif'}
    path=unquote(urlsplit(url).path)
    known=ext(path)
    if known in ('m3u8','mpd'):return known
    if mime in m:return m[mime]
    if mime.startswith(('audio/','image/','video/')):
        subtype=mime.split('/')[-1].removeprefix('x-')
        if category(subtype):return subtype
        return (mimetypes.guess_extension(mime) or '').lstrip('.')
    return known if category(known) else ''

def make_resource(url,title='',mime='',origin='',**kwargs):
    url=checked(url)
    suf=suffix_of(url,mime)
    name=unquote(urlsplit(url).path).split('/')[-1]
    if name and ext(name):name=Path(name).stem
    return Resource(url=url,title=safe_name(title or name or urlsplit(url).hostname),
        engine='manifest' if suf in ('mpd','m3u8') else 'direct',kind=category(suf) or 'video',
        suffix=suf or 'mp4',origin=origin,**kwargs)

def get_text(r,limit=3_000_000):
    chunks=bytearray()
    for piece in r.iter_content(65536):
        chunks.extend(piece)
        if len(chunks)>limit:break
    encoding=r.encoding
    if not encoding or encoding.lower()=='iso-8859-1':
        m=re.search(br'charset=["\']?([A-Za-z0-9_-]+)',bytes(chunks[:2500]),re.I)
        encoding=m.group(1).decode('ascii') if m else 'utf-8'
    try:return chunks.decode(encoding,'replace')
    except LookupError:return chunks.decode('utf8','replace')

def req_headers(resource):
    allowed={'referer','user-agent','accept-language','origin'}
    h={k:v for k,v in resource.headers.items() if k.lower() in allowed and isinstance(v,str) and '\n' not in v and '\r' not in v}
    if resource.origin and resource.origin!=resource.url and not any(k.lower()=='referer' for k in h):
        src=urlsplit(checked(resource.origin))
        h['Referer']=f'{src.scheme}://{src.netloc}/'
    return h

def _dash(item,body,label):
    from xml.etree import ElementTree as ET
    if re.search(r'<(?:[\w-]+:)?ContentProtection\b|:pssh\b|:default_KID\b|<!\s*(?:DOCTYPE|ENTITY)\b',body,re.I):
        raise Protected(label)
    try:root=ET.fromstring(body.strip('\ufeff \r\n\t'))
    except (ET.ParseError,ValueError) as err:raise DiscoveryError('DASH 清单无效') from err
    if root.tag.rsplit('}',1)[-1]!='MPD':raise DiscoveryError('DASH 清单无效')
    for e in root.iter():
        if e.tag.rsplit('}',1)[-1]=='BaseURL' and e.text:
            checked(urljoin(item.url,e.text.strip()))
    item.live=root.get('type')=='dynamic'
    item.suffix='mpd';item.engine='manifest';item.duration=0
    length=re.fullmatch(r'PT(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?',root.get('mediaPresentationDuration',''))
    if length and not item.live:
        item.duration=sum(float(n or 0)*f for n,f in zip(length.groups(),(3600,60,1)))
    def base_uri(parent,element):
        local=element.findtext('{*}BaseURL')
        return checked(urljoin(parent,local.strip())) if local else parent
    periods=root.findall('{*}Period')
    item.variants=[];item.languages=[];item.audio_tracks=[]
    # FFmpeg indexes streams by type within the first period. Representations
    # in later periods normally repeat those ids and are not new qualities.
    for period in (periods or [root])[:1]:
        base=base_uri(item.url,root)
        if period is not root:base=base_uri(base,period)
        for group in period.findall('{*}AdaptationSet'):
            group_base=base_uri(base,group)
            for rep in group.findall('{*}Representation') or [group]:
                a={**group.attrib,**rep.attrib}
                mime=a.get('mimeType','').lower()
                kind=a.get('contentType') or mime.partition('/')[0]
                language=a.get('lang') or 'und'
                uri=base_uri(group_base,rep) if rep is not group else group_base
                if kind=='video' or not kind and 'height' in a:
                    item.variants.append({'kind':'video','height':int(a.get('height') or 0),
                        'id':str(len(item.variants)),'bitrate':int(a.get('bandwidth') or 0)//1000})
                elif kind=='audio':
                    item.audio_tracks.append(dict(lang=language,index=len(item.audio_tracks)))
                    if language not in item.languages:item.languages.append(language)
                elif kind in ('text','subtitle','application') and uri!=item.url:
                    suffix=suffix_of(uri,mime)
                    if suffix in ('vtt','srt','ttml','ass','lrc'):
                        item.captions.setdefault(language,[]).append(dict(url=uri,ext=suffix))
    if item.audio_tracks and not item.variants:item.kind='audio'
    if item.variants:item.has_sound=bool(item.audio_tracks)
    return item

def _attrs(line):
    return {key:val.strip('"') for key,val in re.findall(r'([\w-]+)\s*=\s*("[^"]*"|[^,\s]+)',line)}

def parse_manifest(item,body):
    label='该媒体清单包含加密或访问保护，请使用来源网站提供的离线功能'
    if item.suffix=='mpd' or re.search(r'<(?:\w+:)?MPD\b',body,re.I):return _dash(item,body,label)
    if not body.lstrip('\ufeff \n\r\t').startswith('#EXTM3U'):raise DiscoveryError('该链接没有返回有效的 M3U8 媒体清单')
    lines=[s.strip() for s in body.splitlines() if s.strip()]
    for t in lines:
        if t.startswith(('#EXT-X-KEY:', '#EXT-X-SESSION-KEY:')) and _attrs(t).get('METHOD')!='NONE':raise Protected(label)
        if re.search(r'(?i)(?:^|URI=["\']?)(?:file|data|concat|crypto|subfile|pipe):',t):raise Protected('清单含不受支持的协议')
    item.engine='manifest';item.suffix='m3u8'
    item.live='#EXT-X-ENDLIST' not in body and '#EXT-X-STREAM-INF' not in body and '#EXT-X-PLAYLIST-TYPE:VOD' not in body
    item.duration=sum(map(float,re.findall(r'#EXTINF:\s*(\d+(?:\.\d+)?)',body))) if not item.live else 0
    item.variants=[];item.languages=[];item.audio_tracks=[]
    pending=None
    for line in lines:
        if line.startswith('#EXT-X-STREAM-INF:'):pending=_attrs(line)
        elif line.startswith('#EXT-X-MEDIA:'):
            a=_attrs(line)
            lang=a.get('LANGUAGE') or a.get('NAME') or 'und'
            uri=checked(urljoin(item.url,a['URI'])) if a.get('URI') else ''
            if a.get('TYPE')=='AUDIO':
                item.audio_tracks.append(dict(url=uri,lang=lang,group=a.get('GROUP-ID',''),default=a.get('DEFAULT')=='YES',index=len(item.audio_tracks)))
                if lang not in item.languages:item.languages.append(lang)
            if a.get('TYPE')=='SUBTITLES' and uri:
                item.captions.setdefault(lang,[]).append({'url':uri,'ext':'vtt'})
        elif pending is not None and not line.startswith('#'):
            size=re.fullmatch(r'\d+x(\d+)',pending.get('RESOLUTION',''))
            codecs=pending.get('CODECS','').lower().split(',')
            audio=not size and all(c.strip().startswith(('mp4a','ac-3','ec-3','opus','flac','aac')) for c in codecs)
            rate=pending.get('AVERAGE-BANDWIDTH') or pending.get('BANDWIDTH') or ''
            item.variants.append({'height':int(size[1]) if size else 0,'id':str(len(item.variants)),
                'url':checked(urljoin(item.url,line)),'separate':'AUDIO' in pending,'group':pending.get('AUDIO',''),
                'bitrate':int(rate)//1000 if rate.isdigit() else 0,'kind':'audio' if audio else 'video'})
            pending=None
    if item.variants and all(v['kind']=='audio' for v in item.variants):item.kind='audio'
    return item

def check_manifest(item,cfg,child=True):
    with cfg.session() as s, s.get(checked(item.url),stream=True,timeout=(9,16),headers=req_headers(item)) as r:
        r.raise_for_status()
        item.url=checked(r.url)
        body=get_text(r,6_000_000)
    parsed=parse_manifest(item,body)
    if child and parsed.variants and parsed.suffix=='m3u8':
        v=best_height(parsed.variants,cfg.quality)
        if v.get('url') and v['url']!=item.url:
            info=check_manifest(replace(item,url=v['url'],variants=[],captions={},languages=[]),cfg,False)
            parsed.live=info.live;parsed.duration=info.duration
    return parsed

def best_height(variants,quality):
    cap=QUALITIES.get(quality,9999)
    h=lambda v: int(v.get('height') or 0)
    return max([v for v in variants if h(v)<=cap],key=lambda v:(h(v),v.get('bitrate') or 0),default=min(variants,key=h))

class PageMedia(HTMLParser):
    def __init__(self,base):
        super().__init__(convert_charrefs=True)
        self.base=base;self.in_title=False;self.title='';self.poster='';self.desc=''
        self.media=[];self.tracks={};self.seen=set();self.video_depth=0
        self.ld=False;self.buf=[];self.in_audio=False;self.active_start=0;self.current_tracks={};self.embeds=[]
        self.is_commons=(urlsplit(base).hostname=='commons.wikimedia.org' and unquote(urlsplit(base).path).startswith('/wiki/File:'))
        self.original='';self.original_height=0;self.heights={};self.duration_hint=0
    def add(self,uri,kind='',typ='',title='',poster=''):
        if not uri:return
        try:url=checked(urljoin(self.base,unescape(uri.strip())))
        except Exception:return
        if url in self.seen or len(self.media)>=1000:return
        if not kind and url==self.base:return
        if self.is_commons and urlsplit(url).hostname=='commons.wikimedia.org':return
        suffix=suffix_of(url,typ)
        if suffix=='ico' or kind=='image' and re.search(r'/(?:favicon|apple-touch-icon)(?:[.-]|$)',urlsplit(url).path,re.I):return
        from .public_pages import resembles_embed
        if kind=='video' and resembles_embed(url):
            if url not in self.embeds:self.embeds.append(url)
            return
        if not suffix and not kind:return
        if suffix in ('m4s','ts') and kind!='video':return
        self.seen.add(url)
        item=make_resource(url,title or self.title.strip(),typ,self.base,thumbnail=poster)
        if not suffix and kind:item.kind=kind;item.suffix={'image':'jpg','audio':'mp3','video':'mp4','subtitle':'vtt'}[kind]
        self.media.append(item)
    def handle_starttag(self,tag,attrs):
        kv={k:(v or '') for k,v in attrs}
        key=kv.get('property',kv.get('name','')).lower()
        c=kv.get('content','')
        if tag=='title':self.in_title=True
        elif tag=='script' and 'ld+json' in kv.get('type',''):self.ld=True;self.buf=[]
        elif tag=='base' and kv.get('href'):self.base=urljoin(self.base,kv['href'])
        elif tag=='meta':
            if key in ('og:title','twitter:title') and c:self.title=c
            elif key=='og:image:height' and c.isdecimal() and len(c)<7:self.original_height=int(c)
            elif key in ('description','og:description'):self.desc=c[:2000]
            elif key in ('og:image','og:image:url','twitter:image') and c:self.poster=urljoin(self.base,c);self.add(c,'image')
            elif key in ('og:video','og:video:url','og:video:secure_url','twitter:player:stream'):self.add(c,'video')
            elif key in ('og:audio','og:audio:url','og:audio:secure_url'):self.add(c,'audio')
        elif tag in ('video','audio','source','img'):
            src=kv.get('src') or kv.get('data-src') or kv.get('data-original') or kv.get('data-url')
            if tag=='audio': self.in_audio=True
            if tag in ('video','audio'):
                if not self.video_depth:self.active_start=len(self.media);self.current_tracks={}
                self.video_depth+=1
            if tag=='video' and kv.get('poster'):self.poster=urljoin(self.base,kv['poster'])
            if tag=='video' and kv.get('data-durationhint','').isdecimal() and len(kv['data-durationhint'])<8:
                self.duration_hint=int(kv['data-durationhint'])
            if tag=='source' and src and kv.get('data-height','').isdecimal() and len(kv['data-height'])<7:
                self.heights[urljoin(self.base,src)]=int(kv['data-height'])
            if tag=='img' and (kv.get('width','').isdecimal() and int(kv['width'])<72):return
            kind='image' if tag=='img' else 'audio' if self.in_audio else 'video' if tag=='video' or self.video_depth else ''
            self.add(src,kind,kv.get('type',''),kv.get('title') or kv.get('alt'),self.poster)
        elif tag=='a' and kv.get('href'):
            href=kv['href']
            if self.is_commons and 'internal' in kv.get('class','').split() and urlsplit(urljoin(self.base,href)).hostname=='upload.wikimedia.org':
                self.original=urljoin(self.base,href)
            if suffix_of(href):self.add(href,title=kv.get('title'))
        elif tag=='iframe' and kv.get('src'):
            from .public_pages import resembles_embed
            try:
                page=checked(urljoin(self.base,kv['src']))
                if resembles_embed(page) and page not in self.embeds:self.embeds.append(page)
            except DiscoveryError:pass
        elif tag=='track' and kv.get('src'):
            try:
                url=checked(urljoin(self.base,kv['src']))
                code=kv.get('srclang') or kv.get('label') or 'und'
                file={'url':url,'ext':suffix_of(url) or 'vtt'}
                self.tracks.setdefault(code,[]).append(file)
                if self.video_depth:self.current_tracks.setdefault(code,[]).append(file)
            except DiscoveryError:pass
    def handle_data(self,data):
        if self.in_title:self.title+=data
        if self.ld:self.buf.append(data)
    def from_ld(self,data,depth=0):
        if depth>12:return
        if isinstance(data,list):
            for it in data[:300]:self.from_ld(it,depth+1)
        if not isinstance(data,dict):return
        ty=data.get('@type','')
        if ty in ('VideoObject','AudioObject','ImageObject'):
            uri=data.get('contentUrl')
            if isinstance(uri,str):self.add(uri,ty[:-6].lower(),title=str(data.get('name') or ''))
        for key in ('@graph','video','audio','mainEntity','itemListElement','item'):
            if key in data:self.from_ld(data[key],depth+1)
    def handle_endtag(self,tag):
        if tag=='title':self.in_title=False
        if tag in ('audio','video'):
            self.video_depth=max(self.video_depth-1,0)
            if not self.video_depth and self.current_tracks:
                for record in self.media[self.active_start:]:
                    if record.kind in ('video','audio'):record.captions=self.current_tracks.copy()
        if tag=='audio':self.in_audio=False
        if tag=='script' and self.ld:
            try:self.from_ld(json.loads(''.join(self.buf)))
            except (TypeError,ValueError,RecursionError):pass
            self.ld=False
    def results(self):
        if self.poster:
            try:self.poster=checked(self.poster)
            except Exception:self.poster=''
        audio=[x for x in self.media if x.kind in ('video','audio')]
        for i,x in enumerate(self.media):
            x.desc=self.desc
            if self.title.strip() and not x.title:x.title=safe_name(self.title)
            if x.kind in ('video','audio'):
                if not x.thumbnail and len(audio)==1:x.thumbnail=self.poster
                if x.thumbnail:
                    try:x.thumbnail=checked(x.thumbnail)
                    except DiscoveryError:x.thumbnail=''
                if len(audio)==1 and not x.captions:x.captions=self.tracks.copy()
            if len(self.media)>1:
                x.number=i+1;x.group=self.title.strip() or urlsplit(self.base).hostname
        if self.is_commons and self.original:
            entry=next((x for x in self.media if x.url==self.original),None)
            if entry:
                entry.number=0;entry.group='';entry.duration=self.duration_hint
                if entry.kind=='video':
                    entry.thumbnail=self.poster;entry.captions=self.tracks.copy()
                    vs=[(r,self.heights[r.url]) for r in self.media if r.url in self.heights and r.kind=='video' and urlsplit(r.url).hostname=='upload.wikimedia.org']
                    vs.append((entry,self.original_height))
                    entry.variants=[dict(id=str(i),height=h,url=v.url,ext=v.suffix,kind='video') for i,(v,h) in enumerate(sorted(vs,key=lambda t:t[1]))]
                return [entry]
        return sorted(self.media,key=lambda x:('video','audio','subtitle','image').index(x.kind))

def inspect_http(url,cfg,job,origin='',hint='',name='',playlist=False):
    job.report(-1,'读取网页和媒体信息')
    with cfg.session() as s:
        ref={'Referer':origin} if origin and urlsplit(url).netloc==urlsplit(origin).netloc else {}
        with s.get(checked(url),timeout=(8,17),stream=True,headers=ref) as r:
            r.raise_for_status()
            url=checked(r.url);mime=r.headers.get('Content-Type','').lower().split(';')[0]
            if mime in ('application/octet-stream','binary/octet-stream','text/plain',''):mime=hint or mime
            suffix=suffix_of(url,mime)
            if mime in ('text/html','application/xhtml+xml') or not suffix and (mime.startswith('text/') or mime==''):
                parser=PageMedia(url);body=get_text(r,5_000_000)
                parser.feed(body);parser.close()
                if re.search(r'(?:页面不见了|页面不存在|内容已删除|页面已失效|页面走丢了|页面未找到|\b404\b|page not found|content not available)',parser.title,re.I):
                    raise DiscoveryError('链接不存在或已失效，请更新网址')
                from .public_pages import parse_posts
                posts=parse_posts(body,url,cfg.quality,playlist)
                if posts:return posts,url
                rows=parser.results()
                if parser.embeds and not any(v.kind in ('video','audio') for v in rows):
                    from .resolve import yt_inspect,yt_matches
                    for embed in parser.embeds[:4]:
                        job.check()
                        if embed==url or not yt_matches(embed):continue
                        try:
                            found=yt_inspect(embed,cfg,job,False,1,1)
                            rows[0:0]=found
                        except (Cancelled,Protected):raise
                        except Exception:continue
                return rows,url
            if not suffix: return [],url
            h=r.headers.get('Content-Disposition','')
            m=re.search(r"(?:filename\*=UTF-8''|filename=\x22?)([^\x22;]+)",h,re.I)
            if m and not name:name=Path(unquote(m.group(1))).stem
            item=make_resource(url,name,mime,origin,size=int(r.headers.get('Content-Length') or 0))
            if item.engine=='manifest':
                item.size=0
                parse_manifest(item,get_text(r,6_000_000))
                if item.variants and item.suffix=='m3u8':
                    v=best_height(item.variants,cfg.quality)
                    info=check_manifest(replace(item,url=v['url'],variants=[],captions={},languages=[]),cfg,False)
                    item.live=info.live;item.duration=info.duration
            return [item],url
