"""Produce source/extension archives and verify release contents. Never scan private work data."""
from __future__ import annotations
import sys,json,hashlib,zipfile,argparse
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from flowfetch import VERSION
RELEASE=ROOT/'release'
CODE=f'拾流-{VERSION}-源码.zip'
EXT=f'拾流-{VERSION}-浏览器扩展.zip'
KIT=f'拾流-{VERSION}-离线构建依赖.zip'
SETUP=f'拾流-{VERSION}-Windows-x64-安装包.exe'
FOLDERS=('flowfetch','tests','installer','scripts','assets','docs','vendor/licenses','extension')
SINGLE=('main.py','native_host.py','FlowFetch.spec','requirements.lock','README.md','LICENSE',
        'CONTRIBUTING.md','THIRD_PARTY.md','CHANGELOG.md','.gitignore','.gitattributes')

def digest(path):
    with path.open('rb') as file:return hashlib.file_digest(file,'sha256').hexdigest()

def sources():
    for name in SINGLE:
        yield ROOT/name
    for folder in FOLDERS:
        for f in (ROOT/folder).rglob('*'):
            if not f.is_file():continue
            if '__pycache__' in f.parts or f.suffix in ('.pyc','.pyo','.tmp','.log','.part') or f.name in ('Thumbs.db','desktop.ini','.DS_Store'):continue
            if f.suffix.lower() in ('.exe','.dll','.key','.env','.pem','.pfx','.bak') or f.is_symlink() or not f.resolve().is_relative_to(ROOT):
                raise ValueError('Unexpected source file: '+f.name)
            yield f

def compress(dest,base,files):
    if dest.exists():raise FileExistsError(f'Choose an empty destination or move the existing archive: {dest}')
    with zipfile.ZipFile(dest,'x',zipfile.ZIP_DEFLATED,compresslevel=8) as output:
        for path in sorted(files,key=lambda x:x.as_posix().casefold()):
            name=path.relative_to(base).as_posix()
            if not path.is_file():raise FileNotFoundError(path)
            if path.stat().st_size>12_000_000:raise ValueError('Unexpectedly large source file: '+name)
            output.write(path,name)
    with zipfile.ZipFile(dest) as archive:
        if archive.testzip():raise ValueError(dest.name)
        print('Verified',dest.name,len(archive.namelist()),'files',dest.stat().st_size,'bytes')

def archives(dest):
    dest.mkdir(exist_ok=True,parents=True)
    files=list(sources())
    compress(dest/CODE,ROOT,files)
    compress(dest/EXT,ROOT/'extension',[p for p in files if p.is_relative_to(ROOT/'extension')])

def manifest(dest):
    def sums(paths):
        return ''.join(f'{digest(path)}  {path.relative_to(dest).as_posix()}\n' for path in paths)
    exe=dest/'FlowFetch'/'FlowFetch.exe'
    if not exe.exists():raise FileNotFoundError(exe)
    contents=sorted(p for p in (dest/'FlowFetch').rglob('*') if p.is_file())
    tree=dest/'程序清单.sha256'
    tree.write_text(sums(contents),'utf-8')
    checks=dest/'校验.sha256'
    verify=[dest/name for name in (SETUP,EXT,CODE,KIT)]+[exe,tree]
    verify.extend(f for f in sorted((dest/'验收记录').glob('*')) if f.is_file())
    if (dest/'先读我.txt').is_file():verify.append(dest/'先读我.txt')
    checks.write_text(sums(verify),'utf8')
    print(len(contents),'application files,',len(verify),'release checksums')

def check(dest):
    for name in ('校验.sha256','程序清单.sha256'):
        lines=(dest/name).read_text('utf8').splitlines()
        for line in lines:
            expected,entry=line.split('  ',1)
            path=dest/entry
            if not path.resolve().is_relative_to(dest.resolve()) or not path.is_file() or digest(path)!=expected:
                raise RuntimeError('Integrity check failed: '+entry)
        print(name,len(lines),'passed')

if __name__=='__main__':
    args=argparse.ArgumentParser()
    args.add_argument('action',choices=('archives','manifest','check'))
    args.add_argument('--out',type=Path,default=RELEASE)
    cfg=args.parse_args()
    {'archives':archives,'manifest':manifest,'check':check}[cfg.action](cfg.out.resolve())
