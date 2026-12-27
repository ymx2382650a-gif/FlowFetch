"""Download two explicitly video-only, CC BY Blender movie entries by title from one public playlist."""
from pathlib import Path
import sys,hashlib,time,json
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from flowfetch.resolve import inspect_url,expand
from flowfetch.downloads import download,Choice
from flowfetch.core import Settings,Job
from flowfetch.discovery import http_error
from flowfetch.media import probe,run_ff

url='https://www.bilibili.com/video/BV1VY411d7mc/'
works=[
    ('Elephants Dream',360,'Orange Open Movie Project · Blender Foundation / Netherlands Media Art Institute · CC BY 2.5','https://orange.blender.org/press/'),
    ('Big Buck Bunny',480,'Blender Foundation · CC BY 3.0','https://peach.blender.org/about/')
]
def main():
    rootdir=root/'.work/network'
    cfg=Settings(output=str(rootdir/'合集测试'),by_list=True,numbered=True)
    items=inspect_url(url,cfg,playlist=True,limit=30)
    print('Entries',len(items),flush=True)
    report=[]
    paths=[]
    for title,quality,credit,link in works:
        item=next(x for x in items if x.title.casefold().startswith(title.casefold()))
        entry=dict(sample='哔哩哔哩 · 合集 P'+str(item.number),url=item.url,kind='video',title=title,
                   attribution=title+' · '+credit+' · 仅画面',license_source=link,ok=False,group=item.group,count=len(items))
        try:
            start=time.monotonic()
            data=expand(item,cfg,Job())
            assert data.engine=='yt' and title.casefold() in data.title.casefold()
            vs=[v for v in data.variants if v['kind']=='video' and v.get('has_audio') is False]
            best=min(vs,key=lambda r:(abs(quality-r['height']),r['size'] or 2**50))
            entry.update(available=sorted(set(r['height'] for r in vs)),selected=best['height'],variant=best['id'])
            print('Testing',entry['sample'],title,entry['selected'],flush=True)
            t=time.monotonic()
            path=download(data,cfg,opt=Choice(kind='video',variant=best['id'],video_only=True,allow_live=False,title=item.title))
            end=time.monotonic()
            size=path.stat().st_size
            info=probe(path)
            assert path.name.startswith(f'{item.number:03}') and path.parent.name==item.group
            assert not info['audio'] and len(info['video'])==1 and info['height']==best['height'] and abs(info['duration']-data.duration)<2
            run_ff(['-xerror','-i',path,'-f','null','-'],Job(),info['duration'],'检查整段视频')
            entry.update(size=size,elapsed=round(end-start,3),download_seconds=round(end-t,3),effective_kib_per_sec=round(size/1024/(end-t),1),
                width=info['width'],height=info['height'],duration=info['duration'],video=1,audio=0,sha256=hashlib.sha256(path.read_bytes()).hexdigest(),ok=True)
            paths.append(path)
        except Exception as e:entry.update(error=http_error(e) or type(e).__name__)
        report.append(entry)
        (rootdir/'playlist.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf8')
        print(entry,flush=True)
    assert len(paths)==2 and paths[0].parent==paths[1].parent and paths[0]!=paths[1]

if __name__=='__main__':main()
