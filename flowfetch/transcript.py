"""Speech jobs and a local, editable, multi-document transcript view."""
from __future__ import annotations
from dataclasses import dataclass
import math, tempfile
from .widgets import *
from .locale import media_text
from .local_pages import FileGroup,option,format_combo
from .core import parse_time,output_path
from .media import render_subtitles,subtitle_rows
from .speech import Transcribe,isolated,WHISPER_LANGS,SHORT_LANGS
from .downloads import Choice,download
from .discovery import split_links

@dataclass
class Transcript:
    title:str
    rows:list
    source:str
    path:Path|None=None
    dirty:bool=False

def transcribe_input(src,opts,cfg,job,publish=True):
    with tempfile.TemporaryDirectory(prefix='ff-document-') as temp:
        if isinstance(src,(Path,str)):
            title=Path(src).stem
            data=isolated(src,opts,job)
        else:
            title=src.title
            if src.live:raise ValueError('直播请先结束录制，再对录制文件进行转写')
            tmp=cfg.clone();tmp.output=temp;tmp.vary_metadata=False;tmp.by_list=False;tmp.by_title=False
            speech_file=download(src,tmp,job.sub(0,28),Choice(kind='audio',audio_fmt='wav',allow_live=False))
            if src.preview_only:title+=tr('（试看）')
            data=isolated(speech_file,opts,job.sub(28,72))
        job.check()
        doc=Transcript(title,data,'本地语音识别')
        if publish:doc.path=export_cues(cfg,title,data,'srt',True,True)
        else:doc.dirty=True
        return doc

def export_cues(cfg,title,rows,fmt,names,times):
    content=render_subtitles(rows,fmt,names,times)
    with output_path(cfg.output,title+'_文案',fmt,cfg.max_length) as (tmp,path):
        tmp.write_text(content,encoding='utf-8')
    return path

class TranscriptPage(Page):
    def __init__(self,host):
        super().__init__(host,'文案提取')
        self.docs=[];self.current=-1;self.link=None;self.block=False
        self.show_input=btn('新建转写','plus',self.new,'soft')
        self.loadsub=btn('导入原字幕','captions',self.import_subs,'flat')
        self.return_docs=btn('文案列表','files',self.show_docs,'text')
        put(self.top,self.loadsub,self.return_docs,self.show_input)
        self.stack=QStackedWidget();self.body.addWidget(self.stack)
        self.stack.addWidget(self.input_page());self.stack.addWidget(self.editor())
        self.new()
    def input_page(self):
        self.input_link=entry('粘贴一条音视频链接，或在下方选择本地文件')
        self.input_link.returnPressed.connect(self.use_link)
        self.linkbox=card(row(image('link',BLUE,18,35),(self.input_link,1),btn('从链接提取','arrow-right',self.use_link,'soft')),margin=13)
        self.source=FileGroup('av',hint='支持 MP4、MOV、MKV、MP3、WAV、FLAC 等，可批量添加',img='audio-lines',height=135)
        self.linktitle=Elide('','strong');self.linkinfo=Elide('','small')
        self.preview_hint=text('当前链接只提供试看片段，生成的文案不含整集内容。需要全文时，请选择你有权使用的完整本地文件。','strong',True)
        self.preview_hint.hide()
        self.linkmode=card(row(image('audio-waveform',BLUE,26,48),(col(self.linktitle,self.linkinfo,gap=5),1),
                         ibtn('x',self.unset_link,'移除链接')),self.preview_hint,
                         text('转写所需音频仅作临时处理，完成后自动清理。','small',True),name='tint')
        self.opts=combo({'SenseVoice · 中英日韩粤':'sense','Whisper · 多语种':'whisper'},self.cfg.selected_model)
        self.lang=combo({'自动检测':''})
        self.is_people=chk('区分说话人');self.people=spin(0,20,0,1,' 人',104);self.people.setSpecialValueText(tr('自动'))
        self.do_translate=chk('翻译成英语')
        self.save_srt=chk('自动保存 SRT',True)
        self.maxpiece=spin(2,28,14,1,' 秒');self.sensitivity=spin(.1,.9,.5,.05)
        self.advanced=pane(row(option('最长分段',self.maxpiece),10,option('检测阈值',self.sensitivity)))
        self.advanced.hide()
        self.more=btn('高级','sliders-horizontal',style='flat',check=True)
        self.more.toggled.connect(self.advanced.setVisible)
        self.opts.currentIndexChanged.connect(self.languages)
        self.is_people.toggled.connect(self.people.setEnabled);self.people.setEnabled(False)
        self.languages()
        self.begin=btn('开始转写','scan-text',self.start,'primary')
        hint=row(image('shield-check',MINT,17),(text('语音模型在本机运行，转写后可校对、复制或导出。','small',True),1),self.begin)
        options=card(row(option('语音模型',self.opts,width=77),12,option('语种',self.lang,width=53)),
                     row(self.is_people,self.people,7,self.do_translate,self.save_srt,None,self.more,gap=9),self.advanced,divider(),hint,margin=17)
        self.localbox=card((self.source,1),margin=(17,8,17,16))
        return scroller(pane(col(self.linkbox,(self.localbox,1),(self.linkmode,1),options,gap=13)))
    def languages(self,*a):
        old=self.lang.value()
        ids=SHORT_LANGS if self.opts.value()=='sense' else WHISPER_LANGS
        items={'自动检测':'',**{k:v for k,v in LANGUAGES.items() if v and v in ids}}
        for k in ids:
            if k not in items.values():
                locale=QLocale(k)
                native=locale.nativeLanguageName()
                items[(native+' · ' if native else '')+k]=k
        self.lang.put(items,old)
        self.do_translate.setEnabled(self.opts.value()=='whisper')
        if self.opts.value()!='whisper':self.do_translate.setChecked(False)
    def new(self):
        self.stack.setCurrentIndex(0);self.show_input.hide();self.return_docs.setVisible(bool(self.docs))
        self.unset_link()
    def unset_link(self):
        self.link=None;self.linkmode.hide();self.localbox.show();self.linkbox.show()
        self.preview_hint.hide();self.begin.setText(tr('开始转写'))
    def use_link(self):
        try:urls=split_links(self.input_link.text(),1)
        except Exception as e:self.tip(str(e));return
        self.host.go('links')
        self.host.pages['links'].load_urls([{'url':urls[0]}],transcript=True)
    def set_link(self,item):
        self.new();self.link=item;self.linktitle.setText(item.title);self.linkinfo.setText(media_text(item.text))
        if item.preview_only:
            self.preview_hint.show();self.begin.setText(tr('转写试看片段'))
        self.linkmode.show();self.localbox.hide();self.linkbox.hide()
    def options(self):
        return Transcribe(model=self.opts.value(),language=self.lang.value(),speakers=self.is_people.isChecked(),count=self.people.value(),
                          translate=self.do_translate.isChecked(),max_piece=self.maxpiece.value(),sensitivity=self.sensitivity.value())
    def start(self):
        if not self.link and self.input_link.text().strip() and not self.source.paths():
            self.use_link();return
        sources=[self.link] if self.link else self.source.paths()
        if not self.gate(sources,'请先选择音视频文件或输入链接'):return
        opts=self.options();cfg=self.cfg_copy();publish=self.save_srt.isChecked()
        self.cfg.selected_model=opts.model;self.cfg.save()
        for src in sources:
            title=Path(src).name if isinstance(src,(str,Path)) else src.title
            self.add_job(title,'转写',lambda job,s=src:transcribe_input(s,opts,cfg,job,publish),self.receive,lane='voice')
        self.input_link.clear();self.announce(len(sources))
    def editor(self):
        self.select_doc=combo({});self.select_doc.currentIndexChanged.connect(self.change_doc)
        self.badge=text('','chip');self.stats=text('','small')
        self.table=QTableWidget(0,4);self.table.setShowGrid(False)
        self.table.setHorizontalHeaderLabels([tr(k) for k in ('开始时间','结束时间','说话人','正文')])
        self.table.verticalHeader().setDefaultSectionSize(50)
        self.table.horizontalHeader().setSectionResizeMode(3,QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.setTextElideMode(Qt.ElideRight)
        for i,n in enumerate((123,123,105)):self.table.setColumnWidth(i,n)
        self.table.setMinimumHeight(115)
        self.table.itemChanged.connect(self.mark)
        self.table.itemSelectionChanged.connect(self.fill_text)
        self.focus_text=QPlainTextEdit();self.focus_text.setPlaceholderText(tr('选中一段后可在此编辑完整正文'))
        self.focus_text.setFixedHeight(69);self.focus_text.setTabChangesFocus(True)
        self.focus_text.textChanged.connect(self.apply_text)
        self.search=entry('查找文字或说话人');self.replace=entry('替换为')
        self.script_btn=btn('简繁','languages',self.script_menu,'flat')
        self.search.returnPressed.connect(self.find)
        self.replace.returnPressed.connect(self.replace_all)
        tools=row((self.search,1),(self.replace,1),ibtn('search',self.find,'查找下一处'),
                  btn('全部替换','replace-all',self.replace_all,'flat'),self.script_btn,ibtn('plus',self.insert,'插入新段'),
                  ibtn('trash-2',self.delete,'删除选中段落'),gap=5)
        self.format=format_combo(('txt','srt','vtt','ass','lrc','json'),'txt',97)
        self.detail=chk('时间戳',False);self.names=chk('说话人',True)
        self.format.currentIndexChanged.connect(lambda:self.detail.setEnabled(self.format.value()=='txt'))
        self.save_btn=btn('导出文案','file-down',self.export,'primary')
        return card(row(self.badge,(self.select_doc,1),self.stats,ibtn('x',self.forget,'关闭当前文案')),tools,
                    (self.table,1),self.focus_text,
                    row(self.format,self.detail,self.names,None,btn('复制全文','copy',self.copy_all,'flat'),self.save_btn),margin=15,gap=10)
    def show_docs(self):
        if not self.docs:self.new();return
        self.stack.setCurrentIndex(1);self.return_docs.hide();self.show_input.show()
    def load_doc(self,doc,show=True):
        if doc not in self.docs:
            self.docs.append(doc)
            with QSignalBlocker(self.select_doc):self.select_doc.addItem(doc.title)
        idx=self.docs.index(doc)
        if self.current<0 or show:
            with QSignalBlocker(self.select_doc):self.select_doc.setCurrentIndex(idx)
            self.change_doc(idx)
        if show:self.show_docs()
        else:self.return_docs.show()
    def receive(self,doc):
        if self.host.current=='tasks' and self.current<0:
            self.host.go('speech');self.load_doc(doc,True)
        else:self.load_doc(doc,self.host.current=='speech' and self.stack.currentIndex()==0 and self.current<0)
        self.tip(tr('转写完成')+' · '+doc.title)
    def import_subs(self):
        paths=QFileDialog.getOpenFileNames(self,tr('导入原字幕'),'',tr('字幕')+' (*.srt *.vtt *.ass *.ssa *.lrc *.txt *.json)')[0]
        for p in paths:
            try:
                cues=read_json(p) if ext(p)=='json' else subtitle_rows(p)
                if not isinstance(cues,list) or not cues:raise ValueError('没有可用的文字段落')
                if len(cues)>50000:raise ValueError('字幕超过五万段，请分段导入')
                cues=[dict(start=float(c['start']),end=float(c['end']),speaker=str(c.get('speaker','')),text=str(c['text'])) for c in cues]
                render_subtitles(cues)
                self.load_doc(Transcript(Path(p).stem,cues,'导入的字幕',Path(p)))
            except Exception as e:message(self,'无法导入字幕',str(e))
    def raw(self):
        return [[self.table.item(i,j).text() for j in range(4)] for i in range(self.table.rowCount())]
    def change_doc(self,index):
        if index<0 or index>=len(self.docs):return
        if self.current>=0 and self.current<len(self.docs):
            self.docs[self.current].draft=self.raw()
        self.current=index;doc=self.docs[index]
        self.block=True
        self.badge.setText(tr(doc.source))
        self.table.setUpdatesEnabled(False);self.table.setRowCount(0)
        try:
            values=getattr(doc,'draft',None)
            if values is None:values=[[fmt_time(r['start'],True),fmt_time(r['end'],True),r.get('speaker',''),r['text']] for r in doc.rows]
            for i,r in enumerate(values):self.add_row(i,r)
        finally:self.block=False;self.table.setUpdatesEnabled(True)
        if self.table.rowCount():self.table.setCurrentCell(0,3)
        self.fill_text();self.update_count()
    def add_row(self,i,items):
        self.table.insertRow(i)
        for j,val in enumerate(items):
            cell=QTableWidgetItem(val)
            if j<2:cell.setTextAlignment(CENTER)
            self.table.setItem(i,j,cell)
    def mark(self,item=None):
        if self.block or self.current<0:return
        self.docs[self.current].dirty=True
        if item and item.column()==3 and item.row()==self.table.currentRow() and item.text()!=self.focus_text.toPlainText():self.fill_text()
        self.update_count()
    def update_count(self):
        self.stats.setText(str(self.table.rowCount())+' '+tr('段')+('  ·  '+tr('未导出') if self.current>=0 and self.docs[self.current].dirty else ''))
    def fill_text(self):
        if self.block:return
        item=self.table.item(self.table.currentRow(),3)
        with QSignalBlocker(self.focus_text):
            self.focus_text.setPlainText(item.text() if item else '')
            self.focus_text.setEnabled(item is not None)
    def apply_text(self):
        item=self.table.item(self.table.currentRow(),3)
        if item:item.setText(self.focus_text.toPlainText())
    def read_rows(self):
        rows=[]
        for i,(start,end,person,body) in enumerate(self.raw(),1):
            try:a=parse_time(start);b=parse_time(end)
            except Exception:raise ValueError(tr('时间格式无效')+' · '+str(i))
            if not (0<=a<b and math.isfinite(b)) or not body.strip():
                self.table.setCurrentCell(i-1,3)
                raise ValueError(tr('请检查本段文字和起止时间')+' · '+str(i))
            rows.append(dict(start=a,end=b,speaker=person.strip(),text=body.strip()))
        if not rows:raise ValueError('没有可用的文字段落')
        return rows
    def insert(self):
        i=self.table.currentRow()+1
        try:
            a=parse_time(self.table.item(i-1,1).text()) if i else 0
            b=parse_time(self.table.item(i,0).text()) if i<self.table.rowCount() else a+3
            if b<=a:b=a+1
        except Exception:a=0;b=3
        self.add_row(i,[fmt_time(a,True),fmt_time(b,True),'','']);self.table.setCurrentCell(i,3)
        self.focus_text.setFocus();self.mark()
    def delete(self):
        idx=sorted({s.row() for s in self.table.selectedIndexes()},reverse=True)
        if not idx:return
        if len(idx)>1 and not message(self,'删除段落',tr('确定删除选中的段落吗？')+'  '+str(len(idx)),True):return
        for i in idx:self.table.removeRow(i)
        self.fill_text();self.mark()
    def find(self):
        key=self.search.text();n=self.table.rowCount()
        if not key:return
        for offset in range(1,n+1):
            i=(self.table.currentRow()+offset)%n
            for j in (3,2):
                if key in self.table.item(i,j).text():
                    self.table.setCurrentCell(i,j);self.table.scrollToItem(self.table.item(i,j));return
        self.tip('未找到匹配内容')
    def script_menu(self):
        menu=QMenu(self)
        menu.addAction(tr('正文转简体'),lambda:self.convert_script('t2s'))
        menu.addAction(tr('正文转繁体'),lambda:self.convert_script('s2t'))
        menu.exec(self.script_btn.mapToGlobal(QPoint(0,self.script_btn.height())))
        menu.deleteLater()
    def convert_script(self,mode):
        from opencc import OpenCC
        engine=OpenCC(mode);count=0
        self.block=True
        try:
            for i in range(self.table.rowCount()):
                cell=self.table.item(i,3);old=cell.text();value=engine.convert(old)
                if old!=value:cell.setText(value);count+=1
        finally:self.block=False
        self.fill_text()
        if count:self.mark()
        self.tip(tr('已转换段数')+'  '+str(count))
    def replace_all(self):
        key=self.search.text();val=self.replace.text();n=0
        if not self.gate(key,'请输入要查找的文字'):return
        self.block=True
        try:
            for i in range(self.table.rowCount()):
                for j in (2,3):
                    cell=self.table.item(i,j);s=cell.text();count=s.count(key)
                    if count:cell.setText(s.replace(key,val));n+=count
        finally:self.block=False
        self.fill_text()
        if n:self.mark()
        self.tip(tr('替换次数')+'  '+str(n))
    def forget(self):
        if self.current<0:return
        if self.docs[self.current].dirty and not message(self,'关闭文案','这份文案有未导出的内容，确定关闭吗？',True):return
        i=self.current;self.current=-1;self.docs.pop(i)
        with QSignalBlocker(self.select_doc):self.select_doc.removeItem(i)
        if self.docs:self.change_doc(self.select_doc.currentIndex())
        else:self.new()
    def copy_all(self):
        try:msg=render_subtitles(self.read_rows(),'txt',self.names.isChecked(),self.detail.isChecked())
        except Exception as e:self.tip(str(e));return
        QApplication.clipboard().setText(msg);self.tip('已复制全文')
    def export(self):
        if self.current<0:return
        try:
            doc=self.docs[self.current];rows=self.read_rows()
            file=export_cues(self.cfg,doc.title,rows,self.format.value(),self.names.isChecked(),self.detail.isChecked())
            doc.dirty=False;doc.path=file;doc.rows=rows;self.update_count()
            self.tip(tr('已导出')+' · '+file.name)
        except Exception as e:self.tip(str(e))
