import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from comfy_api.latest import InputImpl


class EncodedVariant(InputImpl.VideoFromFile):
    """Pass a verified MP4 to Save Video without remuxing or rewriting its tags."""

    def __init__(self, source: Path):
        super().__init__(str(source))
        self.source = source

    def save_to(self, path, format="auto", codec="auto", metadata=None, **encoding):
        destination = Path(path)
        if (
            destination.suffix.lower() != ".mp4"
            or getattr(format, "value", format) not in ("auto", "mp4")
            or getattr(codec, "value", codec) not in ("auto", "h264")
            or any(value is not None for value in encoding.values())
        ):
            raise ValueError("Set Save Video to MP4 and Auto to preserve the verified video and its metadata.")

        # Save Video supplies the output path. Copy the final container as-is so
        # workflow and prompt metadata supplied by the saver do not change it.
        with TemporaryDirectory(prefix=".variant-save-", dir=destination.parent) as staging:
            staged_file = Path(staging) / destination.name
            shutil.copyfile(self.source, staged_file)
            staged_file.replace(destination)
