"""Small localizable strings catalog for the desktop interface."""
import json,locale,re
from .core import ASSETS
_LANG='zh'
_CAT={}
def language(code):
    global _LANG,_CAT
    if code=='system':
        from PySide6.QtCore import QLocale
        code='zh' if QLocale.system().name().startswith('zh') else 'en'
    _LANG='en' if code=='en' else 'zh'
    if _LANG=='en':
        _CAT=json.loads((ASSETS/'en.json').read_text('utf8'))
    else:_CAT={}
def tr(s):
    if not _CAT or not isinstance(s,str):return s
    if s in _CAT:return _CAT[s]
    # Keep user-entered titles and file paths untouched. Only translate known status templates.
    for match in (r'^(已加入 )(\d+)( 项任务)$',r'^(共 )(\d+)( 项| 段)$',r'^(已生成 )(\d+)( 段文字)$',
                  r'^(一次最多接受 )(\d+)( 条不同链接，请分批提交)$',r'^(发现 )(\d+)( 个资源)$',
                  r'^(读取列表  ·  已发现 )(\d+)( 条)$',r'^(第 )(\d+)( 段时间无效)$',
                  r'^(来源服务器返回 HTTP )(\d+)(，请检查链接或稍后再试)$'):
        m=re.fullmatch(match,s)
        if m:return _CAT.get(m[1],m[1])+m[2]+_CAT.get(m[3],m[3])
    for prefix in ('正在连接 ','转写 ','录制 ','连接中断，重试 ','无法读取媒体文件。','缺少语音模型 ','检测静音','正在剪辑','正在处理','正在录制','合并轨道','整理媒体文件','下载分段流','提取声音','格式转换','正在生成预览'):
        if s.startswith(prefix):
            tail=s[len(prefix):]
            if tail=='完成':tail=' complete'
            return _CAT.get(prefix,prefix)+tail
    return s

def media_text(s):
    if not _CAT:return s
    out=[]
    for part in s.split('  ·  '):
        if part.startswith('最高 '):part='Up to '+part[3:]
        if part.endswith(' 种字幕'):part=part[:-4]+' subtitle tracks'
        out.append(tr(part))
    return '  ·  '.join(out)
