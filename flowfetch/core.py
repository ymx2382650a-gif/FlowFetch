"""Common paths, settings, safe output allocation, job cancellation and progress."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field, asdict, fields
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from typing import Callable
from urllib.parse import urlsplit

from . import EN_NAME, VERSION

FROZEN = bool(getattr(sys,'frozen',False))
ROOT = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parents[1]
ASSETS = ROOT / 'assets'
BIN = ROOT / 'vendor' / 'bin'
MODELS = ROOT / 'models'
DATA = Path(os.environ.get('FLOWFETCH_HOME') or Path(os.getenv('LOCALAPPDATA') or Path.home()/'.local/share') / EN_NAME)
NO_WINDOW = getattr(subprocess,'CREATE_NO_WINDOW',0)
VIDEO = set('mp4 m4v mov mkv mk3d avi webm wmv mpeg mpg ts mts m2ts 3gp 3g2 ogv flv f4v asf vob mxf rmvb rm m3u8 mpd m4s'.split())
AUDIO = set('mp3 m4a m4b aac wav wma flac ogg oga opus caf alac aiff aif ac3 amr mka weba'.split())
RAW = set('raw arw cr2 cr3 dng nef nrw orf rw2 raf pef srw rwl 3fr'.split())
PICTURE = set('jpg jpeg jpe jfif png apng gif webp bmp tif tiff avif heic heif ico ppm pgm pbm tga'.split()) | RAW
SUBS = set('srt ass ssa vtt txt lrc ttml sub sbv'.split())
CATEGORIES = ('video','audio','image','subtitle')
LABELS = dict(zip(CATEGORIES, ('视频','音频','图片','字幕')))
QUALITIES = {'8K':4320,'4K':2160,'2K':1440,'1080p':1080,'720p':720,'480p':480,'360p':360,'240p':240}
LANGUAGES = {'原始语言':'','中文':'zh','英语':'en','日语':'ja','韩语':'ko','法语':'fr','德语':'de','西班牙语':'es','葡萄牙语':'pt','俄语':'ru','意大利语':'it','阿拉伯语':'ar','泰语':'th','印地语':'hi','越南语':'vi','印尼语':'id','荷兰语':'nl','土耳其语':'tr','粤语':'yue'}
PROXY_TYPES = ('system','direct','custom')
APP_URL = 'https://github.com/yt-dlp/yt-dlp'
def exe(name):
    """Resolve bundled tools first. Never take a DLL search path from a URL."""
    p = BIN / (name+'.exe' if os.name=='nt' else name)
    if p.is_file(): return str(p)
    fallback = shutil.which(name)
    if fallback: return fallback
    raise RuntimeError(f'找不到 {name}，请检查安装包中的 vendor/bin 文件夹')
def ext(path) -> str:
    return Path(str(path)).suffix.lower().lstrip('.')

def category(suffix: str) -> str:
    suffix=suffix.lower().lstrip('.')
    for k,v in zip(CATEGORIES,(VIDEO,AUDIO,PICTURE,SUBS)):
        if suffix in v: return k
    return ''

def read_json(path,default=None):
    try:
        return json.loads(Path(path).read_text('utf-8-sig'))
    except (ValueError,OSError,TypeError): return default

def save_json(path, value):
    path=Path(path)
    path.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.NamedTemporaryFile('w',encoding='utf-8',dir=path.parent,delete=False,suffix='.tmp') as tmp:
        json.dump(value,tmp,ensure_ascii=False,indent=2)
    try:
        os.replace(tmp.name,path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)

def clamp(n,lo,hi): return max(lo,min(n,hi))

def default_output():
    home=Path.home()
    return str((home/'Downloads' if (home/'Downloads').exists() else home) / '拾流下载')

@dataclass
class Settings:
    output: str = field(default_factory=default_output)
    previous: list[str] = field(default_factory=list)
    language: str = 'system'
    quality: str = '1080p'
    audio_language: str = ''
    subtitle_language: str = 'zh'
    jobs: int = 4
    max_length: int = 180
    by_list: bool = True
    by_title: bool = False
    numbered: bool = False
    vary_metadata: bool = False
    proxy: str = 'system'
    proxy_url: str = ''
    automatic: list[str] = field(default_factory=list)
    speed_limit: int = 0
    selected_model: str = 'sense'
    notify: bool = True
    @classmethod
    def load(cls):
        obj = read_json(DATA/'settings.json',{})
        base=cls()
        if isinstance(obj,dict):
            for f in fields(cls):
                v=obj.get(f.name)
                if type(v) is type(getattr(base,f.name)): setattr(base,f.name,v)
        base.jobs=clamp(base.jobs,1,32);base.max_length=clamp(base.max_length,16,220)
        base.previous=[s for s in base.previous if isinstance(s,str)][:10]
        base.automatic=[s for s in base.automatic if s in CATEGORIES]
        if base.quality not in QUALITIES: base.quality='1080p'
        if base.proxy not in PROXY_TYPES: base.proxy='system'
        if not base.output: base.output=default_output()
        return base
    def save(self):
        self.previous=list(dict.fromkeys([self.output]+self.previous))[:10]
        save_json(DATA/'settings.json',asdict(self))
    def clone(self): return Settings(**asdict(self))
    def proxy_value(self):
        if self.proxy=='direct': return ''
        if self.proxy=='custom':
            p=urlsplit(self.proxy_url)
            if p.scheme not in ('http','https','socks5','socks5h') or not p.hostname or p.username or p.password:
                raise ValueError('请填写不含用户名或密码的 HTTP、HTTPS 或 SOCKS5 代理地址')
            if p.port is None: raise ValueError('请填写代理端口')
            return self.proxy_url
        return None
    def session(self):
        import requests
        class PublicSession(requests.Session):
            def rebuild_auth(self,prepared_request,response):
                prepared_request.headers.pop('Authorization',None)
            def prepare_request(self,request):
                # Respect system proxy rules without reading .netrc login credentials.
                if request.auth is None:request.auth=lambda r:r
                return super().prepare_request(request)
        s=PublicSession()
        p=self.proxy_value()
        if p is not None:
            s.trust_env=False
            if p: s.proxies={'http':p,'https':p}
        s.headers['User-Agent']='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
        return s

def safe_name(s, limit=160):
    # strip controls, invalid Windows characters and bidi overrides, bound UTF-16 length
    s=re.sub(r'[\x00-\x1f<>:"/\\|?*\u202a-\u202e\u2066-\u2069]', '_',str(s))
    s=re.sub(r'\s+',' ',s).strip(' .')
    if re.match(r'(?i)^(con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³]|conin\$|conout\$)(?:[.]|$)',s): s='_'+s
    return s.encode('utf-16-le','ignore')[:2*max(limit,1)].decode('utf-16-le','ignore').rstrip(' .') or '未命名'

def fmt_size(n):
    if n is None or n<0: return '—'
    n=float(n)
    for unit in ('B','KB','MB','GB','TB'):
        if n<1024 or unit=='TB':return (f'{n:.1f}' if unit!='B' else str(int(n)))+' '+unit
        n/=1024

def fmt_time(sec,ms=False,sep='.'):
    if sec is None or sec<0:return '—'
    whole,msval=divmod(int(round(float(sec)*1000)),1000)
    h,r=divmod(whole,3600);m,s=divmod(r,60)
    return f'{h:02}:{m:02}:{s:02}'+(f'{sep}{msval:03}' if ms else '')

def parse_time(s):
    parts=str(s).strip().replace(',','.').split(':')
    if len(parts)>3 or not all(re.fullmatch(r'\d+(?:\.\d+)?',x) for x in parts):raise ValueError('时间格式应为 时:分:秒.毫秒')
    n=0
    for x in parts: n=n*60+float(x)
    return n

def scrub(s):
    """Do not write temporary media URLs, authorization data or home paths to logs."""
    s=re.sub(r'https?://[^\s\]\)<>]+', lambda m: 'https://'+(urlsplit(m.group()).hostname or '…')+'/…' if '[' not in m.group() else '[URL]',str(s),flags=re.I)
    s=re.sub(r'(?im)(cookie|authorization|token|password|key|sig)\s*[:=]\s*[^\r\n]+',r'\1=[隐藏]',s)
    s=s.replace(str(Path.home()),'~')
    return s[-850:]

def available_dir(path) -> Path:
    p=Path(path).expanduser()
    p.mkdir(parents=True,exist_ok=True)
    if not p.is_dir(): raise ValueError(f'保存位置不是文件夹 {p}')
    return p

_file_lock=threading.RLock()
_reserved=set()
@contextmanager
def output_path(directory, stem, suffix, limit=180):
    """Write in a private subdirectory, then publish without replacing existing files."""
    root=available_dir(directory)
    suffix=suffix.lower().strip('.')
    if not re.fullmatch(r'[a-z0-9]{1,10}',suffix): raise ValueError('文件扩展名无效')
    if str(stem).casefold().endswith('.'+suffix) and len(str(stem))>len(suffix)+1:stem=str(stem)[:-(len(suffix)+1)]
    stem=safe_name(stem,min(max(limit-len(suffix)-1,6),max(16,232-len(str(root))-len(suffix))))
    with _file_lock:
        i=1
        while True:
            path=root/(stem+('' if i==1 else f' ({i})')+'.'+suffix)
            if path not in _reserved and not path.exists():break
            i+=1
        _reserved.add(path)
    try:
        with tempfile.TemporaryDirectory(dir=root,prefix='.ff-') as tmp:
            work=Path(tmp)/('media.'+suffix)
            yield work,path
            if not work.is_file() or work.stat().st_size==0: raise RuntimeError('没有生成有效的输出文件')
            with _file_lock:
                if path.exists(): raise FileExistsError(f'{path.name} 已存在，请重试')
                if os.name=='nt':os.rename(work,path)
                else:os.link(work,path)
    finally:
        with _file_lock:_reserved.discard(path)

class Cancelled(Exception): pass
class Job:
    """Independent cancellable work, safe to run in both CLI and UI worker threads."""
    def __init__(self, progress:Callable|None=None):
        self.callback=progress or (lambda pct,msg:None)
        self.cancelled=threading.Event()
        self.paused=threading.Event()
        self.finishing=threading.Event()
        self._live=threading.Event()
        self._last=0
    @property
    def is_live(self):return self._live.is_set()
    @is_live.setter
    def is_live(self,value):
        if value:self._live.set()
        else:self._live.clear()
    def check(self):
        while self.paused.is_set() and not self.cancelled.is_set() and not self.finishing.is_set():
            self.cancelled.wait(.12)
        if self.cancelled.is_set(): raise Cancelled('任务已取消')
    def report(self, pct, message='',force=False):
        self.check()
        t=time.monotonic()
        if force or t-self._last>.13 or pct>=100:
            self.callback(max(-1,min(100,float(pct))),str(message))
            self._last=t
    def sub(self,start,span):
        j=Job(lambda pct,msg:self.report(start+max(0,pct)*span/100,msg))
        j.cancelled=self.cancelled;j.paused=self.paused;j.finishing=self.finishing;j._live=self._live
        return j
    def cancel(self):self.cancelled.set()
    def finish(self):self.finishing.set()
    def sleep(self,secs):
        self.cancelled.wait(max(0,secs))
        self.check()
