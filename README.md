# ComfyUI AIGC Delivery Copy

为已有 MP4 生成交付副本，并把原始 AIGC 来源记录和文件校验值保存在 CSV。音视频轨按原编码复制，程序会核对数据包和时间戳。

## 安装

把 `ComfyUI-AIGC-Delivery` 整个文件夹放入 `ComfyUI/custom_nodes/`，重启 ComfyUI。节点名称为 **AIGC Delivery Copy / 交付副本**，分类为 `video/delivery`。可打开文件路径示例 `workflow.example.json` 或上传视频示例 `workflow.load-video.json`。

节点使用 ComfyUI 启动进程的 PATH 中的 FFmpeg 和 ffprobe。节点本身使用 CPU，不需要模型、显卡或额外的 Python 包。上游生成视频的工作流仍使用各自需要的模型。

## 处理已有 MP4

- 在 **Load Video** 上传现成的 MP4，将 `VIDEO` 输出连到节点的 `video` 输入。此模式使用原文件。
- `source_path` 也可以填写 `input/clip.mp4`、`output/video/clip.mp4` 或受支持目录中的绝对路径。填写目录会递归处理 MP4。
- 使用 ComfyUI 自带 Save Video 时，先保存为 MP4，再把保存路径填入 `source_path`。

默认输入范围为 ComfyUI 的 `input`、`output` 和 `temp`。自有服务器的管理员可按需通过 `AIGC_DELIVERY_EXTRA_INPUT_DIRS` 设置额外输入目录。多个目录在 Windows 用 `;` 分隔，在 Linux 用 `:` 分隔。

## 接入 Video Helper Suite

把 **VHS Video Combine** 的 **Filenames** 输出接到 `vhs_filenames`，并选择 MP4。节点使用 VHS 最后输出的成品。VHS 输出带音轨的最终文件时，节点选用带音轨的版本。使用已有 MP4 路径时无需安装 VHS。

## 查看结果

每次导出生成一个独立目录，默认位于 `ComfyUI/output/aigc_delivery/`。节点返回输出目录、来源 CSV 路径和文件数量。

交付副本沿用原编码音画和时间戳，保留文件 UUID。副本移除继承的 AIGC JSON，原始 JSON 按文件保存在 `aigc-provenance.csv`，其中也有源文件和交付副本的 SHA-256。源标记确认是 AI 生成时，MP4 保留 AI 生成属性声明。发布时使用平台提供的 AI 内容声明。

## RunningHub 部署信息

- 节点类 ID 为 `AIGCDeliveryCopy`。Python 3.10 及以上，无额外 Python 包、模型或 GPU 依赖。
- 运行环境需要在 `PATH` 上提供 `ffmpeg` 和 `ffprobe`。Video Helper Suite（VHS）接线为可选功能。
- 测试时上传一个 MP4，接 **Load Video → AIGC Delivery Copy**，或使用示例工作流填写云端文件路径。节点会在实例的输出目录写入 MP4 和 `aigc-provenance.csv`。通过 RunningHub 下载这些产物的方式需在云端审核测试中确认。

## English

**AIGC Delivery Copy** creates verified MP4 delivery copies. It preserves the encoded video and audio packets and their timestamps. The copy keeps the file UUID and a truthful AI-generated indication where present in the source. `aigc-provenance.csv` records each file's exact source AIGC JSON and source and output SHA-256 values.

Install the repository under `ComfyUI/custom_nodes/` and restart ComfyUI. Run with Python 3.10 or newer and `ffmpeg` and `ffprobe` on `PATH`. This node requires no model weights, GPU or additional Python packages. An optional `VHS_FILENAMES` input supports Video Helper Suite.

Connect an MP4 loaded with **Load Video**, connect the VHS **Filenames** output, or enter an existing path such as `input/clip.mp4`. Each run creates a separate directory inside the ComfyUI output folder. In managed deployments, place the MP4 in an approved input folder or pass the file from an upstream node.
