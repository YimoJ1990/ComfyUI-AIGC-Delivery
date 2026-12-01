# ComfyUI AIGC Delivery Copy

**AIGC Delivery Copy** takes one existing MP4 and exports four edited MP4 variants in a single run. Review the four previews in ComfyUI and use the output paths to find each variant.

## Installation

Place the `ComfyUI-AIGC-Delivery` folder in `ComfyUI/custom_nodes/` and restart ComfyUI. Find **AIGC Delivery Copy** under `video/delivery`.

Use Python 3.10 or later and make sure `ffmpeg` and `ffprobe` are on the `PATH` of the process that starts ComfyUI. The FFmpeg build needs the `libx264` video and AAC audio encoders. The node runs on the CPU and requires no models or additional Python packages. Upstream video generation workflows still have their own requirements.

Open the [file path example](workflow.example.json) or the [Load Video example](workflow.load-video.json) in ComfyUI.

## Use an existing MP4

Use an SDR MP4. Variable-frame-rate sources require an FFmpeg build that supports `-fps_mode`.

- To upload a file, select one MP4 in ComfyUI's **Load Video** node and connect its `VIDEO` output to the `video` input of **AIGC Delivery Copy**.
- To enter a file path, set `source_path` to the MP4, such as `input/clip.mp4`, `output/video/clip.mp4`, or an absolute file path in an allowed directory.
- To use a video from ComfyUI's built-in **Save Video** node, save it as an MP4 first, then enter the saved path in `source_path`. Save trimmed or cropped videos as MP4 before using this node.

The node reads from the instance's `input`, `output`, and `temp` directories by default. Administrators of self-hosted instances can add existing absolute directories with `AIGC_DELIVERY_EXTRA_INPUT_DIRS`. Separate multiple paths with a semicolon on Windows or a colon on Linux.

## Connect Video Helper Suite

Select an MP4 format in **VHS Video Combine** and connect its **Filenames** output to the `vhs_filenames` input. If VHS writes a separate final version with audio, the node uses that version as the source for all four edits. Use one source input per run. Path and **Load Video** inputs work without VHS.

## Find the results

Each run writes to a separate directory under `ComfyUI/output/aigc_delivery/` by default. The node supplies four MP4 previews and returns the full paths through `variant_1`, `variant_2`, `variant_3`, and `variant_4`. It also returns `output_directory` and `provenance_csv`.

| Variant | Crop | Color grade | Audio gain when present |
| --- | --- | --- | --- |
| `v01` | 2 px left | Warm | +1.7% |
| `v02` | 4 px top | Cool | -1.5% |
| `v03` | 6 px right | Soft | +2.6% |
| `v04` | 2 px bottom | Crisp | -2.4% |

The fourth variant also trims a frame from each end when the source has at least four frames. The node preserves the cropped dimensions, padding odd dimensions to the nearest even size for H.264. Each variant is encoded as H.264 MP4 with AAC when the source has audio.

The `aigc-provenance.csv` report links the four variants to their source. It records the original AIGC JSON when present and the SHA-256 hashes of the source and variants. Each MP4 retains the source `AIGC` JSON exactly when present. A labeled AIGC block replaces separate `ai_generated` and `ai_content_label` flags. For sources without a labeled block, existing disclosure flags are retained. Use the publishing platform's AI content disclosure when posting.

## RunningHub deployment

The node class ID is `AIGCDeliveryCopy`. The RunningHub instance needs Python 3.10 or later and both FFmpeg executables on `PATH`. The node has no additional Python, model, or GPU dependencies, and VHS is optional.

After the node is available on the RunningHub instance, upload one MP4 and connect **Load Video** to **AIGC Delivery Copy**, or use the file path example with an allowed cloud file path. The node writes four MP4s and `aigc-provenance.csv` to the instance's output directory. Verify node availability and download access for all five files on the target RunningHub instance.
