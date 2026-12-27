"""Build an NSIS installer. Generate a precise removal list, never a recursive deletion."""
from pathlib import Path
import subprocess,os,sys,json
root=Path(__file__).resolve().parents[1]
cache=root/'.work'
source=cache/'dist'/'FlowFetch'
nsis=cache/'downloads/nsis-3.11/makensis.exe'
setup=cache/'FlowFetch-Setup-x64.exe'

def quote(f):
    name=str(f.relative_to(source)).replace('$','$$')
    if len(name)>380 or '"' in name:raise ValueError(name)
    return '"$INSTDIR\\'+name+'"'

def build():
    if not (source/'FlowFetch.exe').exists():raise FileNotFoundError('Stage the application first')
    files=sorted(f for f in source.rglob('*') if f.is_file())
    dirs=sorted([f for f in source.rglob('*') if f.is_dir()],key=lambda f:len(f.parts),reverse=True)
    if any(f.is_symlink() or not f.resolve().is_relative_to(source.resolve()) for f in files+dirs):raise RuntimeError('Unexpected path in stage')
    lines=['Delete '+quote(f) for f in files]+['RMDir '+quote(f) for f in dirs]
    (cache/'installed-files.nsh').write_text('\n'.join(lines)+'\n','utf-8-sig')
    size=sum(p.stat().st_size for p in files)//1024
    args=[str(nsis),'/INPUTCHARSET','UTF8','/V3',f'/DSIZEKB={size}',str(root/'installer/FlowFetch.nsi')]
    print('Building installer',len(files),'files',size,'KB',flush=True)
    out=subprocess.run(args,cwd=root/'installer',stdout=subprocess.PIPE,stderr=subprocess.STDOUT,creationflags=0x08000000)
    log=out.stdout.decode('mbcs','replace').replace('\r\r\n','\n').replace('\r\n','\n')
    (cache/'logs').mkdir(parents=True,exist_ok=True)
    (cache/'logs/installer.log').write_text(log,encoding='utf-8')
    print(log[-2500:],flush=True)
    if out.returncode:sys.exit(out.returncode)
    if not setup.exists() or setup.stat().st_size<100_000_000:sys.exit('Installer output missing')
    print(setup,setup.stat().st_size,'bytes')
if __name__=='__main__':build()
