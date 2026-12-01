import os
import shutil
from datetime import datetime
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory
from uuid import uuid4

import folder_paths

from .delivery import REPORT_NAME
from .variants import export_variants


EXTRA_INPUT_DIRS = "AIGC_DELIVERY_EXTRA_INPUT_DIRS"


def configured_input_roots() -> tuple[Path, ...]:
    directories = []
    for directory in os.environ.get(EXTRA_INPUT_DIRS, "").split(os.pathsep):
        if not directory.strip():
            continue
        path = Path(directory.strip())
        if not path.is_absolute() or not path.is_dir():
            raise ValueError(f"{EXTRA_INPUT_DIRS} must contain absolute paths to existing directories.")
        directories.append(path.resolve(strict=True))
    return tuple(directories)


def resolve_source(path: Path, allowed_roots: tuple[Path, ...]) -> Path:
    resolved = path.resolve()
    if not any(resolved.is_relative_to(root) for root in allowed_roots):
        raise ValueError("The source path must resolve inside an allowed directory.")
    return resolved


def input_path(value: str, roots: dict[str, Path]) -> Path:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    if not value:
        raise ValueError("Enter an existing MP4 path or connect a Load Video or VHS output.")
    path = Path(value)
    if path.is_absolute():
        return resolve_source(path, (*roots.values(), *configured_input_roots())).resolve(strict=True)
    if path.drive or path.root:
        raise ValueError("Enter a full absolute path or a path relative to a ComfyUI directory.")
    if ".." in path.parts:
        raise ValueError("Relative paths cannot contain '..'.")
    if path.parts and path.parts[0] in roots:
        root = roots[path.parts[0]]
        return resolve_source(root.joinpath(*path.parts[1:]), (root,)).resolve(strict=True)
    candidates = (resolve_source(root / path, (root,)) for root in roots.values())
    matches = {candidate for candidate in candidates if candidate.exists()}
    if len(matches) > 1:
        raise ValueError(f"Found {value!r} in multiple ComfyUI directories. Enter the full path.")
    if not matches:
        raise FileNotFoundError(f"Could not find {value!r} in the ComfyUI input, output, or temp directories.")
    return matches.pop()


def native_video_path(video) -> str:
    try:
        from comfy_api.latest import InputImpl
    except ImportError as error:
        raise ValueError("Use a ComfyUI version with Load Video support or enter an existing MP4 path.") from error

    # Other VIDEO implementations can encode a new file when get_stream_source() is called.
    if type(video) is not getattr(InputImpl, "VideoFromFile", None):
        raise ValueError("The VIDEO input accepts local MP4 files opened with Load Video.")
    # ComfyUI has no public accessor for the crop or the unnormalized trim start.
    if (getattr(video, "_VideoFromFile__start_time", 0)
            or getattr(video, "_VideoFromFile__duration", 0)
            or getattr(video, "_VideoFromFile__crop", None) is not None
            or getattr(video, "get_active_trim_window", lambda: (0, 0))() != (0, 0)):
        raise ValueError("This VIDEO has a trim or crop applied. Save the edited MP4 first, then select that file.")
    source = video.get_stream_source()
    if not isinstance(source, (str, os.PathLike)):
        raise ValueError("The VIDEO input requires an MP4 file saved on disk.")
    return os.fspath(source)


def output_root(output_name: str, comfy_output: Path) -> Path:
    name = output_name.strip() or "aigc_delivery"
    if name.endswith(".") or PureWindowsPath(name).is_reserved() or any(
        char in '/\\:*?"<>|' or ord(char) < 32 for char in name
    ):
        raise ValueError("Enter a single folder name, such as 'aigc_delivery'.")
    target = (comfy_output / name).resolve()
    if not target.is_relative_to(comfy_output) or target == comfy_output:
        raise ValueError("The destination must be inside the ComfyUI output directory.")
    if target.exists() and not target.is_dir():
        raise ValueError(f"A file already exists at the destination folder path {target}.")
    return target


def comfy_directories() -> dict[str, Path]:
    return {
        "input": Path(folder_paths.get_input_directory()).resolve(),
        "output": Path(folder_paths.get_output_directory()).resolve(),
        "temp": Path(folder_paths.get_temp_directory()).resolve(),
    }


def validate_export_source(source: Path):
    if not source.is_file() or source.suffix.lower() != ".mp4":
        raise ValueError(f"Select one existing MP4 file in place of {source}.")
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise RuntimeError("Add the directory containing ffmpeg and ffprobe to the ComfyUI process PATH.")


def export_run_id() -> str:
    return f"{datetime.now():%Y%m%d-%H%M%S}-{uuid4().hex[:8]}"


class VideoVariantExporter:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "video": ("VIDEO", {"tooltip": "Connect a Load Video output for one MP4."}),
            },
        }

    RETURN_TYPES = ("VIDEO", "VIDEO", "VIDEO", "VIDEO", "PROVENANCE_CSV")
    RETURN_NAMES = ("variant_1", "variant_2", "variant_3", "variant_4", "provenance_csv")
    FUNCTION = "export_videos"
    CATEGORY = "video/delivery"
    DESCRIPTION = (
        "Create four MP4 variants and one matching provenance CSV. "
        "Connect the video outputs to Save Video and the CSV output to Save Provenance Report."
    )

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        return float("NaN")  # Each queued export creates its own verified files and provenance record.

    def export_videos(self, video):
        from .video_payload import EncodedVariant

        roots = comfy_directories()
        source = input_path(native_video_path(video), roots)
        validate_export_source(source)
        run_id = export_run_id()
        stage = output_root("video_variant_exporter", roots["temp"]) / run_id
        report_dir = output_root("aigc_delivery", roots["output"]) / run_id
        variants, report = export_variants(source, stage)
        report_dir.mkdir(parents=True, exist_ok=False)
        saved_report = report_dir / report.name
        shutil.copyfile(report, saved_report)
        return (*(EncodedVariant(variant) for variant in variants), saved_report)


class SaveProvenanceCSV:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "csv": ("PROVENANCE_CSV", {"tooltip": "Connect the provenance_csv output of Video Variant Exporter."}),
            },
            "optional": {
                "file_format": (
                    ["csv", "txt"],
                    {"default": "csv", "tooltip": "Use TXT to deliver the same CSV contents as a plain-text file."},
                ),
            },
        }

    RETURN_TYPES = ()
    FUNCTION = "publish"
    CATEGORY = "video/delivery"
    OUTPUT_NODE = True
    DESCRIPTION = "Return the run's provenance report as a downloadable CSV or TXT file."

    def publish(self, csv, file_format="csv"):
        if file_format not in ("csv", "txt"):
            raise ValueError("Select CSV or TXT for the provenance report.")
        output = Path(folder_paths.get_output_directory()).resolve()
        report_root = output_root("aigc_delivery", output)
        report = resolve_source(csv, (report_root,)).resolve(strict=True)
        if report.name != REPORT_NAME or report.parent.parent != report_root or not report.is_file():
            raise ValueError("Connect a provenance CSV produced by Video Variant Exporter.")

        contents = report.read_bytes()
        attachment = report
        if file_format == "txt":
            attachment = report.with_suffix(".txt")
            with TemporaryDirectory(prefix=".provenance-", dir=report.parent) as temporary:
                staged_file = Path(temporary) / attachment.name
                staged_file.write_bytes(contents)
                staged_file.replace(attachment)

        # Use the same file and text result fields as the native Save Text node.
        return {
            "ui": {
                "files": [
                    {
                        "filename": attachment.name,
                        "subfolder": attachment.parent.relative_to(output).as_posix(),
                        "type": "output",
                    },
                ],
                "text": [contents.decode("utf-8-sig")],
            },
        }


class AIGCDeliveryCopy:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "source_path": ("STRING", {"default": "", "tooltip": "Path to one existing MP4 file."}),
                "output_name": ("STRING", {"default": "aigc_delivery", "tooltip": "Folder name inside the ComfyUI output directory."}),
            },
            "optional": {
                "vhs_filenames": ("VHS_FILENAMES", {"tooltip": "Connect the Filenames output of VHS Video Combine to use the last saved MP4."}),
                "video": ("VIDEO", {"tooltip": "Connect a Load Video output for the original MP4."}),
            },
        }

    RETURN_TYPES = ("STRING",) * 6
    RETURN_NAMES = ("output_directory", "provenance_csv", "variant_1", "variant_2", "variant_3", "variant_4")
    FUNCTION = "export"
    CATEGORY = "video/delivery"
    OUTPUT_NODE = True
    DESCRIPTION = (
        "Create four edited variants from one MP4. The CSV records the source AIGC provenance."
    )

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        return float("NaN")  # A submitted export gets its own directory even when inputs are unchanged.

    def export(self, source_path, output_name, vhs_filenames=None, video=None):
        roots = comfy_directories()
        if video is not None and vhs_filenames is not None:
            raise ValueError("Connect only one input from Load Video or VHS.")
        if video is not None:
            source_path = native_video_path(video)
        elif vhs_filenames is not None:
            _, paths = vhs_filenames
            if not paths:
                return {
                    "ui": {"text": ["VHS is waiting for a saved MP4. Run this node after saving."]},
                    "result": ("",) * len(self.RETURN_TYPES),
                }
            source_path = str(paths[-1])

        source = input_path(source_path, roots)
        validate_export_source(source)
        delivery_root = output_root(output_name, roots["output"])
        run_id = export_run_id()
        destination = delivery_root / run_id
        variants, report = export_variants(source, destination)
        previews = []
        for variant in variants:
            file = variant.relative_to(roots["output"])
            previews.append({"filename": file.name, "subfolder": file.parent.as_posix(), "type": "output"})
        return {
            "ui": {
                "text": [f"Exported {len(variants)} MP4 variants. The provenance CSV is at {report}."],
                "images": previews,
                "animated": [True] * len(previews),
            },
            "result": (str(destination), str(report), *(str(variant) for variant in variants)),
        }
