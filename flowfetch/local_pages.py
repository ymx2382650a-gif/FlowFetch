"""Batch conversion, batch video editing and track assembly."""
from __future__ import annotations
from dataclasses import replace
from .widgets import *
from .media import VIDEO_OUT,AUDIO_OUT,IMAGE_OUT,convert
from .editor import Edit,FILTERS,RATIOS,POSITIONS,edit_one,tracks,merge,preview_frame

def option(label,control,extra=None,width=96):
    field=text(label,'muted')
    field.setFixedWidth(max(width,field.fontMetrics().horizontalAdvance(field.text())+6))
    l=row(field,(control,1))
    if extra is not None:l.addWidget(extra)
    return l

def format_combo(items,cur=None,width=0):
    return combo({x.upper():x for x in items},cur,width)

def tile(label,details,ico,call,color=BLUE,check=False,height=90):
    w=btn(label,slot=call,style='tile',check=check)
    w.setText('');w.setAccessibleName(tr(label))
    w.setMinimumHeight(height);w.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Preferred)
    b=image(ico,color,23,43)
    b.setStyleSheet('background:'+{'#09987d':'#e2f7ef','#9657cc':'#f4ebff','#bc723a':'#fff2e6'}.get(color,'#eaf2ff')+';border-radius:12px;')
    title=text(label,'strong');desc=text(details,'small',True)
    put(horizontal(w,13,11),b,(col(title,desc,gap=4),1))
    for lab in (b,title,desc):lab.setAttribute(Qt.WA_TransparentForMouseEvents)
    return w

class FileGroup(QFrame):
    def __init__(self,mode='av',title='点击选择文件，或将文件拖到此处',hint='可同时添加多个文件',img='file-plus-2',height=166):
        super().__init__()
        self.box=DropBox(title,hint,img,mode,height=height)
        self.files=FileList(mode);self.files.hide()
        self.files.changed.connect(self.update_view)
        self.box.dropped.connect(self.files.add_files)
        self.detail=text('','small')
        self.add_btn=btn('添加文件','plus',self.files.choose,'text')
        self.remove_btn=btn('移除所选','minus',self.files.remove_selected,'flat')
        self.clear_btn=ibtn('trash-2',self.files.empty,'清空列表')
        bar=row(text('待处理文件','strong'),self.detail,None,self.add_btn,self.remove_btn,self.clear_btn,gap=6)
        put(vertical(self,gap=7),bar,(self.box,1),(self.files,1))
        self.update_view()
    def update_view(self):
        n=self.files.count();self.box.setVisible(not n);self.files.setVisible(bool(n))
        self.detail.setText(str(n) if n else '')
        self.remove_btn.setVisible(bool(n));self.clear_btn.setVisible(bool(n))
    def paths(self):return self.files.paths()

class ConvertPage(Page):
    kinds=[('视频转换','MP4 · MOV · MKV · GIF','video',BLUE,'video',VIDEO_OUT),
           ('音频转换','MP3 · WAV · FLAC · AAC','audio-lines',MINT,'av',AUDIO_OUT),
           ('图片转换','JPG · PNG · HEIF · RAW','image','#9657cc','image',IMAGE_OUT)]
    def __init__(self,host):
        super().__init__(host,'格式转换')
        self.buttons=[];self.group=QButtonGroup(self)
        switch=horizontal(gap=12)
        for i,(name,info,ic,c,_,_) in enumerate(self.kinds):
            w=tile(name,info,ic,lambda k=i:self.select(k),c,True,84)
            switch.addWidget(w,1);self.buttons.append(w);self.group.addButton(w,i)
        self.source=QStackedWidget()
        self.groups=[]
        hints=['支持常见视频格式，可将视频导出为 GIF 动图','从视频提取音轨，或将音频转换为其他格式','支持 RAW、HEIC、HEIF、AVIF 与常见图片格式']
        for i,(_,_,_,_,mode,_) in enumerate(self.kinds):
            g=FileGroup(mode,hint=hints[i],img=['file-video','file-audio','file-image'][i],height=173)
            self.groups.append(g);self.source.addWidget(g)
        self.format=combo([],width=116)
        self.format.currentIndexChanged.connect(self.refresh)
        self.maxpx=spin(0,16384,0,2,' px',128);self.maxpx.setSpecialValueText(tr('原始大小'))
        self.quality=combo({'高质量':17,'均衡':21,'小体积':28},21,110)
        self.bits=combo({str(x)+' kbps':x for x in (64,96,128,160,192,224,256,320)},192,125)
        self.iq=spin(1,100,92,1,' %',100)
        self.lpx=text('最长边','muted');self.lq=text('画质','muted');self.lb=text('比特率','muted')
        params=row(text('输出格式','muted'),self.format,8,self.lpx,self.maxpx,8,self.lq,self.quality,self.iq,self.lb,self.bits,None,gap=6)
        self.help=text('','small',True)
        self.start_button=btn('开始转换','repeat-2',self.start,'primary')
        lower=card(params,divider(),row((self.help,1),self.start_button),margin=(17,15,17,14),gap=12)
        box=card(switch,(self.source,1),margin=16,gap=13)
        put(self.body,(box,1),lower)
        self.current=-1;self.selection=['mp4','mp3','jpg'];self.select(0)
    def select(self,i):
        if self.current>=0:self.selection[self.current]=self.format.value()
        self.current=i;self.source.setCurrentIndex(i);self.buttons[i].setChecked(True)
        self.format.put({x.upper():x for x in self.kinds[i][-1]},self.selection[i]);self.refresh()
    def refresh(self,*args):
        if not hasattr(self,'help'):return
        i=self.current;fmt=self.format.value()
        lossy=fmt in ('mp3','aac','m4a','opus','ac3','wma')
        quality=i==0 and fmt not in ('gif','mpeg','wmv','avi') or i==2 and fmt in ('heif','avif','jpg','webp')
        self.lb.setVisible(i==1 and lossy);self.bits.setVisible(i==1 and lossy)
        self.quality.setVisible(quality and i==0);self.iq.setVisible(quality and i==2)
        self.lq.setVisible(quality)
        self.lpx.setVisible(i!=1);self.maxpx.setVisible(i!=1)
        self.lpx.setText(tr('宽度上限' if i==0 and fmt=='gif' else '最长边'))
        self.maxpx.setSpecialValueText(tr('默认 800' if i==0 and fmt=='gif' else '原始大小'))
        self.help.setText(tr('每个文件独立导出，重名自动编号。' if i==0 else '默认提取第一条音轨。无损格式保留源音频的实际质量。' if i==1 else 'RAW 作为输入解码。保存 JPG 时，透明区域将填充为白色。'))
    def start(self):
        paths=self.groups[self.current].paths()
        if not self.gate(paths,'请先添加文件'):return
        fmt=self.format.value();cfg=self.cfg_copy()
        kw=dict(quality=self.quality.value(),bitrate=self.bits.value(),px=self.maxpx.value(),image_quality=self.iq.value())
        for p in paths:
            self.add_job(Path(p).name+'  →  '+fmt.upper(),'转换',lambda job,path=p:convert(path,fmt,cfg,job,**kw))
        self.announce(len(paths))

class FrameView(QLabel):
    moved=Signal(int,int)
    def __init__(self):
        super().__init__();self.setMinimumSize(220,170);self.setAlignment(CENTER)
        self.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Ignored)
        self.setStyleSheet('background:#172437;color:#c1d2e9;border-radius:9px;')
        self.setText(tr('正在生成预览…'));self.raw=None
    def frame(self,data):
        self.raw=QPixmap();self.raw.loadFromData(data);self.refresh()
    def refresh(self):
        if self.raw:self.setPixmap(self.raw.scaled(self.size(),Qt.KeepAspectRatio,Qt.SmoothTransformation))
    def resizeEvent(self,e):
        self.refresh();super().resizeEvent(e)
    def mouseReleaseEvent(self,e):
        if not self.raw or e.button()!=Qt.LeftButton:return
        w=self.pixmap().width();h=self.pixmap().height()
        x=e.position().x()-(self.width()-w)/2;y=e.position().y()-(self.height()-h)/2
        if 0<=x<=w and 0<=y<=h:self.moved.emit(round(100*x/w),round(100*y/h))

class Preview(QDialog):
    def __init__(self,owner,path):
        super().__init__(owner);self.owner=owner;self.path=path;self.task=None;self.generation=0
        self.setWindowTitle(tr('画面预览'));self.resize(825,574)
        self.view=FrameView();self.info=Elide('','small')
        options=owner.options()
        if options.overlay:
            self.view.setCursor(Qt.CrossCursor)
            self.view.moved.connect(self.place)
        footer='点击画面可调整叠加元素位置，位置会应用到整批素材。' if options.overlay else '显示裁剪后主视频的一帧，不含片头、片尾和音频。'
        put(vertical(self,18,12),row(Elide(Path(path).name,'section'),(self.info,1)),(self.view,1),
            row((text(footer,'small',True),1),btn('完成','check',self.accept,'primary')))
        self.render()
    def place(self,x,y):
        self.owner.anchor.select('自定义');self.owner.x.setValue(x);self.owner.y.setValue(y)
        self.render()
    def render(self):
        self.generation+=1;n=self.generation
        if self.task and self.task.active:self.owner.jobs.cancel(self.task)
        self.info.setText(tr('正在生成预览…'))
        opts=self.owner.options();path=self.path
        def ready(result):
            if n!=self.generation:return
            data,wh,duration=result
            self.view.frame(data)
            self.info.setText(f'{wh[0]} × {wh[1]}    ·    {fmt_time(duration)}')
        def fail(err):
            if n==self.generation:self.info.setText(err);self.view.setText(tr('预览不可用'))
        self.task=self.owner.add_job(tr('预览')+' · '+Path(path).name,'预览',lambda job:preview_frame(path,opts,job),ready,fail)
    def done(self,r):
        self.generation+=1
        if self.task and self.task.active:self.owner.jobs.cancel(self.task)
        super().done(r)

class EditPage(Page):
    modules=[
        ('水平镜像','翻转左右画面','flip-horizontal-2',0,BLUE),
        ('调整画幅','修改比例或自定分辨率','ratio',0,MINT),
        ('滤镜','调整色调与画面风格','palette',1,'#9657cc'),
        ('音频','静音或删除无声片段','volume-2',2,'#bc723a'),
        ('片头片尾','添加素材或裁去首尾','clapperboard',3,BLUE),
        ('叠加元素','添加图片或视频水印','layers',4,MINT),
        ('变速','调整音视频播放速度','gauge',5,'#9657cc')]
    def __init__(self,host):
        super().__init__(host,'批量剪辑')
        self.back=btn('全部工具','layout-grid',self.home,'flat')
        self.reset_ctl=btn('重置参数','rotate-ccw',self.reset,'flat')
        put(self.top,self.back,self.reset_ctl)
        self.stack=QStackedWidget();self.body.addWidget(self.stack)
        grid=base_layout(QGridLayout(),0,13)
        for i,(name,info,ic,tab,color) in enumerate(self.modules):
            grid.addWidget(tile(name,info,ic,lambda x=i:self.show_editor(x),color,height=105),i//2,i%2)
        for i in range(2):grid.setColumnStretch(i,1)
        welcome=card(row(image('sliders-horizontal',BLUE,21,42),(col(text('组合多项剪辑操作','strong'),text('选择任一工具开始。同一批视频使用相同的参数，原文件保持不变。','small',True)),1),
                         btn('打开编辑器','arrow-right',lambda:self.show_editor(-1),'soft')),margin=16,name='tint')
        self.stack.addWidget(scroller(pane(col(welcome,grid,None,gap=14))))
        self.source=FileGroup('video',hint='支持批量添加 MP4、MOV、MKV、WebM 等视频',img='film',height=134)
        self.source.setMinimumHeight(180)
        self.tabs=QTabWidget()
        self.tabs.addTab(self.picture(),tr('画面'))
        self.tabs.addTab(self.filters(),tr('滤镜'))
        self.tabs.addTab(self.audio(),tr('音频'))
        self.tabs.addTab(self.ends(),tr('片头片尾'))
        self.tabs.addTab(self.elements(),tr('元素'))
        self.tabs.addTab(self.pace(),tr('速度'))
        self.fmt=format_combo(('mp4','mkv','mov','webm'),'mp4',97)
        self.crf=combo({'高质量':17,'均衡':21,'小体积':28},21,110)
        self.preview_btn=btn('预览画面','eye',self.preview,'flat')
        self.start_btn=btn('导出视频','file-down',self.start,'primary')
        operation=row(text('导出为','muted'),self.fmt,self.crf,None,self.preview_btn,self.start_btn)
        details=card((self.source,1),self.tabs,divider(),operation,margin=(18,11,18,15),gap=12)
        self.stack.addWidget(scroller(details))
        self.home()
    def home(self):
        self.back.hide();self.reset_ctl.hide();self.stack.setCurrentIndex(0)
    def show_editor(self,i):
        self.back.show();self.reset_ctl.show();self.stack.setCurrentIndex(1)
        self.tabs.setCurrentIndex(self.modules[i][3] if i>=0 else 0)
        if i==0:self.mirror.setChecked(True)
    def tab(self,*items):
        l=vertical(margin=(2,14,2,7),gap=10)
        return pane(put(l,*items,None))
    def picture(self):
        self.ratio=combo(RATIOS);self.mirror=chk('水平镜像')
        self.fit=combo({'等比留边':'pad','居中裁切':'crop','拉伸填满':'stretch'})
        self.w=spin(2,8192,1280,2,' px');self.h=spin(2,8192,720,2,' px')
        self.ratio.currentIndexChanged.connect(self.sync)
        self.custom=pane(row(self.w,text('×','muted'),self.h))
        return self.tab(row(option('画面比例',self.ratio),14,option('填充方式',self.fit)),
            row(option('自定尺寸',self.custom),15,self.mirror,None),
            text('自定义输出时，奇数宽高会向下调整到偶数。','small',True))
    def filters(self):
        g=base_layout(QGridLayout(),0,8)
        self.effects={};self.fxgroup=QButtonGroup(self)
        for i,name in enumerate(FILTERS):
            w=btn(name,style='tab',check=True)
            w.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed)
            self.fxgroup.addButton(w);self.effects[name]=w;g.addWidget(w,i//4,i%4)
        self.effects['无'].setChecked(True)
        return self.tab(g,text('选择滤镜后可使用下方的画面预览检查效果。','small'))
    def audio(self):
        self.silent=chk('静音');self.remove_silence=chk('删除无声片段')
        self.threshold=spin(-90,-5,-38,1,' dB');self.minimum=spin(0.1,30.,0.65,0.05,' 秒')
        self.remove_silence.toggled.connect(self.sync)
        return self.tab(row(self.silent,12,self.remove_silence,None),row(option('静音阈值',self.threshold),15,option('最短时长',self.minimum)),
                        text('删除无声片段时，画面与声音会同步裁切。静音将移除所有音轨。','small',True))
    def ends(self):
        self.intro=FileRow('选择片头视频，可留空');self.outro=FileRow('选择片尾视频，可留空')
        self.head=spin(0.,86400.,0.,.1,' 秒');self.tail=spin(0.,86400.,0.,.1,' 秒')
        return self.tab(option('添加片头',self.intro),option('添加片尾',self.outro),
                        row(option('裁去开头',self.head),13,option('裁去结尾',self.tail)),
                        text('先裁剪主视频，再添加片头片尾。','small'))
    def elements(self):
        self.overlay=FileRow('选择图片或视频，可留空','overlay')
        self.anchor=combo(POSITIONS.keys(),'右下角')
        self.scale=spin(1,100,22,1,' %');self.opacity=spin(1,100,85,1,' %')
        self.x=spin(0,100,75,1,' %');self.y=spin(0,100,75,1,' %')
        self.anchor.currentIndexChanged.connect(self.sync)
        view=self.tab(option('叠加素材',self.overlay),
            row(option('位置',self.anchor,width=58),12,option('相对宽度',self.scale,width=72),12,option('不透明度',self.opacity,width=72)),
            row(option('水平位置',self.x),12,option('垂直位置',self.y)),
            text('可在预览中点击定位。所有视频都按相对位置放置同一元素。','small',True))
        self.sync()
        return view
    def sync(self,*_):
        if not hasattr(self,'y') or not isinstance(self.y,QSpinBox):return
        self.custom.setEnabled(self.ratio.value()=='自定义')
        for x in (self.x,self.y):x.setEnabled(self.anchor.value()=='自定义')
        for x in (self.threshold,self.minimum):x.setEnabled(self.remove_silence.isChecked())
    def pace(self):
        self.speed=spin(.1,8.,1.,.05,' ×',121)
        self.slider=QSlider(H);self.slider.setRange(10,800);self.slider.setValue(100)
        self.slider.valueChanged.connect(lambda n:self.speed.setValue(n/100))
        self.speed.valueChanged.connect(lambda v:self.slider.setValue(round(v*100)))
        picks=row(*[btn(str(i)+' ×',slot=lambda n=i:self.speed.setValue(n),style='tab') for i in (.25,.5,1,1.25,1.5,2,4,8)])
        return self.tab(row(text('播放速度','muted'),(self.slider,1),self.speed,gap=16),picks,
                        text('主视频的画面和音轨同时变速，片头和片尾保留原速。','small',True))
    def options(self):
        return Edit(ratio=self.ratio.value(),width=self.w.value(),height=self.h.value(),fit=self.fit.value(),
            mirror=self.mirror.isChecked(),effect=next(k for k,v in self.effects.items() if v.isChecked()),
            silent=self.silent.isChecked(),remove_silence=self.remove_silence.isChecked(),
            threshold=self.threshold.value(),min_silence=self.minimum.value(),trim_start=self.head.value(),trim_end=self.tail.value(),
            intro=self.intro.value(),outro=self.outro.value(),overlay=self.overlay.value(),anchor=self.anchor.value(),
            scale=self.scale.value(),opacity=self.opacity.value(),x=self.x.value(),y=self.y.value(),
            speed=self.speed.value(),fmt=self.fmt.value(),crf=self.crf.value())
    def reset(self):
        for widget,value in [(self.ratio,'原始比例'),(self.fit,'pad'),(self.anchor,'右下角'),(self.fmt,'mp4'),(self.crf,21)]:widget.select(value)
        for w,n in [(self.w,1280),(self.h,720),(self.threshold,-38),(self.minimum,.65),(self.head,0),(self.tail,0),
                    (self.scale,22),(self.opacity,85),(self.x,75),(self.y,75),(self.speed,1)]:w.setValue(n)
        for f in (self.mirror,self.silent,self.remove_silence):f.setChecked(False)
        for f in (self.intro,self.outro,self.overlay):f.field.clear()
        self.effects['无'].setChecked(True);self.sync();self.tip('已重置剪辑参数')
    def preview(self):
        paths=self.source.paths()
        if not self.gate(paths,'请先添加视频'):return
        dialog=Preview(self,paths[0]);dialog.exec();dialog.deleteLater()
    def start(self):
        paths=self.source.paths()
        if not self.gate(paths,'请先添加视频'):return
        opts=self.options();cfg=self.cfg_copy()
        for p in (opts.intro,opts.outro,opts.overlay):
            if p and not Path(p).is_file():self.tip(tr('文件不存在')+' · '+p);return
        for p in paths:self.add_job(Path(p).name,'剪辑',lambda job,path=p:edit_one(path,opts,cfg,job))
        self.announce(len(paths))

class TrackTable(QTableWidget):
    dropped=Signal(list)
    def __init__(self):
        super().__init__(0,6);self.setShowGrid(False);self.verticalHeader().hide()
        self.setHorizontalHeaderLabels([tr(s) for s in ['保留','类型','来源文件','编码','语言','移除']])
        self.setSelectionBehavior(QAbstractItemView.SelectRows);self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.horizontalHeader().setSectionResizeMode(2,QHeaderView.Stretch)
        for i,width in enumerate((62,94,220,98,103,60)):self.setColumnWidth(i,width)
        self.setAcceptDrops(True);self.setDragDropMode(QAbstractItemView.DropOnly)
        self.setMinimumHeight(146)
    def dragEnterEvent(self,e):
        if e.mimeData().hasUrls():e.acceptProposedAction()
    def dragMoveEvent(self,e):
        if e.mimeData().hasUrls():e.acceptProposedAction()
    def dropEvent(self,e):
        self.dropped.emit([p.toLocalFile() for p in e.mimeData().urls() if p.isLocalFile()]);e.acceptProposedAction()

class MergePage(Page):
    def __init__(self,host):
        super().__init__(host,'音视频合并')
        self.items=[];self.pending=set();self.generation=0
        self.group=QButtonGroup(self);self.table=TrackTable();self.table.dropped.connect(self.add_files)
        self.drop=DropBox('点击或拖入视频、音频和字幕','支持 MP4、WebM、MKV、MP3、WAV、Opus、SRT、TXT 等','layers','merge',height=177)
        self.drop.dropped.connect(self.add_files)
        self.count=text('','small')
        self.clear=btn('清空','trash-2',self.reset,'flat')
        self.btn_add=btn('添加文件','plus',self.drop.choose,'text')
        box=card(row(text('媒体轨道','strong'),self.count,None,self.btn_add,self.clear),
                 (self.drop,1),(self.table,1),row(image('info',MUTED,16),(text('选择一个主视频，可保留多条音轨与字幕。移除轨道不会改动源文件。','small',True),1)),margin=(17,11,17,17))
        self.format=format_combo(('mkv','mp4','mov','webm'),'mkv',120)
        self.recode=chk('重新编码音视频')
        self.name=entry('默认使用主视频名称')
        self.start_button=btn('开始合并','combine',self.start,'primary')
        params=card(row(text('输出格式','muted'),self.format,7,text('文件名','muted'),(self.name,1)),divider(),
                    row(self.recode,(text('默认优先保留兼容轨道的原始质量。','small',True),1),self.start_button,gap=15))
        put(self.body,(box,1),params);self.refresh()
    def reset(self):
        self.items=[];self.generation+=1;self.pending.clear();self.render()
    def refresh(self):
        self.drop.setVisible(not self.items);self.table.setVisible(bool(self.items));self.clear.setVisible(bool(self.items or self.pending))
        self.count.setText(tr('正在读取…') if self.pending else (str(len(self.items))+'  ·  '+tr('已选')+' '+str(sum(t.enabled for t in self.items)) if self.items else ''))
        self.start_button.setEnabled(not self.pending and bool(self.items))
    def add_files(self,paths):
        existing={i.path for i in self.items}|self.pending
        paths=list(dict.fromkeys(str(Path(p)) for p in paths if Path(p).is_file() and str(Path(p)) not in existing))
        if not paths:return
        self.pending.update(paths);self.refresh();n=self.generation
        def get(job):
            rows=[];bad=[]
            for i,p in enumerate(paths):
                job.report(i*100/len(paths),tr('正在检查')+' '+Path(p).name)
                try:rows.extend(tracks([p]))
                except Exception as e:bad.append(f'{Path(p).name}  {e}')
            if not rows:raise ValueError('\n'.join(bad) or '没有找到可用轨道')
            return rows,bad
        def received(result):
            if n!=self.generation:return
            self.pending.difference_update(paths)
            have=any(i.kind=='video' and i.enabled for i in self.items)
            for t in result[0]:
                if t.kind=='video':t.enabled=not have;have=True
                self.items.append(t)
            self.render()
            if result[1]:message(self,'部分文件无法读取','\n'.join(result[1][:10]))
        def failed(err):
            if n==self.generation:self.pending.difference_update(paths);self.refresh();self.tip(err)
        self.add_job(tr('识别轨道')+' · '+str(len(paths)),'分析',get,received,failed)
    def set_enabled(self,t,v):
        t.enabled=v;self.refresh()
    def remove(self,t):
        self.items.remove(t)
        if t.kind=='video' and t.enabled:
            other=next((s for s in self.items if s.kind=='video'),None)
            if other:other.enabled=True
        self.render()
    def render(self):
        self.group.deleteLater();self.group=QButtonGroup(self)
        self.table.setRowCount(0)
        for i,t in enumerate(self.items):
            self.table.insertRow(i);self.table.setRowHeight(i,47)
            check=QRadioButton() if t.kind=='video' else chk('')
            if t.kind=='video':self.group.addButton(check)
            check.setChecked(t.enabled);check.toggled.connect(lambda v,trk=t:self.set_enabled(trk,v))
            self.table.setCellWidget(i,0,pane(row(None,check,None,gap=0)))
            for j,val in enumerate([tr(LABELS[t.kind]),Path(t.path).name,t.codec.upper()],1):
                w=QTableWidgetItem(val);w.setToolTip(t.path+'\n'+str(t.index)+' · '+t.title);self.table.setItem(i,j,w)
            lg=entry('und',t.language);lg.setMaxLength(10);lg.setClearButtonEnabled(False)
            lg.textChanged.connect(lambda v,trk=t:setattr(trk,'language',v.strip()))
            if t.kind=='video':lg.setReadOnly(True)
            self.table.setCellWidget(i,4,pane(row(lg)))
            self.table.setCellWidget(i,5,pane(row(None,ibtn('x',lambda trk=t:self.remove(trk),'移除这条轨道'),None,gap=0)))
        self.refresh()
    def start(self):
        chosen=[replace(t) for t in self.items if t.enabled]
        video=[t for t in chosen if t.kind=='video']
        if not self.gate(len(video)==1,'请指定一个主视频'):return
        cfg=self.cfg_copy();fmt=self.format.value();name=self.name.text().strip();recode=self.recode.isChecked()
        self.add_job(name or Path(video[0].path).stem,'合并',lambda job:merge(chosen,cfg,job,fmt,name,recode))
        self.announce(1)
