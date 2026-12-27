"""Support resumable transfers of public, large build-time dependencies."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import os, time, re, requests, hashlib, shutil

def transfer(url, partial, digest=None, threads=4):
    partial=Path(partial)
    partial.parent.mkdir(parents=True,exist_ok=True)
    common={'Accept-Encoding':'identity'}
    def verify():
        if digest:
            with partial.open('rb') as f:
                if hashlib.file_digest(f,'sha256').hexdigest()!=digest:
                    partial.unlink(missing_ok=True)
                    raise ValueError('Checksum mismatch: '+partial.name)
    with requests.get(url,stream=True,timeout=(18,60),headers={**common,'Range':'bytes=0-0'}) as resp:
        resp.raise_for_status()
        match=re.fullmatch(r'bytes 0-0/(\d+)',resp.headers.get('Content-Range',''))
        if resp.status_code!=206 or not match:
            if resp.status_code!=200:raise ValueError('Invalid download headers')
            with partial.open('wb') as out:
                for chunk in resp.iter_content(65536):out.write(chunk)
            verify()
            return
        total=int(match.group(1))
    start=partial.stat().st_size if partial.exists() else 0
    if start>total:
        partial.unlink()
        start=0
    chunk=3*1024*1024
    pieces=list(range(start,total,chunk))
    def one(a):
        b=min(a+chunk,total)-1
        p=partial.with_name(partial.name+f'.{a}-{b}')
        for k in range(5):
            try:
                local=p.stat().st_size if p.exists() else 0
                if local==b-a+1: return p
                header={**common,'Range':f'bytes={a+local}-{b}'}
                with requests.get(url,headers=header,timeout=(18,65),stream=True) as resp:
                    resp.raise_for_status()
                    if resp.headers.get('Content-Range')!=f'bytes {a+local}-{b}/{total}':raise ValueError('Unexpected byte range')
                    with p.open('ab') as out:
                        for data in resp.iter_content(65536):out.write(data)
                if p.stat().st_size!=b-a+1: raise ValueError('Truncated file')
                return p
            except Exception:
                if k==4:raise
                time.sleep(k+1)
    if pieces:
        with ThreadPoolExecutor(max_workers=threads) as pool:
            parts=list(pool.map(one,pieces))
        with partial.open('ab') as out:
            for p in parts:
                with p.open('rb') as f:shutil.copyfileobj(f,out)
                p.unlink()
    if partial.stat().st_size!=total: raise ValueError('Truncated download')
    verify()
