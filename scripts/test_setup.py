"""Isolated install/relaunch/uninstall using the real installer and a separate QA registration."""
from pathlib import Path
import hashlib,os,sys,winreg,tempfile,json,subprocess,time
root=Path(__file__).resolve().parents[1]
work=root/'.work'
setup=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else work/'FlowFetch-Setup-x64.exe'
directory=Path(tempfile.mkdtemp(prefix='setup-',dir=work))
target=directory/'拾流 安装测试'
profile=directory/'独立数据'
record=directory/'verification.json'
flag=0x08000000

def fetch(path,name=''):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,'Software\\'+path) as k:return winreg.QueryValueEx(k,name)[0]
    except FileNotFoundError:return None

def states():
    return {key:fetch(key,'InstallLocation' if 'Uninstall' in key else '') for key in (
        'Google\\Chrome\\NativeMessagingHosts\\app.flowfetch.desktop',
        'Microsoft\\Edge\\NativeMessagingHosts\\app.flowfetch.desktop',
        'Microsoft\\Windows\\CurrentVersion\\Uninstall\\FlowFetch')}

def run():
    def log(case,**values):
        results.append(dict(check=case,**values));record.write_text(json.dumps(results,ensure_ascii=False,indent=2),'utf8');print(case,values,flush=True)
    def install(dest):
        line=subprocess.list2cmdline([str(setup),'/S','/FLOWFETCH_TEST'])+' /D='+str(dest)
        return subprocess.run(line,env=env,creationflags=flag,timeout=600).returncode
    results=[]
    print('Verification directory:',directory,flush=True)
    assert setup.is_file() and target.resolve().is_relative_to(directory.resolve())
    assert not target.exists()
    key=r'FlowFetch-Test\Install'
    assert fetch(key,'InstallLocation') is None,'Existing isolated test key left unchanged'
    env={**os.environ,'FLOWFETCH_HOME':str(profile),'TEMP':str(directory),'TMP':str(directory)}
    baseline=states()
    other=directory/'非空目录';other.mkdir()
    outsider=other/'example.txt';outsider.write_text('original','utf8')
    assert install(other)!=0 and not (other/'FlowFetch.exe').exists() and outsider.read_text('utf8')=='original'
    log('保护非空目录')
    start=time.monotonic()
    code=install(target)
    if code!=0:raise RuntimeError(f'NSIS install failed {code}')
    exe=target/'FlowFetch.exe';uninstaller=target/'Uninstall.exe'
    assert all(p.exists() for p in [exe,target/'FlowFetchHost.exe',target/'native-host.json',uninstaller])
    assert fetch(key,'InstallLocation')==str(target)
    assert states()==baseline
    log('安装并核对隔离注册项',elapsed=round(time.monotonic()-start,2))
    sentinel=target/'用户自建目录'/'需要保留.txt'
    sentinel.parent.mkdir()
    sentinel.write_text('preserve local data','utf8')
    protected=target/'user-media.keep'
    protected.write_bytes(b'must survive uninstall')
    for attempt in range(2):
        start=time.monotonic()
        r=subprocess.run([str(exe),'--self-test'],cwd=target,env=env,creationflags=flag,timeout=350)
        doc=json.loads((profile/'self-test.json').read_text('utf8'))
        assert r.returncode==0 and doc['ok'],doc.get('error',r.returncode)
        history=json.loads((profile/'history.json').read_text('utf8'))
        if attempt==0:initial=len(history)
        else:assert len(history)>initial
        log('启动和完整功能检查' if not attempt else '再次启动并读取上次历史',elapsed=round(time.monotonic()-start,2),records=len(history),checks=len(doc['steps']))
    media=next((profile/'验证导出').glob('*.mp4'))
    before=hashlib.sha256(media.read_bytes()).hexdigest()
    start=time.monotonic()
    proc=subprocess.run([str(uninstaller),'/S'],env=env,creationflags=flag,timeout=160)
    assert proc.returncode==0
    for i in range(400):
        if not exe.exists() and not uninstaller.exists() and not (target/'_internal').exists():break
        time.sleep(.25)
    assert not exe.exists() and not uninstaller.exists() and not (target/'_internal').exists()
    assert {p for p in target.rglob('*') if p.is_file()}=={protected,sentinel}
    assert fetch(key,'InstallLocation') is None
    assert states()==baseline
    assert protected.read_bytes()==b'must survive uninstall'
    assert sentinel.read_text('utf8')=='preserve local data'
    assert hashlib.sha256(media.read_bytes()).hexdigest()==before
    log('卸载、保留两个自建文件及输出、核对注册项',elapsed=round(time.monotonic()-start,2))
    (work/'logs/last-setup.json').write_text(record.read_text('utf8'),encoding='utf8')

if __name__=='__main__':run()
