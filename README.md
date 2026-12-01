# ComfyUI Video Variant Exporter

Create four edited MP4s from one SDR MP4, with different crops, color grades, and audio levels. The node runs on CPU without model files.

## Install

Clone this repository into `ComfyUI/custom_nodes/` and restart ComfyUI. Use a ComfyUI version with native **Load Video** and **Save Video**. Requires Python 3.10+ and `ffmpeg` and `ffprobe` on `PATH`. FFmpeg needs `libx264` and AAC support. Variable-frame-rate input also requires `-fps_mode`.

## Use

Open the [example workflow](workflow.load-video.json) and select one MP4 in **Load Video**. **Video Variant Exporter** sends one variant to each of four **Save Video** nodes and the matching report to **Save Provenance Report**. Keep the video save format set to **MP4** and the codec set to **Auto**.

## Output

Each run returns four playable MP4s and one provenance report. The default report is `aigc-provenance.csv`. Select `txt` in **Save Provenance Report** for the same contents in `aigc-provenance.txt`, which can be renamed to `.csv`.

Each MP4 gets a unique `identifier` and carries `ai_generated=true` when the source confirms AI generation. The report records the original `AIGC` JSON. Match each saved MP4 to its record by SHA-256.
