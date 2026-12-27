"""Local media inspection, FFmpeg jobs, image conversion and subtitle utilities."""
from __future__ import annotations
from pathlib import Path
import json, os, re, shutil, subprocess, tempfile, time, uuid, wave
from typing import Iterable
from .core import (Job, Cancelled, Settings, exe, NO_WINDOW, ext, fmt_time, safe_name,
                   category, output_path, RAW, PICTURE, SUBS, scrub, clamp)

VIDEO_OUT=('mp4','mkv','mov','webm','avi','mpeg','wmv','flv','m4v','ts','gif')
AUDIO_OUT=('mp3','aac','wav','flac','m4a','ogg','wma','opus','aiff','ac3')
IMAGE_OUT=('jpg','png','webp','gif','bmp','tiff','heif','avif','ico')
SUB_OUT=('srt','vtt','txt','ass','lrc','json')
class MediaError(RuntimeError): pass

def probe(path, *,timeout=30):
    argv=[exe('ffprobe'),'-v','error','-protocol_whitelist','file,pipe',
          '-show_entries','format=duration,format_name,size,bit_rate:stream=index,codec_name,codec_type,channels,width,height,duration,avg_frame_rate,sample_rate:stream_tags=language,title:stream_disposition=attached_pic:stream_side_data=rotation',
          '-of','json','-i',str(path)]
    # Raw ADTS has no stored duration. On short VBR recordings ffprobe's bitrate
    # estimate can be off by seconds, especially for samples containing silence.
    if ext(path)=='aac':
        argv[1:1]=['-count_packets']
        idx=argv.index('-show_entries')+1
        argv[idx]=argv[idx].replace('stream=index','stream=nb_read_packets,index')
    try:r=subprocess.run(argv,capture_output=True,timeout=timeout,creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired as e:raise MediaError('检查媒体超时，请确认文件能正常播放') from e
    if r.returncode:raise MediaError('无法读取媒体文件。'+scrub(r.stderr.decode('utf-8','replace')))
    data=json.loads(r.stdout)
    streams=data.get('streams',[])
    data['video']=[s for s in streams if s['codec_type']=='video' and not s.get('disposition',{}).get('attached_pic')]
    data['audio']=[s for s in streams if s['codec_type']=='audio']
    data['subtitle']=[s for s in streams if s['codec_type']=='subtitle']
    data['duration']=float(data.get('format',{}).get('duration',0) or max([float(s.get('duration',0)) for s in streams]+[0]))
    if data.get('format',{}).get('format_name')=='aac' and data['audio']:
        track=data['audio'][0]
        if track.get('nb_read_packets') and int(track.get('sample_rate') or 0)>0:
            data['duration']=int(track['nb_read_packets'])*1024/int(track['sample_rate'])
    info=(data['video'] or [{}])[0]
    w,h=info.get('width',0),info.get('height',0)
    if any(abs(d.get('rotation',0))%180==90 for d in info.get('side_data_list',[])): w,h=h,w
    data.update(width=w,height=h)
    return data

def run_ff(args, job=None,duration=0,text='正在处理',*,loglevel='error',net=False,timeout=0):
    """Use on-disk progress and stderr to avoid child pipe deadlocks on Windows."""
    job=job or Job()
    job.check()
    with tempfile.TemporaryDirectory(prefix='flow-') as tmp:
        status=Path(tmp)/'progress'
        cmd=[exe('ffmpeg'),'-hide_banner','-y','-loglevel',loglevel,'-nostats',
             '-stats_period','0.25','-progress',str(status),'-filter_threads','3',
             '-filter_complex_threads','3']
        if not net:
            cmd+=['-protocol_whitelist','file,pipe,lavfi']
        cmd.extend(map(str,args))
        start=time.monotonic()
        stop_at=0
        with (Path(tmp)/'err.log').open('w+b') as err:
            proc=subprocess.Popen(cmd,stdout=subprocess.DEVNULL,stdin=subprocess.PIPE,stderr=err,creationflags=NO_WINDOW)
            seen=0; progress=0; pos=0
            try:
                while proc.poll() is None:
                    if job.cancelled.is_set(): raise Cancelled()
                    now=time.monotonic()
                    if timeout and now-start>timeout: raise MediaError('媒体处理超时')
                    if job.finishing.is_set() and not stop_at:
                        try:proc.stdin.write(b'q\n');proc.stdin.flush()
                        except (BrokenPipeError,OSError):pass
                        stop_at=now
                    if stop_at and now-stop_at>15:raise MediaError('未能正常结束录制，请检查网络或输入流')
                    # Report the latest timestamp only. FFmpeg writes UTF-8 key=value records.
                    try:
                        with status.open('r',encoding='utf8',errors='replace') as f:
                            f.seek(pos);data=f.read();pos=f.tell()
                        vals=re.findall(r'out_time_us=(\d+)',data)
                        if vals:seen=int(vals[-1])/1_000_000
                    except OSError:pass
                    progress=min(99,seen/duration*100) if duration>0 else -1
                    job.report(progress,f'{text}  {fmt_time(seen)}' if seen else text)
                    job.cancelled.wait(.15)
                if job.cancelled.is_set():raise Cancelled()
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:proc.wait(4)
                    except subprocess.TimeoutExpired:proc.kill();proc.wait()
                if proc.stdin:proc.stdin.close()
            err.seek(0)
            raw=err.read().decode('utf-8','replace')
            if proc.returncode:
                msg=scrub(raw)
                if 'No space left' in raw:msg='磁盘空间不足，请更换输出目录'
                if 'Permission denied' in raw:msg='没有写入权限，或目标文件正在被占用'
                if 'Invalid data found' in raw:msg='输入不是可识别的媒体，请检查文件或更新链接'
                raise MediaError(msg or f'FFmpeg 未成功完成任务（{proc.returncode}）')
            job.report(100,text+'完成',True)
            return raw

def audio_codec(fmt,bitrate=192):
    name={'mp3':'libmp3lame','aac':'aac','wav':'pcm_s16le','flac':'flac','m4a':'aac',
          'ogg':'libvorbis','wma':'wmav2','opus':'libopus','aiff':'pcm_s16be','ac3':'ac3',
          'webm':'libopus','wmv':'wmav2','mpeg':'mp2','avi':'libmp3lame','flv':'aac'}.get(fmt,'aac')
    args=['-c:a',name]
    if name not in ('flac','pcm_s16le','pcm_s16be'):
        rate=int(bitrate)
        if name=='wmav2':rate=min(rate,192)
        if name=='libvorbis':return args+['-q:a','5']
        args+=['-b:a',f'{rate}k']
    if name in ('wmav2','mp2','libmp3lame'):args+=['-ac','2','-ar','44100']
    return args

def video_codec(fmt,crf=21):
    if fmt=='webm':return ['-c:v','libvpx-vp9','-deadline','realtime','-cpu-used','5','-b:v','0','-crf',str(crf+10),'-pix_fmt','yuv420p']
    if fmt in ('wmv','avi','mpeg'):
        return ['-c:v',{'wmv':'wmv2','avi':'mpeg4','mpeg':'mpeg2video'}[fmt],'-q:v','4','-r','25','-pix_fmt','yuv420p']
    if fmt=='gif':return ['-c:v','gif']
    return ['-c:v','libx264','-crf',str(crf),'-preset','veryfast','-threads','4','-pix_fmt','yuv420p']

def metadata(cfg:Settings):
    return ['-metadata','comment=FlowFetch '+uuid.uuid4().hex] if cfg.vary_metadata else []

def open_image(path):
    from PIL import Image, ImageOps
    if ext(path) in RAW:
        import rawpy
        with rawpy.imread(str(path)) as f: return Image.fromarray(f.postprocess(use_camera_wb=True))
    if ext(path) in ('heic','heif'):
        import pillow_heif
        pillow_heif.register_heif_opener()
    im=Image.open(path)
    if im.width*im.height>100_000_000:
        im.close()
        raise MediaError('图片过大，请先缩小到一亿像素以内')
    if getattr(im,'is_animated',False): return im
    try:
        img=ImageOps.exif_transpose(im)
        img.load()
        return img
    finally:im.close()

def convert_image(src,output,fmt,px=0,q=92,job=None):
    from PIL import Image,ImageSequence
    job=job or Job()
    if fmt in ('heif','heic'):
        import pillow_heif
        pillow_heif.register_heif_opener()
    def adjust(im):
        im=im.convert('RGBA' if 'A' in im.getbands() or 'transparency' in im.info else 'RGB')
        if px:
            im.thumbnail((px,px),Image.Resampling.LANCZOS)
        if fmt in ('jpg','bmp','heif','heic') and im.mode=='RGBA':
            white=Image.new('RGB',im.size,'white')
            white.paste(im,(0,0),im.getchannel('A'));im=white
        return im
    with open_image(src) as image:
        opt={}
        if fmt in ('jpg','webp','avif','heif','heic'): opt.update(quality=int(q))
        if fmt=='jpg':opt.update(optimize=True)
        if getattr(image,'is_animated',False) and fmt in ('gif','webp','png','tiff','avif'):
            if image.n_frames*image.width*image.height>180_000_000:raise MediaError('动画帧总量太大，请用视频转换工具处理')
            frames=[];ds=[]
            for i,frame in enumerate(ImageSequence.Iterator(image)):
                frames.append(adjust(frame))
                ds.append(int(frame.info.get('duration',100)))
                job.report(95*(i+1)/image.n_frames,'正在处理动画帧')
            opt.update(save_all=True,append_images=frames[1:],duration=ds,loop=image.info.get('loop',0))
            im=frames[0]
        else:im=adjust(image)
        job.check();im.save(output,**opt)

def convert(src,fmt,cfg,job=None,*,quality=21,bitrate=192,px=0,image_quality=92,stem=None):
    src=Path(src);fmt=fmt.lower().strip('.')
    job=job or Job()
    if fmt not in VIDEO_OUT+AUDIO_OUT+IMAGE_OUT:raise ValueError('这种输出格式暂不支持')
    with output_path(cfg.output,stem or src.stem,fmt,cfg.max_length) as (out,final):
        if fmt in IMAGE_OUT and ext(src) in PICTURE:
            convert_image(src,out,fmt,px,image_quality,job)
        else:
            info=probe(src)
            cmd=['-i',src]
            if fmt in AUDIO_OUT:
                if not info['audio']:raise MediaError('源文件没有可提取的音轨')
                cmd+=['-map','0:a:0','-vn',*audio_codec(fmt,bitrate)]
            else:
                if not info['video']:raise MediaError('源文件没有视频画面')
                cmd+=['-map','0:V:0']
                if fmt=='gif':
                    vf=f'fps=12,scale=min({px or 800}\\,iw):-1:flags=lanczos,split[x][z];[x]palettegen[p];[z][p]paletteuse'
                    cmd+=['-an','-vf',vf,'-loop','0']
                elif fmt in IMAGE_OUT:
                    cmd+=['-frames:v','1','-an']
                else:
                    vf='scale=ceil(iw/2)*2:ceil(ih/2)*2'
                    if px:vf=f'scale=w=min({px}\\,iw):h=min({px}\\,ih):force_original_aspect_ratio=decrease:force_divisible_by=2'
                    cmd+=['-map','0:a:0?','-vf',vf,*video_codec(fmt,quality),*audio_codec(fmt,bitrate)]
                    if fmt in ('mp4','mov','m4v'):cmd+=['-movflags','+faststart']
            run_ff(cmd+metadata(cfg)+[out],job,info['duration'],'格式转换')
        job.check()
    return final

def read_text(path):
    buf=Path(path).read_bytes()
    for encoding in ('utf-8-sig','utf-16' if buf.startswith((b'\xff\xfe',b'\xfe\xff')) else 'gb18030','big5','cp1252'):
        try:return buf.decode(encoding)
        except UnicodeError:continue
    return buf.decode('utf-8','replace')

def subtitle_rows(path,duration=0):
    """Import subtitle cues or split an untimed transcript proportionally."""
    s=read_text(path).replace('\r','').strip()
    from .core import parse_time
    hits=re.findall(r'(?m)^[ \t]*([\d:,\.]+)\s*-->\s*([\d:,\.]+)[^\n]*\n((?:(?!\n\n).)+)',s,re.S)
    if hits:
        return [{'start':parse_time(a),'end':parse_time(b),'text':re.sub('<[^>]*>','',t).strip(),'speaker':''} for a,b,t in hits]
    if ext(path) in ('ass','ssa'):
        rows=[]
        for line in s.splitlines():
            if line.startswith('Dialogue:'):
                a=line.split(',',9)
                if len(a)==10:rows.append(dict(start=parse_time(a[1]),end=parse_time(a[2]),text=re.sub(r'\{[^}]*\}','',a[-1]).replace('\\N','\n'),speaker=a[4]))
        if rows:return rows
    if ext(path)=='lrc':
        hits=re.findall(r'(?m)^\[(\d+:\d+(?:\.\d+)?)\](.*)$',s)
        if hits:return [dict(start=parse_time(t),end=parse_time(hits[i+1][0]) if i+1<len(hits) else duration or parse_time(t)+3,text=v,speaker='') for i,(t,v) in enumerate(hits)]
    lines=[l.strip() for l in s.splitlines() if l.strip()]
    if not lines:raise MediaError('字幕文件为空')
    dt=(duration or len(lines)*3)/len(lines)
    return [dict(start=i*dt,end=(i+1)*dt,text=t,speaker='') for i,t in enumerate(lines)]

def render_subtitles(rows,fmt='srt',names=True,times=False):
    fmt=fmt.lower().strip('.')
    if fmt=='json':return json.dumps(rows,ensure_ascii=False,indent=2)
    out=[]
    if fmt=='vtt':out=['WEBVTT','']
    if fmt=='ass':
        out=['[Script Info]','ScriptType: v4.00+','PlayResX: 1280','PlayResY: 720','','[V4+ Styles]',
        'Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding',
        'Style: Default,Microsoft YaHei,38,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,2,1,2,20,20,28,1','',
        '[Events]','Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text']
    for i,r in enumerate(rows,1):
        a,b,t=float(r['start']),float(r['end']),r['text'].strip()
        if not 0<=a<b: raise ValueError(f'第 {i} 段时间无效')
        sp=r.get('speaker','').strip() if names else ''
        msg=(sp+'：' if sp else '')+t
        if fmt in ('srt','vtt'):
            sep=',' if fmt=='srt' else '.'
            out.extend([str(i),fmt_time(a,True,sep)+' --> '+fmt_time(b,True,sep),msg,''])
        elif fmt=='ass':
            t2=msg.replace('\n','\\N')
            out.append(f'Dialogue: 0,{fmt_time(a,True)[:-1]},{fmt_time(b,True)[:-1]},Default,,0,0,0,,{t2}')
        elif fmt=='lrc':out.append(f'[{int(a//60):02d}:{a%60:05.2f}]'+msg.replace('\n',' '))
        else:out.append((f'[{fmt_time(a)}] ' if times else '')+msg)
    return '\n'.join(out)+'\n'
