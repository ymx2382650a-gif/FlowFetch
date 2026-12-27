"""Offline speech transcription. The worker process loads the models only when used."""
from __future__ import annotations
from dataclasses import dataclass,asdict
from pathlib import Path
import json, os, re, subprocess, sys, tempfile, time
from .core import Job,Cancelled,DATA,FROZEN,ROOT,MODELS,NO_WINDOW,read_json,save_json,fmt_time
from .media import MediaError,probe,run_ff

RATE=16000
SHORT_LANGS={'','zh','en','ja','ko','yue'}
WHISPER_LANGS="en zh de es ru ko fr ja pt tr pl ca nl ar sv it id hi fi vi he uk el ms cs ro da hu ta no th ur hr bg lt la mi ml cy sk te fa lv bn sr az sl kn et mk br eu is hy ne mn bs kk sq sw gl mr pa si km sn yo so af oc ka be tg sd gu am yi lo uz fo ht ps tk nn mt sa lb my bo tl mg as tt haw ln ha ba jw su".split()
@dataclass
class Transcribe:
    model:str='sense'
    language:str=''
    speakers:bool=False
    count:int=0
    translate:bool=False
    max_piece:int=14
    sensitivity:float=.50

def _models(opts):
    names=['silero_vad.onnx']
    if opts.model=='sense':
        names.extend(['sense-model.int8.onnx','sense-tokens.txt'])
    else:
        names.extend(['base-encoder.int8.onnx','base-decoder.int8.onnx','base-tokens.txt'])
    if opts.speakers:names.extend(['segmentation.onnx','eres2net.onnx'])
    for n in names:
        if not (MODELS/n).is_file(): raise MediaError('缺少语音模型 '+n+'，请重新解压完整版本')
    return {k:str(MODELS/k) for k in names}

def _vad(samples,files,options,job):
    import sherpa_onnx as sh
    config=sh.VadModelConfig(silero_vad=sh.SileroVadModelConfig(
        model=files['silero_vad.onnx'],threshold=options.sensitivity,
        min_silence_duration=.42,min_speech_duration=.2,max_speech_duration=options.max_piece),sample_rate=RATE)
    vad=sh.VoiceActivityDetector(config,buffer_size_in_seconds=45)
    step=512
    clips=[]
    def drain():
        while not vad.empty():
            piece=vad.front
            begin=piece.start;end=begin+len(piece.samples)
            clips.append((max(0,begin-1600),min(len(samples),end+1200)))
            vad.pop()
    for i in range(0,len(samples),step):
        if i%16384==0:job.report(i/len(samples)*100,'检测语音与停顿')
        vad.accept_waveform(samples[i:i+step])
        drain()
    vad.flush()
    drain()
    for i in range(1,len(clips)):
        if clips[i-1][1]>clips[i][0]:
            middle=(clips[i-1][1]+clips[i][0])//2
            clips[i-1]=(clips[i-1][0],middle);clips[i]=(middle,clips[i][1])
    return clips

def _diarize(samples,files,opts,job):
    import sherpa_onnx as sh
    config=sh.OfflineSpeakerDiarizationConfig(
        segmentation=sh.OfflineSpeakerSegmentationModelConfig(
            pyannote=sh.OfflineSpeakerSegmentationPyannoteModelConfig(model=files['segmentation.onnx']),num_threads=3),
        embedding=sh.SpeakerEmbeddingExtractorConfig(model=files['eres2net.onnx'],num_threads=3),
        clustering=sh.FastClusteringConfig(num_clusters=opts.count if opts.count>0 else -1,threshold=.53),
        min_duration_on=.25,min_duration_off=.35)
    sd=sh.OfflineSpeakerDiarization(config)
    def progress(now,total):
        if job.cancelled.is_set():return 1
        job.report(now/max(total,1)*100,'区分说话人')
        return 0
    if len(samples)<RATE*1.2:return []
    results=sd.process(samples,callback=progress)
    job.check()
    return [(round(v.start*RATE),round(v.end*RATE),v.speaker) for v in results.sort_by_start_time()]

def _split_at_speakers(segments,speakers):
    for a,b in segments:
        if not speakers:
            yield a,b,None
            continue
        overlap=[(max(a,l),min(b,r),k) for l,r,k in speakers if r>a and l<b and min(b,r)-max(a,l)>.24*RATE]
        if not overlap:
            yield a,b,None
            continue
        prev=a;which=overlap[0][2]
        for i,(l,r,k) in enumerate(overlap[1:],1):
            cut=(overlap[i-1][1]+l)//2
            if which!=k and min(cut-prev,b-cut)>.55*RATE:
                yield prev,cut,which
                which=k;prev=cut
        yield prev,b,which

def _recognizer(files,opts):
    import sherpa_onnx as sh
    num=min(4,max(1,(os.cpu_count() or 4)//2))
    if opts.model=='sense':
        return sh.OfflineRecognizer.from_sense_voice(model=files['sense-model.int8.onnx'],
            tokens=files['sense-tokens.txt'],language=opts.language or 'auto',use_itn=True,num_threads=num)
    return sh.OfflineRecognizer.from_whisper(encoder=files['base-encoder.int8.onnx'],
        decoder=files['base-decoder.int8.onnx'],tokens=files['base-tokens.txt'],
        language=opts.language,task='translate' if opts.translate else 'transcribe',num_threads=num)

def transcribe(src,opts:Transcribe,job=None):
    import numpy as np
    job=job or Job()
    if opts.model not in ('sense','whisper'):raise MediaError('未知的语音模型')
    if not 0<=opts.count<=20 or not 2<=opts.max_piece<=28 or not 0.1<=opts.sensitivity<=.9:raise MediaError('转写参数超出可用范围')
    if opts.model=='sense' and opts.language not in SHORT_LANGS:raise MediaError('该语言请使用 Whisper 多语种模型')
    if opts.model=='whisper' and opts.language and opts.language not in WHISPER_LANGS:raise MediaError('请检查 Whisper 语言代码')
    files=_models(opts)
    info=probe(src)
    if not info['audio']: raise MediaError('未检测到音轨，无法生成文案')
    with tempfile.TemporaryDirectory(prefix='ff-voice-') as tmp:
        pcm=Path(tmp)/'speech.f32'
        run_ff(['-i',src,'-vn','-map','0:a:0','-ac','1','-ar','16000','-f','f32le',pcm],job.sub(0,6),info['duration'],'提取声音')
        arr=np.memmap(pcm,mode='r',dtype='float32')
        rows=[]
        try:
            parts=_vad(arr,files,opts,job.sub(6,10))
            if not parts:raise MediaError('未检测到语音，请检查音轨或降低检测阈值')
            people=[]
            if opts.speakers:
                job.report(16,'加载说话人模型',True)
                people=_diarize(arr,files,opts,job.sub(16,23))
            job.report(39,'正在载入本地语音模型',True)
            rec=_recognizer(files,opts)
            labels={}
            pieces=list(_split_at_speakers(parts,people))
            for i,(a,b,k) in enumerate(pieces):
                job.report(40+59*i/len(pieces),f'转写 {i+1} / {len(pieces)}  ·  {fmt_time(a/RATE)}',True)
                if b-a<.1*RATE:continue
                stream=rec.create_stream()
                stream.accept_waveform(RATE,arr[a:b])
                rec.decode_stream(stream)
                result=stream.result
                text=re.sub(r'<\|.*?\|>','',result.text).strip()
                if text:
                    if k is not None and k not in labels:labels[k]='说话人 '+str(len(labels)+1)
                    rows.append(dict(start=round(a/RATE,3),end=round(b/RATE,3),text=text,speaker=labels.get(k,'')))
        finally:
            arr._mmap.close()
        if not rows:raise MediaError('没有识别出有效的文字，请尝试其他语言或模型')
        job.report(100,f'已生成 {len(rows)} 段文字')
        return rows

def worker(folder):
    p=Path(folder)
    try:
        spec=read_json(p/'request.json')
        def rec(progress,note):
            try:save_json(p/'progress.json',[progress,note])
            except OSError:pass
        rows=transcribe(spec['file'],Transcribe(**spec['options']),Job(rec))
        save_json(p/'result.json',rows)
        return 0
    except Exception as e:
        save_json(p/'error.json',str(e));return 1

def isolated(src,opts,job):
    """Keep memory-intensive inference out of the desktop and release RAM on completion."""
    with tempfile.TemporaryDirectory(prefix='flowfetch-voice-') as tmp:
        p=Path(tmp)
        save_json(p/'request.json',{'file':str(Path(src).resolve()),'options':asdict(opts)})
        cmd=[sys.executable]+([] if FROZEN else [str(ROOT/'main.py')])+['--transcribe-worker',tmp]
        proc=subprocess.Popen(cmd,creationflags=NO_WINDOW,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            while proc.poll() is None:
                pc,msg=read_json(p/'progress.json',[0,'启动本地转写'])
                job.report(pc,msg)
                job.cancelled.wait(.25)
            job.check()
            if proc.returncode:
                raise MediaError(read_json(p/'error.json',f'语音组件退出（{proc.returncode}），请检查模型及可用内存'))
            data=read_json(p/'result.json')
            if not data: raise MediaError('没有生成转写结果')
            return data
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
