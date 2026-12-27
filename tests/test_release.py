"""Release-only guards for sample files, queued collections and public WebM pages."""
from pathlib import Path
import time
import json
import pytest
from flowfetch.core import ROOT,ASSETS,Job
from flowfetch.discovery import PageMedia
from flowfetch.media import probe,subtitle_rows,open_image,run_ff
from flowfetch.tasks import TaskQueue
from test_ui import wait

def test_samples():
    samples=ROOT/'docs/示例素材'
    info=probe(samples/'双人对话.mp4')
    assert info['width']==960 and info['height']==540 and abs(info['duration']-23.65)<.1
    assert info['video'] and info['audio']
    run_ff(['-i',samples/'双人对话.mp4','-f','null','-'],Job(),info['duration'])
    assert len(subtitle_rows(samples/'对照字幕.srt'))==5
    with open_image(samples/'示例水印.png') as im:assert im.mode=='RGBA' and im.size==(420,104)
    assert 'thank you' in (samples/'对照文字.txt').read_text('utf-8').lower()
    assert '示例素材' in json.loads((ASSETS/'en.json').read_text(encoding='utf-8'))

def test_wiki_video_ignores_navigation():
    p=PageMedia('https://commons.wikimedia.org/wiki/File:Test.webm')
    p.feed('<a href="/wiki/TimedText:Test.webm">Subs</a><meta property="og:image:height" content="720">'
           '<video><source data-height="360" src="https://upload.wikimedia.org/file360.webm"></video>'
           '<a class="internal" href="https://upload.wikimedia.org/file.webm">Original</a>')
    rows=p.results()
    assert len(rows)==1 and rows[0].url.endswith('file.webm')
    assert [v['height'] for v in rows[0].variants]==[360,720]

def test_large_pending_queues(cfg,app):
    q=TaskQueue(cfg)
    seq=[]
    q.counts.connect(lambda a,b:seq.append((a,b)))
    cfg.jobs=1
    def block(job):
        while True:job.sleep(.02)
    first=q.add('下载 1','下载',block,lane='download')
    resting=[q.add('下载 '+str(i+2),'下载',lambda job:True,lane='download') for i in range(10000)]
    assert len(q.pending['download'])==10000 and seq[-1]==(10001,0)
    test=q.add('check','分析',lambda job:42,lane='inspect')
    wait(app,lambda:not test.active)
    assert test.result==42 and len(q.running)==1
    for t in resting:q.cancel(t)
    q.cancel(first)
    wait(app,lambda:not first.active)
    assert seq[-1]==(0,0) and not q.pending['download']
    q.clear({'已取消'})
    assert len(q.items)==1 and not q.running
    q.shutdown();q.deleteLater()
    from PySide6.QtCore import QEvent
    app.sendPostedEvents(None,QEvent.DeferredDelete)

def test_track_selector(ui_for_release,app,cfg):
    from flowfetch.home import Details
    from flowfetch.discovery import Resource,DiscoveryError
    from flowfetch.downloads import _format_selector,download,Choice
    item=Resource('https://example.org/clip','test','yt',variants=[
        dict(id='3',kind='video',height=360,has_audio=False),
        dict(id='2',kind='video',height=720,has_audio=True),
        dict(id='1',kind='audio',has_audio=True)])
    dialog=Details(ui_for_release,item)
    dialog.video_only.setChecked(True)
    assert dialog.track.count()==2
    dialog.track.select('3')
    opt=dialog.choice()
    assert opt.video_only and _format_selector(opt,cfg)=='bv[format_id=3][acodec=none]'
    assert 'ba' not in _format_selector(Choice(kind='video',video_only=True),cfg)
    with pytest.raises(DiscoveryError,match='视频轨道'):
        download(item,cfg,opt=Choice(kind='video',video_only=True,variant='2'))
    dialog.kind.select('audio')
    assert not dialog.choice().video_only
    dialog.close()

@pytest.fixture
def ui_for_release(app,cfg):
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QWidget
    host=QWidget();host.cfg=cfg
    yield host
    host.close();host.deleteLater()
    app.sendPostedEvents(None,QEvent.DeferredDelete)

def test_playlist_titles(monkeypatch,cfg):
    from contextlib import nullcontext
    from flowfetch.resolve import inspect_url
    pages={'videoData':{'title':'公开合集','bvid':'BV00Example','pages':[dict(page=i,part='第'+str(i)+'集',duration=i*10) for i in range(1,6)]}}
    class Html:
        encoding='utf-8'
        def raise_for_status(self):pass
        def iter_content(self,_):
            yield ('<script>window.__INITIAL_STATE__='+json.dumps(pages)+'</script>').encode()
    class Session:
        def get(self,*args,**kwargs):return nullcontext(Html())
    monkeypatch.setattr(cfg,'session',lambda:nullcontext(Session()))
    parts=inspect_url('https://www.bilibili.com/video/BV00Example',cfg,playlist=True,start=3,limit=2)
    assert [(i.number,i.title,i.duration) for i in parts]==[(3,'第3集',30),(4,'第4集',40)]
    assert all(i.engine=='listing' and i.group=='公开合集' for i in parts)

def test_dialog_lifetime(app,ui_for_release):
    from PySide6.QtCore import QEvent
    from flowfetch.home import Details
    from flowfetch.discovery import Resource
    host=ui_for_release
    for i in range(24):
        dialog=Details(host,Resource('https://example.org/test.mp4','示例 '+str(i)))
        dialog.reject();dialog.deleteLater()
        app.sendPostedEvents(None,QEvent.DeferredDelete);app.processEvents()
    assert not host.findChildren(Details)

def test_preview_and_original_filename(media,cfg,tmp_path):
    from test_extended import serve
    from flowfetch.discovery import make_resource,DiscoveryError
    from flowfetch.downloads import picture_preview,download,download_name,Choice
    from flowfetch.core import output_path
    from urllib.parse import quote
    import shutil
    fixture=tmp_path/'web'
    fixture.mkdir()
    shutil.copyfile(media/'印记.png',fixture/'poster.png')
    (fixture/'fake.png').write_text('not a picture')
    with serve(fixture) as url:
        image=make_resource(url+'poster.png',title='Preview.PNG')
        video=make_resource(url+'demo.mp4',thumbnail=image.url)
        for source in (image,video):
            raw,w,h,size=picture_preview(source,cfg,Job())
            assert raw.startswith(b'\x89PNG') and (w,h)==(80,25)
            assert size==(fixture/'poster.png').stat().st_size
        with pytest.raises(DiscoveryError,match='可预览'):
            picture_preview(make_resource(url+'fake.png'),cfg,Job())
        assert not Path(cfg.output).exists()
        assert download(image,cfg).name=='Preview.png'
        assert download_name(video,Choice(title='Alpha.mp4'),cfg)=='Alpha'
    with output_path(cfg.output,'Title.SRT','srt') as (where,final):
        where.write_text('cue','utf-8')
    assert final.name=='Title.srt'

def test_browser_fallback_only_direct():
    import subprocess
    from flowfetch.core import exe,NO_WINDOW
    manifest=json.loads((ROOT/'extension/manifest.json').read_text('utf8'))
    assert 'downloads' not in manifest['permissions'] and manifest['optional_permissions']==['downloads']
    program=(ROOT/'extension/save.js').read_text('utf8')+"""
    const assert=require('assert');
    const row={kind:'video',fmt:'MP4',url:'https://cdn.example.test/demo.mp4',name:'Demo.MP4'};
    assert.deepStrictEqual(browserTarget(row),{url:row.url,filename:'Demo.mp4',saveAs:true,conflictAction:'uniquify'});
    assert.strictEqual(browserTarget({...row,name:'NUL'}).filename,'_NUL.mp4');
    assert.strictEqual(browserTarget({...row,kind:'stream',fmt:'M3U8'}),null);
    assert.strictEqual(browserTarget({...row,kind:'page'}),null);
    for(const url of ['data:text/html,bad','file:///ignored','https://a:b@example.org/name.mp4','https://example.org/file.exe','https://example.org/list.m3u8'])assert.strictEqual(browserTarget({...row,url}),null);
    let saved=[],allowed=false;
    const hint={},button={},section={};
    global.document={getElementById:id=>({saveRow:section,saveHint:hint,saveBrowser:button})[id]};
    global.chrome={permissions:{request:async args=>allowed},downloads:{download:async opt=>{saved.push(opt);return 82;}}};
    (async()=>{
      prepareBrowserSave(row);
      assert.strictEqual(saved.length,0);
      await button.onclick();assert.strictEqual(saved.length,0);
      allowed=true;await button.onclick();assert.deepStrictEqual(saved,[browserTarget(row)]);
      prepareBrowserSave({...row,kind:'page'});assert(section.hidden);assert.strictEqual(button.onclick,null);
    })().catch(e=>{console.error(e);process.exitCode=1});
    """
    subprocess.run([exe('node'),'-'],input=program.encode('utf-8'),check=True,creationflags=NO_WINDOW)

