"""Verify only separate, silent video representations of Blender Foundation's CC BY open movie."""
from pathlib import Path
import sys,hashlib,time,json
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from flowfetch.resolve import inspect_url
from flowfetch.downloads import download,Choice
from flowfetch.core import Settings,Job
from flowfetch.discovery import http_error
from flowfetch.media import probe,run_ff

urls={'BV1Zs411o7Ee':'https://www.bilibili.com/video/BV1Zs411o7Ee/',
      'BV1Fb4111732':'https://www.bilibili.com/video/BV1Fb4111732/',
      'BV15z4y1U7HS':'https://www.bilibili.com/video/BV15z4y1U7HS/'}
def verify(key,quality=360):
    url=urls[key]
    rootdir=root/'.work/network'
    rootdir.mkdir(exist_ok=True,parents=True)
    cfg=Settings(output=str(rootdir))
    entry={'sample':'哔哩哔哩 · '+key,'url':url,'kind':'video','ok':False,'attribution':'Big Buck Bunny · Blender Foundation · CC BY 3.0 · 仅画面',
        'license_source':'https://peach.blender.org/about/'}
    then=time.monotonic()
    try:
        item=inspect_url(url,cfg,limit=1)[0]
        assert item.engine=='yt' and 'big buck bunny' in item.title.lower()
        vs=[v for v in item.variants if v['kind']=='video' and v['has_audio'] is False]
        selected=min([v for v in vs if v['height']==quality],key=lambda v:v['size'] or 2**50)
        entry.update(variant=selected['id'],available=sorted(set(v['height'] for v in vs)),selected=quality)
        print('Video only',entry,flush=True)
        step=time.monotonic()
        file=download(item,cfg,Job(),opt=Choice(kind='video',title='Blender Foundation - Big Buck Bunny - CC BY 3.0 - Video only '+key,
                  variant=selected['id'],video_only=True,allow_live=False))
        end=time.monotonic()
        info=probe(file)
        size=file.stat().st_size
        assert not info['audio'] and len(info['video'])==1
        assert info['height']==quality and abs(info['duration']-item.duration)<2
        run_ff(['-xerror','-i',file,'-f','null','-'],Job(),info['duration'],'检查解码')
        entry.update(size=size,elapsed=round(end-then,3),download_seconds=round(end-step,3),effective_kib_per_sec=round(size/1024/(end-step),1),
            width=info['width'],height=info['height'],audio=0,video=1,duration=info['duration'],sha256=hashlib.sha256(file.read_bytes()).hexdigest(),ok=True)
    except Exception as e:
        entry['error']=http_error(e) or type(e).__name__
    print(entry,flush=True)
    (rootdir/f'{key}-{quality}.json').write_text(json.dumps(entry,ensure_ascii=False,indent=2),'utf8')
    return entry
if __name__=='__main__':
    verify(sys.argv[1] if len(sys.argv)>1 else next(iter(urls)), int(sys.argv[2]) if len(sys.argv)>2 else 360)
