"""Direct network checks for explicitly CC0 demonstration files, plus decode of the saved file."""
from pathlib import Path
import time,json,sys,hashlib,tempfile
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from flowfetch.core import Settings,Job
from flowfetch.media import probe,open_image,run_ff
from flowfetch.discovery import http_error
from flowfetch.downloads import download
from flowfetch.resolve import inspect_url

files=['cc0-videos/flower.mp4','cc0-videos/flower.webm','cc0-audio/t-rex-roar.mp3','cc0-images/grapefruit-slice-332-332.jpg']
dest=root/'.work/network'
dest.mkdir(exist_ok=True,parents=True)
if __name__=='__main__':
    results=[]
    for name in files:
        url='https://interactive-examples.mdn.mozilla.net/media/'+name
        info={'sample':name,'url':url,'ok':False}
        start=time.monotonic()
        try:
            cfg=Settings(output=str(dest))
            items=inspect_url(url,cfg)
            assert len(items)==1
            item=items[0]
            step=time.monotonic()
            result=download(item,cfg)
            stop=time.monotonic()
            size=result.stat().st_size
            info.update(size=size,kind=item.kind,elapsed=round(stop-start,3),download_seconds=round(stop-step,3),
                effective_kib_per_sec=round(size/1024/(stop-step),1),sha256=hashlib.sha256(result.read_bytes()).hexdigest())
            if item.kind=='image':
                with open_image(result) as im:
                    im.load()
                    info.update(width=im.width,height=im.height)
            else:
                data=probe(result)
                assert data['duration']>.05 and data['audio']
                run_ff(['-i',result,'-f','null','-'],Job(),data['duration'],'检查解码')
                info.update(duration=data['duration'],width=data['width'],height=data['height'],
                            video=len(data['video']),audio=len(data['audio']))
            info['ok']=True
        except Exception as e:info['error']=http_error(e)
        results.append(info)
        print(info,flush=True)
        (dest/'audit.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),'utf8')
