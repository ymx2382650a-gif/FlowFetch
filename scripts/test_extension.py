"""Integration test in an isolated Chromium test profile. No personal browser data is used."""
from pathlib import Path
from playwright.sync_api import sync_playwright
import sys,os,tempfile,shutil,threading,time,json
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from functools import partial
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root));sys.path.insert(0,str(root/'tests'))
from flowfetch.bridge import EXT_ID
from conftest import make_media,ff

work=root/'.work'
fixture=make_media(work/'browser-site')
shutil.copyfile(fixture/'短片 sample.mp4',fixture/'clip.mp4')
from PIL import Image
Image.new('RGB',(320,235),(25,125,180)).save(fixture/'photo.png')
ff(['-i',fixture/'clip.mp4','-g','25','-c:v','libx264','-c:a','aac','-hls_time','1','-hls_list_size','0',fixture/'list.m3u8'])
ff(['-i',fixture/'clip.mp4','-codec','copy','-f','dash','-seg_duration','1',(fixture/'demo.mpd').as_posix()])
(fixture/'index.html').write_text("""<!doctype html><meta charset="utf-8"><title>网页媒体测试 · 拾流</title>
<video src="clip.mp4" poster="photo.png" controls preload="metadata"><track kind="subtitles" src="captions.vtt" srclang="zh"></video>
<audio src="audio.wav" controls></audio><img src="photo.png" alt="测试图片"><a href="list.m3u8">测试直播清单</a>
<a href="demo.mpd">分段视频示例</a><a href="caption.srt">中文字幕</a>
<a href="https://www.bilibili.com/video/BV1nK4y1Q7NK/">作品示例</a>
<a href="https://www.youtube.com/watch?v=jNQXAC9IVRw">频道示例</a>
<script>fetch('/foo.m3u8');</script>""",encoding='utf-8')
(fixture/'foo.m3u8').write_text('#EXTM3U\n#EXT-X-ENDLIST')
(fixture/'captions.vtt').write_text('WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nFlowFetch')
(fixture/'caption.srt').write_text('1\n00:00:00,000 --> 00:00:01,000\nTest')
class Quiet(SimpleHTTPRequestHandler):
    def log_message(self,*a):pass
server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,directory=str(fixture)))
threading.Thread(target=server.serve_forever,daemon=True).start()
url=f'http://127.0.0.1:{server.server_port}/'
ext=Path(os.getenv('FLOWFETCH_EXTENSION',root/'extension')).resolve()
exe=Path(os.getenv('FLOWFETCH_BROWSER',work/'downloads/chrome-win64/chrome.exe'))
try:
    with tempfile.TemporaryDirectory(dir=work,prefix='pw-') as profile,sync_playwright() as p:
        ctx=p.chromium.launch_persistent_context(profile,executable_path=str(exe),
            headless=True,accept_downloads=False,viewport={'width':440,'height':610},
            args=['--disable-extensions-except='+str(ext),'--load-extension='+str(ext),'--disable-background-networking','--no-first-run'])
        try:
            errors=[]
            worker=ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event('serviceworker',timeout=12000)
            print('Worker loaded:',worker.url,flush=True)
            assert worker.url==f'chrome-extension://{EXT_ID}/worker.js'
            tab=ctx.pages[0] if ctx.pages else ctx.new_page()
            tab.goto(url);tab.wait_for_timeout(650)
            tid=worker.evaluate("async () => (await chrome.tabs.query({})).find(t=>t.url.startsWith('http://127.0.0.1:')).id")
            print('Detected by headers:',worker.evaluate("async id=>(await chrome.storage.session.get('media:'+id))['media:'+id]?.map(e=>e.kind)",tid))
            panel=ctx.new_page()
            panel.on('pageerror',lambda e: errors.append(str(e)))
            panel.on('console',lambda e: print('console',e.text[:190],flush=True) if e.type=='error' else None)
            panel.goto(f'chrome-extension://{EXT_ID}/panel.html?tab={tid}')
            panel.wait_for_selector('#rows article',timeout=6000)
            panel.wait_for_timeout(450)
            rows=panel.locator('#rows article')
            print('Media rows:',rows.count(),rows.all_inner_texts())
            assert rows.count()>=8
            panel.wait_for_function("() => document.getElementById('host').dataset.state!=='checking'",timeout=18000)
            state=panel.locator('#host').get_attribute('data-state')
            print('Host status',state,flush=True)
            if os.getenv('EXPECT_FLOWFETCH_HOST'):assert state=='ready'
            panel.screenshot(path=work/'panel-test.png')
            assert panel.locator('#float').is_hidden()
            assert panel.locator('#side').is_visible()
            print('Side panel options',worker.evaluate('() => chrome.sidePanel.getOptions({})'))
            side=ctx.new_page()
            side.goto(f'chrome-extension://{EXT_ID}/panel.html?tab={tid}&side')
            side.wait_for_selector('#rows article')
            assert side.locator('#side').is_hidden()
            side.close()
            panel.locator('[data-kind=page]').click()
            assert rows.count()==2
            panel.locator('[data-kind=subtitle]').click()
            panel.locator('article').filter(has_text='中文字幕').locator('button.preview').click()
            assert 'Test' in panel.locator('dialog pre').inner_text(timeout=4500)
            panel.locator('#close').click()
            panel.locator('[data-kind=stream]').click()
            assert rows.count()>=2
            for part in ('测试直播清单','分段视频示例'):
                panel.locator('article').filter(has_text=part).locator('button.preview').click()
                panel.wait_for_selector('dialog video',timeout=4500)
                assert panel.locator('#saveBrowser').is_hidden()
                try:
                    panel.wait_for_function("() => document.querySelector('dialog video')?.readyState>=1",timeout=7000)
                    panel.locator('dialog video').evaluate('v => { v.muted=true; v.play().catch(()=>{}); }')
                    panel.wait_for_function("() => (document.querySelector('dialog video')?.currentTime||0)>0.1",timeout=7000)
                    print(part,'decoded playback',flush=True)
                except Exception:
                    print(part, 'playback not ready',panel.locator('#viewer').inner_text(),errors,flush=True)
                    if os.environ.get('REQUIRE_STREAM_PREVIEW'):raise
                panel.locator('#close').click()
            panel.locator('[data-kind=image]').click()
            assert rows.count()==1
            panel.locator('.preview').first.click()
            panel.wait_for_selector('dialog img',timeout=2500)
            assert panel.locator('#saveBrowser').is_visible()
            assert panel.evaluate("() => browserTarget(active[0]).saveAs")
            panel.locator('#close').click()
            panel.locator('[data-kind=audio]').click()
            assert rows.count()==1
            panel.locator('#all').check()
            if os.environ.get('EXPECT_FLOWFETCH_HOST'):
                for kind in ('video','image','subtitle'):
                    panel.locator(f'[data-kind={kind}]').click()
                    panel.locator('#all').check()
                panel.locator('[data-kind=stream]').click()
                for part in ('测试直播清单','分段视频示例'):
                    panel.locator('article').filter(has_text=part).locator('input').check()
                print('Selection',panel.locator('#send').inner_text(),flush=True)
            assert panel.locator('#send').is_enabled()
            panel.locator('#send').click()
            panel.wait_for_selector('#message',state='visible',timeout=18000)
            print('Host response:',panel.locator('#message').inner_text())
            if os.environ.get('EXPECT_FLOWFETCH_HOST'):
                assert '已将' in panel.locator('#message').inner_text()
                result=Path(os.environ['FLOWFETCH_HOME'])/'self-test.json'
                for _ in range(180):
                    info=json.loads(result.read_text('utf8'))
                    receipt=next((s for s in info['steps'] if s['case']=='真实浏览器到文件'),None)
                    if receipt:break
                    if info.get('error'):raise ValueError(info['error'])
                    panel.wait_for_timeout(300)
                assert receipt,info
                print('Verified',receipt,flush=True)
                suffixes=[Path(p).suffix for p in receipt['files']]
                assert suffixes.count('.mp4')>=3 and '.wav' in suffixes and '.png' in suffixes and suffixes.count('.srt')>=2,suffixes
            panel.locator('[data-kind=video]').click()
            panel.locator('button.preview').first.click()
            panel.wait_for_selector('dialog video',timeout=2000)
            panel.locator('#close').click()
            panel.locator('[data-kind=""]').click()
            panel.locator('#size').select_option('102400')
            assert rows.count()>=2
            panel.locator('#sort').select_option('large')
            assert 'WAV' in rows.first.inner_text()
            panel.locator('#sort').select_option('small')
            assert 'MP4' in rows.first.inner_text()
            panel.locator('#size').select_option('0')
            panel.locator('#q').fill('not_found_55555')
            assert rows.count()==0
            panel.locator('#q').fill('')
            panel.locator('#clear').click()
            panel.wait_for_timeout(250)
            assert rows.count()==0
            assert not errors,errors
            print('Extension test passed')
        finally:ctx.close()
finally:server.shutdown();server.server_close()
