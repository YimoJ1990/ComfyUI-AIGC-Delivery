import os
import shutil
from datetime import datetime
from pathlib import Path, PureWindowsPath
from uuid import uuid4

import folder_paths

from .delivery import export_files


EXTRA_INPUT_DIRS = "AIGC_DELIVERY_EXTRA_INPUT_DIRS"


def configured_input_roots() -> tuple[Path, ...]:
    directories = []
    for directory in os.environ.get(EXTRA_INPUT_DIRS, "").split(os.pathsep):
        if not directory.strip():
            continue
        path = Path(directory.strip())
        if not path.is_absolute() or not path.is_dir():
            raise ValueError(f"{EXTRA_INPUT_DIRS} 需要填写已存在的绝对目录路径。")
        directories.append(path.resolve(strict=True))
    return tuple(directories)


def resolve_source(path: Path, allowed_roots: tuple[Path, ...]) -> Path:
    resolved = path.resolve()
    if not any(resolved.is_relative_to(root) for root in allowed_roots):
        raise ValueError("源文件必须位于允许的 ComfyUI 目录中，且路径不能指向目录外部。")
    return resolved


def input_path(value: str, roots: dict[str, Path]) -> Path:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    if not value:
        raise ValueError("请填写已有的 MP4 路径、视频目录，或连接 Load Video / VHS 的输出。")
    path = Path(value)
    if path.is_absolute():
        return resolve_source(path, (*roots.values(), *configured_input_roots())).resolve(strict=True)
    if path.drive or path.root:
        raise ValueError("请输入完整的绝对路径，或相对 ComfyUI 目录的路径。")
    if ".." in path.parts:
        raise ValueError("相对路径不能包含 ..。")
    if path.parts and path.parts[0] in roots:
        root = roots[path.parts[0]]
        return resolve_source(root.joinpath(*path.parts[1:]), (root,)).resolve(strict=True)
    candidates = (resolve_source(root / path, (root,)) for root in roots.values())
    matches = {candidate for candidate in candidates if candidate.exists()}
    if len(matches) > 1:
        raise ValueError(f"多个 ComfyUI 目录中都存在 {value!r}，请填写完整路径。")
    if not matches:
        raise FileNotFoundError(f"在 ComfyUI 的 input、output、temp 中找不到 {value!r}。")
    return matches.pop()


def native_video_path(video) -> str:
    try:
        from comfy_api.latest import InputImpl
    except ImportError as error:
        raise ValueError("当前 ComfyUI 版本不支持 Load Video 输入，请填写已有 MP4 的路径。") from error

    # Other VIDEO implementations can encode a new file when get_stream_source() is called.
    if type(video) is not getattr(InputImpl, "VideoFromFile", None):
        raise ValueError("VIDEO 输入仅支持 Load Video 打开的本地 MP4 文件。")
    # ComfyUI has no public accessor for the crop or the unnormalized trim start.
    if (getattr(video, "_VideoFromFile__start_time", 0)
            or getattr(video, "_VideoFromFile__duration", 0)
            or getattr(video, "_VideoFromFile__crop", None) is not None
            or getattr(video, "get_active_trim_window", lambda: (0, 0))() != (0, 0)):
        raise ValueError("VIDEO 含有裁剪或截取操作，请先保存编辑后的 MP4，再选择该文件。")
    source = video.get_stream_source()
    if not isinstance(source, (str, os.PathLike)):
        raise ValueError("VIDEO 输入需要本地 MP4 文件，不能读取内存视频流。")
    return os.fspath(source)


def selected_files(source: Path, delivery_root: Path) -> list[tuple[Path, Path]]:
    if source.is_file():
        if source.suffix.lower() != ".mp4":
            raise ValueError(f"请选择已有的 MP4 文件：{source}")
        return [(source, Path(source.name))]
    if not source.is_dir():
        raise ValueError(f"请选择已有的 MP4 文件或目录：{source}")

    selected = []
    for directory, subdirectories, names in os.walk(source):
        folder = Path(directory)
        kept = []
        for name in subdirectories:
            item = folder / name
            path = resolve_source(item, (source,))
            if path == item and not path.is_relative_to(delivery_root):
                kept.append(name)
        subdirectories[:] = kept

        for name in names:
            item = folder / name
            if item.suffix.lower() != ".mp4" or item.is_relative_to(delivery_root):
                continue
            path = resolve_source(item, (source,))
            if path.is_file() and not path.is_relative_to(delivery_root):
                selected.append((path, item.relative_to(source)))
    if not selected:
        raise ValueError(f"没有找到可交付的 MP4：{source}")
    return sorted(selected, key=lambda pair: pair[1])


def output_root(output_name: str, comfy_output: Path) -> Path:
    name = output_name.strip() or "aigc_delivery"
    if name.endswith(".") or PureWindowsPath(name).is_reserved() or any(
        char in '/\\:*?"<>|' or ord(char) < 32 for char in name
    ):
        raise ValueError("输出名称只能是单个文件夹名称，例如 aigc_delivery。")
    target = (comfy_output / name).resolve()
    if not target.is_relative_to(comfy_output) or target == comfy_output:
        raise ValueError("输出目录必须位于 ComfyUI 的 output 下。")
    if target.exists() and not target.is_dir():
        raise ValueError(f"输出文件夹名称已被文件占用：{target}")
    return target


class AIGCDeliveryCopy:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "source_path": ("STRING", {"default": "", "tooltip": "已有 MP4 的路径，或包含 MP4 的目录。"}),
                "output_name": ("STRING", {"default": "aigc_delivery", "tooltip": "ComfyUI output 下的文件夹名称。"}),
            },
            "optional": {
                "vhs_filenames": ("VHS_FILENAMES", {"tooltip": "连接 VHS Video Combine 的 Filenames，使用最后保存的成品。"}),
                "video": ("VIDEO", {"tooltip": "连接 Load Video 打开的原始 MP4。"}),
            },
        }

    RETURN_TYPES = ("STRING", "STRING", "INT")
    RETURN_NAMES = ("output_directory", "provenance_csv", "file_count")
    FUNCTION = "export"
    CATEGORY = "video/delivery"
    OUTPUT_NODE = True
    DESCRIPTION = "无损复制 MP4 音画。交付副本保留 AI 生成属性，原始 AIGC 来源记录写入 CSV。"

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        return float("NaN")  # A submitted export gets its own directory even when inputs are unchanged.

    def export(self, source_path, output_name, vhs_filenames=None, video=None):
        roots = {
            "input": Path(folder_paths.get_input_directory()).resolve(),
            "output": Path(folder_paths.get_output_directory()).resolve(),
            "temp": Path(folder_paths.get_temp_directory()).resolve(),
        }
        if video is not None and vhs_filenames is not None:
            raise ValueError("请选择 Load Video 或 VHS 的一个输入连接。")
        if video is not None:
            source_path = native_video_path(video)
        elif vhs_filenames is not None:
            _, paths = vhs_filenames
            if not paths:
                return {"ui": {"text": ["VHS 暂无成品文件，完成保存后继续。"]}, "result": ("", "", 0)}
            source_path = str(paths[-1])

        source = input_path(source_path, roots)
        if video is not None and not source.is_file():
            raise ValueError("VIDEO 输入需要已有的本地 MP4 文件。")
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            raise RuntimeError("请将 ffmpeg 和 ffprobe 所在目录加入 ComfyUI 启动进程的 PATH。无需安装模型。")
        delivery_root = output_root(output_name, roots["output"])
        files = selected_files(source, delivery_root)
        run_id = f"{datetime.now():%Y%m%d-%H%M%S}-{uuid4().hex[:8]}"
        destination = delivery_root / run_id
        report = export_files(files, destination)
        previews = []
        for _, relative in files:
            file = (destination / relative).relative_to(roots["output"])
            previews.append({"filename": file.name, "subfolder": file.parent.as_posix(), "type": "output"})
        return {
            "ui": {
                "text": [f"已导出并核验 {len(files)} 个 MP4，来源记录：{report}"],
                "images": previews,
                "animated": [True] * len(previews),
            },
            "result": (str(destination), str(report), len(files)),
        }
