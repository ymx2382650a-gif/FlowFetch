from pathlib import Path
import json,time,os,subprocess,threading,contextlib,shutil,tempfile,io
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
import pytest
from conftest import ff
from flowfetch.core import *
from flowfetch.media import *
from flowfetch.editor import *
from flowfetch.discovery import *
from flowfetch.resolve import inspect_url
from flowfetch.downloads import *
from flowfetch.bridge import clean_request,read_packet,write_packet

class SafeHTTP(SimpleHTTPRequestHandler):
    def log_message(self,*a):pass
    def handle(self):
        with contextlib.suppress(ConnectionError):super().handle()

@contextlib.contextmanager
def serve(d):
    s=ThreadingHTTPServer(('127.0.0.1',0),partial(SafeHTTP,directory=str(d)))
    th=threading.Thread(target=s.serve_forever,daemon=True)
    th.start()
    try:yield f'http://127.0.0.1:{s.server_port}/'
    finally:s.shutdown();s.server_close();th.join()

def test_live(media,cfg,tmp_path):
    path=tmp_path/'stream'
    path.mkdir()
    source=media/'短片 sample.mp4'
    cmd=[exe('ffmpeg'),'-v','error','-nostdin','-y','-re','-stream_loop','-1','-i',str(source),
        '-c:v','libx264','-preset','veryfast','-g','25','-keyint_min','25','-sc_threshold','0','-c:a','aac',
        '-f','hls','-hls_time','1','-hls_list_size','9','-hls_flags','temp_file+independent_segments',
        '-hls_segment_filename','part%03d.ts','live.m3u8']
    proc=subprocess.Popen(cmd,cwd=path,creationflags=NO_WINDOW,stderr=subprocess.PIPE)
    try:
        for i in range(120):
            if (path/'part002.ts').exists():break
            if proc.poll() is not None:raise RuntimeError(proc.stderr.read())
            time.sleep(.1)
        assert (path/'live.m3u8').exists()
        with serve(path) as url,ThreadPoolExecutor(2) as pool:
            res=inspect_url(url+'live.m3u8',cfg)[0]
            assert res.live and not res.duration
            job=Job()
            manual=pool.submit(download,res,cfg,job,Choice(title='录制样本'))
            timed=pool.submit(download,res,cfg,Job(),Choice(seconds=2,title='两秒样本'))
            time.sleep(4.5)
            job.finish()
            p=manual.result(timeout=25)
            q=timed.result(timeout=15)
            assert 1.8<probe(p)['duration']<15 and probe(p)['audio']
            assert 1.8<probe(q)['duration']<2.5 and probe(q)['audio']
            assert p.suffix==q.suffix=='.mp4'
    finally:
        if proc.poll() is None:proc.terminate()
        proc.wait(8);proc.stderr.close()

def test_poster_original_audio_and_extra(media,cfg):
    with serve(media) as url:
        item=make_resource(url+'%E7%9F%AD%E7%89%87%20sample.mp4','测试素材')
        item.thumbnail=url+'%E5%8D%B0%E8%AE%B0.png'
        thumb=download(item,cfg,opt=Choice('image'))
        assert thumb.suffix=='.png'
        pcm=download(item,cfg,opt=Choice(kind='audio',audio_fmt='original'))
        assert ext(pcm)=='mka' and not probe(pcm)['video'] and probe(pcm)['audio'][0]['codec_name']=='aac'
        cfg.vary_metadata=True
        a=download(item,cfg);b=download(item,cfg)
        assert a.read_bytes()!=b.read_bytes()
        assert probe(a)['duration']==probe(b)['duration']

def test_preview(media):
    for op in (Edit(mirror=True,effect='暖光生活',ratio='1:1',overlay=str(media/'印记.png')),
               Edit(ratio='自定义',width=512,height=294,fit='crop',anchor='自定义',overlay=str(media/'intro.mp4')),
               Edit()):
        data,(w,h),dur=preview_frame(media/'短片 sample.mp4',op)
        from PIL import Image
        im=Image.open(io.BytesIO(data))
        assert im.size==(w,h) and dur==4

def test_more_inputs_and_mux(media,cfg):
    main=media/'短片 sample.mp4'
    inputs=[convert(main,f,cfg) for f in ['webm','mkv','mp3','opus']]
    chars=tracks([main,*inputs,media/'audio.wav',media/'subtitle.srt',media/'text.txt'])
    seen=0
    for t in chars:
        if t.kind=='video':
            seen+=1
            t.enabled=seen==2
    p=merge(chars,cfg)
    info=probe(p)
    assert len(info['video'])==1 and len(info['audio'])==6 and len(info['subtitle'])==2
    assert info['video'][0]['codec_name']=='vp9'
    for item in inputs:
        wav=convert(item,'wav',cfg)
        assert probe(wav)['audio']

def test_bridge_packets():
    s=io.BytesIO();data={'action':'send','items':[{'title':'测试','url':'https://a.test/item.mp4','origin':'https://b.test/path?x=1','cookie':'ignore'}]}
    write_packet(s,data);s.seek(0)
    req=clean_request(read_packet(s))
    assert req[0]['origin']=='https://b.test/' and 'cookie' not in req[0]
    assert read_packet(s) is None
    for link in ['https://name:pass@site.test','file:///test','x','https://site.invalid\r\nfake']:
        with pytest.raises(ValueError):clean_request({'action':'send','items':[{'url':link}]})
    with pytest.raises(ValueError):clean_request({'action':'send','items':data['items']*31})
    with pytest.raises(ValueError):read_packet(io.BytesIO(b'\xff'*4))

def test_30_links():
    items=split_links('\n'.join('链接 https://t.test/%s。'%(i,) for i in range(30))+'\nhttps://t.test/0')
    assert len(items)==30 and items[0].endswith('/0')

def test_settings_validation(cfg):
    cfg.proxy='custom'
    cfg.proxy_url='socks5h://localhost:8080'
    assert cfg.proxy_value()==cfg.proxy_url
    cfg.proxy_url='http://user:password@proxy.test:77'
    with pytest.raises(ValueError):cfg.proxy_value()
    for label in ('CON','NUL','COM1','A..','文件/名😀','<>:|x'):
        assert safe_name(label)
