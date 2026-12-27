# 第三方资源与许可

[MIT 许可](LICENSE) 适用于拾流项目的原创代码和文档。仓库内保留的第三方资源与构建时另行取得的组件由各自作者授权。完整程序包含多个组件，重新分发前请核对各项许可和声明。

## 仓库附带的文件

| 资源 | 位置 | 授权和声明 |
| --- | --- | --- |
| Lucide 界面图标 | [assets/icons](assets/icons) | [ISC 与继承的版权声明](vendor/licenses/Lucide.txt) |
| Simple Icons 网站标识 | [assets/brands](assets/brands) | [CC0](vendor/licenses/SimpleIcons.txt) 与 [品牌声明](vendor/licenses/SimpleIcons-disclaimer.txt) |
| hls.js light | [extension/players](extension/players) | [Apache 2.0](extension/players/hls-license.txt) |
| dash.js MediaPlayer | [extension/players](extension/players) | [BSD 许可](extension/players/dash-license.md) 和 [附加通知](extension/players/dash-notices.txt) |

网站名称和标识仅用于识别对应来源，各商标归其所有者。扩展清单中的 `key` 是用于保持开发版扩展 ID 稳定的公开密钥，不包含签名私钥。

[双人示例](docs/示例素材) 使用项目自写的中英文对话和程序绘制的画面。语音来自 Windows 的 Microsoft Huihui Desktop 和 Microsoft Zira Desktop 系统语音。仓库不提供这些语音引擎或系统字体。

## 构建时获取的组件

Python 版本清单见 [requirements.lock](requirements.lock)，构建文件校验值见 [inputs.lock.json](scripts/inputs.lock.json)。播放器版本和上游下载信息见 [players.lock.json](scripts/players.lock.json)。具体来源、用途与模型版本见 [组件说明](docs/开源组件与许可.html)。

- PySide6、Shiboken6 和 Qt 的许可见 [LGPL 3.0](vendor/licenses/Qt-LGPL-3.0.txt) 与 [GPL 3.0](vendor/licenses/Qt-GPL-3.0.txt)。
- 媒体解析使用 [yt-dlp](https://github.com/yt-dlp/yt-dlp)、[gallery-dl](https://github.com/mikf/gallery-dl) 和 [Streamlink](https://github.com/streamlink/streamlink)。请特别留意 gallery-dl 的 GPL-2.0-only 条款。
- 桌面端另行调用 [FFmpeg 和 FFprobe](vendor/licenses/FFmpeg-build.txt) 以及 [Node.js](vendor/licenses/Node.txt)。安装程序使用 [NSIS](vendor/licenses/NSIS.txt)。
- 语音识别依赖 [sherpa-onnx](vendor/licenses/sherpa-onnx.txt)、[ONNX Runtime](vendor/licenses/ONNXRuntime.txt) 及[附加通知](vendor/licenses/ONNXRuntime-NOTICES.txt)。[SenseVoice 权重许可](vendor/licenses/FunASR-MODEL_LICENSE.txt) 和 [Whisper](vendor/licenses/Whisper.txt) 各自独立。
- 语音活动检测和说话人区分使用 [Silero](vendor/licenses/Silero.txt)、[pyannote](vendor/licenses/segment-LICENSE.txt) 和 [3D-Speaker](vendor/licenses/3D-Speaker.txt)。

构建脚本会将随 Python 包提供的许可与版本信息整理到程序目录的 `vendor/licenses/python-packages` 中。源码仓库不随附完整的打包环境。
