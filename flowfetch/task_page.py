"""Virtualized task history. Every action is explicit and removing history leaves files alone."""
from __future__ import annotations
from .widgets import *
from .tasks import ACTIVE,Task
from .transcript import Transcript
GROUP_ICONS={'解析':'search','下载':'arrow-down-to-line','直播':'radio','合并':'combine','转换':'repeat-2','剪辑':'scissors','转写':'scan-text','分析':'layers','预览':'eye','网络':'network','导出':'file-text'}
SHORT={'解析','分析','预览','网络'}

def operations(task):
    if task.state in ('正在取消','正在停止'):return []
    if task.active:
        ops=[]
        if task.job.is_live and task.state=='运行中':ops.append(('square','停止并保存','stop'))
        elif task.can_pause and task.state in ('运行中','已暂停'):
            ops.append(('play','继续','pause') if task.state=='已暂停' else ('pause','暂停','pause'))
        return ops+[('x','取消任务','cancel')]
    if task.state=='已完成':
        if task.path:return [('scan-text' if isinstance(task.result,Transcript) else 'external-link','打开','open'),('folder-open','在文件夹中显示','show')]
        if isinstance(task.result,Transcript):return [('scan-text','编辑文案','open'),('x','移除记录','remove')]
        if task.group=='解析' and task.result:return [('list-video','查看资源','open'),('x','移除记录','remove')]
    if task.state in ('已取消','失败') and task.fn:return [('rotate-cw','重试','retry'),('x','移除记录','remove')]
    return [('x','移除记录','remove')]

class JobRenderer(QStyledItemDelegate):
    def __init__(self,page):
        super().__init__(page.list);self.page=page
    def sizeHint(self,option,index):return QSize(100,83)
    def buttons(self,rect,task):
        ops=operations(task)
        return [(QRect(rect.right()-15-(len(ops)-n)*35,rect.top()+22,33,34),*op) for n,op in enumerate(ops)]
    def paint(self,p,option,index):
        t=index.data(Qt.UserRole)
        if not t:return
        p.save();r=option.rect.adjusted(1,2,-3,-4)
        p.setRenderHint(QPainter.Antialiasing)
        selected=bool(option.state&QStyle.State_Selected)
        hover=bool(option.state&QStyle.State_MouseOver)
        p.setPen(QPen(QColor('#aac9fd' if selected else '#d2e1f6' if hover else '#e1e8f1')))
        p.setBrush(QColor('#f5f9ff' if selected else '#ffffff'))
        p.drawRoundedRect(r,10,10)
        tint=MINT if t.state=='已完成' else RED if t.state=='失败' else ORANGE if t.state=='已暂停' else BLUE if t.active else MUTED
        x,y=r.x(),r.y()
        p.setPen(Qt.NoPen);p.setBrush(QColor('#e8f2ff' if t.active else '#f0f5fa'))
        p.drawRoundedRect(QRect(x+15,y+17,42,42),10,10)
        p.drawPixmap(x+26,y+28,svg(GROUP_ICONS.get(t.group,'file'),tint,20))
        font=QFont(option.font)
        def draw(rect,s,c,size=13,bold=False,align=LEFT):
            font.setPixelSize(size);font.setBold(bold);p.setFont(font);p.setPen(QColor(c))
            p.drawText(rect,align,p.fontMetrics().elidedText(str(s).replace('\n',' '),Qt.ElideRight,max(1,rect.width())))
        area=r.width()-272
        draw(QRect(x+70,y+9,area,23),t.title,'#192b43',14,True)
        detail=t.status
        if not t.active and t.state=='已完成' and t.path:detail=t.path
        draw(QRect(x+70,y+33,area,21),tr(t.group)+'  ·  '+tr(detail or t.state),RED if t.state=='失败' else MUTED,12)
        label=tr(t.state)
        if t.active and t.percent>=0:label+=f' {int(t.percent)}%'
        draw(QRect(r.right()-199,y+13,102,22),label,tint,12,False,RIGHT)
        stamp=time.strftime('%m-%d  %H:%M',time.localtime(t.created))
        draw(QRect(r.right()-199,y+36,102,18),stamp,MUTED,11,False,RIGHT)
        if t.active:
            bar=QRect(x+70,y+61,r.width()-169,4)
            p.setPen(Qt.NoPen);p.setBrush(QColor('#e4ecf7'));p.drawRoundedRect(bar,2,2)
            if t.percent<0:
                run=int(max(0,bar.width()-65)*((time.monotonic()*.55)%1))
                bar.setX(bar.x()+run);bar.setWidth(65)
            else:bar.setWidth(int(bar.width()*t.percent/100))
            p.setBrush(QColor(tint));p.drawRoundedRect(bar,2,2)
        for rect,sym,tip,op in self.buttons(option.rect,t):
            if rect.contains(self.page.list.viewport().mapFromGlobal(QCursor.pos())):
                p.setPen(Qt.NoPen);p.setBrush(QColor('#e6efff'));p.drawRoundedRect(rect,7,7)
            p.drawPixmap(rect.left()+8,rect.top()+8,svg(sym,ICON if op in ('remove','cancel') else BLUE,17))
        p.restore()
    def editorEvent(self,e,model,option,index):
        task=index.data(Qt.UserRole)
        if task and e.type()==QEvent.MouseButtonRelease and e.button()==Qt.LeftButton:
            for r,_,__,op in self.buttons(option.rect,task):
                if r.contains(e.position().toPoint()):
                    QTimer.singleShot(0,lambda:self.page.act(task,op));return True
        return super().editorEvent(e,model,option,index)
    def helpEvent(self,e,view,option,index):
        t=index.data(Qt.UserRole)
        if not t:return False
        for r,_,tip,op in self.buttons(option.rect,t):
            if r.contains(e.pos()):QToolTip.showText(e.globalPos(),tr(tip),view);return True
        QToolTip.showText(e.globalPos(),(t.path or t.status or t.title).replace('<','‹')[:350],view);return True

class TaskPage(Page):
    filters=['全部任务','进行中','已完成','失败','已取消','解析记录']
    def __init__(self,host):
        super().__init__(host,'任务中心')
        self.rows={};self.kind=0;self.buttons=[]
        self.clean=btn('清理记录','trash-2',self.clear_menu,'flat')
        self.batch=btn('批量操作','list-checks',self.bulk,'flat')
        put(self.top,self.batch,self.clean)
        self.tabs=QButtonGroup(self);bar=horizontal(gap=6)
        for i,v in enumerate(self.filters):
            b=btn(v,slot=lambda n=i:self.select(n),style='tab',check=True)
            self.tabs.addButton(b);self.buttons.append(b);bar.addWidget(b)
        bar.addStretch(1)
        self.search=entry('搜索文件名');self.search.setMaximumWidth(225);self.search.textChanged.connect(self.filter)
        bar.addWidget(self.search)
        self.list=QListWidget();self.list.setStyleSheet('QListWidget{border:0;background:transparent}QListWidget::item{padding:0;border:0}')
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel);self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setUniformItemSizes(True);self.list.setMouseTracking(True)
        self.list.setItemDelegate(JobRenderer(self))
        self.list.setContextMenuPolicy(Qt.CustomContextMenu);self.list.customContextMenuRequested.connect(self.menu)
        self.list.itemDoubleClicked.connect(lambda i:self.act(i.data(Qt.UserRole),'open'))
        self.list.currentItemChanged.connect(self.update_selected)
        self.placeholder=card(None,(image('inbox',BLUE,32,62),0,CENTER),
            (text('这里还没有任务','section'),0,CENTER),(text('下载、转写、转换和导出的进度会显示在这里。','muted',True),0,CENTER),
            (btn('前往链接下载','arrow-right',lambda:self.host.go('links'),'soft'),0,CENTER),None,gap=14)
        self.num=text('','small')
        self.detail=btn('查看详情','info',self.detail_current,'flat')
        self.ops=btn('更多操作','ellipsis',self.selected_menu,'flat')
        put(self.body,bar,(self.list,1),(self.placeholder,1),row(self.num,None,self.detail,self.ops))
        self.timer=QTimer(self);self.timer.setInterval(75);self.timer.timeout.connect(self.animate)
        self.refilter=QTimer(self);self.refilter.setSingleShot(True);self.refilter.setInterval(70);self.refilter.timeout.connect(self.filter)
        self.jobs.added.connect(self.add);self.jobs.changed.connect(self.update_row);self.jobs.removed.connect(self.remove)
        self.select(0)
    def on_show(self):
        self.filter();self.timer.start()
    def hideEvent(self,e):
        self.timer.stop();super().hideEvent(e)
    def animate(self):
        if any(t.percent<0 for t in self.jobs.running):self.list.viewport().update()
    def add(self,t):
        item=QListWidgetItem()
        item.setData(Qt.UserRole,t);item.setText(t.title)
        self.rows[t]=item;self.list.insertItem(0,item)
        item.setHidden(not self.matches(t))
        if not item.isHidden():self.list.setCurrentItem(item)
        if not self.refilter.isActive():self.refilter.start()
    def remove(self,t):
        item=self.rows.pop(t,None)
        if item:self.list.takeItem(self.list.row(item))
        if not self.refilter.isActive():self.refilter.start()
    def update_row(self,t):
        item=self.rows.get(t)
        if item:
            show=self.matches(t)
            if item.isHidden()==show:item.setHidden(not show);self.refilter.start()
            if show and self.isVisible():self.list.update(self.list.indexFromItem(item))
            if not t.active and not self.refilter.isActive():self.refilter.start()
    def matches(self,t):
        s=self.search.text().strip().casefold()
        if s and s not in t.title.casefold() and s not in t.path.casefold():return False
        if self.kind==5:return t.group in SHORT
        if self.kind==0:return t.group not in SHORT or t.state=='失败'
        if self.kind==1:return t.active
        if self.kind==2 and t.group in SHORT:return False
        return t.state==self.filters[self.kind]
    def select(self,i):
        self.kind=i;self.buttons[i].setChecked(True);self.filter()
    def filter(self,*a):
        n=0;first=None
        self.list.setUpdatesEnabled(False)
        for i in range(self.list.count()):
            item=self.list.item(i);t=item.data(Qt.UserRole)
            ok=self.matches(t);item.setHidden(not ok)
            if ok:
                n+=1
                if first is None:first=item
        if not self.list.currentItem() or self.list.currentItem().isHidden():self.list.setCurrentItem(first)
        self.list.setUpdatesEnabled(True)
        self.list.setVisible(bool(n));self.placeholder.setVisible(not n)
        self.num.setText(str(n)+' '+tr('项')+'  ·  '+tr('仅保存最近 200 条文件记录'))
        self.update_selected()
    def update_selected(self,*a):
        active=bool(self.list.currentItem() and not self.list.currentItem().isHidden())
        self.ops.setEnabled(active);self.detail.setEnabled(active)
    def selected(self):
        i=self.list.currentItem()
        return i.data(Qt.UserRole) if i and not i.isHidden() else None
    def detail_current(self):
        t=self.selected()
        if t:self.act(t,'detail')
    def selected_menu(self):
        t=self.selected()
        if t:self.popup(t,self.ops.mapToGlobal(QPoint(0,self.ops.height())))
    def menu(self,pos):
        it=self.list.itemAt(pos)
        if it:self.list.setCurrentItem(it);self.popup(it.data(Qt.UserRole),self.list.viewport().mapToGlobal(pos))
    def popup(self,t,at):
        m=QMenu(self)
        ops=operations(t)
        for sym,label,op in ops:m.addAction(icon(sym),tr(label),lambda checked=False,k=op:self.act(t,k))
        if t.path:
            m.addAction(icon('copy'),tr('复制路径'),lambda:self.act(t,'copy'))
            if ext(t.path) in VIDEO|AUDIO:
                m.addAction(icon('scan-text'),tr('提取文案'),lambda:self.act(t,'speech'))
        m.addAction(icon('info'),tr('查看详情'),lambda:self.act(t,'detail'))
        if not t.active and 'remove' not in [s[2] for s in ops]:
            m.addAction(icon('trash-2'),tr('移除记录'),lambda:self.act(t,'remove'))
        m.exec(at)
        m.deleteLater()
    def act(self,t,op):
        if t not in self.rows:return
        if op=='pause':self.jobs.pause(t)
        elif op=='retry':
            if t.group=='解析':
                owner=getattr(t,'source_page',None)
                if not owner or not owner.retry_scan(t):
                    t.done=lambda data:self.host.review(data)
                    t.failed=lambda e:self.tip(e)
            self.jobs.retry(t)
        elif op=='cancel':self.jobs.cancel(t)
        elif op=='stop':self.jobs.stop_recording(t)
        elif op=='remove':self.jobs.remove(t)
        elif op=='copy':QApplication.clipboard().setText(t.path);self.tip('已复制路径')
        elif op=='speech':
            p=self.host.pages['speech'];p.new();p.source.files.add_files([t.path]);self.host.go('speech')
        elif op=='open' and isinstance(t.result,Transcript):
            page=self.host.pages['speech'];page.load_doc(t.result);self.host.go('speech')
        elif op=='open' and t.group=='解析' and t.result:self.host.review(t.result)
        elif op in ('show','open') and t.path:
            if not open_file(t.path,select=op=='show'):self.tip('文件不存在，可能已移动或删除')
        else:
            lines=[t.title,tr(t.group)+'  ·  '+tr(t.state),tr(t.status)]
            if t.path:lines.append(t.path)
            message(self,'任务详情','\n\n'.join(lines))
    def bulk(self):
        menu=QMenu(self)
        menu.addAction(tr('暂停可暂停的任务'),lambda:self.apply_bulk('pause','运行中'))
        menu.addAction(tr('继续全部暂停任务'),lambda:self.apply_bulk('pause','已暂停'))
        menu.addAction(tr('重试失败任务'),lambda:self.apply_bulk('retry','失败'))
        menu.addSeparator();menu.addAction(tr('取消全部活动任务'),lambda:self.apply_bulk('cancel',''))
        menu.exec(self.batch.mapToGlobal(QPoint(0,self.batch.height())))
        menu.deleteLater()
    def apply_bulk(self,op,state):
        if op=='cancel' and not message(self,'取消任务','取消将丢弃未完成的下载和录制。确定继续吗？',True):return
        for t in list(self.rows):
            if (t.state==state or not state and t.active) and not (op=='retry' and t.group in SHORT):self.act(t,op)
    def clear_menu(self):
        m=QMenu(self)
        for state in ('已完成','失败','已取消'):
            m.addAction(tr('清理')+' · '+tr(state),lambda checked=False,k=state:self.jobs.clear({k}))
        m.addSeparator()
        m.addAction(tr('清理全部非活动记录'),lambda:self.jobs.clear({'已完成','已取消','失败'}))
        m.addAction(tr('不会删除本地文件')).setEnabled(False)
        m.exec(self.clean.mapToGlobal(QPoint(0,self.clean.height())))
        m.deleteLater()
