from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from functools import partial
from pathlib import Path
import socket,threading,time,shutil,contextlib
import pytest
from conftest import ff
from flowfetch.core import *
from flowfetch.discovery import *
from flowfetch.downloads import *
from flowfetch.resolve import inspect_url, as_resource,yt_matches,yt_inspect

class TestSite(SimpleHTTPRequestHandler):
    __test__=False
    def log_message(self,*args): pass
    def do_GET(self):
        if self.path=='/cut.mp4':
            data=(Path(self.directory)/'test.mp4').read_bytes()*3
            pos=int(self.headers.get('Range','bytes=0-').split('=')[1].strip('-'))
            self.send_response(206 if pos else 200)
            self.send_header('Content-Type','video/mp4')
            self.send_header('Content-Length',str(len(data)-pos))
            if pos:self.send_header('Content-Range',f'bytes {pos}-{len(data)-1}/{len(data)}')
            self.end_headers()
            self.wfile.write(data[pos:] if pos else data[:70000])
            self.close_connection=True
        elif self.path=='/fake.mp4':
            self.send_response(200);self.send_header('Content-Type','text/html');self.end_headers();self.wfile.write(b'<html><h1>Oops!</h1></html>')
        else:
            with contextlib.suppress(ConnectionResetError,BrokenPipeError,ConnectionAbortedError):
                super().do_GET()

@pytest.fixture(scope='module')
def site(media):
    shutil.copyfile(media/'短片 sample.mp4',media/'test.mp4')
    shutil.copyfile(media/'印记.png',media/'poster.png')
    (media/'demo.html').write_text('<!doctype html><html><head><meta charset="utf-8"><title>我的实验</title><meta name="description" content="教学素材"></head><body><video controls poster="poster.png" src="test.mp4"><track src="subtitle.srt" srclang="zh"></video><audio src="audio.wav"></audio><img src="poster.png"></body></html>','utf8')
    (media/'list.html').write_text('<html><title>课程合集</title><a href="test.mp4" title="第一课">1</a><a href="intro.mp4" title="第二课">2</a></html>','utf-8')
    (media/'sub.html').write_text('<html><video src="test.mp4"><track kind="subtitles" src="subtitle.srt" srclang="zh"></video></html>','utf-8')
    (media/'protect.m3u8').write_text('#EXTM3U\n#EXT-X-KEY:METHOD=SAMPLE-AES,URI="test.key"\n#EXTINF:4,\na.ts\n#EXT-X-ENDLIST')
    ff(['-i',media/'test.mp4','-g','25','-c:v','libx264','-c:a','aac','-hls_time','1','-hls_list_size','0','-hls_segment_filename',media/'seg%02d.ts',media/'test.m3u8'])
    (media/'master.m3u8').write_text('#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=350000,RESOLUTION=320x180\n/test.m3u8\n')
    ff(['-i',media/'test.mp4','-codec','copy','-f','dash','-seg_duration','1',(media/'example.mpd').as_posix()])
    server=ThreadingHTTPServer(('127.0.0.1',0),partial(TestSite,directory=str(media)))
    worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
    yield f'http://127.0.0.1:{server.server_port}/'
    server.shutdown();server.server_close();worker.join()

def test_links():
    assert split_links('我的视频 https://test.invalid/abc，打开应用\n https://test.invalid/abc\nhttps://test.invalid/def')==['https://test.invalid/abc','https://test.invalid/def']
    with pytest.raises(DiscoveryError):split_links('\n'.join(f'https://sample.test/{i}' for i in range(31)))
    for bad in ['javascript:1','file:///data','http://a:b@host/','https:///test','http://a\nlocalhost']:
        with pytest.raises(DiscoveryError):checked(bad)

def test_basic(site,cfg,media):
    res=inspect_url(site+'test.mp4',cfg)[0]
    assert res.engine=='direct' and res.size==(media/'test.mp4').stat().st_size
    p=download(res,cfg);q=download(res,cfg)
    assert q!=p and p.read_bytes()==(media/'test.mp4').read_bytes()==q.read_bytes()
    audio=download(res,cfg,opt=Choice(kind='audio'))
    assert not probe(audio)['video'] and probe(audio)['audio']
    pic=download(inspect_url(site+'poster.png',cfg)[0],cfg)
    assert pic.read_bytes()==(media/'poster.png').read_bytes()
    s=download(inspect_url(site+'subtitle.srt',cfg)[0],cfg)
    assert len(subtitle_rows(s))==2

def test_web(site,cfg):
    data=inspect_url(site+'demo.html',cfg)
    assert [r.kind for r in data]==['video','audio','image']
    assert data[0].title=='我的实验'
    desc=download(data[0],cfg,opt=Choice('description'))
    assert desc.read_text('utf-8')=='教学素材'
    res=inspect_url(site+'sub.html',cfg)[0]
    assert 'zh' in res.captions
    p=download(res,cfg,opt=Choice('subtitle',caption='zh',subtitle_fmt='vtt'))
    assert p.read_text('utf8').startswith('WEBVTT')
    items=inspect_url(site+'list.html',cfg,playlist=True)
    cfg.numbered=True
    assert len(items)==2
    outputs=[download(r,cfg) for r in items]
    assert outputs[1].name.startswith('002') and outputs[0].parent.name=='课程合集'
    assert len(inspect_url(site+'list.html',cfg,playlist=True,start=2,limit=1))==1

@pytest.mark.parametrize('url',['test.m3u8','master.m3u8','example.mpd'])
def test_manifest(site,cfg,url):
    item=inspect_url(site+url,cfg)[0]
    assert item.engine=='manifest' and not item.live
    p=download(item,cfg)
    info=probe(p)
    assert p.suffix=='.mp4' and info['audio'] and info['video'] and abs(info['duration']-4)<.3

def test_online_safety(site,cfg):
    with pytest.raises(Protected):inspect_url(site+'protect.m3u8',cfg)
    with pytest.raises(Protected):parse_manifest(Resource(site+'x',suffix='mpd'),'<MPD><ContentProtection /></MPD>')
    with pytest.raises(DiscoveryError):download(make_resource(site+'fake.mp4'),cfg)
    assert not list(Path(cfg.output).glob('*.mp4'))

def test_resume(site,cfg,media):
    p=download(make_resource(site+'cut.mp4'),cfg)
    assert p.read_bytes()==(media/'test.mp4').read_bytes()*3

def test_video_engine(site,cfg):
    r=yt_inspect(site+'test.mp4',cfg,Job(),False,1,1)[0]
    assert r.engine=='yt'
    p=download(r,cfg)
    assert probe(p)['audio'] and probe(p)['video']

def test_routes():
    for url in ['https://www.bilibili.com/video/BV1nK4y1Q7NK','https://www.douyin.com/video/7494578413089459493','https://www.xiaohongshu.com/explore/66951b5800000000250046a1','https://www.youtube.com/watch?v=BaW_jenozKc','https://www.tiktok.com/@example/video/1234567890123456789']:
        assert yt_matches(url)
    test=as_resource(dict(title='视频',formats=[{'url':'https://example.com/a.mp4','vcodec':'h264','acodec':'aac','height':720,'language':'zh'}],subtitles={'en':[{'url':'https://example.com/cap.srt'}]}),'https://example.com')
    assert test.languages==['zh'] and test.variants[0]['height']==720 and 'en' in test.captions
