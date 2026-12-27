"""Private Native Messaging handoff. No listener, clipboard monitor or credential capture."""
from __future__ import annotations
from pathlib import Path
import json, sys, os, subprocess, struct, re, time, uuid
from urllib.parse import urlsplit,urlunsplit
from . import HOST, VERSION
from .core import DATA, ROOT, FROZEN, NO_WINDOW, save_json, safe_name

EXT_ID='logeghbmdlhjckiakabaofhlhaebljlb'
ORIGIN='chrome-extension://'+EXT_ID+'/'
INBOX=DATA/'inbox'
BROWSERS=('Google\\Chrome','Microsoft\\Edge')
MAX_BYTES=1024*1024

def safe_url(url):
    if not isinstance(url,str) or not 7<len(url)<=16384 or any(ord(ch)<32 for ch in url) or '\\' in url:
        raise ValueError('链接格式错误')
    u=urlsplit(url)
    if u.scheme not in ('http','https') or not u.hostname or u.username is not None or u.password is not None or ' ' in u.netloc:
        raise ValueError('只接受 HTTP 或 HTTPS 页面和资源地址')
    _=u.port
    return url

def clean_request(data):
    if not isinstance(data,dict) or data.get('action')!='send':raise ValueError('无法识别的任务')
    items=data.get('items')
    if not isinstance(items,list) or not (1<=len(items)<=30):raise ValueError('每次可发送 1 至 30 项')
    seen=set();clean=[]
    for item in items:
        if not isinstance(item,dict):raise ValueError('无效资源')
        url=safe_url(item.get('url'))
        if url in seen:continue
        seen.add(url)
        origin=item.get('origin') or ''
        if origin:
            u=urlsplit(safe_url(origin))
            origin=urlunsplit((u.scheme,u.netloc,'/','',''))
        mime=str(item.get('mime') or '')[:80].split(';')[0].lower()
        if not re.fullmatch('[a-z0-9._+/-]*',mime):mime=''
        title=item.get('title') or ''
        clean.append(dict(url=url,origin=origin,mime=mime,title=safe_name(title,160) if title else ''))
    return clean

def read_packet(stream):
    head=stream.read(4)
    if not head:return None
    if len(head)!=4:raise ValueError('消息不完整')
    size=struct.unpack('<I',head)[0]
    if size<2 or size>MAX_BYTES:raise ValueError('扩展消息过大')
    payload=stream.read(size)
    if len(payload)!=size:raise ValueError('消息不完整')
    return json.loads(payload.decode('utf-8'))

def write_packet(stream,doc):
    data=json.dumps(doc,ensure_ascii=False,separators=(',',':')).encode('utf8')
    stream.write(struct.pack('<I',len(data))+data);stream.flush()

def handle(data,launch=True):
    if not isinstance(data,dict):raise ValueError('消息格式错误')
    if data.get('action')=='ping':return {'ok':True,'version':VERSION}
    items=clean_request(data)
    INBOX.mkdir(parents=True,exist_ok=True)
    if sum(1 for x in INBOX.glob('*.json'))>=100:raise ValueError('未处理任务过多，请先打开桌面端')
    dest=INBOX/(str(time.time_ns())+'-'+uuid.uuid4().hex+'.json')
    save_json(dest,dict(action='send',items=items))
    try:
        if launch:
            cmd=[str(ROOT/'FlowFetch.exe'),'--show-inbox'] if FROZEN else [sys.executable,str(ROOT/'main.py'),'--show-inbox']
            subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=NO_WINDOW,cwd=str(ROOT))
    except Exception:
        dest.unlink(missing_ok=True)
        raise
    return {'ok':True,'count':len(items)}

def host_main():
    if os.name=='nt':
        import msvcrt
        msvcrt.setmode(sys.stdin.fileno(),os.O_BINARY)
        msvcrt.setmode(sys.stdout.fileno(),os.O_BINARY)
    if len(sys.argv)<2 or sys.argv[1]!=ORIGIN:return 1
    try:
        request=read_packet(sys.stdin.buffer)
        if request is not None:write_packet(sys.stdout.buffer,handle(request))
    except Exception as e:
        write_packet(sys.stdout.buffer,{'ok':False,'error':str(e)[:220] if isinstance(e,ValueError) else '无法启动拾流，请检查安装目录'})
        return 2
    return 0

def host_path():return ROOT/'FlowFetchHost.exe'

def manifest(destination=None):
    path=Path(destination or host_path()).resolve()
    return {'name':HOST,'description':'FlowFetch media task bridge','type':'stdio','path':str(path),'allowed_origins':[ORIGIN]}

def register(enable=True):
    import winreg
    filename=ROOT/'native-host.json'
    if enable:
        if not host_path().is_file():raise FileNotFoundError('请从已打包的应用目录注册插件连接')
        doc=manifest();doc['path']=host_path().name
        from .core import read_json
        if read_json(filename,{})!=doc:save_json(filename,doc)
    for browser in BROWSERS:
        path=f'Software\\{browser}\\NativeMessagingHosts\\{HOST}'
        for view in (winreg.KEY_WOW64_32KEY,winreg.KEY_WOW64_64KEY):
            if enable:
                with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,path,0,winreg.KEY_WRITE|view) as key:
                    winreg.SetValueEx(key,'',0,winreg.REG_SZ,str(filename))
            else:
                try:
                    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,path,0,winreg.KEY_READ|view) as key:
                        old=winreg.QueryValueEx(key,'')[0]
                    if str(Path(old)).casefold()==str(filename).casefold():
                        winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER,path,view,0)
                except FileNotFoundError:pass
    # Keep the bundled manifest. Disconnecting removes only the registry pointer.

def connection_info():
    if os.name!='nt':return []
    import winreg
    supported=[]
    for browser in BROWSERS:
        k=f'Software\\{browser}\\NativeMessagingHosts\\{HOST}'
        for view in (winreg.KEY_WOW64_32KEY,winreg.KEY_WOW64_64KEY):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER,k,0,winreg.KEY_READ|view) as key:
                    file=Path(winreg.QueryValueEx(key,'')[0])
                if not file.is_absolute() or not file.is_file():continue
                doc=json.loads(file.read_text('utf-8-sig'))
                p=Path(doc.get('path',''))
                if not p.is_absolute():p=file.parent/p
                if doc['name']==HOST and ORIGIN in doc['allowed_origins'] and p.is_file() and p.resolve()==host_path().resolve():
                    supported.append(browser.split('\\')[-1]);break
            except (OSError,ValueError,KeyError,TypeError):pass
    return supported
