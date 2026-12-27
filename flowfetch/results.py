"""A virtualized media list. Painting a visible row creates no persistent child widgets."""
from __future__ import annotations
from PySide6.QtCore import QAbstractListModel,QModelIndex
from .widgets import *
from .locale import media_text
from .downloads import Choice
from .media import AUDIO_OUT

PICTOS={'video':'film','image':'image','audio':'audio-lines','subtitle':'captions'}

class MediaModel(QAbstractListModel):
    def __init__(self,page):
        super().__init__(page);self.page=page;self.indices=[]
    def rowCount(self,parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.indices)
    def data(self,index,role=Qt.DisplayRole):
        if not index.isValid() or index.row()>=len(self.indices):return None
        i=self.indices[index.row()]
        if i>=len(self.page.rows):return None
        item=self.page.rows[i]
        if role==Qt.UserRole:return i
        if role==Qt.DisplayRole:return item.title
        if role==Qt.AccessibleTextRole:return item.title+' '+media_text(item.text)
        if role==Qt.CheckStateRole:return Qt.Checked if i in self.page.selected else Qt.Unchecked
        return None
    def update_list(self,items):
        self.beginResetModel();self.indices=items;self.endResetModel()

class MediaRenderer(QStyledItemDelegate):
    def __init__(self,view):super().__init__(view);self.view=view
    def sizeHint(self,option,index):return QSize(120,68)
    def controls(self,r):
        return [(QRect(r.left()+3,r.top()+15,34,38),'toggle','选择或取消'),
                (QRect(r.right()-157,r.top()+18,70,32),'detail','资源选项'),
                (QRect(r.right()-80,r.top()+17,34,34),'quick','直接下载'),
                (QRect(r.right()-39,r.top()+17,34,34),'extra','更多操作')]
    def paint(self,p,option,index):
        page=self.view.page;i=index.data(Qt.UserRole)
        if i is None:return
        item=page.rows[i];r=option.rect;x=r.left();y=r.top()
        p.save();p.setRenderHint(QPainter.Antialiasing)
        hover=bool(option.state&QStyle.State_MouseOver)
        if hover:p.fillRect(r,QColor('#f7faff'))
        p.setPen(QColor('#ecf0f6'));p.drawLine(r.bottomLeft(),r.bottomRight())
        p.setBrush(QColor('#edf4ff'));p.setPen(Qt.NoPen);p.drawRoundedRect(QRect(x+42,y+15,38,38),10,10)
        p.drawPixmap(x+51,y+24,svg('radio' if item.live else PICTOS.get(item.kind,'file-text'),BLUE,20))
        font=QFont(option.font)
        def draw(rect,text,color,size,bold=False,align=LEFT):
            font.setPixelSize(size);font.setBold(bold);p.setFont(font);p.setPen(QColor(color))
            p.drawText(rect,align,p.fontMetrics().elidedText(str(text).replace('\n',' '),Qt.ElideRight,max(1,rect.width())))
        lead=(f'{item.number:03d}   ' if item.number and page.playlist else '')
        draw(QRect(x+91,y+9,r.width()-260,25),lead+item.title,'#1b3048',14,True)
        draw(QRect(x+91,y+35,r.width()-260,23),media_text(item.text),'#657790',12)
        cursor=self.view.viewport().mapFromGlobal(QCursor.pos())
        for rect,key,tip in self.controls(r):
            hot=hover and rect.contains(cursor)
            if key=='toggle':
                checked=i in page.selected
                p.setPen(QColor(BLUE if checked or hot else '#b6c9e1'))
                p.setBrush(QColor(BLUE if checked else '#ffffff'))
                p.drawRoundedRect(QRect(x+11,y+25,17,17),4,4)
                if checked:p.drawPixmap(x+12,y+26,svg('check','#fff',15))
            elif key=='detail':
                p.setPen(QColor('#bbd3fb' if hot else '#dce6f3'));p.setBrush(QColor('#f1f7ff' if hot else '#fff'))
                p.drawRoundedRect(rect,7,7)
                draw(rect,tr('读取中' if i in page.expanding else '选项'),BLUE if hot else ICON,12,False,CENTER)
            else:
                if hot:
                    p.setBrush(QColor('#e4efff'));p.setPen(Qt.NoPen);p.drawRoundedRect(rect,7,7)
                p.drawPixmap(rect.left()+8,rect.top()+8,svg('ellipsis' if key=='extra' else 'arrow-down-to-line',ICON if key=='extra' else BLUE,17))
        p.restore()
    def helpEvent(self,e,view,option,index):
        i=index.data(Qt.UserRole)
        if i is None:return False
        for rect,key,tip in self.controls(option.rect):
            if rect.contains(e.pos()):QToolTip.showText(e.globalPos(),tr(tip),view);return True
        item=self.view.page.rows[i]
        QToolTip.showText(e.globalPos(),(item.title+'\n'+media_text(item.text)).replace('<','‹')[:450],view);return True

class MediaList(QListView):
    def __init__(self,page):
        super().__init__();self.page=page;self.rows=MediaModel(page);self.setModel(self.rows)
        self.renderer=MediaRenderer(self);self.setItemDelegate(self.renderer)
        self.setUniformItemSizes(True);self.setMouseTracking(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel);self.setMinimumHeight(88)
        self.setStyleSheet('QListView{border:0;}')
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self.popup)
    def refresh(self):
        scroll=self.verticalScrollBar().value()
        self.rows.update_list(self.page.visible())
        self.verticalScrollBar().setValue(scroll)
    def popup(self,pt):
        idx=self.indexAt(pt)
        if idx.isValid():self.page.extra(idx.data(Qt.UserRole),self.viewport().mapToGlobal(pt))
    def handle(self,index,action,point=None):
        i=index.data(Qt.UserRole)
        if i is None:return
        if action=='toggle':
            self.page.toggle(i,i not in self.page.selected)
            self.update(index)
        elif action=='extra':self.page.extra(i,self.viewport().mapToGlobal(point))
        elif action=='detail':self.page.detail(i)
        elif action=='quick':self.page.quick(i)
    def mouseReleaseEvent(self,e):
        super().mouseReleaseEvent(e)
        pt=e.position().toPoint();idx=self.indexAt(pt)
        if not idx.isValid() or e.button()!=Qt.LeftButton:return
        for rect,action,_ in self.renderer.controls(self.visualRect(idx)):
            if rect.contains(pt):self.handle(idx,action,pt);return
    def mouseDoubleClickEvent(self,e):
        pos=e.position().toPoint();idx=self.indexAt(pos)
        if idx.isValid() and 40<pos.x()<self.viewport().width()-160:self.handle(idx,'detail')
    def keyPressEvent(self,e):
        if self.currentIndex().isValid() and e.key() in (Qt.Key_Space,Qt.Key_Enter,Qt.Key_Return):
            self.handle(self.currentIndex(),'toggle' if e.key()==Qt.Key_Space else 'detail');return
        super().keyPressEvent(e)

def range_selection(query,order):
    query=query.strip().replace('，',',').replace('–','-').replace('—','-')
    if not query:return list(order)
    selection=set()
    for piece in query.split(','):
        m=re.fullmatch(r'\s*(\d+)\s*(?:-\s*(\d+)\s*)?',piece)
        if not m:raise ValueError('请按示例填写序号范围')
        lo=int(m[1]);hi=int(m[2] or m[1])
        if not 1<=lo<=hi<=len(order):raise ValueError('序号超出当前筛选结果的范围')
        selection.update(order[lo-1:hi])
    return [i for i in order if i in selection]

class BatchDialog(QDialog):
    def __init__(self,page):
        super().__init__(page.host);self.page=page;self.order=page.visible()
        self.setWindowTitle(tr('批量选项'));self.resize(592,465)
        self.ranges=entry('例如 1-3, 5, 8-12，留空沿用当前勾选')
        self.quality=combo(QUALITIES.keys(),page.cfg.quality if page.playlist else page.quality.value())
        self.language=combo(LANGUAGES,page.cfg.audio_language)
        self.caps=combo({'按来源顺序':'',**{n:c for n,c in LANGUAGES.items() if c}},page.cfg.subtitle_language)
        self.afmt=combo({'原始音轨':'original',**{i.upper():i for i in AUDIO_OUT}},'mp3')
        self.cfmt=combo({x.upper():x for x in ('srt','txt','vtt','lrc','ass','json')})
        self.types={}
        section=base_layout(QGridLayout(),0,12)
        for i,(k,label) in enumerate([('original','原始资源'),('audio','单独音轨'),('subtitle','配套字幕'),('image','封面图片'),('description','发布文案')]):
            box=chk(label,k=='original');self.types[k]=box;section.addWidget(box,i//3,i%3)
        self.just_video=chk('仅保存独立画面轨（无声）')
        self.just_video.setVisible(any(page.rows[i].engine=='listing' or page.rows[i].engine=='yt' and any(v.get('kind')=='video' and v.get('has_audio') is False for v in page.rows[i].variants) for i in self.order))
        self.types['original'].toggled.connect(self.just_video.setEnabled)
        section.addWidget(self.just_video,1,2)
        self.caps.setEnabled(False);self.cfmt.setEnabled(False);self.afmt.setEnabled(False)
        self.types['subtitle'].toggled.connect(self.caps.setEnabled);self.types['subtitle'].toggled.connect(self.cfmt.setEnabled)
        self.types['audio'].toggled.connect(self.afmt.setEnabled)
        self.note=text('','danger',True);self.chosen=[]
        body=vertical(self,20,12)
        def line(name,w):
            l=text(name,'muted');l.setFixedWidth(102);return row(l,(w,1))
        put(body,text('批量选项','section'),text('序号按当前筛选结果从 1 开始。直播请单独选择，避免意外录制。','small',True),
            card(line('序号范围',self.ranges),section,divider(),line('最高画质',self.quality),line('音轨语言',self.language),
                 line('音频格式',self.afmt),line('字幕语言',self.caps),line('字幕格式',self.cfmt)),
            self.note,None,row(btn('仅更新勾选',slot=self.apply_selection,style='flat'),None,btn('取消',slot=self.reject),btn('加入任务','list-plus',self.start,'primary')))
    def selection(self):
        try:
            indices=range_selection(self.ranges.text(),self.order) if self.ranges.text().strip() else [i for i in self.order if i in self.page.selected]
            if not indices:raise ValueError('请先选择资源或填写序号')
            self.note.clear();return indices
        except ValueError as e:self.note.setText(tr(str(e)));return []
    def apply_selection(self):
        ids=self.selection()
        if ids:
            self.page.selected.difference_update(self.order);self.page.selected.update(ids)
            self.page.list.viewport().update();self.page.count();self.accept()
    def start(self):
        ids=self.selection()
        if not ids:return
        chosen=[]
        for i in ids:
            item=self.page.rows[i]
            if item.live:continue
            seen=set()
            for k,box in self.types.items():
                if not box.isChecked():continue
                actual=item.kind if k=='original' else k
                if actual in seen:continue
                if k=='audio' and not (item.kind in ('audio','video') and item.has_sound):continue
                if k=='image' and not (item.thumbnail or item.kind=='image' or item.engine=='listing'):continue
                if k=='subtitle' and not (item.captions or item.engine=='listing' or item.kind=='subtitle'):continue
                if k=='description' and not item.desc and item.engine!='listing':continue
                seen.add(actual)
                chosen.append((item,Choice(k,quality=self.quality.value(),language=self.language.value(),
                    caption=self.caps.value(),audio_fmt=self.afmt.value(),subtitle_fmt=self.cfmt.value(),
                    allow_live=False,video_only=(k=='original' and actual=='video' and self.just_video.isChecked()))))
        if not chosen:self.note.setText(tr('所选资源没有匹配的类型'));return
        self.chosen=chosen;self.accept()
