"""Main desktop window, local inbox and action routing."""
from __future__ import annotations
from .widgets import *
from .tasks import TaskQueue
from .home import LinkPage,Details
from .local_pages import EditPage,ConvertPage,MergePage
from .transcript import TranscriptPage
from .preferences import SettingsPage,PluginPage
from .task_page import TaskPage,SHORT
from .bridge import INBOX,clean_request,MAX_BYTES
from .downloads import Choice,download

NAV=[('links','链接下载','link-2'),('lists','播放列表下载','list-video'),('speech','文案提取','scan-text'),
     ('convert','格式转换','repeat-2'),('edit','批量剪辑','scissors'),('plugin','浏览器插件','puzzle'),
     ('merge','音视频合并','combine'),('tasks','任务中心','inbox'),('settings','设置','settings-2')]

class MainWindow(QMainWindow):
    def __init__(self,cfg=None,inbox=True):
        super().__init__()
        self.cfg=cfg or Settings.load();self.jobs=TaskQueue(self.cfg,self)
        self.setWindowTitle('拾流  FlowFetch')
        self.setWindowIcon(QIcon(str(ASSETS/'flow.ico')))
        self.current='';self.pages={};self.nav={};self.compact=False;self.closing=False;self.active_count=0
        self.incoming=[];self.test_mode=False
        self.root=QFrame();self.root.setObjectName('root');self.setCentralWidget(self.root)
        self.stack=QStackedWidget()
        self.side=self.sidebar();self.bottom=self.footer()
        put(horizontal(self.root,gap=0),self.side,(col((self.stack,1),self.bottom,gap=0),1))
        self.notice=text('','toast',True);self.notice.setParent(self.root)
        self.notice.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.notice.setAlignment(CENTER);self.notice.hide()
        self.timer=QTimer(self);self.timer.setSingleShot(True);self.timer.timeout.connect(self.notice.hide)
        for name,creator in [('links',LinkPage),('lists',lambda h:LinkPage(h,True)),('speech',TranscriptPage),('convert',ConvertPage),
                             ('edit',EditPage),('plugin',PluginPage),('merge',MergePage),('tasks',TaskPage),('settings',SettingsPage)]:
            w=creator(self)
            self.stack.addWidget(w);self.pages[name]=w
        self.jobs.counts.connect(self.counts);self.jobs.finished.connect(self.finish_note);self.jobs.load()
        self.go('links')
        self.inbox_timer=QTimer(self);self.inbox_timer.timeout.connect(self.read_inbox)
        if inbox:
            self.inbox_timer.start(1500);QTimer.singleShot(250,self.read_inbox)
        self.setMinimumSize(942,630)
        screen=QApplication.primaryScreen().availableGeometry()
        self.resize(min(1116,screen.width()-40),min(814,screen.height()-56))
        if screen.width()<1020:self.collapse()
        self.keys=[]
        for key,fn in [('Ctrl+O',self.open_output),('Ctrl+J',lambda:self.go('tasks')),('Ctrl+,',lambda:self.go('settings')),
                       ('Ctrl+B',self.collapse),('F1',self.help)]:
            s=QShortcut(QKeySequence(key),self);s.activated.connect(fn);self.keys.append(s)
    def sidebar(self):
        w=QFrame();w.setObjectName('sidebar');w.setFixedWidth(195)
        layout=vertical(w,(13,16,13,13),5)
        self.brand=text('拾流','brand');self.logo=image('logo',BLUE,37)
        if self.brand.text()=='FlowFetch':self.brand.setStyleSheet('font-family:"Segoe UI";font-size:16px;font-weight:700;')
        self.fold=ibtn('panel-left-close',self.collapse,'收起或展开侧边栏',MUTED,17)
        self.brandrow=horizontal(margin=(6,0,0,0),gap=8)
        put(self.brandrow,self.logo,self.brand,None,self.fold)
        self.label=text('媒体工具','eyebrow');self.label.setContentsMargins(12,7,0,3)
        put(layout,self.brandrow,5,self.label,2)
        self.help_btn=btn('  使用帮助','book-open-text',self.help,'nav',size=19,tip='使用帮助')
        self.version=text('FlowFetch    '+VERSION,'tiny');self.version.setContentsMargins(14,2,0,2)
        self.extra=btn('浏览器收件箱','inbox',self.open_inbox,'soft')
        self.extra.hide()
        self.navgroup=QButtonGroup(self)
        for name,label,ico in NAV:
            if name=='tasks':put(layout,5,divider(),5)
            if name=='settings':put(layout,self.extra,None,self.help_btn)
            b=btn('  '+tr(label),ico,lambda n=name:self.go(n),'nav',size=19,tip=label,check=True)
            self.navgroup.addButton(b)
            self.nav[name]=b
            layout.addWidget(b)
        put(layout,2,self.version)
        return w
    def footer(self):
        bar=QFrame();bar.setObjectName('footer')
        l=horizontal(bar,(25,9,23,9),8)
        self.location=Elide(self.cfg.output,'hint');self.location.setCursor(Qt.PointingHandCursor)
        self.location.mouseReleaseEvent=lambda e:self.open_output() if e.button()==Qt.LeftButton else None
        self.recent=ibtn('chevron-down',self.folders,'最近使用的文件夹')
        change=btn('更改','folder-open',self.choose_output,'flat')
        openbtn=btn('打开目录','external-link',self.open_output,'soft')
        put(l,image('folder-down',BLUE,19),text('保存至','muted'),(self.location,1),self.recent,change,4,openbtn)
        return bar
    def collapse(self):
        self.compact=not self.compact
        self.side.setFixedWidth(74 if self.compact else 195)
        for x in (self.brand,self.label,self.version,self.logo):x.setVisible(not self.compact)
        self.fold.setIcon(icon('panel-left-open' if self.compact else 'panel-left-close',BLUE,18))
        self.brandrow.setContentsMargins(0 if self.compact else 6,0,6 if self.compact else 0,0)
        for name,label,_ in NAV+[('help','使用帮助','')]:
            b=self.help_btn if name=='help' else self.nav[name]
            b.setProperty('compact',self.compact)
            b.setText('' if self.compact else '  '+tr(label));repolish(b)
        self.counts(self.active_count,0);self.inbox_label()
    def go(self,name):
        if name not in self.pages:return
        self.current=name;self.stack.setCurrentWidget(self.pages[name])
        for k,label,sym in NAV:
            b=self.nav[k];b.setChecked(k==name);b.setIcon(icon(sym,BLUE if k==name else ICON,19))
        self.pages[name].on_show()
    def counts(self,active,failed):
        self.active_count=active
        label=tr('任务中心')+(f'   {active}' if active else '')
        self.nav['tasks'].setText('' if self.compact else '  '+label)
        self.nav['tasks'].setToolTip(label+(f'   ·   {failed} '+tr('项失败') if failed else ''))
    def finish_note(self,t):
        if t.group in SHORT or t.group=='转写' and t.state=='已完成':return
        if self.cfg.notify and t.state in ('已完成','失败') and not self.closing:
            self.toast(tr(t.group)+' '+tr(t.state)+'  ·  '+(tr(t.status) if t.state=='失败' else t.title))
    def toast(self,s):
        if self.closing:return
        lab=self.notice
        lab.setText(tr(str(s)).strip()[:230]);lab.setMaximumWidth(max(300,self.width()-self.side.width()-85))
        lab.adjustSize()
        maxw=lab.maximumWidth();w=min(maxw,max(115,lab.sizeHint().width()+4))
        h=max(lab.sizeHint().height(),lab.heightForWidth(w)+4,45)
        lab.setGeometry((self.width()-w+self.side.width())//2,self.height()-h-71,w,h)
        lab.show();lab.raise_();self.timer.start(3600 if len(str(s))<45 else 6500)
    def set_output(self,path):
        if not path:return
        try:
            p=available_dir(path);cfg=self.cfg.clone();cfg.output=str(p);cfg.save()
            self.cfg.output=cfg.output;self.cfg.previous=cfg.previous
            self.location.setText(cfg.output)
            if 'settings' in self.pages:self.pages['settings'].loc.setText(cfg.output)
        except Exception as e:self.toast(str(e))
    def choose_output(self):
        path=QFileDialog.getExistingDirectory(self,tr('选择保存目录'),str(Path(self.cfg.output) if Path(self.cfg.output).is_dir() else Path.home()))
        self.set_output(path)
    def open_output(self):
        try:open_file(available_dir(self.cfg.output))
        except Exception as e:self.toast(str(e))
    def folders(self):
        m=QMenu(self)
        for p in dict.fromkeys([self.cfg.output]+self.cfg.previous):
            a=m.addAction(icon('folder'),p.replace('&','&&'))
            a.setCheckable(True);a.setChecked(p==self.cfg.output)
            a.triggered.connect(lambda checked=False,path=p:self.set_output(path))
        m.addSeparator();m.addAction(tr('清除最近目录'),self.reset_history)
        m.exec(self.recent.mapToGlobal(QPoint(0,self.recent.height())))
        m.deleteLater()
    def reset_history(self):
        self.cfg.previous=[];self.cfg.save()
    def help(self):
        path=ROOT/'docs'/'使用手册.html'
        if not open_file(path):message(self,'使用帮助','先粘贴公开链接并提取，选择资源后下载。使用下方保存栏更改目录。在任务中心查看进度和重试。')
    def download_task(self,item,opt=None):
        cfg=self.cfg.clone();opt=opt or Choice()
        record=bool(item.live and opt.kind in ('original','audio','video'))
        pause=not record and item.engine in ('direct','yt','listing') and opt.kind not in ('description',)
        title=opt.title or item.title or item.site
        if item.number:title=f'{item.number:03}  '+title
        if opt.kind in LABELS:title+='  ·  '+tr(LABELS[opt.kind])
        return self.jobs.add(title,'直播' if record else '下载',lambda job:download(item,cfg,job,opt),lane='download',pause=pause,record=record)
    def transcribe_link(self,item):
        if item.live:self.toast('请先录制直播，再选择录制文件进行转写');return
        if not item.has_sound:self.toast('该资源没有可识别的音轨');return
        self.pages['speech'].set_link(item);self.go('speech')
    def review(self,resources):
        page=self.pages['links']
        if page.outstanding:self.toast('请等待当前提取完成');return
        page.reset();page.stack.setCurrentIndex(1)
        for item in resources:
            page.lookup[(item.kind,item.url)]=len(page.rows);page.add_row(item)
        page.filter_rows();self.go('links')
    def inbox_label(self):
        n=len(self.incoming)
        self.extra.setVisible(bool(n))
        self.extra.setText(str(n) if self.compact else tr('浏览器收件箱')+'  '+str(n))
    def read_inbox(self):
        if self.closing or not INBOX.exists():return
        for f in sorted(INBOX.glob('*.json')):
            if not re.fullmatch(r'\d{14,24}-[a-f0-9]{32}\.json',f.name):continue
            try:
                if time.time()-f.stat().st_mtime>86400 or f.stat().st_size>MAX_BYTES*2:
                    f.unlink(missing_ok=True);continue
                items=clean_request(read_json(f,{}));f.unlink(missing_ok=True)
            except (ValueError,TypeError,OSError):
                continue
            self.incoming.append(items)
            self.inbox_label()
            page=self.pages['links']
            if self.current in ('links','plugin') and not page.outstanding and not page.input.toPlainText().strip() and not page.rows:
                self.open_inbox()
            else:self.toast('已收到插件任务，点击侧栏收件箱查看')
    def open_inbox(self):
        if not self.incoming:return
        page=self.pages['links']
        if page.outstanding:
            self.toast('请等待当前提取完成');return
        if page.rows or page.input.toPlainText().strip():
            if not message(self,'打开浏览器收件箱','将替换当前链接输入和提取列表，已加入的下载不受影响。确定继续吗？',True):return
        batch=self.incoming.pop(0);self.inbox_label();self.go('links')
        page.load_urls(batch,auto=True)
    def wake(self):
        if not self.test_mode:
            if self.isMinimized():self.showNormal()
            self.show();self.raise_();self.activateWindow()
        self.read_inbox()
    def closeEvent(self,e):
        if self.closing:
            if self.jobs.running:e.ignore();return
            self.jobs.shutdown();e.accept();return
        if not self.test_mode:
            pending=any(x.dirty for x in self.pages['speech'].docs)
            reasons=[]
            if self.active_count:reasons.append(tr('退出将取消尚未结束的任务，包括正在录制的直播。'))
            if pending:reasons.append(tr('文案中有尚未导出的修改。'))
            if self.incoming:reasons.append(tr('收件箱还有未打开的链接。'))
            if reasons and not message(self,'退出拾流','\n'.join(reasons+[tr('仍然退出吗？')]),True):
                e.ignore();return
        self.closing=True;self.inbox_timer.stop()
        self.jobs.shutdown()
        if self.jobs.running:
            self.setEnabled(False);self.setWindowTitle(tr('正在结束任务…'))
            self.exit_timer=QTimer(self);self.exit_timer.timeout.connect(self.finish_close);self.exit_timer.start(120)
            e.ignore()
        else:e.accept()
    def finish_close(self):
        if not self.jobs.running:self.exit_timer.stop();self.close()
