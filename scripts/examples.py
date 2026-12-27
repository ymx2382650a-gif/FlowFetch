"""Make a short original moving waveform tutorial from the local two-voice test fixture."""
from pathlib import Path
import sys, os, subprocess, wave, math, json
import numpy as np
from PySide6.QtGui import QGuiApplication,QFont,QPainter,QImage,QColor,QPen,QPainterPath
from PySide6.QtCore import Qt,QRectF,QPointF
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from flowfetch.media import render_subtitles,probe
from flowfetch.core import exe,NO_WINDOW
dialogue=[
    (0.084,5.735,'说话人 1','欢迎使用拾流，今天我们介绍如何在电脑上处理视频。'),
    (7.38,10.695,'说话人 2','First, open the file and select the video format.'),
    (12.468,17.095,'说话人 1','请在下方选择保存位置，然后点击开始转换。'),
    (18.676,20.103,'说话人 2','The new file is ready.'),
    (20.756,22.087,'说话人 2','Thank you for listening.')
]
rows=[dict(start=a,end=b,speaker=s,text=t) for a,b,s,t in dialogue]
folder=root/'docs'/'示例素材'
target=folder/'双人对话.mp4'
voice=root/'.work/voice/双人测试.wav'
def make():
    folder.mkdir(parents=True,exist_ok=True)
    if not voice.is_file():raise FileNotFoundError('Run scripts/test_speech.ps1 first')
    app=QGuiApplication([])
    with wave.open(str(voice),'rb') as inp:
        assert inp.getframerate()==16000 and inp.getnchannels()==1
        sound=np.frombuffer(inp.readframes(inp.getnframes()),'<i2').astype(float)
        length=len(sound)/16000
    w,h=960,540
    fps=24
    frames=math.ceil(length*fps)
    n=103;window=400
    envelope=np.sqrt(np.mean(np.pad(sound,(window*n,window*n+(-len(sound))%window)).reshape(-1,window)**2,axis=1))
    envelope=(envelope/(max(envelope)+1))**.52
    thumb=QImage(str(root/'assets/flow.png'))
    cmd=[exe('ffmpeg'),'-v','error','-y','-f','rawvideo','-pix_fmt','bgra','-s',f'{w}x{h}','-r',str(fps),'-i','pipe:0',
        '-i',str(voice),'-c:v','libx264','-crf','19','-threads','4','-pix_fmt','yuv420p','-c:a','aac','-b:a','96k','-ar','44100',
        '-movflags','+faststart','-metadata','title=拾流 · 双人语音练习',str(target)]
    child=subprocess.Popen(cmd,stdin=subprocess.PIPE,creationflags=NO_WINDOW)
    for frame in range(frames):
        t=frame/fps
        row=max(i for i,e in enumerate(dialogue) if e[0]-.16<=t)
        a,b,s,words=dialogue[row]
        first=s.endswith('1')
        color=QColor('#2064ef' if first else '#008974')
        img=QImage(w,h,QImage.Format_ARGB32)
        img.fill(QColor('#f4f7fc'))
        p=QPainter(img);p.setRenderHint(QPainter.Antialiasing);p.setRenderHint(QPainter.SmoothPixmapTransform)
        def label(rect,text,sz,c,bold=False,align=Qt.AlignCenter):
            f=QFont('Microsoft YaHei UI');f.setPixelSize(sz);f.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
            p.setFont(f);p.setPen(QColor(c));p.drawText(QRectF(*rect),align|Qt.AlignVCenter,text)
        p.drawImage(QRectF(55,40,46,46),thumb)
        label((115,38,280,48),'拾流   FlowFetch',24,'#122742',True,Qt.AlignLeft)
        label((490,40,411,46),'双人语音练习      %02d / 05'%(row+1),19,'#51637f',False,Qt.AlignRight)
        p.setPen(Qt.NoPen);p.setBrush(QColor('white'));p.drawRoundedRect(QRectF(55,121,850,296),23,23)
        p.setBrush(QColor('#ecf3ff' if first else '#e9f8f4'));p.drawRoundedRect(QRectF(371,151,218,47),23,23)
        label((371,151,218,47),s+('    ·    中文' if first else '    ·    English'),19,color,True)
        p.setPen(Qt.NoPen)
        pos=t*16000/window+n
        for j in range(n):
            v=pos+j-n//2
            k=int(v);e=envelope[k]*(1-(v-k))+envelope[k+1]*(v-k)
            height=6+84*e
            p.setBrush(color if j<=n//2 else QColor('#c5d5ec'))
            p.drawRoundedRect(QRectF(120+j*7,269-height/2,4.2,height),2,2)
        label((66,320,828,62),words,27,'#18304e',True)
        p.setPen(Qt.NoPen);p.setBrush(QColor('#dfe8f7'));p.drawRoundedRect(QRectF(58,462,842,7),4,4)
        p.setBrush(color);p.drawRoundedRect(QRectF(58,462,842*t/length,7),4,4)
        label((58,473,320,32),'00:%02d'%int(t),17,'#5b718f',False,Qt.AlignLeft)
        label((580,473,320,32),'00:%02d'%math.ceil(length),17,'#5b718f',False,Qt.AlignRight)
        p.end()
        child.stdin.write(img.constBits())
    child.stdin.close()
    if child.wait()!=0:raise RuntimeError('Example render failed')
    (folder/'对照字幕.srt').write_text(render_subtitles(rows,'srt'),encoding='utf-8')
    (folder/'对照文字.txt').write_text(render_subtitles(rows,'txt',True,True),encoding='utf-8')
    logo=QImage(420,104,QImage.Format_ARGB32);logo.fill(Qt.transparent)
    p=QPainter(logo);p.setRenderHint(QPainter.Antialiasing);p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.setPen(Qt.NoPen);p.setBrush(QColor(255,255,255,218));p.drawRoundedRect(QRectF(1,1,418,102),20,20)
    p.drawImage(QRectF(17,16,72,72),thumb);label((102,4,300,94),'拾流   FlowFetch',34,'#163151',True)
    p.end();logo.save(str(folder/'示例水印.png'))
    data=probe(target)
    assert abs(data['duration']-length)<.2 and data['video'] and data['audio']
    print('Example',target.name,data['duration'],target.stat().st_size)

if __name__=='__main__':make()
