"""Link, playlist and media detail screens."""
from __future__ import annotations
from .widgets import *
from .locale import media_text
from .discovery import Resource,split_links,DiscoveryError,http_error
from .resolve import inspect_url,expand
from .results import MediaList,BatchDialog
from .discovery import check_manifest
from .downloads import download,Choice
from .media import AUDIO_OUT

SITES=[
 ('哔哩哔哩','bilibili','#ec729a','www.bilibili.com'),
 ('抖音','tiktok','#151a23','www.douyin.com'),
 ('小红书','xiaohongshu','#f33250','www.xiaohongshu.com'),
 ('微博','sinaweibo','#e74835','weibo.com'),
 ('YouTube','youtube','#ef3849','www.youtube.com'),
 ('TikTok','tiktok','#122231','www.tiktok.com'),
 ('Instagram','instagram','#d34289','www.instagram.com'),
 ('X','x','#202839','x.com'),
 ('Facebook','facebook','#1c70ee','www.facebook.com'),
 ('Vimeo','vimeo','#17add6','vimeo.com'),
 ('Twitch','twitch','#8749ed','www.twitch.tv'),
 ('Reddit','reddit','#f25b2a','www.reddit.com'),
 ('快手','kuaishou','#e96023','www.kuaishou.com'),
 ('Pinterest','pinterest','#cf2348','www.pinterest.com'),
 ('Threads','threads','#202938','www.threads.net'),
 ('Dailymotion','dailymotion','#255dd2','www.dailymotion.com')]
MODES={'智能识别':'auto','网页媒体':'page','视频列表 · yt-dlp':'yt','图集 · gallery-dl':'gallery','直播 · Streamlink':'stream'}
KIND_ICONS={'video':'film','image':'image','audio':'audio-lines','subtitle':'captions','description':'file-text'}

def language_labels(codes):
    return {next((tr(k)+' · '+code for k,v in LANGUAGES.items() if v and v==code),code):code for code in codes}
def summarise_error(s):
    return s.replace('\n',' ')[:165]

class URLBox(QPlainTextEdit):
    submit=Signal()
    def keyPressEvent(self,e):
        if e.key() in (Qt.Key_Return,Qt.Key_Enter) and e.modifiers() & Qt.ControlModifier:
            self.submit.emit();return
        super().keyPressEvent(e)

class Details(QDialog):
    def __init__(self,host,item):
        super().__init__(host);self.host=host;self.item=item
        self.setWindowTitle(tr('资源选项'));self.resize(592,460)
        self.setMinimumWidth(482)
        body=vertical(self,22,14)
        top=row(image(KIND_ICONS.get(item.kind,'file'),BLUE,22,46),(col(Elide(item.title,'section'),Elide(media_text(item.text),'small'),gap=5),1))
        if item.kind=='image' or item.thumbnail:
            self.show_preview=btn('预览图片' if item.kind=='image' else '预览封面','eye',self.preview,'soft')
            top.addWidget(self.show_preview)
        put(body,top)
        opts=vertical(margin=17,gap=10)
        possible=[item.kind]
        if item.kind=='video' and item.has_sound:possible.append('audio')
        if item.thumbnail and item.kind!='image':possible.append('image')
        if (item.captions or item.engine=='listing') and item.kind!='subtitle':possible.append('subtitle')
        if item.desc:possible.append('description')
        kinds={tr({'video':'视频','audio':'音频','image':'封面图片' if item.kind!='image' else '图片','subtitle':'字幕','description':'发布文案'}[k]):k for k in possible}
        self.kind=combo(kinds)
        self.title_in=entry('沿用原标题',item.title)
        self.quality=combo(QUALITIES.keys(),host.cfg.quality)
        self.lang=combo({'原始语言':'',**language_labels(item.languages or [x for x in LANGUAGES.values() if x])},host.cfg.audio_language)
        self.track=combo({'自动选择':''})
        self.afmt=combo({'原始音轨':'original',**{i.upper():i for i in AUDIO_OUT}},'mp3' if item.kind=='video' else 'original')
        self.caps=combo(language_labels(item.captions.keys()) if item.captions else {'自动选择':''},host.cfg.subtitle_language)
        self.cfmt=combo({x.upper():x for x in ('srt','txt','vtt','lrc','ass','json')})
        self.limit=spin(0,86400,0,1,' 秒');self.limit.setSpecialValueText(tr('手动停止'))
        self.lines={}
        for name,control in [('保存名称',self.title_in),('资源类型',self.kind),('最高画质',self.quality),('指定格式',self.track),('音轨语言',self.lang),('音频格式',self.afmt),('字幕语言',self.caps),('字幕格式',self.cfmt),('录制时长',self.limit)]:
            lab=text(name,'muted');lab.setFixedWidth(93)
            l=pane(row(lab,(control,1)))
            self.lines[control]=l;opts.addWidget(l)
        self.video_only=chk('仅保存独立画面轨（无声）')
        self.video_only.toggled.connect(self.refresh)
        opts.addWidget(self.video_only)
        body.addWidget(pane(opts,'formCard'))
        if item.desc:
            self.desc=QPlainTextEdit();self.desc.setPlainText(item.desc);self.desc.setReadOnly(True);self.desc.setFixedHeight(75)
            body.addWidget(self.desc)
        self.kind.currentIndexChanged.connect(self.refresh)
        self.track.currentIndexChanged.connect(lambda:self.quality.setEnabled(not bool(self.track.value())))
        put(body,None,row(btn('复制链接','copy',lambda:QApplication.clipboard().setText(item.url),'flat'),
            btn('在浏览器打开','external-link',lambda:open_web(item.origin or item.url),'flat'),None,
            btn('取消',slot=self.reject),btn('加入任务','download',self.accept,'primary')))
        self.refresh()
    def preview(self):
        from .downloads import picture_preview
        from .local_pages import FrameView
        dialog=QDialog(self);dialog.setWindowTitle(tr('预览图片'));dialog.resize(720,505)
        view=FrameView();info=Elide(self.item.title,'small')
        put(vertical(dialog,16,12),(view,1),row((info,1),btn('完成','check',dialog.accept,'primary')))
        data=self.item;cfg=self.host.cfg.clone()
        def ready(value):
            if not dialog.isVisible():return
            raw,w,h,size=value
            view.frame(raw);info.setText(f'{w} × {h}    ·    {fmt_size(size)}    ·    {data.title}')
        def failed(err):
            if dialog.isVisible():view.setText(tr('预览不可用'));info.setText(tr(err))
        task=self.host.jobs.add(data.title,'预览',lambda job:picture_preview(data,cfg,job),ready,failed,lane='inspect')
        dialog.exec()
        task.done=task.failed=task.result=None
        if task.active:self.host.jobs.cancel(task)
        dialog.deleteLater()
    def refresh(self,*_):
        k=self.kind.value()
        self.lines[self.quality].setVisible(k=='video')
        self.video_only.setVisible(k=='video' and self.item.engine=='yt' and not self.item.live and any(v.get('kind')=='video' and v.get('has_audio') is False for v in self.item.variants))
        only=k=='video' and self.video_only.isChecked()
        tracks={'自动选择':''}
        for v in reversed(self.item.variants):
            if only and v.get('has_audio') is not False:continue
            if v.get('kind','video')!=k or not v.get('id'):continue
            title='  ·  '.join(x for x in [v['id'],str(v.get('ext','')).upper(),f"{v['height']}p" if v.get('height') else '',
                v.get('lang',''),fmt_size(v['size']) if v.get('size') else '',str(v['bitrate'])+'k' if v.get('bitrate') else ''] if x)
            tracks[title]=str(v['id'])
        self.track.put(tracks)
        self.lines[self.track].setVisible(len(tracks)>1)
        self.lines[self.lang].setVisible(k in ('video','audio') and (bool(self.item.languages) or self.item.engine=='listing'))
        self.lines[self.lang].setEnabled(not only)
        self.lines[self.afmt].setVisible(k=='audio')
        self.lines[self.caps].setVisible(k=='subtitle' and self.item.kind!='subtitle')
        self.lines[self.cfmt].setVisible(k=='subtitle')
        self.lines[self.limit].setVisible(self.item.live and k in ('audio','video'))
    def choice(self):
        return Choice(kind=self.kind.value(),quality=self.quality.value(),language=self.lang.value(),caption=self.caps.value(),
          variant=self.track.value() or '',audio_fmt=self.afmt.value(),subtitle_fmt=self.cfmt.value(),seconds=self.limit.value(),
          title=self.title_in.text().strip(),video_only=self.kind.value()=='video' and self.video_only.isChecked())

class LinkPage(Page):
    def __init__(self,host,playlist=False):
        super().__init__(host,'播放列表下载' if playlist else '链接下载')
        self.playlist=playlist;self.rows=[];self.lookup={};self.batch=0;self.outstanding=0;self.errors=[];self.tasks=[]
        self.pending_options={};self.transcript_after=False;self.selected=set();self.expanding=set()
        self.auto=btn('自动下载 · 关闭','bolt',self.auto_menu,'flat',tip='选择提取后自动保存的资源类型')
        self.auto.setIconSize(QSize(16,16))
        self.top.addWidget(self.auto)
        self.refresh_auto()
        self.input=URLBox();self.input.setObjectName('urlbox');self.input.setTabChangesFocus(True)
        self.input.setPlaceholderText(tr('粘贴主页、频道、播放列表或话题链接' if playlist else '粘贴视频、音频、图片或直播链接，每行一个，最多 30 条'))
        self.input.setFixedHeight(66 if playlist else 91)
        self.input.submit.connect(self.submit)
        self.input.setAccessibleName(tr('媒体链接'))
        self.input.textChanged.connect(self.counter)
        self.counter_label=text('','small')
        self.paste=btn('粘贴','clipboard',self.paste_text,'flat',tip='只粘贴，不提取')
        self.clear_btn=ibtn('x',self.reset,'清空输入和结果')
        self.method=combo(MODES,width=136)
        self.method.setToolTip(tr('选择解析方式，通常使用智能识别'))
        self.go=btn('提取资源','search',self.submit,'primary',tip='Ctrl + Enter')
        self.menu_extra=ibtn('chevron-down',self.paste_menu,'更多提取操作')
        self.menu_extra.setFixedSize(30,38)
        self.start=spin(1,1000000,1,1,'',88)
        self.limit=combo({'前 30 项':30,'前 100 项':100,'前 500 项':500,'全部条目':0},100,114)
        top=row(text('列表链接' if playlist else '媒体链接','strong'),self.counter_label,None,self.paste,self.clear_btn,gap=6)
        ops=row(self.method)
        if playlist:put(ops,text('起始序号','small'),self.start,self.limit)
        else:
            self.quality=combo(QUALITIES.keys(),self.cfg.quality,104);self.quality.setToolTip(tr('最高画质'))
            put(ops,self.quality)
        put(ops,None,self.go,self.menu_extra)
        self.form=card(top,self.input,ops,margin=(18,10,16,15),gap=10)
        self.body.addWidget(self.form)
        self.stack=QStackedWidget()
        self.empty=self.empty_panel()
        self.stack.addWidget(self.empty)
        self.results=self.make_results()
        self.stack.addWidget(self.results)
        self.body.addWidget(self.stack,1)
        self.counter()
    def empty_panel(self):
        grid=base_layout(QGridLayout(),0,10)
        for i,(name,ico,c,url) in enumerate(SITES):
            b=btn(name,'brand/'+ico,lambda u=url:open_web('https://'+u+'/'),'site',tip=tr('打开网站')+' · '+url,color=c,size=17)
            b.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed);b.setMinimumWidth(65)
            grid.addWidget(b,i//4,i%4)
        for i in range(4):grid.setColumnStretch(i,1)
        title='主页、频道与合集' if self.playlist else '常用网站'
        cap='粘贴列表链接，提取后可按需勾选条目。' if self.playlist else '点击打开网站，复制分享链接后在上方提取。'
        intro=card(row(text(title,'section'),None,btn('示例素材','folder-open',lambda:open_file(ROOT/'docs'/'示例素材'),'text'),
            btn('浏览器插件','puzzle',lambda:self.host.go('plugin'),'text')),
            text(cap,'muted',True),grid,None,divider(),
            row(image('info',MUTED,15),(text('部分网页需要登录或仅提供预览。请只保存你有权使用的内容。','small',True),1)),gap=11)
        scroll=scroller(intro)
        return scroll
    def make_results(self):
        form=QFrame();form.setObjectName('formCard')
        content=vertical(form,(15,10,15,12),8)
        self.all=chk('全选')
        self.all.clicked.connect(self.select_all)
        self.nresults=text('','muted')
        self.errors_btn=btn('','circle-alert',self.show_errors,'text',color=RED,width=108)
        self.errors_btn.setVisible(False)
        self.result_filter=combo({'全部类型':'',**{v:k for k,v in LABELS.items()}},width=112)
        self.result_filter.currentIndexChanged.connect(self.filter_rows)
        self.stop_btn=btn('停止提取','square',self.abort,'flat')
        self.stop_btn.hide()
        put(content,row(self.all,self.nresults,None,self.stop_btn,self.errors_btn,self.result_filter))
        self.list=MediaList(self)
        self.placeholder=text('','muted',True);self.placeholder.setAlignment(CENTER)
        self.placeholder.setMinimumHeight(40)
        self.bulk_type=combo({'原始资源':'original','仅视频':'video','仅音频':'audio','图片 / 封面':'image','字幕':'subtitle','发布文案':'description'},width=138)
        self.ocr=btn('提取文案','scan-text',self.transcribe_selected,'flat')
        self.down=btn('下载选中','arrow-down-to-line',self.save_selected,'primary')
        self.batch_btn=btn('批量选项','sliders-horizontal',self.batch_dialog,'flat')
        put(content,(self.list,1),(self.placeholder,1),divider(),row(self.bulk_type,self.batch_btn,self.ocr,None,self.down))
        return form
    def on_show(self):
        self.refresh_auto()
        if not self.playlist and not self.rows:self.quality.select(self.cfg.quality)
    def refresh_auto(self):
        self.auto.setText(tr('自动下载')+'  ·  '+(' / '.join(tr(LABELS[k]) for k in self.cfg.automatic) if self.cfg.automatic else tr('关闭'))+'  ▾')
    def auto_menu(self):
        menu=QMenu(self)
        for k,v in LABELS.items():
            a=menu.addAction(tr(v));a.setCheckable(True);a.setChecked(k in self.cfg.automatic)
            a.triggered.connect(lambda checked=False,key=k:self.flip_auto(key,checked))
        menu.addSeparator();menu.addAction(tr('关闭自动下载'),lambda:self.flip_auto('',False))
        menu.exec(self.auto.mapToGlobal(QPoint(0,self.auto.height())))
        menu.deleteLater()
    def flip_auto(self,key,checked):
        if not key:self.cfg.automatic=[]
        elif checked and key not in self.cfg.automatic:self.cfg.automatic.append(key)
        elif key in self.cfg.automatic:self.cfg.automatic.remove(key)
        self.cfg.save()
        for p in self.host.pages.values():
            if isinstance(p,LinkPage):p.refresh_auto()
    def paste_text(self):
        s=QApplication.clipboard().text().strip()
        if s:self.input.setPlainText(s);self.input.setFocus()
        else:self.tip('剪贴板中没有文字')
        return bool(s)
    def paste_menu(self):
        menu=QMenu(self);menu.addAction(tr('粘贴并提取'),lambda:self.paste_text() and self.submit())
        menu.addAction(tr('从文本文件导入'),self.import_file)
        menu.exec(self.menu_extra.mapToGlobal(QPoint(0,self.menu_extra.height())))
        menu.deleteLater()
    def import_file(self):
        p=QFileDialog.getOpenFileName(self,tr('导入链接'),'',tr('文本文件')+' (*.txt *.csv *.list)')[0]
        if not p:return
        from .media import read_text
        try:self.input.setPlainText('\n'.join(split_links(read_text(p),1 if self.playlist else 30)))
        except Exception as e:self.tip(str(e))
    def counter(self):
        n=len(re.findall(r'https?://',self.input.toPlainText(),flags=re.I))
        self.counter_label.setText(str(n)+' / '+('1' if self.playlist else '30'))
        self.clear_btn.setVisible(bool(self.input.toPlainText()))
        self.pending_options={}
    def reset_results(self):
        self.rows=[];self.lookup={};self.selected=set();self.errors=[];self.tasks=[]
        self.expanding.clear();self.list.refresh();self.result_filter.setCurrentIndex(0)
        self.placeholder.setText(tr('正在提取资源…'));self.placeholder.show();self.list.hide()
        self.errors_btn.hide();self.bulk_type.setCurrentIndex(0)
        self.all.setChecked(False);self.count()
    def abort(self):
        self.batch+=1
        for t in self.tasks:
            if t.active:self.jobs.cancel(t)
        self.outstanding=0;self.go.setEnabled(True);self.stop_btn.hide();self.count()
        if not self.rows:self.placeholder.setText(tr('已停止提取'))
    def reset(self):
        self.abort();self.reset_results();self.input.clear();self.stack.setCurrentIndex(0);self.transcript_after=False
    def load_urls(self,items,auto=True,transcript=False):
        self.reset();self.input.setPlainText('\n'.join(x['url'] for x in items))
        self.pending_options={x['url']:x for x in items}
        self.method.select('auto')
        self.transcript_after=transcript
        if auto:self.submit()
    def submit(self):
        try:urls=split_links(self.input.toPlainText(),1 if self.playlist else 30)
        except Exception as e:self.tip(str(e));return
        self.abort();self.reset_results()
        self.stack.setCurrentIndex(1)
        self.outstanding=len(urls);self.go.setEnabled(False);self.stop_btn.show()
        generation=self.batch
        cnt=self.limit.value() if self.playlist else 100
        start=self.start.value() if self.playlist else 1
        mode=self.method.value()
        cfg=self.cfg_copy()
        if not self.playlist:cfg.quality=self.quality.value()
        for index,url in enumerate(urls,1):
            hint=self.pending_options.get(url,{})
            opts=dict(playlist=self.playlist,limit=cnt,start=start,origin=hint.get('origin',''),hint=hint.get('mime',''),name=hint.get('title',''),mode=mode)
            t=self.add_job(tr('解析')+f' {index} · '+(urlsplit(url).hostname or ''),'解析',
                lambda job,u=url,o=opts:inspect_url(u,cfg,job,**o),
                lambda data,g=generation:self.receive(g,data,''),lambda e,g=generation,n=index:self.receive(g,[],f'{n}  ·  '+tr(e)),lane='inspect')
            t.source_page=self;t.source_batch=generation;t.source_index=index
            self.tasks.append(t)
        self.count()
    def receive(self,generation,rows,error):
        if self.batch!=generation:return
        if error:self.errors.append(error)
        self.outstanding=max(0,self.outstanding-1)
        fresh=[]
        self.list.setUpdatesEnabled(False)
        try:
            for item in rows:
                key=(item.kind,item.url)
                if key in self.lookup:continue
                self.lookup[key]=len(self.rows)
                self.add_row(item)
                fresh.append(item)
        finally:self.list.setUpdatesEnabled(True)
        self.filter_rows()
        if self.errors:
            self.errors_btn.show();self.errors_btn.setText(f'{len(self.errors)} '+tr('项失败'))
        if not self.outstanding:
            self.stop_btn.hide();self.go.setEnabled(True)
            if not self.rows:
                self.placeholder.setText(summarise_error(self.errors[0]) if self.errors else tr('未发现可导出的资源'))
        if self.transcript_after and fresh:
            self.transcript_after=False
            media=next((x for x in fresh if x.kind in ('video','audio')),None)
            if media:self.host.transcribe_link(media)
            else:self.tip('该链接未提供可转写的音视频')
        elif self.cfg.automatic:
            for item in fresh:
                if item.live:continue
                for k in self.cfg.automatic:
                    if k==item.kind or k=='audio' and item.kind=='video' and item.has_sound or k=='image' and item.thumbnail or k=='subtitle' and item.captions:
                        self.queue(item,Choice(kind='original' if k==item.kind else k,allow_live=False))
    def add_row(self,item):
        i=len(self.rows);self.rows.append(item);self.selected.add(i)
    def extra(self,i,point):
        item=self.rows[i]
        m=QMenu(self)
        m.addAction(tr('复制链接'),lambda:QApplication.clipboard().setText(item.url))
        m.addAction(tr('打开来源网页'),lambda:open_web(item.origin or item.url))
        if item.kind in ('video','audio'):
            m.addAction(tr('提取文案'),lambda:self.host.transcribe_link(item))
            if item.thumbnail:m.addAction(tr('下载封面'),lambda:self.queue(item,Choice('image')))
            if item.captions:m.addAction(tr('下载字幕'),lambda:self.queue(item,Choice('subtitle')))
        if item.desc:m.addAction(tr('保存发布文案'),lambda:self.queue(item,Choice('description')))
        m.exec(point)
        m.deleteLater()
    def filter_rows(self,*_):
        self.list.refresh()
        self.list.setVisible(bool(self.list.rows.indices));self.placeholder.setVisible(not self.list.rows.indices)
        if self.rows and not self.list.rows.indices:self.placeholder.setText(tr('当前筛选下没有资源'))
        self.count()
    def toggle(self,i,v):
        if v:self.selected.add(i)
        else:self.selected.discard(i)
        self.count()
    def visible(self):
        kind=self.result_filter.value()
        return [i for i,r in enumerate(self.rows) if not kind or r.kind==kind]
    def select_all(self,v):
        if v:self.selected.update(self.visible())
        else:self.selected.difference_update(self.visible())
        self.list.viewport().update();self.count()
    def count(self):
        visible=self.visible();n=len(self.selected.intersection(visible))
        self.all.setChecked(n>0 and n==len(visible))
        self.nresults.setText((f'{n} / {len(visible)} '+tr('已选择'))+('  ·  '+tr('提取中')+f' {self.outstanding}' if self.outstanding else ''))
        self.down.setEnabled(n>0);self.ocr.setEnabled(n==1);self.batch_btn.setEnabled(bool(visible))
    def show_errors(self):
        message(self,'提取详情','\n\n'.join(dict.fromkeys(self.errors))[:1700])
    def retry_scan(self,t):
        # Join successful retries to the same batch without disturbing other selected items.
        if t not in self.tasks or getattr(t,'source_batch',-1)!=self.batch:return False
        if t.status in self.errors:self.errors.remove(t.status)
        self.errors=[msg for msg in self.errors if not msg.startswith(str(t.source_index)+'  ·  ')]
        self.outstanding+=1;self.go.setEnabled(False);self.stop_btn.show()
        self.errors_btn.setVisible(bool(self.errors))
        if not self.rows:self.placeholder.setText(tr('正在提取资源…'))
        self.count();return True
    def open_details(self,item):
        dialog=Details(self.host,item)
        if dialog.exec():self.queue(item,dialog.choice());self.announce(1)
        dialog.deleteLater()
    def detail(self,i):
        if i>=len(self.rows) or i in self.expanding:return
        item=self.rows[i]
        if item.engine=='listing' or item.engine=='manifest' and not item.variants and not item.duration and not item.live:
            self.expanding.add(i);n=self.batch;cfg=self.cfg_copy()
            self.list.viewport().update()
            def ready(value):
                if n!=self.batch:return
                self.expanding.discard(i);self.rows[i]=value;self.filter_rows()
                if self.host.current in ('links','lists') and self.isVisible():self.open_details(value)
            def fail(error):
                if n==self.batch:self.expanding.discard(i);self.list.viewport().update();self.tip(error)
            from dataclasses import replace
            self.add_job(item.title,'分析',lambda job:expand(item,cfg,job) if item.engine=='listing' else check_manifest(replace(item,variants=[],captions={k:list(v) for k,v in item.captions.items()},languages=[]),cfg),ready,fail,lane='inspect')
        else:self.open_details(item)
    def batch_dialog(self):
        d=BatchDialog(self)
        if d.exec() and d.chosen:
            for item,opt in d.chosen:self.queue(item,opt)
            self.announce(len(d.chosen))
        d.deleteLater()
    def queue(self,item,opt):
        if not self.playlist and not opt.quality:opt.quality=self.quality.value()
        self.host.download_task(item,opt)
    def quick(self,i):
        self.queue(self.rows[i],Choice());self.announce(1)
    def save_selected(self):
        n=0;kind=self.bulk_type.value()
        count=len(self.selected.intersection(self.visible()));skipped=False
        for i in self.visible():
            if i not in self.selected:continue
            item=self.rows[i]
            if (kind=='audio' and not (item.kind in ('audio','video') and item.has_sound)
                or kind=='video' and item.kind!='video' or kind=='image' and not (item.kind=='image' or item.thumbnail)
                or kind=='subtitle' and not (item.engine=='listing' or item.captions or item.kind=='subtitle')
                or kind=='description' and not item.desc):continue
            if item.live and kind in ('original','video','audio') and count>1:
                skipped=True;continue
            self.queue(item,Choice(kind=kind,allow_live=count==1));n+=1
        if skipped:self.tip(tr('已跳过直播，请单独选择录制')+'  ·  '+str(n)+' '+tr('已加入任务'))
        elif n:self.announce(n)
        else:self.tip('所选资源没有这种类型。无原始字幕时可使用文案提取')
    def transcribe_selected(self):
        idx=self.selected.intersection(self.visible())
        if len(idx)!=1:return
        item=self.rows[next(iter(idx))]
        if item.kind not in ('audio','video'):self.tip('请选择一条音视频资源');return
        self.host.transcribe_link(item)

from urllib.parse import urlsplit
