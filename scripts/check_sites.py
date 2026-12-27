"""Public-page compatibility audit. Resolves metadata only, no authentication, no media downloads."""
from __future__ import annotations
from pathlib import Path
import subprocess,json,sys,os,concurrent.futures,time
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
sites={
    '哔哩哔哩':'https://www.bilibili.com/video/BV1nK4y1Q7NK/',
    '抖音':'https://www.douyin.com/video/7494578413089459493',
    '小红书':'https://www.xiaohongshu.com/explore/6411cf99000000001300b6d9',
    '微博':'https://weibo.com/7827771738/N4xlMvjhI',
    '快手作品':'https://www.kuaishou.com/short-video/3x738e29pqt8k4w',
    '快手第二条':'https://www.kuaishou.com/short-video/3x2cvn2u7fq8k8s',
    '哔哩哔哩分P列表':'https://www.bilibili.com/video/BV1bK411W797',
    '哔哩哔哩主页':'https://space.bilibili.com/2/video',
    '抖音短片':'https://www.douyin.com/video/6967592866732920044',
    '小红书笔记':'https://www.xiaohongshu.com/discovery/item/674051740000000007027a15',
    '微信视频号入口':'https://channels.weixin.qq.com/',
    '抖音校园短链':'https://v.douyin.com/NnVrRmaJ99M/',
    '抖音第二条短链':'https://v.douyin.com/4xPoAszc8NI/',
    '快手校园短链':'https://v.kuaishou.com/uIKi47',
    '小红书分享短链':'https://xhslink.com/o/1WiQ1QI6Uc0',
    'YouTube':'https://www.youtube.com/watch?v=jNQXAC9IVRw',
    'YouTube 第二条':'https://www.youtube.com/watch?v=aqz-KE-bpKQ',
    'YouTube 频道':'https://www.youtube.com/@NASA/videos',
    'YouTube 列表':'https://www.youtube.com/playlist?list=PL590L5WQmH8fJ54F369BLDSqIwcs-TCfs',
    'TikTok':'https://www.tiktok.com/@leenabhushan/video/6748451240264420610',
    'Instagram':'https://www.instagram.com/reel/Chunk8-jurw/',
    'X':'https://x.com/BTNBrentYarina/status/705235433198714880',
    'X 第二条':'https://x.com/LisPower1/status/1001551623938805763',
    'Facebook 新闻':'https://www.facebook.com/cnn/videos/10155529876156509/',
    'Vimeo 样例':'https://vimeo.com/76979871',
    'Facebook':'https://www.facebook.com/video.php?v=637842556329505',
    'Vimeo':'https://vimeo.com/56015672',
    'Twitch':'https://www.twitch.tv/videos/6528877',
    'MDN 公共样片':'https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4',
}
if __name__=='__main__' and len(sys.argv)>1:
    from flowfetch.resolve import inspect_url,yt_matches
    from flowfetch.discovery import http_error
    from flowfetch.core import Settings,Job
    n=sys.argv[1]
    url=sites[n]
    out={'name':n,'url':url,'handler':yt_matches(url) or '通用网页','media':0,'images':0,'error':''}
    try:
        data=inspect_url(url,Settings(),Job(),limit=4,playlist=any(x in n for x in ('列表','频道','主页')))
        out['listing']=sum(i.engine=='listing' for i in data)
        out['subtitle_languages']=max([len(i.captions) for i in data]+[0])
        out['live']=sum(i.live for i in data)
        out['media']=sum(i.kind in ('video','audio') for i in data)
        out['images']=sum(i.kind=='image' for i in data)
        out['engines']=sorted({r.engine for r in data})
        out['available']=sorted({v.get('height',0) for i in data for v in i.variants if v.get('height')})
    except Exception as ex:out['error']=http_error(ex)[:135]
    print(json.dumps(out))
elif __name__=='__main__':
    def f(pair):
        name,url=pair
        try:
            r=subprocess.run([sys.executable,str(Path(__file__).resolve()),name],cwd=root,
                env={**os.environ,'PYTHONUTF8':'1'},capture_output=True,timeout=85)
            out=json.loads(r.stdout.decode('utf-8').splitlines()[-1])
        except subprocess.TimeoutExpired:out={'name':name,'url':url,'error':'超时，未验证'}
        except Exception as e:out={'name':name,'url':url,'error':'无法获取解析器结果'}
        print(name, out.get('handler'),out.get('media'),out.get('error',''),flush=True)
        return out
    with concurrent.futures.ThreadPoolExecutor(3) as ex:result=list(ex.map(f,sites.items()))
    dest=root/'.work/logs/sites.json'
    dest.parent.mkdir(exist_ok=True,parents=True)
    dest.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
