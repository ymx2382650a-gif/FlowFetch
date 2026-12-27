"""Render demonstration data in Qt without capturing the user's desktop."""
from pathlib import Path
import os,sys,traceback,time
root=Path(__file__).resolve().parents[1]
os.environ['FLOWFETCH_HOME']=str(root/'.work/ui-profile')
sys.path.insert(0,str(root))
from flowfetch.widgets import *
from flowfetch.window import MainWindow
from flowfetch.discovery import Resource
from flowfetch.transcript import Transcript
from flowfetch.home import Details
from flowfetch.tasks import Task
app=QApplication([])
if app.platformName()=='offscreen' and sys.platform=='win32':
    # Qt's offscreen font database has no Windows fonts by default.
    from PySide6.QtGui import QFontDatabase
    for name in ('msyh.ttc','msyhbd.ttc','segoeui.ttf','seguisb.ttf','seguisym.ttf','consola.ttf','arial.ttf'):
        font=Path(os.environ['WINDIR'])/'Fonts'/name
        if font.exists():QFontDatabase.addApplicationFont(str(font))
lang=sys.argv[1] if len(sys.argv)>1 else 'zh'
cfg=Settings(language=lang,output=r'D:\媒体\拾流下载' if lang=='zh' else r'D:\Media\FlowFetch')
apply_theme(app,cfg)
if app.platformName()=='offscreen' and sys.platform=='win32':
    app.setStyleSheet(app.styleSheet().replace('"Segoe UI",sans-serif','"Segoe UI","Segoe UI Symbol",sans-serif'))
errors=[]
def catch(t,e,tb):traceback.print_exception(t,e,tb);errors.append(str(e))
sys.excepthook=catch
w=MainWindow(cfg,inbox=False);w.test_mode=True;w.setAttribute(Qt.WA_DontShowOnScreen)
w.show()
w.pages['plugin'].folder.setText(r'D:\Apps\FlowFetch\extension')
out=root/'.work'/('screens-'+lang)
out.mkdir(exist_ok=True)
if len(sys.argv)>2:w.resize(*map(int,sys.argv[2:4]))
print('window',w.size(),w.minimumSizeHint(),app.platformName(),app.primaryScreen().availableGeometry())
def snap(name,widget=w):
    app.processEvents();app.processEvents()
    shot=widget.grab()
    shot.save(str(out/(name+'.png')))
    shot.scaledToWidth(1050,Qt.SmoothTransformation).save(str(out/(name+'-small.png')))
    print(name,widget.size(),widget.minimumSizeHint())
for k in w.pages:
    w.go(k);snap(k)
    if k=='edit':
        p=w.pages[k]
        p.show_editor(1)
        for i in range(p.tabs.count()):
            p.tabs.setCurrentIndex(i)
            snap('edit'+str(i))
    if k=='settings':
        p=w.pages[k]
        for i in range(1,4):
            p.tabs.setCurrentIndex(i);snap('settings'+str(i))
w.go('speech');sp=w.pages['speech']
sp.load_doc(Transcript('转写样片',[{'speaker':'说话人 1','start':0.,'end':2.63,'text':'你好，欢迎使用拾流。'},{'speaker':'说话人 2','start':3.,'end':6.,'text':'Sample speech to check the interface.'}],'本地语音识别'));snap('doc')
items=[Resource('https://samples.example.org/'+str(i),'媒体样片  '+str(i),kind='video' if i%2 else 'audio',duration=i+20,variants=[dict(kind='video',id='301',height=720)],captions={'zh':[]},desc='示例文案') for i in range(1,12)]
w.review(items);snap('results')
d=Details(w,items[0]);d.setAttribute(Qt.WA_DontShowOnScreen);d.show();snap('detail',d);d.close()
w.go('tasks');queue=w.jobs
for i,state in enumerate(['已取消','失败','已完成','等待中','已暂停','运行中']):
    t=Task('测试短片 '+str(i),['合并','下载','转写','转换','下载','直播'][i],None,state=state,percent=54,can_pause=True,record=i==5)
    t.job.is_live=t.record
    t.status=['任务已取消','文件已移动','已导出字幕','等待中','已暂停，可继续','00:02:54  ·  1.6 MB/s'][i]
    queue.items.insert(0,t);queue.added.emit(t)
w.pages['tasks'].filter()
snap('active')
w.collapse();snap('collapsed')
w.close()
if errors:sys.exit(1)
