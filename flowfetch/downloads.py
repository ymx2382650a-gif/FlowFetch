"""Download, validate, and publish files. No loaded authentication profiles or DRM handling."""
from __future__ import annotations
import os, re, shutil, time, tempfile, subprocess, json, logging
from pathlib import Path
from dataclasses import dataclass,replace
from urllib.parse import urlsplit
from contextlib import closing
import requests
from .core import (Job,Cancelled,Settings,fmt_size,fmt_time,exe,ext,safe_name,output_path,category,
                   CATEGORIES,QUALITIES,PICTURE,VIDEO,AUDIO,SUBS,LABELS,clamp,available_dir)
from .discovery import (Resource,checked,DiscoveryError,Protected,http_error,suffix_of,parse_manifest,
                        req_headers,check_manifest,best_height,make_resource)
from .resolve import expand,ydl_opts,stream_session
from .media import (probe,run_ff,convert,MediaError,metadata,subtitle_rows,render_subtitles,open_image)

@dataclass
class Choice:
    kind:str='original' # original, video, audio, image, subtitle, description
    quality:str=''
    language:str=''
    caption:str=''
    variant:str=''
    audio_fmt:str='mp3'
    subtitle_fmt:str='srt'
    seconds:int=0
    title:str=''
    allow_live:bool=True
    video_only:bool=False

def download_folder(item,cfg):
    path=Path(cfg.output)
    if cfg.by_list and item.group:path/=safe_name(item.group,56)
    if cfg.by_title:path/=safe_name(item.title,68)
    return available_dir(path)

def download_name(item,opt,cfg):
    s=opt.title or item.title or item.site
    # Some pages use the original filename (extension included) as the title.
    if item.suffix and s.casefold().endswith('.'+item.suffix.casefold()) and len(s)>len(item.suffix)+1:
        s=s[:-(len(item.suffix)+1)]
    if cfg.numbered and item.number:s=f'{item.number:03d} '+s
    return safe_name(s,cfg.max_length)

def picture_preview(item,cfg,job):
    """Read one explicitly requested cover or image without publishing or caching it."""
    import io
    from PIL import Image,ImageOps,UnidentifiedImageError
    import pillow_heif
    url=checked(item.url if item.kind=='image' else item.thumbnail)
    source=replace(item,url=url,origin=item.origin or item.url)
    limit=16*1024*1024
    failure='图片过大，预览仅支持 16 MB 以内的普通图片'
    buf=io.BytesIO()
    with cfg.session() as session,session.get(url,headers=req_headers(source),timeout=(8,12),stream=True) as response:
        response.raise_for_status()
        if response.headers.get('Content-Type','').lower().startswith('text/'):raise DiscoveryError('当前来源没有可预览的图片')
        size=int(response.headers.get('Content-Length') or 0)
        if size>limit:raise DiscoveryError(failure)
        for part in response.iter_content(32768):
            job.check()
            if buf.tell()+len(part)>limit:raise DiscoveryError(failure)
            buf.write(part)
            job.report(buf.tell()*95/size if size else -1,'正在生成预览…')
    job.check()
    pillow_heif.register_heif_opener()
    buf.seek(0)
    try:
        with Image.open(buf) as im:
            if im.width*im.height>50_000_000:raise DiscoveryError(failure)
            width,height=im.size
            im.thumbnail((1260,840),Image.Resampling.LANCZOS)
            with ImageOps.exif_transpose(im) as oriented:
                preview=io.BytesIO()
                oriented.convert('RGBA').save(preview,'PNG')
        return preview.getvalue(),width,height,size or buf.getbuffer().nbytes
    except (OSError,ValueError,UnidentifiedImageError,Image.DecompressionBombError):
        raise DiscoveryError('当前来源没有可预览的图片') from None


def _file_request(item,path,cfg,job):
    """Resume after interrupted HTTP transfers when the server honors range requests."""
    url=checked(item.url)
    extra=req_headers(item)
    extra['Accept-Encoding']='identity'
    started=time.monotonic()
    expected=None;validator=None;last=0
    actual=item.suffix
    with cfg.session() as session:
        for attempt in range(4):
            job.check()
            pos=path.stat().st_size if path.exists() else 0
            headers=extra.copy()
            if pos:
                headers.update({'Range':f'bytes={pos}-'})
                if validator:headers['If-Range']=validator
            try:
                with session.get(url,headers=headers,timeout=(10,22),stream=True) as r:
                    r.raise_for_status()
                    mime=r.headers.get('Content-Type','').lower().split(';')[0]
                    if mime in ('text/html','application/xhtml+xml') or mime=='application/json' and item.kind!='subtitle':raise DiscoveryError('服务器返回了网页或错误信息，未保存为媒体文件')
                    if mime.startswith(('audio/','video/','image/')):
                        actual=suffix_of(r.url,mime) or item.suffix
                    if r.status_code!=206:
                        pos=0
                        expected=int(r.headers.get('Content-Length') or 0)
                        validator=r.headers.get('ETag') or r.headers.get('Last-Modified')
                    else:
                        m=re.fullmatch(r'bytes (\d+)-(\d+)/(\d+|\*)',r.headers.get('Content-Range',''))
                        if not m or int(m[1])!=pos or expected and m[3]!='*' and int(m[3])!=expected:
                            raise DiscoveryError('来源文件已变化，未拼接不同版本的媒体，请重新提取')
                        if m[3]!='*':expected=int(m[3])
                    if r.headers.get('Content-Encoding','').lower() not in ('','identity'):expected=None
                    initial=pos
                    with path.open('ab' if pos else 'wb') as f:
                        for chunk in r.iter_content(chunk_size=65536):
                            job.check()
                            if not chunk:continue
                            if pos==0 and chunk[:120].strip().lower().startswith((b'<html',b'<!doctype html',b'<script',b'<?php',b'mz\x90',b'\x7felf')):
                                raise DiscoveryError('响应内容不是可保存的媒体')
                            f.write(chunk);pos+=len(chunk)
                            if cfg.speed_limit>0:
                                ahead=pos/(cfg.speed_limit*1024)-(time.monotonic()-started)
                                if ahead>0:job.sleep(ahead)
                            elapsed=max(.02,time.monotonic()-started)
                            percent=pos/expected*100 if expected else -1
                            job.report(percent,f'{fmt_size(pos)}'+(f' / {fmt_size(expected)}' if expected else '')+f'   ·   {fmt_size(pos/elapsed)}/s')
                            if item.live and (job.finishing.is_set() or getattr(job,'end_time',0) and time.monotonic()>=job.end_time):break
                    if not item.live and expected and pos!=expected:raise requests.ConnectionError('文件不完整')
                    if not pos:raise DiscoveryError('服务器返回了空文件')
                    return actual
            except (requests.ConnectionError,requests.Timeout,requests.exceptions.ChunkedEncodingError,requests.HTTPError) as e:
                if attempt==3 or isinstance(e,requests.HTTPError) and e.response is not None and e.response.status_code<500:raise
                job.report(-1,f'连接中断，重试 {attempt+1}/3',True)
                job.sleep(.6*2**attempt)

def _format_selector(opt,cfg):
    cap=QUALITIES.get(opt.quality or cfg.quality,1080)
    if opt.video_only:
        if opt.variant:
            if not re.fullmatch(r'[-_.a-zA-Z0-9]{1,80}',opt.variant):raise DiscoveryError('指定的视频轨道无效')
            return f'bv[format_id={opt.variant}][acodec=none]'
        return f'bv[height<=?{cap}][acodec=none]/wv[acodec=none]'
    lang=opt.language or cfg.audio_language
    if not re.fullmatch(r'[A-Za-z0-9-]{1,24}',lang or ''):lang=''
    a=f'ba[language^={lang}]' if lang else 'ba'
    if opt.variant and re.fullmatch(r'[-_.a-zA-Z0-9]{1,80}',opt.variant):
        fid=opt.variant
        if opt.kind=='audio':return fid
        return f'{fid}+{a}/{fid}+ba/{fid}'
    if opt.kind=='audio':
        # Some single-file MP4 sources (including Bilibili Bangumi) omit codec
        # fields. Prefer confirmed sound, then try a muxed file with an unknown
        # codec. Explicitly silent variants stay excluded. download() uses ffprobe
        # to verify the actual audio track before conversion.
        choices=[a,'ba'] if lang else ['ba']
        return '/'.join([*choices,'best[acodec!=none]','best[acodec!=?none]'])
    # Prefer separate streams in the requested language, then muxed video.
    sel=[]
    if lang:sel.extend([f'bv[height<=?{cap}]+{a}',f'b[height<=?{cap}][language^={lang}]'])
    sel.extend([f'bv*[height<=?{cap}]+ba',f'b[height<=?{cap}]',f'bv[height<=?{cap}]','worst','wv+wa','wv'])
    return '/'.join(sel)

def _yt(item,opt,tmp,cfg,job):
    import yt_dlp
    begin=time.monotonic()
    live=item.live
    settings=ydl_opts(cfg,job)
    def report(d):
        job.check()
        if d.get('status')=='downloading':
            current=d.get('downloaded_bytes') or 0
            total=d.get('total_bytes') or d.get('total_bytes_estimate')
            speed=d.get('speed')
            details=fmt_size(current)+(f'  /  {fmt_size(total)}' if total else '')+(f'   ·   {fmt_size(speed)}/s' if speed else '')
            job.report(100*current/total if total else -1,details)
        elif d.get('status')=='finished':job.report(96,'正在校验并合并媒体',True)
    settings.update(skip_download=False,format=_format_selector(opt,cfg),outtmpl=str(tmp/'asset.%(ext)s'),
        noplaylist=True,progress_hooks=[report],postprocessor_hooks=[lambda d:job.report(97,'正在处理音视频轨道')],
        merge_output_format='mp4/mkv',restrictfilenames=True,continuedl=True,windowsfilenames=True,
        postprocessors=[],nopart=False,quiet=True)
    with yt_dlp.YoutubeDL(settings) as y:
        if live:
            v=y.extract_info(item.url,download=False)
            chosen=v.get('requested_formats') or [v]
            if len(chosen)>1:
                streams=[r for r in v.get('formats',[]) if r.get('acodec')!='none' and r.get('vcodec')!='none' and not r.get('has_drm') and r.get('url')]
                if not streams:raise DiscoveryError('此直播的视频和音频为分离源，请从页面插件选择可用的流')
                chosen=[best_height(streams,opt.quality or cfg.quality)]
            stream=chosen[0]
            if stream.get('has_drm'):raise Protected('该直播受保护')
            h=stream.get('http_headers',{}) or {}
            url=checked(stream.get('url',''))
            suffix='m3u8' if 'm3u8' in stream.get('protocol','') else suffix_of(url) or 'ts'
            res=replace(item,url=url,engine='manifest',suffix=suffix,headers=h,variants=[],origin=item.url)
            return _manifest(res,opt,tmp,cfg,job)
        data=y.extract_info(item.url,download=True)
        if not data:raise DiscoveryError('来源未返回下载结果')
        if data.get('has_drm') is True:raise Protected('该内容受保护')
    job.check()
    files=[p for p in tmp.glob('asset.*') if p.is_file() and ext(p) in (AUDIO|VIDEO)]
    files.sort(key=lambda p:(len(p.suffixes),-p.stat().st_size))
    if not files:raise DiscoveryError('没有找到下载完成的媒体，请重新提取')
    return files[0]

LIVE_WARNING='此条目是直播，请单独选择录制时长或手动停止'

def _requested_track(tracks,lang):
    def match(t):
        key=t['lang'].lower().replace('_','-')
        request=lang.lower().replace('_','-')
        short={'zh':'zho','en':'eng','ja':'jpn','fr':'fra','ko':'kor','es':'spa','ru':'rus','de':'deu','it':'ita'}
        if request and request==key:return 3
        if request and (key.startswith(request+'-') or key==short.get(request)):return 2
        return 1 if t.get('default') else 0
    return max(tracks,key=match,default=None)

def _network_input(resource,cfg):
    args=['-protocol_whitelist','http,https,tcp,tls','-rw_timeout','18000000']
    if cfg.proxy_value():
        if cfg.proxy_url.startswith(('http://','https://')):args+=['-http_proxy',cfg.proxy_url]
        else:raise DiscoveryError('网络流请使用 HTTP 代理，或直接连接')
    hdr=req_headers(resource)
    if hdr:args+=['-headers',''.join(f'{k}: {v}\r\n' for k,v in hdr.items())]
    return args+['-i',checked(resource.url)]

def _manifest(item,opt,tmp,cfg,job):
    selected=item;audio=None;audio_index=0
    language=opt.language or cfg.audio_language
    if item.suffix in ('mpd','m3u8'):
        selected=check_manifest(replace(item,captions={},languages=[],variants=[],audio_tracks=[]),cfg,False)
        if selected.suffix=='m3u8' and selected.variants:
            var=next((v for v in selected.variants if v['id']==opt.variant),None) or best_height(selected.variants,opt.quality or cfg.quality)
            track=_requested_track([v for v in selected.audio_tracks if v['group']==var.get('group')],language) if var.get('separate') else None
            # Open exactly the requested variant and external audio rendition.
            # Do not ask FFmpeg to fetch all other playlists and languages.
            if track and track['url'] and track['url']!=var['url']:
                audio=check_manifest(replace(selected,url=track['url'],variants=[],captions={},languages=[],audio_tracks=[]),cfg,False)
            selected=check_manifest(replace(selected,url=var['url'],variants=[],captions={},languages=[],audio_tracks=[]),cfg,False)
        elif selected.suffix=='mpd':
            track=_requested_track(selected.audio_tracks,language)
            if track:audio_index=track['index']
    live=selected.live or bool(audio and audio.live)
    if live and not opt.allow_live:raise DiscoveryError(LIVE_WARNING)
    job.is_live=live
    args=_network_input(selected,cfg)
    if audio:args+=_network_input(audio,cfg)
    if opt.seconds>0:args+=['-t',str(opt.seconds)]
    target=tmp/'asset.mkv'
    map_video='0:V:0?'
    if selected.variants:
        v=next((r for r in selected.variants if r['id']==opt.variant),None) or best_height(selected.variants,opt.quality or cfg.quality)
        map_video=f'0:V:{v["id"]}?'
    args+=['-map',map_video,'-map','1:a:0' if audio else f'0:a:{audio_index}?','-c','copy',target]
    run_ff(args,job,opt.seconds or selected.duration,'正在录制' if live else '下载分段流',net=True)
    return target

def _stream(item,opt,tmp,cfg,job):
    session=stream_session(item.url,cfg)
    streams=session.streams(item.url)
    name=opt.variant or (best_height(item.variants,opt.quality or cfg.quality)['id'] if item.variants else 'best')
    stream=streams.get(name) or streams.get('best')
    if not stream:raise DiscoveryError('直播已结束或暂不可用')
    target=tmp/'asset.ts'
    start=time.monotonic()
    with closing(stream.open()) as pipe,target.open('wb') as out:
        while True:
            job.check()
            if job.finishing.is_set() or opt.seconds and time.monotonic()-start>opt.seconds:break
            data=pipe.read(32768)
            if not data:break
            out.write(data)
            elapsed=time.monotonic()-start
            job.report(elapsed/opt.seconds*100 if opt.seconds else -1,'录制 '+fmt_time(elapsed)+'  ·  '+fmt_size(out.tell()))
    if target.stat().st_size==0:raise DiscoveryError('未读取到直播数据')
    return target

def _caption(item,opt,tmp,cfg,job):
    if item.kind=='subtitle':
        choice={'url':item.url,'ext':item.suffix}
        lang=opt.caption
    else:
        if not item.captions:raise DiscoveryError('来源没有原始字幕。可下载音视频后使用“文案提取”生成字幕')
        lang=opt.caption or cfg.subtitle_language
        if lang not in item.captions:
            lang=next((k for k in item.captions if k.startswith(lang)),next(iter(item.captions)))
        choices=item.captions.get(lang,[])
        if not choices:raise DiscoveryError('该字幕不可用')
        priorities=[opt.subtitle_fmt,'vtt','srt','ass','json3','ttml']
        choice=min(choices,key=lambda x:priorities.index(x.get('ext')) if x.get('ext') in priorities else 99)
    original=choice.get('ext') or 'vtt'
    if not re.fullmatch('[A-Za-z0-9]{1,8}',original):raise DiscoveryError('未知的字幕格式')
    raw=tmp/('source.'+original)
    res=replace(item,url=checked(choice['url']),suffix=original,kind='subtitle',live=False)
    _file_request(res,raw,cfg,job)
    if raw.stat().st_size>50_000_000:raise DiscoveryError('字幕文件异常，请核对链接')
    fmt=opt.subtitle_fmt if opt.subtitle_fmt in ('srt','vtt','txt','ass','lrc','json') else 'srt'
    target=tmp/('caption.'+fmt)
    if raw.read_bytes()[:128].lstrip().startswith(b'#EXTM3U'):
        manifest=check_manifest(replace(res,suffix='m3u8'),cfg)
        if manifest.live:raise DiscoveryError('正在直播的字幕清单尚未结束')
        run_ff(_network_input(res,cfg)+['-map','0:s:0',tmp/'text.vtt'],job,net=True)
        raw=tmp/'text.vtt';original='vtt'
    if original in ('srt','vtt','txt','ass','ssa','lrc'):
        rows=subtitle_rows(raw,item.duration)
    elif original=='json3':
        rows=[]
        for e in json.loads(raw.read_text('utf-8-sig')).get('events',[]):
            text=''.join(s.get('utf8','') for s in e.get('segs',[])).strip()
            t=e.get('tStartMs',0)/1000
            if text:rows.append(dict(start=t,end=t+(e.get('dDurationMs') or 1500)/1000,text=text,speaker=''))
    else:
        run_ff(['-i',raw,tmp/'decoded.srt'],job,text='转换字幕')
        rows=subtitle_rows(tmp/'decoded.srt')
    if not rows:raise DiscoveryError('没有可用字幕')
    target.write_text(render_subtitles(rows,fmt),encoding='utf-8')
    return target,lang

def _publish(raw,kind,folder,stem,cfg,job,fmt=None):
    suffix=fmt or ext(raw)
    if suffix not in VIDEO|AUDIO|PICTURE|SUBS|{'json'}:raise DiscoveryError('无法识别输出文件的真实格式')
    with output_path(folder,stem,suffix,cfg.max_length) as (work,final):
        if kind in ('video','audio'):
            info=probe(raw)
            if kind=='video' and not info['video']: raise MediaError('下载结果没有画面，请选择音频或更换资源')
            if kind=='audio' and not info['audio']: raise MediaError('下载结果没有音轨')
            if cfg.vary_metadata or ext(raw)!=suffix:
                cmd=['-i',raw,'-map','0:V?','-map','0:a?','-map','0:s?','-c','copy']
                if suffix in ('mp4','mov','m4a'):cmd+=['-c:s','mov_text','-movflags','+faststart']
                cmd+=metadata(cfg)+[work]
                run_ff(cmd,job,info['duration'],'整理媒体文件')
                check=probe(work)
                if not check['video'] and not check['audio']:raise MediaError('合并后的音视频无效')
            else:shutil.move(raw,work)
        elif kind=='image':
            with open_image(raw) as im:
                if not im.width or not im.height: raise MediaError('下载的图片无效')
            shutil.move(raw,work)
        else:shutil.move(raw,work)
        job.check()
    return final

def download(item:Resource,cfg:Settings,job=None,opt=None):
    job=job or Job()
    opt=opt or Choice()
    job.check()
    folder=None
    try:
        item=expand(item,cfg,job)
        if item.engine=='direct' and item.variants and all('url' in v for v in item.variants):
            variant=next((v for v in item.variants if v.get('id')==opt.variant),None) or best_height(item.variants,opt.quality or cfg.quality)
            item=replace(item,url=checked(variant['url']),suffix=variant['ext'],size=variant.get('size',0))
        kind=opt.kind if opt.kind!='original' else item.kind
        if kind not in (*CATEGORIES,'description'):raise DiscoveryError('未选择文件类型')
        if item.live and kind in ('audio','video') and not opt.allow_live:raise DiscoveryError(LIVE_WARNING)
        if opt.video_only:
            if kind!='video' or item.engine!='yt' or item.live:
                raise DiscoveryError('此来源不提供可单独保存的视频轨道')
            if not any(v['kind']=='video' and v.get('has_audio') is False and (not opt.variant or v.get('id')==opt.variant) for v in item.variants):
                raise DiscoveryError('此来源不提供可单独保存的视频轨道')
        folder=download_folder(item,cfg)
        stem=download_name(item,opt,cfg)
        job.is_live=item.live
        with tempfile.TemporaryDirectory(prefix='.flow-',dir=folder) as d:
            tmp=Path(d)
            if kind=='description':
                if not item.desc: raise DiscoveryError('该网页未提供发布文案')
                with output_path(folder,stem+'_文案','txt',cfg.max_length) as (w,p):
                    w.write_text(item.desc,encoding='utf-8')
                return p
            if kind=='subtitle':
                raw,language=_caption(item,opt,tmp,cfg,job)
                return _publish(raw,kind,folder,stem+('_'+language if language else ''),cfg,job)
            if kind=='image' and item.kind!='image':
                if not item.thumbnail:raise DiscoveryError('该资源没有可用封面')
                item=make_resource(checked(item.thumbnail),item.title,'',item.origin or item.url)
                item.kind='image'
                if item.suffix not in PICTURE:item.suffix='jpg'
                stem+='_封面'
            job.report(0,'正在连接 '+item.site,True)
            sub=job.sub(0,90)
            sub.is_live=item.live
            if opt.seconds:sub.end_time=time.monotonic()+opt.seconds
            if item.engine=='yt':raw=_yt(item,opt,tmp,cfg,sub)
            elif item.engine=='stream':raw=_stream(item,opt,tmp,cfg,sub)
            elif item.engine=='manifest':raw=_manifest(item,opt,tmp,cfg,sub)
            else:
                raw=tmp/'transfer.part'
                suffix=_file_request(item,raw,cfg,sub)
                if suffix in ('m3u8','mpd'):raise DiscoveryError('媒体是分段清单，请重新提取')
                if not category(suffix):raise DiscoveryError('无法识别媒体类型')
                dest=tmp/('asset.'+suffix);raw.rename(dest);raw=dest
            job.check()
            # A stop request ends the live input only. Let final remuxing finish normally.
            job.is_live=False
            job.finishing.clear()
            job.report(91,'校验文件',True)
            if opt.video_only and probe(raw)['audio']:raise DiscoveryError('来源返回了不同的轨道，请重新选择')
            if item.engine in ('manifest','stream') and kind=='video' and opt.kind=='original':
                streams=probe(raw)
                if not streams['video'] and streams['audio']:kind='audio';opt=replace(opt,audio_fmt='original')
            if kind=='audio' and (opt.kind=='audio' or category(ext(raw))!='audio'):
                if not probe(raw)['audio']:raise MediaError('没有音轨')
                if opt.audio_fmt not in ('original',''):
                    c=cfg.clone();c.output=str(folder)
                    return convert(raw,opt.audio_fmt or 'mp3',c,job.sub(92,8),stem=stem)
                if ext(raw) in VIDEO:
                    audio=probe(raw)['audio']
                    if not audio: raise MediaError('没有音轨')
                    target=tmp/'only.mka'
                    run_ff(['-i',raw,'-map','0:a:0','-vn','-c:a','copy',target],job.sub(91,4),text='提取原始音轨')
                    raw=target
            if kind=='video' and ext(raw) in ('ts','mkv') and (item.engine in ('manifest','stream') or item.live):
                info=probe(raw)
                if info['video'] and info['video'][0]['codec_name'] in ('h264','hevc','av1') and all(a['codec_name'] in ('aac','mp3','ac3') for a in info['audio']):
                    return _publish(raw,kind,folder,stem,cfg,job.sub(92,8),'mp4')
            return _publish(raw,kind,folder,stem,cfg,job.sub(92,8))
    except (Cancelled,DiscoveryError,MediaError):raise
    except Exception as e:
        if job.cancelled.is_set():raise Cancelled() from e
        raise DiscoveryError(http_error(e)) from e
