# 开发与测试

欢迎提交可复现的错误和小范围改进。请注明 Windows 版本、应用版本、操作步骤和期望结果。涉及媒体时，优先提供自制的小样或匿名化的格式信息。请勿把登录信息、签名链接、账号标识、私人录音或含个人路径的日志放进公开 Issue。

## 从干净目录开始

使用 Windows x64、CPython 3.11 x64 和 PowerShell。在项目根目录执行以下命令，首次联网准备依赖并构建免安装版。

~~~powershell
.\scripts\build.ps1 -Online -SkipInstaller
~~~

脚本只在项目内创建开发环境和构建缓存。`.work`、`vendor/bin` 和 `models` 存放下载或生成的文件。请勿在这些目录保存个人素材。依赖来源和校验信息见 [inputs.lock.json](scripts/inputs.lock.json) 与 [sources.lock.json](scripts/sources.lock.json)。不要为了跳过校验而修改哈希。

## 复用本地依赖

已有完整构建环境时，可用下列命令在本地生成离线构建包，供自己在另一份干净源码中使用。

~~~powershell
& .\.work\env\Scripts\python.exe .\scripts\bootstrap.py --create ..\FlowFetch-build-inputs.zip
.\scripts\build.ps1 -Dependencies ..\FlowFetch-build-inputs.zip -SkipInstaller
~~~

依赖包包含第三方程序和模型。请勿将其提交到 Git。重复运行构建脚本会重建 `.work\dist` 中的输出。

## 运行程序和测试

完成环境准备后，可直接从源码启动。以下命令在源码根目录执行。

~~~powershell
$python = '.\.work\env\Scripts\python.exe'
& $python .\main.py
& $python -m pytest tests -q --tb=short
& $python -m pip check
~~~

本地回归使用临时文件、可控的 127.0.0.1 模拟网站和程序生成的素材。测试包括 30 条混合链接、失败重试、HTTP 断线、双音轨 HLS 与 DASH、直播停止、10,000 条列表与待执行队列、图片原始输入、音视频转码、字幕和 Qt 窗口生命周期。测试不会请求外部媒体网站。

### 已打包程序自检

~~~powershell
$env:FLOWFETCH_HOME = Join-Path $PWD ('.work\qa-' + [guid]::NewGuid().ToString('N'))
$check = Start-Process -FilePath '.\.work\dist\FlowFetch\FlowFetch.exe' -ArgumentList '--self-test' -WindowStyle Hidden -PassThru -Wait
Get-Content -LiteralPath (Join-Path $env:FLOWFETCH_HOME 'self-test.json') -Encoding UTF8
Remove-Item Env:FLOWFETCH_HOME
~~~

设置 `FLOWFETCH_HOME` 仅重定向本次进程的资料目录。请使用新的测试目录。默认自检包括导航、组件加载、下载、转换、编辑、合并和网络设置。要增加两种转写测试，可先通过 `scripts\test_speech.ps1` 生成双人测试 WAV，再把 `FLOWFETCH_SPEECH_FIXTURE` 设置为其绝对路径。生成脚本需要 Windows 本地安装的 Microsoft Huihui Desktop 和 Microsoft Zira Desktop。`scripts\evaluate_speech.py 测试目录` 对原始字幕评分。`scripts\examples.py` 重建随附示例，正常构建不依赖本地语音包。

### 安装与扩展验收

~~~powershell
& $python .\scripts\test_setup.py
~~~

安装验收用 `/FLOWFETCH_TEST` 参数，使用临时的中文目录、独立注册项并跳过桌面快捷方式。检查拒绝覆盖无关目录、实际安装、启动、再次启动、完成记录和卸载后文件保留。脚本也接受待测安装包的绝对路径作为参数。

扩展的端到端自动化测试另需 Python Playwright、pytest、Pillow、Google Chrome for Testing 和本机 Edge。仅用于开发验证，应用运行时不需要这些工具。Chrome 可放在 `.work\downloads\chrome-win64\chrome.exe`，Edge 使用标准安装位置。请在尚未注册同名拾流连接的测试账号中运行，脚本遇到已有连接会退出，不会替换现有连接。使用一次性用户目录并在 finally 中清除本次创建的通信注册。`FLOWFETCH_BIN` 可指向已有成品目录。可选 `REQUIRE_STREAM_PREVIEW=1` 要求测试浏览器的 HLS 和 DASH 预览真正开始解码。

~~~powershell
py.exe -3.11 .\scripts\test_native.py
py.exe -3.11 .\scripts\test_native.py --edge
~~~

### 网络抽查和校验

- `scripts\check_sites.py` 抽查 29 个公开网址，仅解析元数据。网络和站点行为会改变。
- `scripts\check_public.py` 对 MDN CC0 示例执行直链下载和解码。
- `scripts\check_pages.py` 核对两张公开图片和 Wikimedia 的无声视频。
- `scripts\check_video_only.py` 和 `scripts\check_collection.py` 使用开放电影的独立画面轨。两者均限定不含音频的格式。请只在来源许可和网络条件允许时运行，联网样本不随源文件归档。
- `scripts\archives.py archives --out 输出目录` 以白名单打包源码和扩展，输出目录不能有同名 ZIP。`scripts\bootstrap.py --create 路径.zip` 从已核验的本地依赖重建离线包。
- `scripts\archives.py check --out 发布目录` 复查发布清单和整个程序目录。可使用 PowerShell 的 `Get-FileHash -Algorithm SHA256` 单独核对发布文件。校验只能验证与给定清单的一致性，不代表数字签名。

## 源码导览

| 路径 | 职责 |
| --- | --- |
| main.py、native_host.py | Qt 单实例、转写工作进程、原生消息入口 |
| flowfetch/core.py、tasks.py | 配置、文件名处理、原子输出与并发队列 |
| flowfetch/discovery.py、public_pages.py、resolve.py | 公开页面、HLS、DASH 和各媒体解析器 |
| flowfetch/downloads.py | 画质、音轨、字幕、直链、直播与保存校验 |
| flowfetch/media.py、editor.py | 音视频和图片转换、时间轴编辑、多轨合并 |
| flowfetch/speech.py、transcript.py | 本地语音推理、说话人标签、校对和导出 |
| flowfetch/window.py、home.py、results.py、local_pages.py、task_page.py、preferences.py、widgets.py | 桌面界面 |
| flowfetch/bridge.py、extension | 当前用户的 Native Messaging 与 Manifest V3 扩展 |
| assets、docs、vendor/licenses | 自制标识、界面资源、示例、报告和声明 |
| installer、FlowFetch.spec、scripts | Windows 资源、依赖准备、构建与测试 |

## 提交前检查

- 将代码和覆盖该行为的测试放在一起。站点解析测试优先使用本机 HTTP 服务，避免依赖特定账号、时区或网络条件。
- 在 `tests` 下运行回归。修改字幕、音视频或图片输出后，验证文件内容与时间轴。
- 更新对用户可见的文字时，同步维护 `assets/en.json` 和相关帮助页。
- 仅提交你有权提供的文件。新增依赖时请列明版本、来源和许可。
