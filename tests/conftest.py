import os,sys,subprocess
from pathlib import Path
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
os.environ.setdefault('FLOWFETCH_HOME', str(ROOT/'.work/testhome'))
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from flowfetch.core import Settings,exe,NO_WINDOW

def ff(args):
    subprocess.run([exe('ffmpeg'),'-v','error','-y',*map(str,args)],check=True,creationflags=NO_WINDOW)

def make_media(d):
    from PIL import Image
    d=Path(d)
    d.mkdir(parents=True,exist_ok=True)
    main=d/'短片 sample.mp4'
    ff(['-f','lavfi','-i','testsrc2=size=320x180:rate=25:duration=4','-f','lavfi','-i','sine=frequency=520:sample_rate=44100:duration=4','-af',"volume=0:enable='between(t,1,2.2)'",'-c:v','libx264','-pix_fmt','yuv420p','-preset','veryfast','-c:a','aac',main])
    ff(['-f','lavfi','-i','color=c=0x206EDB:s=180x256:d=0.64:r=25','-c:v','libx264',d/'intro.mp4'])
    ff(['-i',main,'-vn',d/'audio.wav'])
    Image.new('RGBA',(80,25),(255,0,42,200)).save(d/'印记.png')
    (d/'subtitle.srt').write_text('1\n00:00:00,150 --> 00:00:01,500\n你好\n\n2\n00:00:02,130 --> 00:00:03,450\n第二段\n',encoding='utf8')
    (d/'text.txt').write_text('测试素材\nsecond line\n',encoding='utf8')
    return d

@pytest.fixture(scope='session')
def media(tmp_path_factory):
    return make_media(tmp_path_factory.mktemp('样例 001'))

@pytest.fixture
def cfg(tmp_path):
    return Settings(output=str(tmp_path/'导出内容 test'),proxy='direct')

@pytest.fixture(scope='session')
def app():
    # Mirror the actual product: one QApplication and one application style per process.
    from flowfetch.widgets import QApplication, apply_theme, QEvent
    application=QApplication.instance() or QApplication([])
    application.setQuitOnLastWindowClosed(False)
    apply_theme(application,Settings(language='zh'))
    yield application
    application.sendPostedEvents(None,QEvent.DeferredDelete)
    application.processEvents()
