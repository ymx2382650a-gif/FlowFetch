"""Check three public license pages. Fetch only the expected Flickr images and one silent WebM."""
from pathlib import Path
from urllib.parse import urlsplit
import sys,hashlib,time,json,concurrent.futures
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from flowfetch.resolve import inspect_url
from flowfetch.downloads import download,Choice
from flowfetch.core import Settings,Job
from flowfetch.discovery import http_error
from flowfetch.media import probe,open_image,run_ff

samples=[
    ('Flickr · AS11-40-5903','https://www.flickr.com/photos/projectapolloarchive/22078734751/','live.staticflickr.com','22078734751_','Project Apollo Archive · Public Domain'),
    ('Flickr · Small White Flowers','https://www.flickr.com/photos/image-catalog/17770108413/','live.staticflickr.com','17770108413_','Image Catalog · CC0'),
    ('Wikimedia Commons · Bounce-ball','https://commons.wikimedia.org/wiki/File:Bounce-ball.webm','upload.wikimedia.org','/Bounce-ball.webm','Thecd3m · CC BY-SA 4.0'),
]
dest=root/'.work/network'
def check(case):
    title,url,domain,token,credit=case
    entry=dict(sample=title,url=url,attribution=credit,ok=False)
    try:
        cfg=Settings(output=str(dest))
        start=time.monotonic()
        data=inspect_url(url,cfg,limit=10)
        item=next(i for i in data if urlsplit(i.url).hostname==domain and token in urlsplit(i.url).path)
        assert all(urlsplit(v['url']).hostname==domain and token in urlsplit(v['url']).path for v in item.variants)
        step=time.monotonic()
        output=download(item,cfg,opt=Choice(allow_live=False))
        end=time.monotonic()
        size=output.stat().st_size
        entry.update(found=len(data),kind=item.kind,engine=item.engine,size=size,elapsed=round(end-start,3),download_seconds=round(end-step,3),
            effective_kib_per_sec=round(size/1024/(end-step),1),sha256=hashlib.sha256(output.read_bytes()).hexdigest())
        if item.kind=='image':
            with open_image(output) as im:
                im.load()
                assert im.width>512 and im.height>400
                entry.update(width=im.width,height=im.height)
        else:
            data=probe(output)
            assert data['video'] and not data['audio'] and abs(data['duration']-3.2)<.2
            run_ff(['-i',output,'-f','null','-'],Job(),data['duration'],'检查解码')
            entry.update(width=data['width'],height=data['height'],duration=data['duration'],audio=0,video=1,
                         available=sorted({r['height'] for r in item.variants}))
        entry['ok']=True
    except Exception as e:entry.update(error=http_error(e) or type(e).__name__)
    print(entry,flush=True)
    return entry

if __name__=='__main__':
    dest.mkdir(parents=True,exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor(3) as w:rows=list(w.map(check,samples))
    (dest/'pages.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),'utf8')
