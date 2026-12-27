"""Fetch public upstream models and build tools. No application data is used."""
from pathlib import Path
import hashlib, json, os, shutil, sys, time, tarfile, zipfile, concurrent.futures
import requests

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".work/downloads"
MODELS = ROOT / "models"
LIC = ROOT / 'vendor/licenses'
for path in [CACHE, MODELS, LIC]:
    path.mkdir(parents=True, exist_ok=True)

K2 = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
HF = "https://huggingface.co/csukuangfj/sherpa-onnx-whisper-base/resolve/main/"
SOURCES = {
    "base-encoder.int8.onnx": HF + "base-encoder.int8.onnx",
    "base-decoder.int8.onnx": HF + "base-decoder.int8.onnx",
    "base-tokens.txt": HF + "base-tokens.txt",
    "segment.tar.bz2": K2+"speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2",
    "eres2net.onnx": K2+"speaker-recongition-models/3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx",
    "silero_vad.onnx": K2+"asr-models/silero_vad.onnx",
    "sensevoice.tar.bz2": K2+"asr-models/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17.tar.bz2",
    "nsis.zip":"https://downloads.sourceforge.net/project/nsis/NSIS%203/3.11/nsis-3.11.zip",
    "Whisper.txt":"https://raw.githubusercontent.com/openai/whisper/main/LICENSE",
    "3D-Speaker.txt":"https://raw.githubusercontent.com/modelscope/3D-Speaker/main/LICENSE",
    "Silero.txt":"https://raw.githubusercontent.com/snakers4/silero-vad/master/LICENSE",
    "sherpa-onnx.txt":"https://raw.githubusercontent.com/k2-fsa/sherpa-onnx/master/LICENSE",
}
LOCK = ROOT/'scripts/sources.lock.json'
hashes = json.loads(LOCK.read_text('utf-8')) if LOCK.exists() else {}
def sha(p):
    with open(p,'rb') as f: return hashlib.file_digest(f, 'sha256').hexdigest()
def download(name):
    dest = (MODELS if name.endswith('.onnx') or name == 'base-tokens.txt' else LIC if name.endswith('.txt') else CACHE) / name
    tmp = dest.with_suffix(dest.suffix+'.partial')
    if not dest.exists() or name in hashes and sha(dest)!=hashes[name]:
        for attempt in range(4):
            try:
                from transfer import transfer
                transfer(SOURCES[name],tmp,hashes.get(name))
                with open(tmp,'rb') as f: prefix = f.read(24)
                if b'<html' in prefix.lower() or tmp.stat().st_size<100 or name.endswith('.onnx') and tmp.stat().st_size<100000: raise ValueError("Invalid response")
                if name in hashes and sha(tmp)!=hashes[name]: raise ValueError("Checksum mismatch")
                tmp.replace(dest)
                break
            except Exception as e:
                print(name, str(e)[:190],flush=True)
                if attempt==3: raise
                time.sleep(2**attempt)
    print(name, dest.stat().st_size, flush=True)
    hashes[name]=sha(dest)
    if name.endswith('.bz2'):
        with tarfile.open(dest, 'r:bz2') as f:
            for m in f:
                if not m.isfile(): continue
                fn=Path(m.name).name
                target=None
                if name=='segment.tar.bz2' and fn=='model.onnx': target=MODELS/'segmentation.onnx'
                if name=='sensevoice.tar.bz2' and fn in ('model.int8.onnx','tokens.txt'): target=MODELS/('sense-'+fn)
                if fn.startswith(('LICENSE','README')): target=LIC/(name.split('.')[0]+'-'+fn+'.txt')
                if target:
                    with target.open('wb') as out: shutil.copyfileobj(f.extractfile(m),out)
    if name=='nsis.zip':
        with zipfile.ZipFile(dest) as zf:
            for n in zf.namelist():
                if not (CACHE/n).resolve().is_relative_to(CACHE.resolve()): raise ValueError('Unexpected archive path')
            zf.extractall(CACHE)
if __name__=='__main__':
    names=[n for n in SOURCES if not sys.argv[1:] or n in sys.argv[1:]]
    errors=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        futures={pool.submit(download,n):n for n in names}
        for f in concurrent.futures.as_completed(futures):
            if f.exception(): errors.append(futures[f])
    if not LOCK.exists() and not errors and len(hashes)==len(SOURCES):
        LOCK.write_text(json.dumps(hashes,indent=2,sort_keys=True)+'\n','utf-8')
    if errors: sys.exit('Failed: '+', '.join(errors))
