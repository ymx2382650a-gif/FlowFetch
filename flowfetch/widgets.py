"""Small shared Qt controls; all user or network text is treated as plain text."""
from __future__ import annotations
import os,sys,functools,re,subprocess,time,threading,json
from pathlib import Path
from PySide6.QtCore import Qt, QSize, QUrl, Signal, QObject, QTimer, QRectF, QRect, QPoint, QEvent, QLocale, QStandardPaths, QSignalBlocker
from PySide6.QtGui import (QAction,QColor,QIcon,QImage,QImageReader,QPixmap,QPainter,QPainterPath,QPen,QLinearGradient,
    QBrush,QFont,QFontMetrics,QClipboard,QShortcut,QKeySequence,QDesktopServices,QCursor,QPolygonF)
from PySide6.QtWidgets import *
from PySide6.QtSvg import QSvgRenderer
from . import VERSION, NAME, EN_NAME
from .core import (ASSETS, ROOT, DATA, BIN, MODELS, Settings, Job, Cancelled, ext, category, LABELS,
                   QUALITIES, LANGUAGES, fmt_size, fmt_time, safe_name, save_json,read_json, available_dir,
                   VIDEO, AUDIO, PICTURE, SUBS, RAW,NO_WINDOW,exe)
from .locale import tr,language
BLUE='#2065df'
ICON='#566e8c'
DARK='#223a55'
MUTED='#70849f'
MINT='#09987d'
RED='#c74a50'
ORANGE='#c7772e'
H=Qt.Horizontal
V=Qt.Vertical
CENTER=Qt.AlignCenter
RIGHT=Qt.AlignRight|Qt.AlignVCenter
LEFT=Qt.AlignLeft|Qt.AlignVCenter

def apply_theme(app,cfg):
    app.setStyle('Fusion')
    font=QFont('Microsoft YaHei UI');font.setPixelSize(14);app.setFont(font)
    palette=app.palette()
    palette.setColor(palette.ColorRole.PlaceholderText,QColor('#8495ac'))
    palette.setColor(palette.ColorRole.Highlight,QColor('#dbe9ff'))
    palette.setColor(palette.ColorRole.HighlightedText,QColor('#183d76'))
    palette.setColor(palette.ColorRole.Window,QColor('#f7f9fc'))
    palette.setColor(palette.ColorRole.Base,QColor('#ffffff'))
    palette.setColor(palette.ColorRole.Text,QColor('#1c344e'))
    palette.setColor(palette.ColorRole.WindowText,QColor('#1c344e'))
    app.setPalette(palette)
    language(cfg.language)
    style=(ASSETS/'style.qss').read_text('utf8')
    style=style.replace('@icons',(ASSETS/'icons').as_posix()).replace('@assets',ASSETS.as_posix())
    app.setStyleSheet(style)
    app.setWindowIcon(QIcon(str(ASSETS/'flow.ico')))

def repolish(w,name=None):
    if name is not None:w.setObjectName(name)
    w.style().unpolish(w);w.style().polish(w);w.update()

@functools.lru_cache(480)
def svg(name,color=ICON,size=19):
    is_brand=name.startswith('brand/')
    file=ASSETS/('brands/'+name[6:]+'.svg' if is_brand else 'icons/'+name+'.svg')
    if name=='logo':file=ASSETS/'mark.svg'
    if not file.exists():file=ASSETS/'icons'/'circle.svg'
    data=file.read_text('utf8').replace('currentColor',color)
    if is_brand:data=data.replace('<path ','<path fill="'+color+'" ')
    data=data.replace('stroke-width="2"','stroke-width="1.85"')
    px=QPixmap(size*2,size*2);px.fill(Qt.transparent)
    p=QPainter(px);p.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(data.encode()).render(p)
    p.end();px.setDevicePixelRatio(2)
    return px

@functools.lru_cache(450)
def icon(name,color=ICON,size=18):
    return QIcon(svg(name,color,size))

def image(name,color=ICON,size=20,box=0):
    w=QLabel();w.setAlignment(CENTER)
    w.setPixmap(svg(name,color,size));w.setFixedSize(box or size,box or size)
    if box:w.setObjectName('iconBadge')
    return w

def text(s='',style='',wrap=False):
    lab=QLabel()
    lab.setTextFormat(Qt.PlainText);lab.setText(tr(str(s)))
    if style:lab.setObjectName(style)
    if wrap:lab.setWordWrap(True)
    return lab

class Elide(QLabel):
    def __init__(self,s='',style=''):
        super().__init__()
        self.setTextFormat(Qt.PlainText);self.setObjectName(style)
        self.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.setMinimumWidth(22);self.setText(str(s))
    def setText(self,s):
        self.full=str(s);self.setToolTip(self.full.replace('<','‹')[:1000])
        self.fit()
    def fit(self):
        super().setText(self.fontMetrics().elidedText(self.full.replace('\n',' '),Qt.ElideRight,max(12,self.width()-2)))
    def resizeEvent(self,e):
        if hasattr(self,'full'):self.fit()
        super().resizeEvent(e)

def btn(label='',ico='',slot=None,style='',*,tip='',size=17,width=0,color='',check=False):
    w=QPushButton(tr(label))
    w.setAutoDefault(False);w.setDefault(False)
    w.setCursor(Qt.PointingHandCursor)
    if style:w.setObjectName(style)
    if ico:
        c=color or ('#ffffff' if style=='primary' else BLUE if style in ('soft','text') else ICON)
        w.setIcon(icon(ico,c,size));w.setIconSize(QSize(size,size))
    if slot:w.clicked.connect(lambda checked=False:slot())
    if tip:w.setToolTip(tr(tip))
    if check:w.setCheckable(True)
    if width:w.setFixedWidth(width)
    elif not label:w.setFixedSize(34,34);w.setStyleSheet('padding:0;min-height:0;')
    return w

def ibtn(ico,slot=None,tip='',color=ICON,size=17):
    return btn('',ico,slot,'icon',tip=tip,color=color,size=size)

def chk(label,checked=False):
    w=QCheckBox(tr(label));w.setChecked(checked);w.setCursor(Qt.PointingHandCursor)
    return w

def entry(hint='',value=''):
    w=QLineEdit(str(value));w.setPlaceholderText(tr(hint));w.setClearButtonEnabled(True)
    return w

class Combo(QComboBox):
    def wheelEvent(self,e):e.ignore()
    def value(self):return self.currentData() if self.currentData() is not None else self.currentText()
    def select(self,value):
        i=self.findData(value)
        if i<0:i=self.findText(str(value))
        if i>=0:self.setCurrentIndex(i)
    def put(self,items,cur=None):
        self.clear()
        for k,v in (items.items() if isinstance(items,dict) else ((x,x) for x in items)):
            self.addItem(tr(str(k)),v)
        if cur is not None:self.select(cur)

def combo(items,cur=None,width=0):
    w=Combo();w.setCursor(Qt.PointingHandCursor);w.put(items,cur)
    w.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    w.setMinimumContentsLength(4)
    if width:w.setFixedWidth(width)
    else:w.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed)
    w.setMaxVisibleItems(12)
    return w

class Spin(QSpinBox):
    def wheelEvent(self,e):e.ignore()
class FSpin(QDoubleSpinBox):
    def wheelEvent(self,e):e.ignore()
def spin(lo,hi,val,step=1,suffix='',w=0):
    x=FSpin() if any(isinstance(v,float) for v in (lo,hi,step,val)) else Spin()
    if isinstance(x,FSpin):x.setDecimals(2)
    x.setRange(lo,hi);x.setSingleStep(step);x.setValue(val)
    if suffix:x.setSuffix(tr(suffix))
    if w:x.setFixedWidth(w)
    return x

def base_layout(l,margin=0,gap=8):
    if isinstance(margin,int):margin=(margin,)*4
    l.setContentsMargins(*margin);l.setSpacing(gap)
    return l

def vertical(parent=None,margin=0,gap=10):return base_layout(QVBoxLayout(parent),margin,gap)
def horizontal(parent=None,margin=0,gap=8):return base_layout(QHBoxLayout(parent),margin,gap)

def put(l,*items):
    for x in items:
        if x is None:l.addStretch(1)
        elif isinstance(x,int):l.addSpacing(x)
        elif isinstance(x,tuple):
            if isinstance(x[0],QLayout):l.addLayout(*x)
            else:l.addWidget(*x)
        elif isinstance(x,QLayout):l.addLayout(x)
        else:l.addWidget(x)
    return l
def row(*items,gap=8):return put(horizontal(gap=gap),*items)
def col(*items,gap=8):return put(vertical(gap=gap),*items)
def pane(layout,name=''):
    w=QFrame()
    if name:w.setObjectName(name)
    w.setLayout(layout);return w
def card(*items,margin=18,gap=12,name='formCard'):
    return pane(put(vertical(margin=margin,gap=gap),*items),name)

def divider():
    x=QFrame();x.setObjectName('divider');x.setFixedHeight(1);return x

def scroller(content=None):
    q=QScrollArea();q.setWidgetResizable(True);q.setFrameShape(QFrame.NoFrame)
    q.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    if content:q.setWidget(content)
    return q

def clear_layout(l):
    while l.count():
        child=l.takeAt(0)
        if child.widget():child.widget().deleteLater()
        elif child.layout():clear_layout(child.layout())

def message(parent,title,detail,question=False):
    m=QMessageBox(parent)
    m.setTextFormat(Qt.PlainText)
    m.setWindowTitle(tr(title));m.setText(tr(str(detail)))
    m.setIcon(QMessageBox.Question if question else QMessageBox.Information)
    ok=m.addButton(tr('确定'),QMessageBox.AcceptRole)
    if question:m.addButton(tr('取消'),QMessageBox.RejectRole)
    m.setDefaultButton(ok)
    m.exec();accepted=m.clickedButton()==ok
    m.deleteLater();return accepted

def pick_paths(parent,mode='all',multi=True):
    mapping={'video':VIDEO-{'mpd','m3u8','m4s'},'image':PICTURE,'audio':AUDIO,'av':(VIDEO|AUDIO)-{'mpd','m3u8','m4s'},
             'overlay':VIDEO|PICTURE,'subtitle':SUBS,'merge':VIDEO|AUDIO|SUBS,'all':VIDEO|AUDIO|PICTURE|SUBS}
    filters=tr('媒体文件')+' ('+' '.join('*.'+s for s in sorted(mapping[mode]))+');;'+tr('所有文件')+' (*)'
    getter=QFileDialog.getOpenFileNames if multi else QFileDialog.getOpenFileName
    result=getter(parent,tr('选择文件'),'',filters)[0]
    if multi:return result
    return [result] if result else []

def open_file(path,select=False):
    if not path:return False
    p=Path(path)
    if not p.exists():return False
    if select and os.name=='nt' and p.is_file():
        subprocess.Popen(['explorer.exe','/select,',os.path.normpath(str(p))],creationflags=NO_WINDOW)
        return True
    if select and p.is_file():p=p.parent
    if p.is_file() and ext(p) not in VIDEO|AUDIO|PICTURE|SUBS|{'json','md','pdf','html','log'}:p=p.parent
    return QDesktopServices.openUrl(QUrl.fromLocalFile(str(p.resolve())))

def open_web(url):
    from .discovery import checked
    return QDesktopServices.openUrl(QUrl(checked(url)))

class DropBox(QFrame):
    dropped=Signal(list)
    def __init__(self,title,desc,img='file-plus-2',mode='all',multi=True,height=148):
        super().__init__();self.setObjectName('drop');self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor);self.setMinimumHeight(height)
        self.mode=mode;self.multi=multi
        layout=vertical(self,14,8)
        self.ico=image(img,BLUE,26,48)
        self.caption=text(title,'strong',True);self.caption.setAlignment(CENTER)
        self.sub=text(desc,'small',True);self.sub.setAlignment(CENTER)
        put(layout,None,(self.ico,0,CENTER),self.caption,self.sub,None)
    def choose(self):
        paths=pick_paths(self,self.mode,self.multi)
        if paths:self.dropped.emit(paths)
    def mouseReleaseEvent(self,e):
        if e.button()==Qt.LeftButton and self.rect().contains(e.position().toPoint()):self.choose()
    def dragEnterEvent(self,event):
        if event.mimeData().hasUrls() and any(x.isLocalFile() for x in event.mimeData().urls()):
            event.acceptProposedAction();self.setProperty('hot',True);repolish(self)
    def dragLeaveEvent(self,event):
        self.setProperty('hot',False);repolish(self)
    def dropEvent(self,event):
        paths=[x.toLocalFile() for x in event.mimeData().urls() if x.isLocalFile() and Path(x.toLocalFile()).is_file()]
        self.setProperty('hot',False);repolish(self)
        if paths:
            event.acceptProposedAction();self.dropped.emit(paths if self.multi else paths[:1])

class FileList(QListWidget):
    changed=Signal()
    def __init__(self,mode='av',limit=5000):
        super().__init__()
        self.mode=mode;self.limit=limit
        self.setAcceptDrops(True);self.setDragDropMode(QAbstractItemView.DropOnly)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setTextElideMode(Qt.ElideMiddle)
        self.setIconSize(QSize(19,19))
        self.setMinimumHeight(95)
        self.key=QShortcut(QKeySequence.Delete,self);self.key.setContext(Qt.WidgetWithChildrenShortcut)
        self.key.activated.connect(self.remove_selected)
    def paths(self):return [self.item(i).data(Qt.UserRole) for i in range(self.count())]
    def add_files(self,paths):
        existing=set(self.paths())
        for p in map(Path,paths):
            if self.count()>=self.limit:break
            path=str(p)
            if path in existing or not p.is_file():continue
            existing.add(path)
            kind=category(ext(p))
            i=QListWidgetItem(icon({'video':'file-video','image':'file-image','audio':'file-audio'}.get(kind,'file-text'),BLUE),p.name)
            i.setData(Qt.UserRole,path);i.setToolTip(path+'\n'+fmt_size(p.stat().st_size));i.setSizeHint(QSize(0,39))
            self.addItem(i)
        self.changed.emit()
    def choose(self):self.add_files(pick_paths(self,self.mode))
    def remove_selected(self):
        for it in self.selectedItems():self.takeItem(self.row(it))
        self.changed.emit()
    def empty(self):self.clear();self.changed.emit()
    def dragEnterEvent(self,event):
        if event.mimeData().hasUrls():event.acceptProposedAction()
    def dragMoveEvent(self,event):
        if event.mimeData().hasUrls():event.acceptProposedAction()
    def dropEvent(self,event):
        self.add_files([p.toLocalFile() for p in event.mimeData().urls() if p.isLocalFile()]);event.acceptProposedAction()

class FileRow(QFrame):
    def __init__(self,hint='',mode='video'):
        super().__init__()
        self.field=entry(hint);self.mode=mode
        put(horizontal(self), (self.field,1),ibtn('folder-open',self.choose,'选择文件'))
    def choose(self):
        files=pick_paths(self,self.mode,False)
        if files:self.field.setText(files[0])
    def value(self):return self.field.text().strip().strip('"')

class Page(QWidget):
    def __init__(self,host,title,subtitle=''):
        super().__init__()
        self.host=host; self.cfg=host.cfg;self.jobs=host.jobs
        self.layout_main=vertical(self,(27,23,27,16),16)
        self.title=text(title,'title')
        self.top=row(self.title,None,gap=9)
        self.layout_main.addLayout(self.top)
        if subtitle:self.layout_main.addWidget(text(subtitle,'muted',True))
        self.body=vertical(gap=14);self.layout_main.addLayout(self.body,1)
    def tip(self,s):self.host.toast(s)
    def on_show(self):pass
    def add_job(self,*args,**kwargs):
        return self.jobs.add(*args,**kwargs)
    def announce(self,n):
        if n:
            self.host.go('tasks');self.tip(f'已加入 {n} 项任务')
    def cfg_copy(self):return self.host.cfg.clone()
    def gate(self,condition,warning):
        if not condition:self.tip(warning)
        return bool(condition)
