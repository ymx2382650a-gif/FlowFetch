"""Reopen files after export. Raw input uses a small, original uncompressed Bayer DNG."""
import struct
from fractions import Fraction
from pathlib import Path
import pytest
from PIL import Image
from flowfetch.media import *
from flowfetch.editor import *
from flowfetch.core import *

def make_dng(path):
    width,height=240,150
    entries=[]
    def tag(tagid,kind,*nums):
        formats={1:'B',2:'B',3:'H',4:'I',5:'II',10:'ii'}
        size=2 if kind in (5,10) else 1
        entries.append((tagid,kind,len(nums)//size,struct.pack('<'+formats[kind]*(len(nums)//size),*nums)))
    tag(254,4,0);tag(256,4,width);tag(257,4,height);tag(258,3,16);tag(259,3,1);tag(262,3,32803)
    tag(271,2,*b'FlowFetch\x00');tag(272,2,*b'Bayer test\x00')
    tag(273,4,0);tag(274,3,1);tag(277,3,1);tag(278,4,height);tag(279,4,width*height*2)
    tag(284,3,1);tag(33421,3,2,2);tag(33422,1,0,1,1,2)
    tag(50706,1,1,4,0,0);tag(50707,1,1,1,0,0);tag(50708,2,*b'FlowFetch Test Camera\x00')
    tag(50710,1,0,1,2);tag(50711,3,1);tag(50714,3,0);tag(50717,4,4095)
    tag(50721,10,1,1,0,1,0,1,0,1,1,1,0,1,0,1,0,1,1,1)
    tag(50728,5,1,1,1,1,1,1);tag(50778,3,21)
    total=8+2+len(entries)*12+4
    tail=bytearray();d=bytearray(b'II*\x00\x08\x00\x00\x00'+struct.pack('<H',len(entries)))
    start=0
    for idx,kind,count,buf in sorted(entries):
        d.extend(struct.pack('<HHI',idx,kind,count))
        if idx==273:start=len(d)
        if len(buf)<=4:d.extend(buf.ljust(4,b'\x00'))
        else:
            d.extend(struct.pack('<I',total+len(tail)))
            tail.extend(buf)
            if len(tail)%2:tail.extend(b'\x00')
    d.extend(bytes(4));d.extend(tail)
    struct.pack_into('<I',d,start,len(d))
    for y in range(height):
        for x in range(width):
            channel=2 if x%2==y%2==1 else 0 if x%2==y%2==0 else 1
            d.extend(struct.pack('<H',64+[x*3800//width,y*3100//height,(x+y)*2800//(width+height)][channel]))
    path.write_bytes(d)

def test_real_bayer(cfg,tmp_path):
    src=tmp_path/'原始马赛克图.dng'
    make_dng(src)
    with open_image(src) as im:
        assert im.size==(240,150) and im.mode=='RGB'
        assert len(set(im.get_flattened_data()))>400
    dest=convert(src,'png',cfg)
    with Image.open(dest) as im:assert im.size==(240,150)

@pytest.mark.parametrize('fmt',IMAGE_OUT)
def test_image_inputs(media,cfg,fmt):
    first=convert(media/'印记.png',fmt,cfg)
    target=convert(first,'jpg',cfg)
    with Image.open(target) as im:
        assert im.format=='JPEG' and im.width>1

@pytest.mark.parametrize('fmt',VIDEO_OUT)
def test_video_inputs(media,cfg,fmt):
    first=convert(media/'短片 sample.mp4',fmt,cfg)
    second=convert(first,'mp4',cfg)
    info=probe(second)
    assert info['video'] and abs(info['duration']-4)<.65

@pytest.mark.parametrize('fmt',AUDIO_OUT)
def test_audio_inputs(media,cfg,fmt):
    first=convert(media/'audio.wav',fmt,cfg)
    second=convert(first,'wav',cfg)
    info=probe(second)
    assert info['audio'] and abs(info['duration']-4)<.55

def test_gif_animation(media,cfg):
    p=convert(media/'短片 sample.mp4','gif',cfg,px=240)
    with Image.open(p) as im:assert im.is_animated and im.n_frames>=40
    dest=convert(p,'webp',cfg,px=154)
    with open_image(dest) as im:assert im.is_animated and im.n_frames>=40 and im.width<=154

def test_chinese_and_timeline(media,cfg):
    paths=[media/'短片 sample.mp4',media/'intro.mp4']
    for ratio in RATIOS:
        ed=Edit(ratio=ratio,fit='crop',trim_start=.08,trim_end=.12,speed=.5,mirror=True)
        p=edit_one(paths[0],ed,cfg)
        r=probe(p)
        assert abs(float(r['video'][0]['duration'])-float(r['audio'][0]['duration']))<.15
        assert abs(r['duration']-7.6)<.2
    alt=edit_one(paths[1],Edit(speed=1.25,overlay=str(paths[0]),anchor='左上角'),cfg)
    assert not probe(alt)['audio']
