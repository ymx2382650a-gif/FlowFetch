from pathlib import Path
import os,io
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QPainter,QImage
from PySide6.QtCore import Qt
from PySide6.QtSvg import QSvgRenderer
from PIL import Image
root=Path(__file__).resolve().parents[1]
app=QApplication([])
r=QSvgRenderer(str(root/'assets/mark.svg'))
for n in [16,32,48,64,128,256]:
    img=QImage(n,n,QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p=QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    r.render(p);p.end()
    if n in (16,32,48,128):img.save(str(root/f'extension/icon{n}.png'))
    if n==256:
        img.save(str(root/'assets/flow.png'))
        with Image.open(root/'assets/flow.png') as logo:
            logo.save(root/'assets/flow.ico',sizes=[(x,x) for x in (16,20,24,32,40,48,64,96,128,256)])
