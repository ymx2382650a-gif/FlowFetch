"""Offline product check in a dedicated QA profile. Uses a disposable loopback server."""
from __future__ import annotations
import os,sys,json,time,traceback,contextlib,threading,shutil,subprocess
from pathlib import Path
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from functools import partial
from .core import DATA,ROOT,Job,exe,NO_WINDOW,save_json,fmt_time,ext
from .media import probe,subtitle_rows,convert,open_image
from .editor import preview_frame
from .preferences import component_table
from .downloads import download,Choice
from .resolve import yt_list,yt_matches,inspect_url,yt_inspect
from .bridge import handle

class LocalFile(SimpleHTTPRequestHandler):
    def log_message(self,*args):pass
    def handle(self):
        with contextlib.suppress(ConnectionError):super().handle()

def run(app,w):
    report={'ok':False,'steps':[]};out=DATA/'self-test.json';server=None
    def step(label,**detail):
        report['steps'].append({'case':label,**detail})
        save_json(out,report)
        if sys.stdout:print(label,detail,flush=True)
    def verify(condition,reason):
        if not condition:raise RuntimeError(reason)
    def wait(until,secs=45):
        end=time.monotonic()+secs
        while time.monotonic()<end:
            app.processEvents()
            if until():return
            time.sleep(.025)
        raise TimeoutError('任务等待超时 '+repr([(t.title,t.status) for t in w.jobs.items[:4]]))
    def finished(n=1,timeout=45):
        chosen=w.jobs.items[:n]
        verify(len(chosen)==n,'没有创建足够任务')
        wait(lambda:all(not t.active for t in chosen),timeout)
        for t in chosen:verify(t.state=='已完成',t.group+' '+t.title+' '+t.status)
        return chosen
    def ff(args):
        p=subprocess.run([exe('ffmpeg'),'-v','error','-y',*map(str,args)],capture_output=True,creationflags=NO_WINDOW,timeout=35)
        verify(not p.returncode,p.stderr.decode('utf8','replace'))
    try:
        components=component_table();step('组件与版本',versions=components)
        verify('未找到' not in components.values(),'打包后缺少版本信息')
        from opencc import OpenCC
        verify(OpenCC('t2s').convert('智能轉換')=='智能转换' and OpenCC('s2t').convert('处理')=='處理','简繁字典缺失')
        step('简体与繁体中文双向转换')
        for key,page in w.pages.items():
            w.go(key);app.processEvents();verify(w.stack.currentWidget()==page,'界面切换错误')
            if os.getenv('FLOWFETCH_SNAPSHOTS'):w.grab().save(str(DATA/(key+'.png')))
        w.collapse();w.collapse();w.go('links');step('界面与导航',pages=list(w.pages))
        import rawpy,sherpa_onnx,pillow_heif
        from gallery_dl import extractor
        from streamlink import Streamlink
        import yt_dlp_ejs.yt.solver
        session=Streamlink();names=session.plugins.get_names()
        verify(len(names)>50 and 'twitch' in names,'未加载 Streamlink 插件')
        verify(yt_matches('https://www.youtube.com/watch?v=jNQXAC9IVRw') and yt_matches('https://www.bilibili.com/video/BV1nK4y1Q7NK/'),'未加载视频提取器')
        found=extractor.find('https://www.instagram.com/p/Chunk8-jurw/')
        verify(found is not None,'未加载图集插件')
        verify(session.resolve_url('https://www.twitch.tv/flowfetchtest')[0]=='twitch','直播插件加载失败')
        step('解析引擎',yt_extractors=len(yt_list()),gallery=found.__class__.__name__,stream_plugins=len(names))
        src=DATA/'素材 样片';src.mkdir(parents=True,exist_ok=True)
        output=Path(w.cfg.output);output.mkdir(parents=True,exist_ok=True)
        from PIL import Image
        main=src/'demo.mp4'
        ff(['-f','lavfi','-i','testsrc2=size=320x180:rate=25:duration=4','-f','lavfi','-i','sine=frequency=523:duration=4','-af',"volume=0:enable='between(t,1.0,2.2)'",'-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',main])
        ff(['-i',main,'-c','copy',src/'test.mkv'])
        ff(['-i',main,'-g','25','-c:v','libx264','-c:a','aac','-hls_time','1','-hls_list_size','0',src/'list.m3u8'])
        ff(['-i',main,'-codec','copy','-f','dash','-seg_duration','1',(src/'dash.mpd').as_posix()])
        Image.new('RGB',(280,100),(55,142,230)).save(src/'photo.png')
        (src/'en.srt').write_text('1\n00:00:00,200 --> 00:00:01,500\nSample\n\n2\n00:00:02,000 --> 00:00:03,200\n测试\n',encoding='utf8')
        (src/'index.html').write_text('<title>测试播放列表</title><video src="demo.mp4" poster="photo.png"><track src="en.srt" srclang="en"></video><a href="test.mkv">第二段</a>',encoding='utf8')
        step('创建本地无版权测试材料',duration=probe(main)['duration'])
        server=ThreadingHTTPServer(('127.0.0.1',0),partial(LocalFile,directory=str(src)))
        threading.Thread(target=server.serve_forever,daemon=True).start()
        url=f'http://127.0.0.1:{server.server_port}/'
        link=w.pages['links'];w.cfg.automatic=['video','audio','subtitle','image']
        if os.environ.get('FLOWFETCH_WAIT_FOR_HOST')=='1':
            step('等待浏览器发送')
            wait(lambda:bool(link.rows) and not link.outstanding,100)
            wait(lambda:not any(t.active for t in w.jobs.items),65)
            done=[t for t in w.jobs.items if t.group=='下载' and t.path]
            verify(len(done)==10,'真实浏览器发送的资源数量不符 '+repr([(t.group,t.state,t.status) for t in w.jobs.items]))
            verify(len({t.path for t in done})==10 and all(Path(t.path).is_file() for t in done),'扩展导出文件不完整')
            import collections
            verify(collections.Counter(ext(t.path) for t in done)=={'mp4':3,'mp3':3,'wav':1,'png':1,'srt':2},'扩展导出类型不符')
            step('真实浏览器到文件',files=[Path(t.path).name for t in done])
            link.reset()
        w.cfg.automatic=[]
        handle(dict(action='send',items=[dict(url=url+'demo.mp4',title='测试视频'),dict(url=url+'photo.png')]),launch=False)
        w.read_inbox();wait(lambda:not link.outstanding)
        verify({r.kind for r in link.rows}=={'video','image'},'本机消息接收失败 '+str(link.errors))
        link.down.click()
        transfers=finished(2)
        verify(all(t.path and Path(t.path).is_file() for t in transfers),'下载结果缺失')
        step('扩展收件箱与批量下载',count=len(transfers))
        w.go('lists');lists=w.pages['lists'];lists.input.setPlainText(url+'index.html');lists.go.click()
        wait(lambda:not lists.outstanding)
        verify(sum(r.kind=='video' for r in lists.rows)==2,'播放列表解析失败 '+str(lists.errors))
        lists.result_filter.select('video');w.cfg.numbered=True;lists.down.click();files=finished(2)
        verify(all(Path(t.path).name[:3].isnumeric() and probe(t.path)['video'] for t in files),'播放列表导出失败')
        step('播放列表筛选与编号',selected=len(files))
        w.cfg.numbered=False
        for name in ('list.m3u8','dash.mpd'):
            dest=download(inspect_url(url+name,w.cfg)[0],w.cfg)
            info=probe(dest)
            verify(info['video'] and info['audio'] and abs(info['duration']-4)<.5,'清单下载失败')
            step(name,duration=info['duration'])
        r=yt_inspect(url+'demo.mp4',w.cfg,Job(),False,1,1)[0]
        dest=download(r,w.cfg);verify(probe(dest)['video'],'yt-dlp 直接获取失败')
        step('yt-dlp 实际下载')
        w.go('convert');cv=w.pages['convert']
        for i,fmt,path in [(0,'mov',main),(1,'opus',main),(2,'heif',src/'photo.png')]:
            cv.select(i);cv.format.select(fmt);cv.groups[i].files.add_files([path]);cv.start_button.click()
            dest=Path(finished()[0].path);verify(ext(dest)==fmt,'输出格式错误')
            if fmt=='heif':
                with open_image(dest) as image:verify(image.size==(280,100),'HEIF 解码失败')
            else:verify(probe(dest)['audio'],'缺少音频')
            step('格式转换 '+fmt)
        w.go('edit');ed=w.pages['edit'];ed.show_editor(0);ed.ratio.select('9:16');ed.effects['清透日常'].setChecked(True)
        ed.overlay.field.setText(str(src/'photo.png'));ed.speed.setValue(1.5);ed.remove_silence.setChecked(True)
        ed.source.files.add_files([main,src/'test.mkv'])
        data,wh,duration=preview_frame(main,ed.options())
        verify(len(data)>500 and wh[0]/wh[1]==9/16,'预览生成错误')
        (DATA/'preview.png').write_bytes(data)
        ed.start_btn.click();edits=finished(2)
        for t in edits:
            info=probe(t.path);verify(info['video'] and info['audio'] and 1.5<info['duration']<2.4 and info['width']/info['height']==9/16,'剪辑产生错误文件')
        step('多文件调色、画幅、叠加、变速、静音剪除和预览',count=len(edits),duration=info['duration'])
        w.go('merge');mp=w.pages['merge'];mp.add_files([main,src/'en.srt',src/'test.mkv']);finished()
        verify(len(mp.items)==5 and sum(i.enabled for i in mp.items)==4,'轨道选择错误')
        mp.start_button.click();mixed=probe(finished()[0].path)
        verify(len(mixed['audio'])==2 and len(mixed['subtitle'])==1,'多轨输出失败')
        step('多轨合并',audio=len(mixed['audio']),subs=len(mixed['subtitle']))
        w.go('settings');settings=w.pages['settings'];settings.target.setText(url+'index.html');settings.testbtn.click();finished()
        verify('HTTP 200' in settings.test_result.text(),'网络测试未成功')
        step('设置与代理本地网络测试')
        if os.getenv('FLOWFETCH_SPEECH_FIXTURE'):
            sp=w.pages['speech'];voice=Path(os.environ['FLOWFETCH_SPEECH_FIXTURE'])
            verify(voice.is_file() and voice.suffix.lower()=='.wav','缺少双人测试素材')
            shutil.copyfile(voice,src/'voice.wav')
            # A plain single MP4 with no labelled audio codec is a legitimate
            # transfer candidate. Exercise the installed downloader and the real
            # worker with only a loopback source and our synthetic dialogue.
            shutil.copyfile(ROOT/'docs/示例素材/双人对话.mp4',src/'speech-preview.mp4')
            media=yt_inspect(url+'speech-preview.mp4',w.cfg,Job(),False,1,1)[0]
            media.preview_only=True
            w.go('speech');sp.new();sp.opts.select('sense')
            sp.is_people.setChecked(True);sp.people.setValue(0)
            sp.set_link(media)
            verify(not sp.preview_hint.isHidden() and '试看' in sp.begin.text(),'缺少试看说明')
            sp.begin.click();t=finished(timeout=240)[0];doc=t.result
            verify(doc.path.is_file() and '试看' in doc.path.name and doc.path.suffix=='.srt','试看字幕未正确保存')
            labels=sorted({r['speaker'] for r in doc.rows if r.get('speaker')})
            verify(len(doc.rows)>=2 and len(subtitle_rows(doc.path))==len(doc.rows) and labels,'自动识别未完成')
            step('单文件 MP4 链接转写与试看提示',cues=len(doc.rows),speakers=labels,auto=True)
            sp.new()
            verify(sp.preview_hint.isHidden() and '试看' not in sp.begin.text(),'试看提示没有清除')
            for model in ['sense','whisper']:
                w.go('speech');sp.new();sp.opts.select(model);sp.is_people.setChecked(True);sp.people.setValue(2)
                if model=='sense':
                    sp.source.files.add_files([voice])
                else:
                    sp.set_link(inspect_url(url+'voice.wav',w.cfg)[0])
                sp.begin.click();t=finished(timeout=240)[0]
                doc=t.result;sp.load_doc(doc)
                verify(doc.path.is_file() and len(doc.rows)>=2 and len({r['speaker'] for r in doc.rows})>=2,'转写或说话人缺失')
                sp.table.setCurrentCell(0,3);sp.focus_text.setPlainText('石榴测试第一段。')
                sp.search.setText('石榴');sp.replace.setText('拾流');sp.replace_all();sp.format.select('txt')
                sp.detail.setChecked(True);sp.save_btn.click()
                verify('拾流测试第一段。' in doc.path.read_text('utf8'),'文案校对失败')
                step('转写与编辑 '+model,cues=len(doc.rows),speakers=sorted({r['speaker'] for r in doc.rows}))
        w.jobs.flush()
        if (DATA/'desktop.log').exists():verify(not (DATA/'desktop.log').read_text('utf8').strip(),'运行中发生界面异常，请检查桌面日志')
        report['ok']=True
    except BaseException:
        report['error']=traceback.format_exc()
        if sys.stderr:print(report['error'],file=sys.stderr)
    finally:
        if server:server.shutdown();server.server_close()
        save_json(out,report)
        w.jobs.shutdown();app.exit(0 if report['ok'] else 1)
