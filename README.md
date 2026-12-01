# ComfyUI Video Variant Exporter

Create four edited MP4s from one SDR MP4, with different crops, color grades, and audio levels. The node runs on CPU without model files.

## Install

Clone this repository into `ComfyUI/custom_nodes/` and restart ComfyUI. Requires Python 3.10+ and `ffmpeg` and `ffprobe` on `PATH`. FFmpeg needs `libx264` and AAC support. Variable-frame-rate input also requires `-fps_mode`.

## Use

Search for **Video Variant Exporter** under `video/delivery`. Open the [Load Video example](workflow.load-video.json) or the [file path example](workflow.example.json). The node also accepts `Filenames` from **VHS Video Combine**.

## Output

Each run saves four MP4s and `aigc-provenance.csv` under `ComfyUI/output/aigc_delivery/`. Each MP4 gets a unique `identifier`. The CSV stores the original `AIGC` JSON and file hashes. When the source confirms AI generation, the MP4 carries `ai_generated=true`.
