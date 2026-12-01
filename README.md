# ComfyUI Video Variant Exporter

Create four edited MP4s from one SDR MP4, with different crops, color grades, and audio levels. The node runs on CPU without model files.

## Install

Clone this repository into `ComfyUI/custom_nodes/` and restart ComfyUI. Use a ComfyUI version with native **Load Video** and **Save Video**. Requires Python 3.10+ and `ffmpeg` and `ffprobe` on `PATH`. FFmpeg needs `libx264` and AAC support. Variable-frame-rate input also requires `-fps_mode`.

## Use

Open the [example workflow](workflow.load-video.json) and select one MP4 in **Load Video**. **Video Variant Exporter** sends one variant to each of four **Save Video** nodes. Keep the save format set to **MP4** and the codec set to **Auto**.

## Output

Each **Save Video** node returns one playable MP4. Each file gets a unique `identifier` and carries `ai_generated=true` when the source confirms AI generation. The server-side `aigc-provenance.csv` records the original `AIGC` JSON. Match each saved MP4 to its record by SHA-256.
