"""Add the offline runtime, documentation and extension to a PyInstaller directory."""
from __future__ import annotations
from pathlib import Path
import importlib.metadata as metadata
import os,sys,shutil,json,re
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from flowfetch.bridge import manifest
from flowfetch import VERSION
dist=ROOT/'.work/dist/FlowFetch'

def stage():
    if not (dist/'FlowFetch.exe').is_file() or not (dist/'FlowFetchHost.exe').is_file():raise RuntimeError('Run PyInstaller first')
    for name in ('assets','vendor','models','extension','docs'):
        shutil.copytree(ROOT/name,dist/name,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','*.tmp','*.partial','*.log','*.pyc','.DS_Store'))
    for name in ('LICENSE','README.md','THIRD_PARTY.md','CONTRIBUTING.md','CHANGELOG.md','requirements.lock'):
        p=ROOT/name
        if p.is_file():shutil.copyfile(p,dist/p.name)
    native=manifest();native['path']='FlowFetchHost.exe'
    (dist/'native-host.json').write_text(json.dumps(native,indent=2)+'\n','utf8')
    target=dist/'vendor/licenses/python-packages'
    target.mkdir(parents=True,exist_ok=True)
    exclude={'pytest','pluggy','iniconfig','pygments','pefile','pywin32-ctypes','pyinstaller-hooks-contrib','altgraph'}
    report=[]
    for line in (ROOT/'requirements.lock').read_text('utf8').splitlines():
        if not line or line.startswith('#'):continue
        name=line.split('==')[0]
        if name.lower() in exclude:continue
        pkg=metadata.distribution(name)
        info=pkg.metadata
        record={'name':info['Name'],'version':pkg.version,'source':'https://pypi.org/project/'+info['Name']+'/'+pkg.version+'/'}
        files=[p for p in pkg.files or [] if ('/licenses/' in str(p).lower() or any(k in p.name.lower() for k in ('licence','license','copying','copyright','credits','notice'))) and p.suffix.lower() not in ('.pyc','.py','.pyd','.dll','.exe','.h','.hpp','.cpp','.ts','.qml','.js')]
        if name.lower().startswith(('pyside6','shiboken6')):
            files=[p for p in files if 'commercial' not in p.name.lower()]
        here=target/name;here.mkdir(exist_ok=True)
        if name.lower().startswith(('pyside6','shiboken6')):
            for licensefile in ('Qt-LGPL-3.0.txt','Qt-GPL-3.0.txt'):
                shutil.copyfile(ROOT/'vendor/licenses'/licensefile,here/licensefile)
        for i,f in enumerate(files):
            if f.locate().is_file():shutil.copyfile(f.locate(),here/(str(i).zfill(2)+'-'+f.name))
        license=info.get('License-Expression') or info.get('License') or '; '.join(c.replace('License :: ','') for c in info.get_all('Classifier',[]) if c.startswith('License ::'))
        record['license']=license.splitlines()[0][:120] if license else ''
        (here/'package.txt').write_text(record['name']+' '+pkg.version+'\n'+record['source']+'\n'+str(license or '')+'\n',encoding='utf8')
        report.append(record)
    python_license=Path(sys.base_prefix)/'LICENSE.txt'
    if python_license.is_file():shutil.copyfile(python_license,target/'Python.txt')
    (target/'inventory.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n','utf8')
    (dist/'FlowFetch.version').write_text(VERSION+'\n',encoding='ascii')
    count=0;size=0
    for f in dist.rglob('*'):
        if f.is_file():size+=f.stat().st_size;count+=1
    print('Staged',dist,'files',count,'MiB',round(size/2**20,1))

if __name__=='__main__':stage()
