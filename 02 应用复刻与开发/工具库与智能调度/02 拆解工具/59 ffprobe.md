# ffprobe

[返回总表](../../拆解与复刻工具总览.md) · [官方文档或仓库](https://ffmpeg.org/ffprobe.html)

解析媒体封装及流头，列出编码和几何信息。

## 适用范围

- 用途　查自有录像的可解码帧数、编码与时长。
- 边界　容器声明的 nb_frames 可能缺失，帧数本身不验证画面内容。

## 安装与入口

安装包含 ffprobe 的 FFmpeg 工具包，运行 ffprobe -version。

- 入口类型　命令，参考文件 `ffprobe`
- 登记后在工具库目录运行 `python3 tools.py check 59`，再用 `python3 tools.py path 59` 取得本机位置。
- 使用已核对的本机命令，例中的命令名可换成 path 返回的绝对路径。

## 调用与核验

ffprobe -v error -select_streams v:0 -show_entries stream=codec_name,width,height -of json sample.mp4

- 预期结果　JSON 包含已知视频流的编码、宽度、高度。
- 交叉检查　FFmpeg 抽帧核对画面。
- 失败处理　字段缺失时查看 -show_streams 与解码错误，无法解码的输入另记失败。

## 开发和验收

先筛出短帧、缺轨或时长异常，再将相关片段交画面对照。

**历史范围 · 有盲测产物**　已核 ffprobe 与 ffmpeg 实际版本路径。未验证所有容器。

[配置与权限](../05%20自动安装与配置.md) · [状态定义](../01%20工具总览与验证状态.md)
