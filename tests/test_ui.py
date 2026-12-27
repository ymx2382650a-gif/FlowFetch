"""Desktop interactions, task control and large collection regressions without a real account."""
from __future__ import annotations
import os,time,sys,threading,contextlib,shutil,json
from pathlib import Path
import pytest
from PySide6.QtTest import QTest
from flowfetch.widgets import *
from flowfetch.window import MainWindow
from flowfetch.results import BatchDialog,range_selection
from flowfetch.tasks import TaskQueue
from flowfetch.preferences import diagnostics
from flowfetch.transcript import Transcript
from flowfetch.discovery import Resource
from flowfetch.media import subtitle_rows
from test_extended import serve


def wait(a,fn,seconds=12):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        a.processEvents()
        if fn():return
        time.sleep(.02)
    raise TimeoutError()

@pytest.fixture
def ui(app,cfg,tmp_path,monkeypatch):
    import flowfetch.core,flowfetch.tasks,flowfetch.window
    for obj in (flowfetch.core,flowfetch.tasks,flowfetch.window):monkeypatch.setattr(obj,'DATA',tmp_path/'profile')
    monkeypatch.setattr(flowfetch.window,'INBOX',tmp_path/'profile/inbox')
    cfg.language='zh';cfg.notify=False
    w=MainWindow(cfg,inbox=False);w.test_mode=True
    w.setAttribute(Qt.WA_DontShowOnScreen)
    w.show();app.processEvents()
    yield w
    w.close()
    wait(app,lambda:not w.jobs.running)
    w.deleteLater();app.sendPostedEvents(None,QEvent.DeferredDelete);app.processEvents()

def test_long_list(app,ui):
    page=ui.pages['lists']
    ui.go('lists')
    page.reset_results();page.stack.setCurrentIndex(1)
    rows=[Resource('https://example.invalid/'+str(i),title='测试条目 '+str(i),engine='listing',number=i+1,group='数据') for i in range(10000)]
    start=time.monotonic()
    page.receive(page.batch,rows,'');app.processEvents()
    assert page.list.model().rowCount()==10000 and len(page.list.findChildren(QCheckBox))==0
    assert time.monotonic()-start<8
    page.list.scrollToBottom();app.processEvents()
    idx=page.list.model().index(9999,0)
    assert idx.data(Qt.UserRole)==9999
    page.list.setCurrentIndex(idx);QTest.keyClick(page.list,Qt.Key_Space)
    assert 9999 not in page.selected
    d=BatchDialog(page);d.ranges.setText('1-3, 5, 8-12,9999-10000')
    d.apply_selection();assert page.selected=={0,1,2,4,7,8,9,10,11,9998,9999}
    chosen=BatchDialog(page);chosen.quality.select('720p')
    chosen.types['subtitle'].setChecked(True);chosen.caps.select('en');chosen.start()
    assert len(chosen.chosen)==22 and chosen.chosen[-1][1].caption=='en' and chosen.chosen[-1][1].quality=='720p'
    chosen.just_video.setChecked(True);chosen.start()
    assert chosen.chosen[0][1].video_only and not chosen.chosen[1][1].video_only
    page.select_all(False);assert not page.selected
    page.select_all(True);assert len(page.selected)==len(rows)
    page.list.scrollToTop();app.processEvents()
    rect=page.list.visualRect(page.list.model().index(0,0))
    QTest.mouseClick(page.list.viewport(),Qt.LeftButton,Qt.NoModifier,QPoint(20,rect.center().y()))
    assert 0 not in page.selected

@pytest.mark.parametrize('expr',['-1','2-1','1-100','4','0','a','3,'])
def test_range_gate(expr):
    with pytest.raises(ValueError):range_selection(expr,[0,7,9])

def test_real_30_and_retry(app,ui,tmp_path,media):
    web=tmp_path/'web';web.mkdir()
    for i in range(29):shutil.copyfile(media/'印记.png',web/f'{i}.png')
    page=ui.pages['links']
    with serve(web) as url:
        page.input.setPlainText('\n'.join(url+str(i)+'.png' for i in range(30)));page.go.click()
        wait(app,lambda:page.outstanding==0,35)
        assert len(page.rows)==29 and len(page.errors)==1
        failed=[t for t in ui.jobs.items if t.state=='失败']
        assert len(failed)==1
        shutil.copyfile(media/'印记.png',web/'29.png')
        ui.pages['tasks'].act(failed[0],'retry')
        wait(app,lambda:not failed[0].active,15)
        assert len(page.rows)==30 and len(page.selected)==30 and not page.errors
        page.down.click();wait(app,lambda:not any(t.active for t in ui.jobs.items),50)
        written=[t.path for t in ui.jobs.items if t.group=='下载' and t.path]
        assert len(written)==30 and len(set(written))==30
        ui.jobs.clear({'已完成'})
        assert all(Path(f).is_file() for f in written)

def test_pause_resume_cancel(app,ui,tmp_path):
    ui.cfg.jobs=1
    def counting(job):
        for n in range(34):
            job.report(n*100/34,str(n),True);job.sleep(.016)
        return True
    q=ui.jobs
    t=q.add('下载一','下载',counting,lane='download',pause=True)
    k=q.add('下载二','下载',counting,lane='download',pause=True)
    assert k.state=='等待中'
    wait(app,lambda:t.percent>=10)
    q.pause(t);start=t.percent
    QTest.qWait(90);assert t.state=='已暂停' and t.percent==start
    q.pause(t);wait(app,lambda:t.state=='已完成')
    wait(app,lambda:k.state=='运行中')
    q.cancel(k);wait(app,lambda:k.state=='已取消')
    q.retry(k);wait(app,lambda:k.state=='已完成')
    assert not q.running

def test_settings_history_and_privacy(app,ui,tmp_path):
    settings=ui.pages['settings'];ui.go('settings')
    settings.quality.select('4K');settings.bytitle.setChecked(True);settings.par.setValue(20)
    settings.proxy.select('custom');settings.proxy_url.setText('http://127.0.0.1:8899')
    settings.save();c=Settings.load()
    assert c.quality=='4K' and c.jobs==20 and c.by_title
    assert ui.pages['links'].quality.value()=='4K'
    for n in range(13):ui.set_output(tmp_path/('目录'+str(n)))
    assert len(ui.cfg.previous)==10 and ui.cfg.previous[0].endswith('目录12')
    q=ui.jobs
    task=q.add('机密测试名字','下载',lambda job:tmp_path/'secret.mp4',lane='download')
    wait(app,lambda:not task.active);q.flush()
    d=json.dumps(diagnostics(ui.cfg,q),ensure_ascii=False)
    for word in ('secret.mp4','机密测试名字','目录12','8899'):assert word not in d
    data=read_json(q.history_file)
    assert len(data)==1 and set(data[0])=={'title','group','path','created'}

def test_transcript_drafts(app,ui):
    t=ui.pages['speech'];ui.go('speech')
    rows=[dict(start=1,end=3,text='样本',speaker='小郑'),dict(start=4,end=6,text='第二行',speaker='小张')]
    a=Transcript('一',rows,'本地语音识别');b=Transcript('二',rows,'导入的字幕')
    t.load_doc(a);t.table.setCurrentCell(0,3);t.focus_text.setPlainText('本地校正')
    t.load_doc(b);t.select_doc.setCurrentIndex(0)
    assert t.read_rows()[0]['text']=='本地校正' and a.dirty and not b.dirty
    t.search.setText('小郑');t.replace.setText('说话人 1');t.replace_all()
    assert t.read_rows()[0]['speaker']=='说话人 1'
    t.table.item(1,3).setText('請檢查檔案與時間')
    t.convert_script('t2s');assert t.read_rows()[1]['text'].startswith('请检查')
    t.convert_script('s2t');assert t.read_rows()[1]['text'].startswith('請檢查')
    t.table.item(0,1).setText('00:00:00.000')
    with pytest.raises(ValueError):t.read_rows()
    t.table.item(0,1).setText('00:00:02.500')
    for f in ('srt','ass','lrc','txt','vtt','json'):
        t.format.select(f);t.export()
        assert a.path.is_file() and ext(a.path)==f and '本地校正' in a.path.read_text(encoding='utf8')
    t.table.setCurrentCell(1,3);t.insert();t.focus_text.setPlainText('新增段落')
    assert len(t.read_rows())==3 and t.read_rows()[-1]['text']=='新增段落'
    t.delete();assert len(t.read_rows())==2

def test_inbox_once(ui,app,media,tmp_path):
    import flowfetch.window
    target=flowfetch.window.INBOX;target.mkdir(parents=True,exist_ok=True)
    w=ui;link=ui.pages['links']
    with serve(media) as url:
        path=target/('1234567891234567890-'+'a'*32+'.json')
        save_json(path,dict(action='send',items=[{'url':url+'audio.wav'},{'url':url+'audio.wav'}]))
        w.cfg.automatic=['audio']
        w.read_inbox();w.read_inbox();w.read_inbox()
        wait(app,lambda:not link.outstanding and not any(t.active for t in w.jobs.items),12)
        assert len(link.rows)==1 and len([t for t in w.jobs.items if t.group=='下载'])==1
        assert not path.exists()

def test_all_views(app,ui):
    for name in ui.pages:
        ui.nav[name].click()
        assert ui.current==name
    # Narrow or offscreen displays may start in compact mode. Check both
    # transitions and the restored width regardless of the initial viewport.
    starting=ui.compact
    for expected in (starting,not starting,starting):
        if ui.compact!=expected:ui.collapse()
        assert ui.compact==expected
        assert ui.side.width()==(74 if expected else 195)
    ui.go('edit');p=ui.pages['edit'];p.show_editor(0);assert p.options().mirror
    p.speed.setValue(2.25);assert p.slider.value()==225
    p.reset();assert p.options().speed==1 and not p.options().mirror

def test_picture_modal(app,ui,media,monkeypatch):
    from urllib.parse import quote
    import flowfetch.home as home
    from flowfetch.local_pages import FrameView
    from flowfetch.discovery import make_resource
    class HiddenDialog(QDialog):
        def __init__(self,*args,**kwargs):
            super().__init__(*args,**kwargs)
            self.setAttribute(Qt.WA_DontShowOnScreen)
    monkeypatch.setattr(home,'QDialog',HiddenDialog)
    with serve(media) as url:
        dialog=home.Details(ui,make_resource(url+quote('印记.png')))
        sizes=[]
        timer=QTimer()
        start=time.monotonic()
        def watch():
            view=dialog.findChild(FrameView)
            if view is not None and view.raw:
                sizes.append((view.raw.width(),view.raw.height()))
                view.window().accept()
            elif time.monotonic()-start>7:
                for win in dialog.findChildren(HiddenDialog):win.reject()
        timer.timeout.connect(watch)
        timer.start(40)
        try:dialog.show_preview.click()
        finally:timer.stop()
        assert sizes==[(80,25)]
        t=ui.jobs.items[0]
        assert t.state=='已完成' and t.group=='预览'
        assert t.result is t.fn is t.done is t.failed is None
        dialog.deleteLater()
        app.sendPostedEvents(None,QEvent.DeferredDelete);app.processEvents()
