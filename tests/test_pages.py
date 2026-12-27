from pathlib import Path
from types import SimpleNamespace
import json,urllib.parse,shutil,io
import pytest
from flowfetch.public_pages import parse_posts,resembles_embed
from flowfetch.discovery import *
from flowfetch.resolve import inspect_url
from flowfetch.downloads import Choice,download
from flowfetch.media import probe,subtitle_rows
from test_extended import serve
from conftest import ff

def test_public_metadata():
    for site,kind,typ in [('www.douyin.com','video','RENDER_DATA'),('www.tiktok.com','video','__UNIVERSAL_DATA_FOR_REHYDRATION__'),('www.kuaishou.com','short-video','__APOLLO_STATE__'),('www.xiaohongshu.com','explore','__INITIAL_STATE__')]:
        index='1234567890123456789';url='https://'+site+'/'+kind+'/'+index
        media={'id':index,'title':'公开教学测试','video':{'duration':4000,'media':{'stream':{'h264':[
            dict(masterUrl='https://files.test/low.mp4',height=240,size=1500),
            dict(masterUrl='https://files.test/standard.mp4',height=720,size=18000),
            dict(masterUrl='https://files.test/hd.mp4',height=1080,size=42000)
        ]}}},'imageList':[{'urlDefault':'https://files.test/01.webp'},{'urlDefault':'https://files.test/02.jpg'}]}
        d=json.dumps({'data':media})
        body=f'<script>window.{typ}={d};</script>' if typ in ('__APOLLO_STATE__','__INITIAL_STATE__') else f'<script id="{typ}">{urllib.parse.quote(d) if typ=="RENDER_DATA" else d}</script>'
        data=parse_posts(body,url,'720p')
        assert len(data)==3 and data[0].url.endswith('/standard.mp4')
        assert data[0].duration==4 and len(data[0].variants)==3
        assert [i.kind for i in data]==['video','image','image']
        assert parse_posts(body,url+'1','720p')==[]
    assert parse_posts('<script>window.__INITIAL_STATE__={"id":12345678,"video":{"playAddr":"file:///a.mov"}}</script>','https://www.douyin.com/video/12345678')==[]
    assert resembles_embed('https://player.vimeo.com/video/9999')

def test_common_share_forms():
    index='22334455000000'
    for host,info in [
        ('www.kuaishou.com',{'photoId':index,'mainMvUrls':[{'url':'https://example.test/post.mp4'}]}),
        ('www.douyin.com',{'aweme_id':index,'video':{'play_addr':{'url_list':['https://example.test/post.mp4']}}}),
        ('www.xiaohongshu.com',{'noteId':index,'video':{'media':{'stream':{'h264':[dict(masterUrl='https://example.test/post.mp4',height=720)]}}}}),
        ('www.tiktok.com',{'id':index,'video':{'playAddr':'https://example.test/post.mp4'}})]:
        html='<script>window.__INITIAL_STATE__='+json.dumps({'items':[info]})+';</script>'
        out=parse_posts(html,f'https://{host}/post/{index}')
        assert len(out)==1 and out[0].url.endswith('post.mp4')

def test_real_multiepisode_job(cfg,media,tmp_path):
    site=tmp_path/'page';site.mkdir()
    shutil.copyfile(media/'短片 sample.mp4',site/'source.mp4')
    for lang in ('first','second'):
        (site/(lang+'.srt')).write_text('1\n00:00:00,200 --> 00:00:02,400\n'+lang+'\n','utf8')
        for h in [240,360]:
            ff(['-i',site/'source.mp4','-vf','scale=-2:'+str(h),'-g','25','-c:v','libx264','-preset','ultrafast','-c:a','aac','-hls_time','1','-hls_list_size','0',site/f'{lang}-{h}.m3u8'])
        (site/(lang+'.m3u8')).write_text('#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=500000,RESOLUTION=426x240\n'+lang+'-240.m3u8\n#EXT-X-STREAM-INF:BANDWIDTH=900000,RESOLUTION=640x360\n'+lang+'-360.m3u8\n')
    (site/'index.html').write_text('<title>课程</title><video src="first.m3u8" title="课程上"><track src="first.srt" srclang="zh"></video><video src="second.m3u8" title="课程下"><track src="second.srt" srclang="zh"></video><link rel="icon" href="favicon.ico"><img src="favicon.ico">','utf8')
    (site/'gone.html').write_text('<title>你访问的页面不见了</title><img src="placeholder.png">','utf8')
    with serve(site) as url:
        cfg.numbered=True
        items=inspect_url(url+'index.html',cfg,playlist=True)
        assert len(items)==2
        for i,(item,expected) in enumerate(zip(items,['first','second'])):
            file=download(item,cfg,opt=Choice(quality='240p' if not i else '360p'))
            cap=download(item,cfg,opt=Choice(kind='subtitle',caption='zh'))
            assert file.name.startswith('00'+str(i+1)) and cap.parent==file.parent
            info=probe(file)
            assert info['audio'] and info['height']==[240,360][i] and abs(info['duration']-4)<.3
            assert subtitle_rows(cap)[0]['text']==expected
        with pytest.raises(DiscoveryError,match='失效'):inspect_url(url+'gone.html',cfg,mode='page')

def test_reject_embed_and_favicon():
    p=PageMedia('https://vimeo.com/007')
    p.feed('<meta property="og:video" content="https://player.vimeo.com/video/007"><img src="/favicon.ico">')
    assert not p.results() and p.embeds==['https://player.vimeo.com/video/007']
