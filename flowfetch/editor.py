"""Batch editor and per-track muxer. Only reads local, user-selected input files."""
from __future__ import annotations
from dataclasses import dataclass
import math
from pathlib import Path
import re, tempfile

from .core import (Job, Settings, clamp, ext, output_path, PICTURE, SUBS, RAW)
from .media import (MediaError, audio_codec, metadata, probe, render_subtitles, run_ff, subtitle_rows,
                    video_codec,open_image)

FILTERS={
    '无':'',
    '自然原色':'eq=contrast=1.03:saturation=1.06',
    '清透日常':'eq=brightness=0.035:contrast=1.06:saturation=1.04:gamma=1.04',
    '柔和肤色':'eq=contrast=0.93:brightness=0.025:saturation=0.94,colorbalance=rs=0.025:bm=-0.02',
    '暖光生活':'colorbalance=rs=0.09:gs=0.02:bs=-0.06:rm=0.04:bh=-0.04',
    '明亮人像':'eq=contrast=1.035:brightness=0.05:saturation=1.08:gamma=1.06',
    '清凉通透':'colorbalance=bs=0.10:rm=-0.055:gm=0.015,eq=contrast=1.04:saturation=0.97',
    '胶片记忆':'curves=preset=vintage,eq=saturation=0.88',
    '高对比':'eq=contrast=1.19:saturation=1.15,unsharp=5:5:0.4',
    '黑白':'hue=s=0',
    '褐色怀旧':'colorchannelmixer=.393:.769:.189:0:.349:.686:.168:0:.272:.534:.131',
    '反色':'negate'
}
RATIOS=('原始比例','16:9','4:3','1:1','9:16','3:4','4:5','自定义')
POSITIONS={'右下角':('W-w-18','H-h-18'),'左下角':('18','H-h-18'),'左上角':('18','18'),
           '右上角':('W-w-18','18'),'居中':('(W-w)/2','(H-h)/2'),'自定义':('0','0')}

@dataclass
class Edit:
    ratio:str='原始比例'
    width:int=1280
    height:int=720
    fit:str='pad'
    mirror:bool=False
    effect:str='无'
    silent:bool=False
    remove_silence:bool=False
    threshold:int=-38
    min_silence:float=0.65
    trim_start:float=0
    trim_end:float=0
    intro:str=''
    outro:str=''
    overlay:str=''
    anchor:str='右下角'
    scale:int=22
    opacity:int=85
    x:int=75
    y:int=75
    speed:float=1.0
    fmt:str='mp4'
    crf:int=21

def keep_intervals(path,duration,start,end,options,job):
    lo=float(start); hi=duration-float(end)
    if lo<0 or end<0 or hi-lo<.04:raise MediaError('裁去的时长过长，剩余视频不足一帧')
    if not options.remove_silence: return [(lo,hi)]
    raw=run_ff(['-i',path,'-vn','-af',f'silencedetect=n={options.threshold}dB:d={options.min_silence}','-f','null','-'],
        job,duration,'检测静音',loglevel='info')
    cuts=[];a=None
    for kind,ts in re.findall(r'silence_(start|end):\s*([0-9.eE+-]+)',raw):
        if kind=='start':a=float(ts)
        elif a is not None:
            cuts.append((max(lo,a+0.045),min(hi,float(ts)-0.045)));a=None
    if a is not None:cuts.append((max(lo,a),hi))
    cursor=lo
    keep=[]
    for a,b in cuts:
        if b<=a or b<=cursor:continue
        if a-cursor>=.06:keep.append((cursor,a))
        cursor=b
    if hi-cursor>=.05: keep.append((cursor,hi))
    if not keep:raise MediaError('整段音频低于静音阈值，请降低阈值或关闭删除无声片段')
    return keep

def dimensions(info,options):
    w,h=info['width'],info['height']
    if not w or not h:raise MediaError('无法识别主视频尺寸')
    if options.ratio=='自定义':
        w,h=options.width,options.height
    elif options.ratio in RATIOS[1:-1]:
        a,b=map(int,options.ratio.split(':'))
        factor=max(1,round(min(w/a,h/b)/2))
        w,h=2*a*factor,2*b*factor
    w,h=int(w)//2*2,int(h)//2*2
    if min(w,h)<2 or max(w,h)>8192 or w*h>35_000_000: raise MediaError('请选用有效的输出尺寸')
    return w,h

def tempo(r):
    if not .1<=r<=8: raise ValueError('请在 0.1 至 8 倍之间设置速度')
    fs=[]
    while r>2:fs.append('atempo=2');r/=2
    while r<.5:fs.append('atempo=0.5');r*=2
    return ','.join(fs+[f'atempo={r:.6f}'])

def video_fit(w,h,mode):
    if mode=='crop':return f'scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1'
    if mode=='stretch':return f'scale={w}:{h},setsar=1'
    return f'scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1'

def preview_frame(src,opts:Edit,job=None):
    """Render one representative frame using the same main-picture filter chain as export."""
    info=probe(src)
    w,h=dimensions(info,opts)
    if opts.trim_start+opts.trim_end>=info['duration']:raise MediaError('裁剪时长超出视频长度')
    seek=min(opts.trim_start+0.35,(info['duration']-opts.trim_end+opts.trim_start)/2)
    vf=[video_fit(w,h,opts.fit)]
    if opts.mirror:vf.append('hflip')
    if FILTERS[opts.effect]:vf.append(FILTERS[opts.effect])
    vf.append('format=yuv420p')
    graph='[0:V:0]'+','.join(vf)+'[stage];'
    args=['-ss',str(seek),'-i',src]
    with tempfile.TemporaryDirectory(prefix='ff-preview-') as d:
        p=Path(d)/'preview.png'
        if opts.overlay:
            ov=Path(opts.overlay)
            if ext(ov) in RAW|{'heic','heif','avif','ico'}:
                with open_image(ov) as im: im.save(p.with_name('overlay.png'))
                ov=p.with_name('overlay.png')
            args+=['-i',ov]
            x,y=POSITIONS[opts.anchor]
            if opts.anchor=='自定义':x,y=f'(W-w)*{opts.x/100:.4f}',f'(H-h)*{opts.y/100:.4f}'
            size=max(2,int(w*clamp(opts.scale,1,100)/100))
            graph+=f'[1:V:0]scale={size}:{h}:force_original_aspect_ratio=decrease,format=rgba,colorchannelmixer=aa={opts.opacity/100:.3f}[wm];'
            graph+=f'[stage][wm]overlay=x={x}:y={y}[marked];'
        graph+=('[marked]' if opts.overlay else '[stage]')+f'scale={min(w,1200)}:{min(h,840)}:force_original_aspect_ratio=decrease,setsar=1[outv]'
        run_ff(args+['-filter_complex',graph,'-map','[outv]','-an','-frames:v','1',p],job,0,'正在生成预览',timeout=40)
        if not p.exists():raise MediaError('无法生成预览，请检查当前素材和裁剪位置')
        return p.read_bytes(),(w,h),info['duration']

def edit_one(src,opts:Edit,cfg:Settings,job=None):
    job=job or Job()
    src=Path(src)
    info=probe(src)
    w,h=dimensions(info,opts)
    if opts.remove_silence and not info['audio']:raise MediaError('视频没有音轨，无法检测无声片段')
    if opts.effect not in FILTERS or opts.anchor not in POSITIONS: raise MediaError('请重新选择滤镜或元素位置')
    if opts.fmt not in ('mp4','mkv','mov','webm'):raise MediaError('请重新选择输出格式')
    parts=keep_intervals(src,info['duration'],opts.trim_start,opts.trim_end,opts,job.sub(0,15))
    if len(parts)>600: raise MediaError('静音片段超过 600 处，请调高最短静音时长或分段处理')
    body_len=sum(b-a for a,b in parts)/opts.speed
    with output_path(cfg.output,src.stem+'_剪辑',opts.fmt,cfg.max_length) as (out,final):
        argv=['-i',src]
        extras={}
        for key in ('intro','outro'):
            p=getattr(opts,key)
            if p:
                i=probe(p)
                if not i['video'] or not i['duration']:raise MediaError('片头和片尾需为有效视频')
                argv+=['-i',p]
                extras[key]=(len(extras)+1,i)
        snd=not opts.silent and (bool(info['audio']) or any(i['audio'] for idx,i in extras.values()))
        framespeed=info['video'][0].get('avg_frame_rate','25/1').split('/')
        fps=round(clamp(float(framespeed[0])/max(1,float(framespeed[-1])),1,60),3) or 25
        if fps<5:fps=25
        # Apply the speed change before final frame rate alignment.
        base=video_fit(w,h,opts.fit)
        common=f'fps={fps},format=yuv420p,setsar=1,settb=AVTB'
        ag='aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo'
        graph=[]
        if len(parts)==1:
            a,b=parts[0]
            graph.append(f'[0:V:0]trim={a:.6f}:{b:.6f},setpts=PTS-STARTPTS[cutv]')
            if snd and info['audio']:graph.append(f'[0:a:0]atrim={a:.6f}:{b:.6f},asetpts=PTS-STARTPTS[cuta]')
        else:
            # A single expression avoids creating a decoder for every retained span.
            expr='+'.join(f'between(t,{a:.6f},{b:.6f})' for a,b in parts)
            graph.append(f"[0:V:0]select='{expr}',setpts=N/({fps}*TB)[cutv]")
            if snd and info['audio']:graph.append(f"[0:a:0]aselect='{expr}',asetpts=N/SR/TB[cuta]")
        vf=[base]
        if opts.mirror:vf+=['hflip']
        if FILTERS[opts.effect]:vf+=[FILTERS[opts.effect]]
        vf.extend([f'setpts=PTS/{opts.speed:.6f}',common,f'trim=duration={body_len:.6f}'])
        graph.append('[cutv]'+','.join(vf)+('[pre]' if opts.overlay else '[bodyv]'))
        if snd:
            if info['audio']:
                graph.append(f'[cuta]{ag},{tempo(opts.speed)},apad,atrim=duration={body_len:.6f},asetpts=PTS-STARTPTS[bodya]')
            else:
                graph.append(f'anullsrc=r=48000:cl=stereo,atrim=duration={body_len:.6f},{ag}[bodya]')
        if opts.overlay:
            n=len(extras)+1
            ov=Path(opts.overlay)
            if ext(ov) in PICTURE:
                if ext(ov) in RAW|{'heic','heif','avif','ico'}:
                    with open_image(ov) as im: im.save(out.parent/'mark.png')
                    ov=out.parent/'mark.png'
                argv+=['-loop','1','-framerate',str(fps),'-i',ov] if ext(ov) not in ('gif','webp') else ['-stream_loop','-1','-i',ov]
            else:argv+=['-stream_loop','-1','-i',ov]
            x,y=POSITIONS[opts.anchor]
            if opts.anchor=='自定义':x,y=f'(W-w)*{opts.x/100:.4f}',f'(H-h)*{opts.y/100:.4f}'
            size=max(2,int(w*clamp(opts.scale,1,100)/100))
            graph.append(f'[{n}:V:0]scale={size}:{h}:force_original_aspect_ratio=decrease,format=rgba,colorchannelmixer=aa={opts.opacity/100:.3f},setpts=PTS-STARTPTS[wm]')
            graph.append(f'[pre][wm]overlay=x={x}:y={y}:shortest=1,format=yuv420p[bodyv]')
        seq=[]
        duration=body_len
        for item in ('intro','body','outro'):
            if item!='body':
                if item not in extras:continue
                n,inf=extras[item]
                d=inf['duration'];duration+=d
                graph.append(f'[{n}:V:0]{video_fit(w,h,"pad")},setpts=PTS-STARTPTS,{common}[{item}v]')
                if snd:
                    feed=f'[{n}:a:0]{ag},apad' if inf['audio'] else f'anullsrc=r=48000:cl=stereo,{ag}'
                    graph.append(f'{feed},atrim=duration={d:.6f},asetpts=PTS-STARTPTS[{item}a]')
            seq.append(f'[{item}v]'+(f'[{item}a]' if snd else ''))
        if len(seq)>1:
            graph.append(''.join(seq)+f'concat=n={len(seq)}:v=1:a={int(snd)}[v]'+('[a]' if snd else ''))
            mapping=['-map','[v]']+(['-map','[a]'] if snd else ['-an'])
        else:mapping=['-map','[bodyv]']+(['-map','[bodya]'] if snd else ['-an'])
        script=out.parent/'filters.txt'
        script.write_text(';'.join(graph),encoding='utf8')
        argv+=['-filter_complex_script',script]+mapping+video_codec(opts.fmt,opts.crf)
        if snd:argv+=audio_codec(opts.fmt)
        argv+=metadata(cfg)+[out]
        run_ff(argv,job.sub(15,85),duration,'正在剪辑')
        if not probe(out)['video']:raise MediaError('未生成有效的视频画面')
    return final

@dataclass
class Track:
    path:str
    index:int
    kind:str
    codec:str
    language:str=''
    title:str=''
    enabled:bool=True

def tracks(paths):
    items=[]
    for p in map(Path,paths):
        if ext(p)=='txt':
            items.append(Track(str(p),0,'subtitle','txt'))
            continue
        info=probe(p)
        for s in info['streams']:
            t=s['codec_type']
            if s.get('disposition',{}).get('attached_pic') or t not in ('audio','video','subtitle'):continue
            tags=s.get('tags',{})
            items.append(Track(str(p),s['index'],t,s.get('codec_name',''),tags.get('language',''),tags.get('title','')))
    return items

def merge(chosen,cfg,job=None,fmt='mkv',stem='',recode=False):
    job=job or Job()
    chosen=[c for c in chosen if c.enabled]
    vids=[t for t in chosen if t.kind=='video']
    if len(vids)!=1: raise MediaError('请指定一个主视频')
    if fmt not in ('mkv','mp4','mov','webm'):raise MediaError('未知的合并格式')
    video=vids[0];info=probe(video.path)
    ordered=[video]+[t for t in chosen if t.kind=='audio']+[t for t in chosen if t.kind=='subtitle']
    args=[];mapping=[];inputs=[];audio_count=0;sub_count=0
    with output_path(cfg.output,stem or Path(video.path).stem+'_合并',fmt,cfg.max_length) as (out,final):
        for track in ordered:
            if track.path not in inputs:
                path=Path(track.path)
                if ext(path)=='txt' or ext(path) in ('srt','vtt','ass','ssa','lrc') and not _utf8(path):
                    temp=out.parent/f'caption{len(inputs)}.srt'
                    temp.write_text(render_subtitles(subtitle_rows(path,info['duration'])),encoding='utf-8')
                    path=temp
                args+=['-i',path];inputs.append(track.path)
            mapping+=['-map',f'{inputs.index(track.path)}:{track.index}']
            if track.kind=='video':
                copy_v=not recode and (fmt=='mkv' or fmt in ('mp4','mov') and track.codec in ('h264','hevc','av1','mpeg4') or fmt=='webm' and track.codec in ('vp8','vp9','av1'))
                mapping+=['-c:v','copy'] if copy_v else video_codec(fmt)
            elif track.kind=='audio':
                idx=audio_count;audio_count+=1
                compatible=fmt=='mkv' or fmt=='webm' and track.codec in ('vorbis','opus') or fmt in ('mp4','mov') and track.codec in ('aac','mp3','alac','ac3')
                codec='copy' if compatible and not recode else ('libopus' if fmt=='webm' else 'aac')
                mapping+=[f'-c:a:{idx}',codec,f'-disposition:a:{idx}','default' if not idx else '0']
                if track.language:mapping+=[f'-metadata:s:a:{idx}',f'language={track.language}']
            else:
                idx=sub_count;sub_count+=1
                codec='mov_text' if fmt in ('mp4','mov') else 'webvtt' if fmt=='webm' else 'srt' if track.codec in ('txt','mov_text','webvtt') else 'copy'
                mapping+=[f'-c:s:{idx}',codec,f'-disposition:s:{idx}','default' if not idx else '0']
                if track.language:mapping+=[f'-metadata:s:s:{idx}',f'language={track.language}']
        run_ff(args+mapping+metadata(cfg)+[out],job,info['duration'],'合并轨道')
        check=probe(out)
        if not check['video'] or len(check['audio'])!=audio_count or len(check['subtitle'])!=sub_count: raise MediaError('合并后的轨道数量不符合选择，请更换容器格式')
    return final

def _utf8(p):
    try:p.read_bytes().decode('utf-8');return True
    except UnicodeError:return False
