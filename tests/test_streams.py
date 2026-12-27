"""Exercise real HLS and DASH renditions served only by a loopback server."""
import subprocess
from pathlib import Path
import numpy as np
import pytest
from conftest import ff
from test_extended import serve
from flowfetch.core import exe,NO_WINDOW
from flowfetch.discovery import Resource,DiscoveryError,Protected,parse_manifest,make_resource
from flowfetch.resolve import inspect_url
from flowfetch.downloads import Choice,download
from flowfetch.media import probe,subtitle_rows

def tone(path):
    pcm=subprocess.check_output([exe('ffmpeg'),'-v','error','-i',str(path),'-ss','0.7','-t','1','-vn','-map','0:a:0','-ac','1','-ar','8000','-f','s16le','-'],creationflags=NO_WINDOW)
    x=np.frombuffer(pcm,dtype='<i2')
    # AAC timestamps and resampling may put one extra sample at either boundary.
    assert abs(len(x)-8000)<=2
    return float(np.fft.rfftfreq(len(x),1/8000)[np.abs(np.fft.rfft(x)).argmax()])

def test_language_hls(media,cfg,tmp_path):
    site=tmp_path/'hls';site.mkdir()
    args=['-hls_time','1','-hls_list_size','0']
    ff(['-i',media/'短片 sample.mp4','-an','-g','25','-c:v','libx264',*args,site/'video.m3u8'])
    for label,hz in [('en',400),('zh',675)]:
        ff(['-f','lavfi','-i',f'sine=frequency={hz}:duration=4','-c:a','aac',*args,site/f'{label}.m3u8'])
    (site/'zh.vtt').write_text('WEBVTT\n\n00:00:00.100 --> 00:00:01.700\n字幕测试\n',encoding='utf-8')
    (site/'master.m3u8').write_text(
        '#EXTM3U\n#EXT-X-VERSION:3\n'
        '#EXT-X-MEDIA:GROUP-ID="a",TYPE=AUDIO,NAME="English",LANGUAGE="en",URI="en.m3u8",DEFAULT=YES\n'
        '#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",NAME="Chinese",LANGUAGE="zh-CN",URI="zh.m3u8"\n'
        '#EXT-X-MEDIA:GROUP-ID="sub",TYPE=SUBTITLES,LANGUAGE="zh",URI="zh.vtt"\n'
        '#EXT-X-STREAM-INF:CODECS="avc1.4d401f,mp4a.40.2",BANDWIDTH=700000,AUDIO="a",SUBTITLES="sub",RESOLUTION=320x180\nvideo.m3u8\n')
    with serve(site) as u:
        item=inspect_url(u+'master.m3u8',cfg)[0]
        assert item.languages==['en','zh-CN'] and 'zh' in item.captions
        for language,hz in [('zh',675),('en',400)]:
            file=download(item,cfg,opt=Choice(language=language))
            assert probe(file)['width']==320 and abs(tone(file)-hz)<2
        assert '字幕测试'==subtitle_rows(download(item,cfg,opt=Choice(kind='subtitle',caption='zh')))[0]['text']
        raw=download(inspect_url(u+'en.m3u8',cfg)[0],cfg)
        assert raw.suffix=='.mka' and abs(tone(raw)-400)<2

def test_language_dash(media,cfg,tmp_path):
    site=tmp_path/'dash';site.mkdir()
    ff(['-i',media/'短片 sample.mp4','-f','lavfi','-i','sine=frequency=415:duration=4',
        '-f','lavfi','-i','sine=frequency=740:duration=4',
        '-map','0:v','-map','0:v','-map','1:a','-map','2:a','-s:v:0','426x240','-s:v:1','640x360',
        '-c:v','libx264','-g','25','-c:a','aac','-metadata:s:a:0','language=eng','-metadata:s:a:1','language=zho',
        '-adaptation_sets','id=0,streams=0,1 id=1,streams=2 id=2,streams=3','-f','dash','-seg_duration','1',(site/'master.mpd').as_posix()])
    with serve(site) as u:
        item=inspect_url(u+'master.mpd',cfg)[0]
        assert item.languages==['eng','zho'] and abs(item.duration-4)<.25
        assert [r['height'] for r in item.variants]==[240,360]
        for language,height,hz in [('zh',240,740),('en',360,415)]:
            file=download(item,cfg,opt=Choice(language=language,quality=str(height)+'p'))
            assert probe(file)['height']==height and abs(tone(file)-hz)<2

def test_unresolved_live_guards(cfg,tmp_path):
    (tmp_path/'feed.m3u8').write_text('#EXTM3U\n#EXT-X-TARGETDURATION:1\n#EXTINF:1,\nf.ts\n')
    with serve(tmp_path) as url:
        unresolved=make_resource(url+'feed.m3u8')
        assert not unresolved.live
        known=inspect_url(url+'feed.m3u8',cfg)[0]
        assert known.live
        for item in [unresolved,known]:
            with pytest.raises(DiscoveryError,match='直播'):
                download(item,cfg,opt=Choice(allow_live=False))
    assert not list(Path(cfg.output).rglob('*.*'))

def test_reject_unexpected_xml_sources():
    item=make_resource('https://example.test/master.mpd')
    for text in ['<!DOCTYPE foo><MPD/>','<MPD><Period><ContentProtection/></Period></MPD>','<MPD><BaseURL>file:///etc/ignored</BaseURL></MPD>']:
        with pytest.raises(DiscoveryError):parse_manifest(item,text)
    with pytest.raises(Protected):
        parse_manifest(make_resource('https://example.test/index.m3u8'),'#EXTM3U\n #EXT-X-KEY:METHOD=AES-128,URI="key.bin"\n')
