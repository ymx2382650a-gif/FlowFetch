"""Exercise Chrome or Edge Native Messaging using a fresh QA profile, preserving existing registrations."""
from __future__ import annotations
from pathlib import Path
import contextlib,os,sys,subprocess,winreg,time,tempfile,json
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from flowfetch import HOST
from flowfetch.bridge import BROWSERS,ORIGIN,manifest
from flowfetch.core import NO_WINDOW

@contextlib.contextmanager
def registered(folder,edge):
    filename=str((folder/'native-host.json').resolve())
    paths=[f'Software\\{BROWSERS[int(edge)]}\\NativeMessagingHosts\\{HOST}']
    current=winreg.HKEY_CURRENT_USER
    views=[winreg.KEY_WOW64_32KEY,winreg.KEY_WOW64_64KEY]
    created=[]
    for path in paths:
        for v in views:
            try:
                with winreg.OpenKey(current,path,0,winreg.KEY_READ|v) as key:
                    raise RuntimeError('Existing FlowFetch registration left untouched')
            except FileNotFoundError:pass
    try:
        for path in paths:
            for v in views:
                with winreg.CreateKeyEx(current,path,0,winreg.KEY_WRITE|v) as key:
                    winreg.SetValueEx(key,'',0,winreg.REG_SZ,filename)
                    created.append((path,v))
        yield
    finally:
        for path,v in reversed(created):
            try:
                with winreg.OpenKey(current,path,0,winreg.KEY_READ|v) as key:
                    if winreg.QueryValueEx(key,'')[0]!=filename:continue
                winreg.DeleteKeyEx(current,path,v,0)
            except FileNotFoundError:pass
        print('Test registration removed',flush=True)

def run():
    edge='--edge' in sys.argv
    folder=Path(os.getenv('FLOWFETCH_BIN',root/'.work/dist/FlowFetch')).resolve()
    assert (folder/'FlowFetchHost.exe').is_file()
    qa=Path(tempfile.mkdtemp(prefix='host-edge-' if edge else 'host-chrome-',dir=root/'.work'))
    print('QA',qa,flush=True)
    engine=Path(r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe') if edge else root/'.work/downloads/chrome-win64/chrome.exe'
    env={**os.environ,'FLOWFETCH_HOME':str(qa),'FLOWFETCH_WAIT_FOR_HOST':'1','EXPECT_FLOWFETCH_HOST':'1',
        'FLOWFETCH_EXTENSION':str(folder/'extension'),'FLOWFETCH_BROWSER':str(engine),'PYTHONUTF8':'1'}
    env.pop('FLOWFETCH_SPEECH_FIXTURE',None)
    result=qa/'self-test.json'
    with registered(folder,edge):
        app=subprocess.Popen([str(folder/'FlowFetch.exe'),'--self-test'],cwd=folder,env=env,creationflags=NO_WINDOW)
        try:
            for i in range(140):
                if app.poll() is not None:raise RuntimeError('App exited before receiving links')
                if result.exists() and '等待浏览器发送' in result.read_text('utf8'):break
                time.sleep(.3)
            assert result.exists() and '等待浏览器发送' in result.read_text('utf8')
            check=subprocess.run([sys.executable,str(root/'scripts/test_extension.py')],cwd=root,env=env,creationflags=NO_WINDOW,capture_output=True,timeout=120)
            print(check.stdout.decode('utf8','replace'),flush=True)
            if check.stderr:print(check.stderr.decode('utf8','replace'),file=sys.stderr)
            check.check_returncode()
            app.wait(140)
            report=json.loads(result.read_text('utf8'))
            assert report['ok'],report.get('error')
            print('Browser -> Native Messaging -> Windows app -> files passed',flush=True)
        finally:
            if app.poll() is None:app.terminate();app.wait(15)
            if (qa/'desktop.log').exists():print((qa/'desktop.log').read_text('utf8')[-1200:])

if __name__=='__main__':run()
