"""Verify and restore the locked x64 build inputs, even before creating the build venv."""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
LOCK = json.loads((ROOT/'scripts/inputs.lock.json').read_text('utf8'))
CACHE = ROOT/'.work/downloads'
NSIS = '.work/downloads/nsis.zip'
FFMPEG = 'https://github.com/GyanD/codexffmpeg/releases/download/8.1.1/ffmpeg-8.1.1-essentials_build.zip'
NODE = 'https://nodejs.org/dist/v24.15.0/win-x64/node.exe'

def target(key):
    location=ROOT/key
    if key not in LOCK or not location.resolve().is_relative_to(ROOT):
        raise ValueError('Unexpected dependency path: '+str(key))
    return location

def matches(path,key):
    if not path.is_file() or path.stat().st_size!=LOCK[key]['bytes']:
        return False
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()==LOCK[key]['sha256']

def install_stream(key,stream):
    path=target(key)
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False,suffix='.partial') as f:
        stage=Path(f.name)
        try:
            length=0
            while data:=stream.read(1024*1024):
                length+=len(data)
                if length>LOCK[key]['bytes']:raise ValueError('Invalid length: '+key)
                f.write(data)
            f.close()
            if not matches(stage,key):raise ValueError('SHA-256 mismatch: '+key)
            os.replace(stage,path)
        finally:
            f.close()
            stage.unlink(missing_ok=True)

def restore_archive(file):
    with zipfile.ZipFile(file) as z:
        names=z.namelist()
        if len(names)!=len(set(names)) or set(names)!=set(LOCK):
            raise ValueError('Dependency kit must match scripts/inputs.lock.json')
        for key,info in LOCK.items():
            if matches(target(key),key):continue
            if z.getinfo(key).file_size!=info['bytes']:raise ValueError('Invalid length: '+key)
            with z.open(key) as f:install_stream(key,f)

def make_kit(file):
    file=Path(file)
    file.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(file,'x',allowZip64=True) as z:
        for key in LOCK:
            f=target(key)
            if not matches(f,key):raise RuntimeError('Cannot package altered dependency: '+key)
            method=zipfile.ZIP_STORED if f.suffix in ('.zip','.whl') else zipfile.ZIP_DEFLATED
            print(f.name, flush=True)
            z.write(f,key,compress_type=method,compresslevel=5 if method else None)
    print('Dependency kit',len(LOCK),file.stat().st_size)

def unpack_nsis():
    path=target(NSIS)
    if not matches(path,NSIS):raise ValueError('NSIS build input invalid')
    with zipfile.ZipFile(path) as z:
        folder=(CACHE/'nsis-3.11').resolve()
        if not folder.is_relative_to(ROOT):raise ValueError('Bad NSIS location')
        for entry in z.infolist():
            if not (CACHE/entry.filename).resolve().is_relative_to(folder):raise ValueError('Bad NSIS path')
        z.extractall(CACHE)

def wheel(key):
    if matches(target(key),key):return
    filename=Path(key).name
    package,version=filename.split('-')[:2]
    for attempt in range(4):
        try:
            with urllib.request.urlopen(f'https://pypi.org/pypi/{package}/{version}/json',timeout=45) as f:
                item=next(i for i in json.load(f)['urls'] if i['filename'].lower()==filename.lower())
            if item['digests']['sha256']!=LOCK[key]['sha256']:raise ValueError('PyPI digest mismatch: '+filename)
            with urllib.request.urlopen(item['url'],timeout=150) as inp:install_stream(key,inp)
            print('Verified',filename,flush=True)
            return
        except Exception:
            if attempt==3:raise
            time.sleep(2**attempt)

def fetch_tools():
    # This phase runs with the locked wheels installed, so requests is available.
    import prepare
    from transfer import transfer
    unchecked=[k for k in LOCK if not matches(target(k),k)]
    if NSIS in unchecked:prepare.download('nsis.zip')
    needs=set()
    for key in unchecked:
        if key.startswith('models/'):
            name=Path(key).name
            if name.startswith('sense-'):name='sensevoice.tar.bz2'
            if name=='segmentation.onnx':name='segment.tar.bz2'
            needs.add(name)
    with concurrent.futures.ThreadPoolExecutor(3) as pool:list(pool.map(prepare.download,sorted(needs)))
    key='vendor/bin/node.exe'
    if key in unchecked:
        tmp=CACHE/'node.exe.part'
        transfer(NODE,tmp,LOCK[key]['sha256'])
        with tmp.open('rb') as f:install_stream(key,f)
        tmp.unlink(missing_ok=True)
    if any(k.startswith('vendor/bin/ff') for k in unchecked):
        tmp=CACHE/'ffmpeg-essentials.zip'
        transfer(FFMPEG,tmp)
        with zipfile.ZipFile(tmp) as z:
            for exe in ('ffmpeg.exe','ffprobe.exe'):
                member=next(n for n in z.namelist() if n.endswith('/bin/'+exe))
                with z.open(member) as inp:install_stream('vendor/bin/'+exe,inp)

def verify():
    errors=[k for k in LOCK if not matches(target(k),k)]
    if errors:
        raise SystemExit('Missing or changed build inputs. Supply the matching dependencies ZIP or run with -Online.\n'+'\n'.join(errors[:8]))
    extras=[p.name for p in (ROOT/'.work/wheels').glob('*.whl') if p.relative_to(ROOT).as_posix() not in LOCK]
    if extras:raise SystemExit('Unexpected wheels in build cache: '+', '.join(extras))
    for folder in ('models','vendor/bin'):
        for p in (ROOT/folder).rglob('*'):
            if p.is_file() and p.relative_to(ROOT).as_posix() not in LOCK:
                raise SystemExit('Unexpected runtime input: '+p.name)
    unpack_nsis()
    print('Verified all',len(LOCK),'locked inputs.',flush=True)

def main():
    if sys.version_info[:2]!=(3,11) or sys.maxsize<2**32 or sys.platform!='win32':
        raise SystemExit('Use CPython 3.11 for Windows x64')
    args=argparse.ArgumentParser()
    group=args.add_mutually_exclusive_group()
    group.add_argument('--archive',type=Path)
    group.add_argument('--create',type=Path)
    group.add_argument('--download-wheels',action='store_true')
    group.add_argument('--download-runtime',action='store_true')
    flags=args.parse_args()
    CACHE.mkdir(exist_ok=True,parents=True)
    if flags.create:return make_kit(flags.create)
    if flags.download_wheels:
        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            list(pool.map(wheel,[k for k in LOCK if k.endswith('.whl')]))
        return
    if flags.archive:restore_archive(flags.archive)
    if flags.download_runtime:fetch_tools()
    verify()

if __name__=='__main__':main()
