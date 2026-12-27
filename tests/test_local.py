import pytest
from pathlib import Path
from PIL import Image
from flowfetch.core import *
from flowfetch.media import *
from flowfetch.editor import *

def test_guard(cfg):
    assert safe_name('CON.mp4')=='_CON.mp4'
    assert safe_name('..\\folder/file').find('/')<0
    assert len(safe_name('😀'*20,15))<=8
    with output_path(cfg.output,'x','mp4') as (p,q):
        with output_path(cfg.output,'x','mp4') as (r,s):
            assert q!=s
            p.write_text('one')
            r.write_text('two')
    assert q.read_text()=='one' and s.read_text()=='two'
    with pytest.raises(RuntimeError):
        with output_path(cfg.output,'x','mp4') as (r,t):
            r.write_text('xx')
            raise RuntimeError()
    assert not t.exists()
    assert not list(t.parent.glob('.ff-*'))
    with pytest.raises(ValueError):
        with output_path(cfg.output,'x','../bad'):pass

@pytest.mark.parametrize('fmt',VIDEO_OUT+AUDIO_OUT)
def test_av(media,cfg,fmt):
    src=media/'短片 sample.mp4'
    out=convert(src,fmt,cfg)
    p=probe(out)
    assert out.stat().st_size>300 and abs(p['duration']-4)<.45
    if fmt in VIDEO_OUT:assert p['video']
    if fmt!='gif':assert p['audio']

@pytest.mark.parametrize('fmt',IMAGE_OUT)
def test_image(media,cfg,fmt):
    p=convert(media/'印记.png',fmt,cfg)
    with open_image(p) as im:assert im.width>0 and im.height>0

def test_sub(media,cfg):
    rows=subtitle_rows(media/'subtitle.srt')
    assert len(rows)==2 and rows[0]['text']=='你好'
    for f in SUB_OUT:
        p=media/('out.'+f)
        p.write_text(render_subtitles(rows,f),encoding='utf-8')
        if f in ('srt','vtt','ass','lrc'):
            back=subtitle_rows(p)
            assert back[1]['text']==rows[1]['text']
            assert abs(back[1]['start']-2.13)<.02
    assert subtitle_rows(media/'text.txt',4)[-1]['start']==2

@pytest.mark.parametrize('fmt',['mp4','webm','mkv','mov'])
def test_mux(media,cfg,fmt):
    tr=tracks([media/f for f in ['短片 sample.mp4','audio.wav','subtitle.srt','text.txt']])
    p=merge(tr,cfg,fmt=fmt)
    info=probe(p)
    assert len(info['audio'])==2 and len(info['subtitle'])==2
    tr[1].enabled=False
    q=merge(tr,cfg,fmt=fmt)
    assert len(probe(q)['audio'])==1

def test_edit(media,cfg):
    o=Edit(effect='清透日常',ratio='9:16',mirror=True,speed=1.5,remove_silence=True,
      trim_start=.1,trim_end=.1,intro=str(media/'intro.mp4'),overlay=str(media/'印记.png'),outro=str(media/'intro.mp4'))
    p=edit_one(media/'短片 sample.mp4',o,cfg)
    inf=probe(p)
    assert 2.85<=inf['duration']<3.4 and inf['audio'] and inf['width']/inf['height']==9/16
    assert abs(float(inf['audio'][0]['duration'])-float(inf['video'][0]['duration']))<.16
    muted=edit_one(media/'短片 sample.mp4',Edit(silent=True,overlay=str(media/'intro.mp4'),ratio='自定义',width=480,height=270),cfg)
    assert not probe(muted)['audio'] and probe(muted)['width']==480

@pytest.mark.parametrize('effect',list(FILTERS))
def test_effect(media,cfg,effect):
    p=edit_one(media/'intro.mp4',Edit(effect=effect),cfg)
    assert probe(p)['video']

def test_bad_and_cancel(media,cfg):
    j=Job();j.cancel()
    with pytest.raises(Cancelled): convert(media/'短片 sample.mp4','mp3',cfg,j)
    with pytest.raises(MediaError):edit_one(media/'intro.mp4',Edit(trim_start=3),cfg)
    assert not list(Path(cfg.output).glob('*'))
