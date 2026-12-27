"""Local preferences, extension setup, offline guide and component inventory."""
from __future__ import annotations
from dataclasses import fields
import platform,zipfile,shutil
from importlib.metadata import version,PackageNotFoundError
from .widgets import *
from .bridge import register,connection_info,EXT_ID
from .local_pages import option
from .discovery import checked

def command_version(name,flag):
    try:return subprocess.run([exe(name),flag],capture_output=True,timeout=5,creationflags=NO_WINDOW).stdout.decode('utf-8','replace').splitlines()[0][:90]
    except Exception:return tr('未找到')

def component_table():
    info={'FlowFetch':VERSION,'Python':platform.python_version(),'Windows':platform.version()}
    for name in ('yt-dlp','yt-dlp-ejs','gallery-dl','streamlink','PySide6-Essentials','pillow','pillow-heif','rawpy','sherpa-onnx','numpy','opencc-python-reimplemented'):
        try:info[name]=version(name)
        except PackageNotFoundError:info[name]=tr('未找到')
    info['FFmpeg']=command_version('ffmpeg','-version').split(' Copyright')[0].replace('ffmpeg version ','')
    info['FFprobe']=command_version('ffprobe','-version').split(' Copyright')[0].replace('ffprobe version ','')
    info['Node.js']=command_version('node','--version')
    info['SenseVoiceSmall']='2024-07-17 · INT8'
    info['Whisper']='base · INT8'
    info['Silero VAD / Pyannote / 3D-Speaker']='ONNX'
    info['Chromium extension']=read_json(ROOT/'extension/manifest.json',{}).get('version','—')
    return info

def diagnostics(cfg,jobs):
    return dict(platform=platform.system()+' '+platform.release()+' '+platform.machine(),
        components=component_table(),models={f.name:f.stat().st_size for f in MODELS.glob('*.onnx')},
        browser_hosts=connection_info(),language=cfg.language,network_mode=cfg.proxy,
        output_exists=Path(cfg.output).is_dir(),parallel_jobs=cfg.jobs,quality=cfg.quality,
        counts={label:sum(t.state==label for t in jobs.items) for label in ('运行中','等待中','已完成','失败','已取消')})

def network_check(cfg,url,job):
    start=time.monotonic();url=checked(url)
    job.report(-1,'正在连接',True)
    with cfg.session() as session:
        with session.get(url,timeout=(7,12),stream=True,allow_redirects=True) as r:
            elapsed=round(1000*(time.monotonic()-start))
            if r.status_code>=400:r.raise_for_status()
            return f'HTTP {r.status_code}   ·   {elapsed} ms'

class SettingsPage(Page):
    def __init__(self,host):
        super().__init__(host,'设置')
        self.ready=False
        self.restore_btn=btn('恢复默认值','rotate-ccw',self.restore,'flat')
        self.save_btn=btn('保存设置','check',self.save,'primary')
        put(self.top,self.restore_btn,self.save_btn)
        self.tabs=QTabWidget()
        for t,make in [('常规',self.general),('下载与命名',self.output),('网络',self.network),('关于',self.about)]:
            self.tabs.addTab(scroller(make()),tr(t))
        self.tabs.currentChanged.connect(self.refresh_view)
        self.body.addWidget(card((self.tabs,1),margin=(17,8,17,15)))
        self.read(self.cfg);self.ready=True
    def general(self):
        self.ui_lang=combo({'跟随系统':'system','简体中文':'zh','English':'en'})
        self.quality=combo(QUALITIES.keys())
        self.alang=combo(LANGUAGES);self.slang=combo({'按来源顺序':'',**{n:c for n,c in LANGUAGES.items() if c}})
        self.notify=chk('任务完成或失败时显示提示')
        self.par=spin(1,32,4,1,' 项');self.speed=spin(0,1000000,0,128,' KB/s');self.speed.setSpecialValueText(tr('不限速'))
        return card(text('界面','section'),option('显示语言',self.ui_lang),
            text('语言在下次启动时生效。','small'),self.notify,divider(),text('默认下载选项','section'),
            row(option('最高画质',self.quality),14,option('音轨语言',self.alang)),
            row(option('字幕语言',self.slang),14,option('并行下载',self.par)),
            option('单任务限速',self.speed),text('画质与语言以来源实际提供的选项为准。限速适用于直链与常规 yt-dlp 下载。','small',True),
            None,margin=(3,19,9,12),gap=14,name='plain')
    def output(self):
        self.loc=Elide('','hint')
        self.maxlen=spin(16,220,180,1,' 字符')
        self.bylist=chk('按播放列表名称建立子文件夹');self.bytitle=chk('按资源标题建立子文件夹')
        self.prefix=chk('在列表文件名前加序号');self.metadata=chk('修改文件 MD5（写入唯一备注）')
        return card(text('保存位置','section'),
            row((self.loc,1),btn('更改目录','folder-open',self.pick,'soft')),
            divider(),text('文件命名','section'),option('名称上限',self.maxlen),
            self.bylist,self.bytitle,self.prefix,text('Windows 文件名中的特殊字符会替换为下划线。遇到同名文件自动追加编号。','small',True),
            divider(),self.metadata,text('在支持的媒体容器上写入不同的备注，保持原文件不变。图片、字幕和部分原始格式不会写入。','small',True),
            None,margin=(3,19,9,12),gap=13,name='plain')
    def pick(self):
        self.host.choose_output();self.loc.setText(self.cfg.output)
    def network(self):
        self.proxy=combo({'跟随系统':'system','直接连接':'direct','自定义代理':'custom'})
        self.proxy_url=entry('例如 http://127.0.0.1:7890')
        self.proxy.currentIndexChanged.connect(lambda:self.proxy_url.setEnabled(self.proxy.value()=='custom'))
        self.target=entry('输入要测试的 HTTP 或 HTTPS 网址','https://www.bilibili.com/')
        self.testbtn=btn('测试连接','wifi',self.check_net,'soft')
        self.test_result=text('','muted',True);self.test_result.setTextInteractionFlags(Qt.TextSelectableByMouse)
        return card(text('网络代理','section'),option('连接方式',self.proxy),option('代理地址',self.proxy_url),
            text('支持 HTTP、HTTPS、SOCKS5 和 SOCKS5H。仅对拾流生效，请不要在地址中填写账号密码。','small',True),
            divider(),text('网络测试','section'),option('测试网址',self.target,self.testbtn),
            text('点击测试会按上方设置访问该网址。连通结果不能代表视频可用性。','small',True),
            self.test_result,None,margin=(3,19,9,12),gap=15,name='plain')
    def about(self):
        self.versions=QTableWidget(0,2)
        self.versions.setHorizontalHeaderLabels([tr('组件'),tr('版本')])
        self.versions.verticalHeader().hide()
        self.versions.horizontalHeader().setSectionResizeMode(0,QHeaderView.Stretch)
        self.versions.horizontalHeader().setSectionResizeMode(1,QHeaderView.Stretch)
        self.versions.setMinimumHeight(190);self.versions.setShowGrid(False)
        self.versions.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.versions.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.versions.verticalHeader().setDefaultSectionSize(37)
        return card(row(image('logo',BLUE,49),col(text('拾流  FlowFetch','section'),text(tr('个人桌面版')+'   v'+VERSION,'muted'),gap=5),None,
                         btn('查看许可','book-open',lambda:open_file(ROOT/'vendor/licenses'),'flat')),
            text('视频下载、离线转写与本地媒体工具。独立开发，无需会员或登录。','muted',True),
            (self.versions,1),row(btn('使用帮助','book-open-text',self.host.help,'flat'),None,btn('导出诊断信息','file-down',self.export,'soft')),
            text('诊断文件仅包含系统和组件版本、模型大小、连接状态与任务统计，不含网址、文件名或账号信息。','small',True),
            margin=(3,19,9,12),gap=12,name='plain')
    def refresh_view(self,*_):
        show=self.tabs.currentIndex()==3
        self.restore_btn.setVisible(not show);self.save_btn.setVisible(not show)
        if show and not self.versions.rowCount():
            for i,(k,v) in enumerate(component_table().items()):
                self.versions.insertRow(i)
                self.versions.setItem(i,0,QTableWidgetItem(k));self.versions.setItem(i,1,QTableWidgetItem(v))
    def on_show(self):self.loc.setText(self.cfg.output);self.refresh_view()
    def read(self,c):
        self.ui_lang.select(c.language);self.quality.select(c.quality);self.alang.select(c.audio_language)
        self.slang.select(c.subtitle_language);self.par.setValue(c.jobs);self.maxlen.setValue(c.max_length)
        self.bylist.setChecked(c.by_list);self.bytitle.setChecked(c.by_title);self.prefix.setChecked(c.numbered)
        self.metadata.setChecked(c.vary_metadata);self.speed.setValue(c.speed_limit);self.notify.setChecked(c.notify)
        self.loc.setText(c.output);self.proxy.select(c.proxy);self.proxy_url.setText(c.proxy_url)
        self.proxy_url.setEnabled(self.proxy.value()=='custom')
    def values(self):
        c=self.cfg_copy()
        c.language=self.ui_lang.value();c.quality=self.quality.value();c.audio_language=self.alang.value()
        c.subtitle_language=self.slang.value();c.jobs=self.par.value();c.max_length=self.maxlen.value()
        c.by_list=self.bylist.isChecked();c.by_title=self.bytitle.isChecked();c.numbered=self.prefix.isChecked()
        c.vary_metadata=self.metadata.isChecked();c.speed_limit=self.speed.value();c.notify=self.notify.isChecked()
        c.proxy=self.proxy.value();c.proxy_url=self.proxy_url.text().strip()
        if c.proxy!='custom':c.proxy_url=''
        c.proxy_value()
        return c
    def restore(self):
        reset=Settings(output=self.cfg.output);self.read(reset);self.tip('已恢复默认值，点击保存后生效')
    def save(self):
        try:
            c=self.values();c.save()
        except Exception as e:self.tip(str(e));return
        lang=c.language!=self.cfg.language
        for f in fields(Settings):setattr(self.cfg,f.name,getattr(c,f.name))
        self.host.pages['links'].quality.select(c.quality)
        self.tip('设置已保存，下次启动将使用新语言' if lang else '设置已保存')
    def check_net(self):
        try:cfg=self.values();url=checked(self.target.text().strip())
        except Exception as e:self.tip(str(e));return
        self.testbtn.setEnabled(False);self.test_result.setText(tr('正在连接…'));repolish(self.test_result,'muted')
        def end(msg,ok):
            self.testbtn.setEnabled(True);self.test_result.setText(str(msg));repolish(self.test_result,'success' if ok else 'danger')
        self.add_job('网络测试','网络',lambda job:network_check(cfg,url,job),lambda s:end(s,True),lambda s:end(s,False),lane='inspect')
    def export(self):
        file=QFileDialog.getSaveFileName(self,tr('导出诊断信息'),str(Path(self.cfg.output)/'FlowFetch-Diagnostics.json'),'JSON (*.json)')[0]
        if file:
            try:save_json(file,diagnostics(self.cfg,self.jobs));self.tip('已保存诊断文件')
            except OSError as e:self.tip(str(e))

class PluginPage(Page):
    def __init__(self,host):
        super().__init__(host,'浏览器插件')
        self.path=ROOT/'extension'
        self.status=text('','mint');self.top.addWidget(self.status)
        self.chrome=btn('Google Chrome','globe-2',lambda:self.browser(True),'tab',check=True)
        self.edge=btn('Microsoft Edge','earth',lambda:self.browser(False),'tab',check=True)
        self.url=entry();self.url.setReadOnly(True);self.url.setClearButtonEnabled(False)
        self.btn_reg=btn('连接桌面端','plug',lambda:self.change(True),'primary')
        self.btn_remove=btn('断开连接','unplug',lambda:self.change(False),'flat')
        self.btn_refresh=ibtn('refresh-cw',self.on_show,'刷新连接状态')
        self.folder=entry(value=str(self.path));self.folder.setReadOnly(True);self.folder.setClearButtonEnabled(False)
        self.ready=text('','small',True)
        hero=card(row(image('puzzle',BLUE,30,54),(col(text('拾流 · 网页媒体助手','section'),
               text('在网页中识别视频、图片、音频、字幕与直播，选择后发送到桌面端。','muted',True),gap=6),1),btn('导出 ZIP','archive',self.archive,'soft')),margin=18,name='tint')
        steps=card(row(self.chrome,self.edge,None),
            self.step('1','复制地址，在对应浏览器中打开扩展管理页'),
            row((self.url,1),btn('复制地址','copy',lambda:self.copy(self.url.text()))),
            self.step('2','打开“开发者模式”，点击“加载已解压的扩展程序”并选择下方文件夹'),
            row((self.folder,1),ibtn('copy',lambda:self.copy(str(self.path)),'复制文件夹路径'),btn('打开文件夹','folder-open',lambda:open_file(self.path))),
            self.step('3','连接本机，刷新目标网页并打开插件'),
            row((self.ready,1),self.btn_refresh,self.btn_remove,self.btn_reg),
            divider(),row(image('shield-check',MINT,18),(text('插件使用当前标签页的资源地址，不提取账号密码或 Cookie。仅在你点击发送时把所选信息交给拾流。','small',True),1)),
            gap=13,margin=19)
        self.body.addWidget(scroller(pane(col(hero,steps,None,gap=14))))
        self.browser(True);self.on_show()
    def browser(self,chrome=True):
        self.chrome.setChecked(chrome);self.edge.setChecked(not chrome)
        self.url.setText('chrome://extensions/' if chrome else 'edge://extensions/')
    def step(self,n,s):
        count=text(n,'chip');count.setAlignment(CENTER)
        return row(count,(text(s,'strong',True),1),gap=10)
    def on_show(self):
        connected=connection_info()
        self.status.setText(tr('已注册本机连接') if connected else tr('尚未注册'))
        repolish(self.status,'mint' if connected else 'chip')
        self.btn_remove.setVisible(bool(connected));self.btn_reg.setText(tr('修复连接' if connected else '连接桌面端'))
        self.ready.setText((' / '.join(connected)+'  ·  '+tr('请在插件中确认连接')) if connected else tr('仅为当前 Windows 用户注册。不会自动安装插件。'))
    def change(self,mode):
        try:
            register(mode);self.on_show()
            self.tip('已注册 Chrome 和 Edge 连接' if mode else '已断开插件连接')
        except Exception as e:self.tip(str(e))
    def copy(self,s):
        QApplication.clipboard().setText(s);self.tip('已复制')
    def archive(self):
        path=QFileDialog.getSaveFileName(self,tr('导出 ZIP'),str(Path(self.cfg.output)/('FlowFetch-extension-'+VERSION+'.zip')),'ZIP (*.zip)')[0]
        if not path:return
        try:
            with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED) as z:
                for p in self.path.rglob('*'):
                    if p.is_file():z.write(p,p.relative_to(self.path))
            self.tip('扩展已保存，解压后按页面步骤加载')
        except Exception as e:self.tip(str(e))
