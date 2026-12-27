"""Read public, pre-rendered post data without evaluating site scripts or logging page state."""
from __future__ import annotations
import json,re,html
from urllib.parse import unquote,urlsplit,urljoin
from .core import safe_name
from .discovery import checked,make_resource,suffix_of,best_height,DiscoveryError

SUPPORTED=('kuaishou.com','kwai.com','xiaohongshu.com','xhslink.com','douyin.com','tiktok.com','weibo.com','weibo.cn')
def domain(host,key):return host==key or host.endswith('.'+key)
def resembles_embed(url):
    parts=urlsplit(url);host=(parts.hostname or '').casefold()
    if host in ('player.vimeo.com','player.bilibili.com','www.youtube-nocookie.com','www.dailymotion.com') and any(k in parts.path for k in ('/video/','/embed/','player.html')):return True
    return (domain(host,'youtube.com') and parts.path.startswith(('/embed/','/watch'))) or parts.path.endswith(('.html','.htm','.php'))

def public_state(body):
    # JSON in the public HTML response only. No script execution, browser storage, or API calls.
    candidates=[]
    for m in re.finditer(r'<script\b[^>]*\bid\s*=\s*["\'](?:__NEXT_DATA__|RENDER_DATA|__UNIVERSAL_DATA_FOR_REHYDRATION__|SIGI_STATE)["\'][^>]*>\s*([^<]+)</script>',body,re.I):
        s=m[1].strip();candidates.append(unquote(s) if s.startswith('%') else s)
    for m in re.finditer(r'(?:window\.)?(?:__INITIAL_STATE__|__APOLLO_STATE__|_ROUTER_DATA|__PRELOADED_STATE__|__INIT_PROPS__)\s*=\s*(?=[{\[])',body):
        if len(candidates)>=12:break
        candidates.append(body[m.end():].split('</script>',1)[0].strip())
    for s in candidates[:12]:
        try:yield json.JSONDecoder().raw_decode(s)[0]
        except (ValueError,RecursionError):
            try:yield json.JSONDecoder().raw_decode(re.sub(r'([:\[,]\s*)undefined\s*(?=[,\]}])',r'\1null',s))[0]
            except (ValueError,RecursionError):pass

def objects(root,limit=25000):
    stack=[(root,0)]
    for _ in range(limit):
        if not stack:break
        current,depth=stack.pop()
        if depth>22:continue
        if isinstance(current,dict):
            yield current
            stack.extend((v,depth+1) for v in reversed(list(current.values())[:2000]) if isinstance(v,(dict,list)))
        elif isinstance(current,list):stack.extend((v,depth+1) for v in reversed(current[:2000]) if isinstance(v,(dict,list)))

def first(data,*names):
    if isinstance(data,dict):
        for name in names:
            obj=data.get(name)
            if obj is not None and obj!='':return obj
    return ''

def address(value,base,depth=0):
    if not value or depth>5:return ''
    if isinstance(value,list):
        for v in value[:10]:
            url=address(v,base,depth+1)
            if url:return url
    if isinstance(value,dict):
        return address(first(value,'url','urlDefault','urlPre','url_list','urlList','src','originUrl','masterUrl','imageUrl'),base,depth+1)
    if isinstance(value,str) and value.startswith(('http://','https://','//')):
        try:return checked(urljoin(base,html.unescape(value)))
        except (TypeError,ValueError,DiscoveryError):pass
    return ''

def number(v):
    try:return min(2147483647,max(0,int(float(v))))
    except (ValueError,TypeError,OverflowError):return 0

def bili_parts(url,cfg,job):
    """Use titles supplied by the public page for flat multi-part entries."""
    from .discovery import get_text,Resource
    u=urlsplit(url)
    if u.hostname not in ('www.bilibili.com','bilibili.com','m.bilibili.com'):return []
    m=re.fullmatch(r'/video/(BV[\w]+|av\d+)/?',u.path,re.I)
    if not m:return []
    ident=m[1]
    base='https://www.bilibili.com/video/'+ident
    with cfg.session() as s,s.get(base+'/',stream=True,timeout=(6,10)) as r:
        r.raise_for_status()
        body=get_text(r,4_000_000)
    job.check()
    for state in public_state(body):
        if not isinstance(state,dict):continue
        info=state.get('videoData') or {}
        if not isinstance(info,dict):continue
        if ident not in (info.get('bvid'),'av'+str(info.get('aid'))):continue
        pages=info.get('pages')
        if not isinstance(pages,list) or len(pages)<2:continue
        title=safe_name(info.get('title') or ident)
        results=[]
        for i,part in enumerate(pages,1):
            if not isinstance(part,dict):continue
            idx=number(part.get('page') or i)
            if idx<1:continue
            name=safe_name(part.get('part') or f'{title} P{idx:02d}')
            cover=address(part.get('first_frame') or info.get('pic'),base)
            results.append(Resource(base+'?p='+str(idx),name,'listing',thumbnail=cover,
                duration=number(part.get('duration')),group=title,number=idx))
        return results
    return []

def parse_posts(body,url,quality='1080p',playlist=False):
    host=urlsplit(url).hostname or ''
    if not any(domain(host,h) for h in SUPPORTED):return []
    slug=urlsplit(url).path.strip('/').split('/')[-1]
    rows=[];seen=set()
    for state in public_state(body):
        for post in objects(state):
            identifier=str(first(post,'noteId','awemeId','aweme_id','photoId','id','mid','itemId','videoId'))
            if not identifier or len(identifier)>128:continue
            if not playlist and re.fullmatch(r'[\w-]{8,}',slug) and slug not in ('discovery','short-video') and slug!=identifier:continue
            video=first(post,'video','videoResource','videoInfo','media_info')
            if not isinstance(video,dict):video=post
            caption=first(post,'title','desc','caption','description','text_raw','text')
            title=safe_name((caption[:160] if isinstance(caption,str) else '') or identifier)
            cover=address(first(post,'cover','coverUrl','poster','posterUrl','thumbnailUrl') or first(video,'cover','poster','coverUrl','originCover'),url)
            duration=number(first(video,'duration','durationMs') or first(post,'duration'))
            if duration>1000:duration/=1000
            options={}
            def add_video(value,height=0,fmt='',size=0):
                link=address(value,url)
                if not link or link in options or resembles_embed(link):return
                suffix=suffix_of(link) or ('m3u8' if 'hls' in str(fmt).lower() else 'mp4')
                if suffix not in ('mp4','webm','mov','flv','m3u8','mpd','m4v'):return
                options[link]=dict(url=link,kind='video',height=number(height),ext=suffix,id=str(len(options)+1),size=number(size),label=str(fmt or '')[:45])
            add_video(first(video,'playAddr','play_addr','playUrl','play_url','playURL','mainMvUrls','photoUrl','videoUrl','stream_url_hd','stream_url','masterUrl'),first(video,'height','videoHeight'))
            groups=[video.get(k) for k in ('stream','manifest','videoResource','bitRate','bit_rate','playInfo','h264','h265','media','video_list') if video.get(k)]
            for group in groups:
                for stream in objects(group,650):
                    if any(k in stream for k in ('masterUrl','playAddr','play_addr','playUrl','play_url','videoUrl','mainMvUrls','url','baseUrl')):
                        add_video(first(stream,'masterUrl','playAddr','play_addr','playUrl','play_url','videoUrl','mainMvUrls','url','baseUrl'),
                                  first(stream,'height','videoHeight','Height') or first(first(stream,'play_addr','playAddr'),'height'),
                                  first(stream,'qualityType','qualityLabel','quality','gearName','type','format'),first(stream,'size','dataSize'))
            if options:
                variants=list(options.values());best=best_height(variants,quality);key=best['url']
                if key not in seen:
                    seen.update(options)
                    item=make_resource(key,title,origin=url,duration=duration,thumbnail=cover,desc=str(caption or '')[:4000])
                    item.suffix=best['ext'];item.size=best['size']
                    if len(variants)>1 and all(x['ext'] not in ('mpd','m3u8') for x in variants):item.variants=variants
                    if item.suffix in ('mpd','m3u8'):item.engine='manifest'
                    rows.append(item)
            pics=first(post,'imageList','images','image_list','pictures','pics')
            if not pics and isinstance(post.get('imagePost'),dict):pics=post['imagePost'].get('images')
            if isinstance(pics,list):
                for i,image in enumerate(pics[:400],1):
                    loc=first(image,'displayImage','imageURL','large','original','urlDefault') or image
                    link=address(loc,url)
                    if not link or link in seen:continue
                    seen.add(link)
                    row=make_resource(link,f'{title} {i:02d}',origin=url,thumbnail=link,desc=str(caption or '')[:4000])
                    row.kind='image';row.suffix=suffix_of(link) or 'jpg';row.group=title;row.number=i
                    rows.append(row)
            if len(rows)>=1000:break
    if playlist or len(rows)>1:
        for i,r in enumerate(rows,1):
            if not r.group:r.group=host
            r.number=i
    return rows
