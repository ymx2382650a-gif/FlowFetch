<p align="center">
  <img src="assets/flow.png" alt="拾流应用图标" width="76">
</p>

<h1 align="center">拾流 · FlowFetch</h1>

<p align="center">在 Windows 上整理媒体、离线转写对话、校对字幕和批量剪辑。</p>
<p align="center">Windows x64 · Python 3.11 · PySide6 · <a href="LICENSE">MIT</a></p>

FlowFetch 是一款中文和英文双语桌面工具。将音视频拖入「文案提取」，就能在本机得到带时间戳的文字，按说话人校对，再导出字幕或纯文本。也可以从获准使用的网页提取媒体，继续转换、剪辑或合并。

**FlowFetch** is a Windows desktop app for local transcription, subtitle editing, batch conversion and media management. Speech recognition runs on your computer. The source distribution includes the desktop app, a Chromium extension, tests and build scripts.

![拾流的文案提取界面，左侧选择功能，右侧可按说话人和时间戳校对](docs/images/doc.png)

## 可以做什么

| 任务 | 支持的操作 |
| --- | --- |
| 链接与列表 | 一次解析多条链接，选择画质、音轨及字幕，按列表编号保存 |
| 文案提取 | SenseVoice、Whisper、说话人区分、简繁转换、查找替换 |
| 字幕与文字 | 导入原字幕，编辑时间戳，导出 TXT、SRT、VTT、ASS、LRC 或 JSON |
| 格式转换 | 批量处理视频、音频、图片和字幕，查看任务进度与错误 |
| 剪辑与合并 | 裁切、调速、静音检测、片头片尾、水印、多音轨和字幕合并 |
| 浏览器扩展 | 在 Chrome 或 Edge 中预览网页资源，把选中的条目发送到桌面端 |

<details>
<summary>查看链接下载、剪辑和任务中心</summary>

![链接下载](docs/images/links.png)
![批量剪辑](docs/images/edit.png)
![任务中心](docs/images/active.png)

</details>

## 在 Windows 上运行

仓库提供源码。需要 Windows 10 或 11 x64、CPython 3.11 x64 和 PowerShell，建议预留至少 6 GB 磁盘空间。克隆仓库或下载源码 ZIP 并解压。在包含 `FlowFetch.spec` 的目录执行以下命令。

~~~powershell
.\scripts\build.ps1 -Online -SkipInstaller
& .\.work\dist\FlowFetch\FlowFetch.exe
~~~

首次构建会下载并核对依赖、FFmpeg、Node.js 和语音模型，然后运行测试并生成免安装版。上游文件的可用性会影响构建。请保留完整的 `.work\dist\FlowFetch` 目录。需要生成安装包时省略 `-SkipInstaller`。离线构建与开发调试见 [开发指南](CONTRIBUTING.md)。

### 先试一段双人对话

1. 将 [自制双人样片](docs/示例素材/双人对话.mp4) 拖入「文案提取」。
2. 选择 SenseVoice 和自动检测，勾选「区分说话人」，点击「开始转写」。
3. 对照 [参考字幕](docs/示例素材/对照字幕.srt) 校对文字，选择所需格式并导出。人名、同音词和多人重叠讲话需要人工复核。

### 可选的浏览器扩展

在「浏览器插件」页注册本机连接，在 Chrome 或 Edge 的扩展管理页启用开发者模式，再加载程序目录中的 `extension` 文件夹。使用本地转写、剪辑或转换时无需安装扩展。

## 版本与限制

[1.0.1](CHANGELOG.md) 修复了部分单文件 MP4 未声明音频编码时的链接转写失败。来源只开放试看且解析器明确提示时，转写页和输出名称会标记为试看。需要完整文案时，可选择有权使用的完整本地文件。

仅处理有权访问和保存的内容。站点访问权限、地区和接口变化都会影响解析。项目不提供受保护媒体的解密能力。网站样本的结果记录在 [网站实测](docs/网站实测.html)。

## 隐私与许可

本地语音处理无需上传素材。在线解析会请求相应网站与媒体服务器。可选扩展会在浏览器会话中记录媒体候选项，用户选择发送时才交给桌面程序。设置与最近完成的任务记录默认保存在 `%LOCALAPPDATA%\FlowFetch`。反馈问题前请移除私人路径、签名链接和账号信息。

原创代码和文档采用 [MIT 许可](LICENSE)。第三方播放器、图标、模型和运行组件沿用各自许可，详见 [第三方声明](THIRD_PARTY.md)。本仓库不包含模型权重、安装程序或用户数据。

[使用手册](docs/使用手册.html) · [功能验证](docs/功能对照与验证.html) · [开发与测试](CONTRIBUTING.md) · [版本记录](CHANGELOG.md)

HTML 帮助页可下载后在本地打开，也可以在桌面程序中按 F1 查看。
