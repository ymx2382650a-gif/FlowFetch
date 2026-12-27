"""Regression tests for muxed links, explicit silence and preview-only transcripts."""
from pathlib import Path
import shutil

import pytest
import yt_dlp

from flowfetch.core import Job, ROOT
from flowfetch.discovery import http_error
from flowfetch.downloads import Choice, _format_selector, download
from flowfetch.media import MediaError, subtitle_rows
from flowfetch.resolve import yt_inspect, ydl_opts
from flowfetch.speech import Transcribe
from flowfetch.transcript import transcribe_input
from test_extended import serve

def fmt(identifier, **fields):
    return dict(format_id=identifier, url=f'https://example.invalid/{identifier}.mp4',
                ext='mp4', height=480, **fields)

def select(cfg, formats, language='', selector=None):
    choice=Choice(kind='audio',audio_fmt='wav',allow_live=False,language=language)
    with yt_dlp.YoutubeDL(ydl_opts(cfg,Job())) as ydl:
        choose=ydl.build_format_selector(selector or _format_selector(choice,cfg))
        ctx=dict(formats=formats,has_merged_format=True,incomplete_formats=False)
        return [i['format_id'] for i in choose(ctx)]

def test_single_unlabelled_mp4(cfg):
    original=[fmt('32',filesize=21876522)]
    assert not select(cfg,original,selector='ba/ba/best[acodec!=none]')
    assert select(cfg,original)==['32']
    assert select(cfg,original,'zh')==['32']
    assert select(cfg,[fmt('unknown',acodec=None,vcodec=None)])==['unknown']

def test_prefer_known_and_requested_audio(cfg):
    muxed=fmt('both',vcodec='h264',acodec='aac')
    unknown=fmt('unknown')
    assert select(cfg,[muxed,unknown])==['both']
    cn=fmt('zh',vcodec='none',acodec='aac',language='zh-CN')
    en=fmt('en',vcodec='none',acodec='opus',language='en')
    assert select(cfg,[cn,en,muxed,unknown],'zh')==['zh']
    assert select(cfg,[cn,en,muxed,unknown])==['en']

@pytest.mark.parametrize('vcodec',['avc1',None,'none'])
def test_explicitly_silent_never_selected(cfg,vcodec):
    assert not select(cfg,[fmt('no-sound',vcodec=vcodec,acodec='none')])

def test_missing_format_message():
    err=RuntimeError('ERROR: [site] Requested format is not available. Use --list-formats')
    assert '来源未提供所选格式' in http_error(err)

def test_preview_from_parser_warning_is_scoped(cfg,monkeypatch):
    def parse(self,url,download=False,**kwargs):
        if 'preview' in url:
            self.report_warning('[BiliBiliBangumi] Only preview format is available, you have to become a premium member')
            self.report_warning('An unrelated later message')
        return {'title':'测试','formats':[fmt('32')],'duration':1261.29,'webpage_url':url}
    monkeypatch.setattr(yt_dlp.YoutubeDL,'extract_info',parse)
    preview=yt_inspect('https://example.invalid/preview',cfg,Job(),False,1,1)[0]
    normal=yt_inspect('https://example.invalid/full',cfg,Job(),False,1,1)[0]
    assert preview.has_sound and preview.preview_only
    assert '仅限试看' in preview.text and '00:21:01' not in preview.text
    assert not normal.preview_only and '00:21:01' in normal.text

def test_actual_silent_mp4_refused_after_transfer(cfg,media,tmp_path):
    web=tmp_path/'site'
    web.mkdir()
    shutil.copyfile(media/'intro.mp4',web/'silent.mp4')
    with serve(web) as url:
        item=yt_inspect(url+'silent.mp4',cfg,Job(),False,1,1)[0]
        with pytest.raises(MediaError,match='没有音轨'):
            download(item,cfg,Job(),Choice(kind='audio',audio_fmt='wav'))
    assert not list(Path(cfg.output).rglob('*.wav'))

def test_loopback_mp4_auto_speakers_to_srt(cfg,tmp_path):
    web=tmp_path/'site'
    web.mkdir()
    shutil.copyfile(ROOT/'docs/示例素材/双人对话.mp4',web/'dialogue.mp4')
    with serve(web) as url:
        item=yt_inspect(url+'dialogue.mp4',cfg,Job(),False,1,1)[0]
        item.preview_only=True
        document=transcribe_input(item,Transcribe(speakers=True,count=0),cfg,Job())
    assert document.path.suffix=='.srt' and '试看' in document.path.name
    assert len(document.rows)==len(subtitle_rows(document.path))>=2
    assert any(row.get('speaker') for row in document.rows)
    assert not list(Path(cfg.output).rglob('*.wav'))
    assert not list(Path(cfg.output).rglob('*.mp4'))
