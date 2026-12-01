"""Render and verify four local delivery variants from one SDR MP4."""

import csv
import json
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from .delivery import AI_STATUS_KEYS, REPORT_FIELDS, REPORT_NAME, delivery_changes, metadata_key, run, sha256


MUXER_TAGS = ("major_brand", "minor_version", "compatible_brands")


@dataclass(frozen=True)
class Preset:
    name: str
    crop: tuple[int, int, int, int]  # left, top, right, bottom
    grade: str
    gain: str
    trim_edges: bool = False


PRESETS = (
    Preset("v01", (2, 0, 0, 0),
           "colorbalance=rs=.038:gs=.003:bs=-.038:rm=.081:gm=.014:bm=-.087:"
           "rh=.055:gh=.015:bh=-.056:pl=1,eq=contrast=1.07:saturation=1.13:gamma=1.025", "1.017"),
    Preset("v02", (0, 4, 0, 0),
           "colorbalance=rs=-.041:gs=.013:bs=.062:rm=-.061:gm=.006:bm=.068:"
           "rh=-.037:gh=.005:bh=.039:pl=1,eq=contrast=1.11:saturation=.86", "0.985"),
    Preset("v03", (0, 0, 6, 0), "eq=contrast=.92:saturation=.85:gamma=1.09:brightness=.017", "1.026"),
    Preset("v04", (0, 0, 0, 2),
           "eq=contrast=1.065:saturation=1.075:gamma=1.045,unsharp=5:5:.18:5:5:0", "0.976", True),
)


@dataclass(frozen=True)
class SourceVideo:
    stream: dict
    audio: dict | None
    width: int
    height: int
    sar: Fraction
    time_base: Fraction
    frame_pts: tuple[int, ...]
    end_pts: int
    tags: dict


def probe(path, *options):
    return json.loads(run(["ffprobe", "-v", "error", *options, "-of", "json", str(path)]))


def primary_stream(streams, kind):
    eligible = [stream for stream in streams if stream["codec_type"] == kind
                and not stream.get("disposition", {}).get("attached_pic")]
    return next((stream for stream in eligible if stream.get("disposition", {}).get("default")),
                eligible[0] if eligible else None)


def number(value):
    return Fraction(value) if value not in (None, "N/A") else None


def source_tags(data):
    tags = data.get("format", {}).get("tags", {}).copy()
    for stream in data.get("streams", []):
        stream_tags = stream.get("tags", {})
        for name in ("AIGC", *AI_STATUS_KEYS):
            stream_key = metadata_key(stream_tags, name)
            if stream_key not in stream_tags:
                continue
            existing = metadata_key(tags, name)
            value = stream_tags[stream_key]
            if existing in tags and tags[existing] != value:
                raise ValueError(f"Conflicting {name} metadata on the source file and its streams.")
            tags[existing] = value
    return tags


def inspect_source(source):
    data = probe(source, "-show_streams", "-show_format")
    streams = data.get("streams", [])
    video = primary_stream(streams, "video")
    if video is None:
        raise ValueError("No playable video stream was found in the source MP4.")
    if video.get("color_transfer") in {"smpte2084", "arib-std-b67"}:
        raise ValueError("HDR sources require a color-managed SDR export before creating variants.")
    width, height = video["width"], video["height"]
    sar_text = video.get("sample_aspect_ratio") or "N/A"
    sar = (number(sar_text.replace(":", "/")) or Fraction(1)) if sar_text != "0:0" else Fraction(1)
    rotation = next((side["rotation"] for side in video.get("side_data_list", []) if "rotation" in side), 0)
    if abs(float(rotation)) % 180 == 90:
        width, height, sar = height, width, 1 / sar
    if width < 8 or height < 6:
        raise ValueError("Video display dimensions are too small for the crop presets (minimum 8×6).")

    frame_data = probe(source, "-select_streams", str(video["index"]), "-show_frames", "-show_entries",
                       "frame=best_effort_timestamp,duration,pkt_duration")
    frames = frame_data.get("frames", [])
    if not frames or any("best_effort_timestamp" not in frame for frame in frames):
        raise ValueError("The source has no usable video frame timestamps.")
    frame_pts = tuple(int(frame["best_effort_timestamp"]) for frame in frames)
    if any(left >= right for left, right in zip(frame_pts, frame_pts[1:])):
        raise ValueError("Source video frame timestamps must be strictly increasing.")
    time_base = Fraction(video["time_base"])
    last_frame = frames[-1]
    last_duration = int(last_frame.get("duration") or last_frame.get("pkt_duration") or 0)
    if last_duration <= 0:
        if len(frame_pts) > 1:
            last_duration = frame_pts[-1] - frame_pts[-2]
        else:
            frame_rate = number(video.get("avg_frame_rate", "0/1")) if video.get("avg_frame_rate") != "0/0" else None
            last_duration = max(1, round(1 / (frame_rate * time_base))) if frame_rate else 1

    return SourceVideo(video, primary_stream(streams, "audio"), width, height, sar, time_base,
                       frame_pts, frame_pts[-1] + last_duration, source_tags(data))


def audio_overlaps(audio, start, end):
    if audio is None:
        return False
    audio_start = number(audio.get("start_time"))
    audio_duration = number(audio.get("duration"))
    if audio_start is None:
        return True
    return audio_start < end and (audio_duration is None or audio_start + audio_duration > start)


def ffmpeg_options(video):
    # Older FFmpeg uses -vsync, which was removed after -fps_mode was added.
    help_text = run(["ffmpeg", "-hide_banner", "-h", "full"])
    if "-fps_mode" in help_text:
        timing = ("-fps_mode:v", "passthrough", "-enc_time_base:v", str(video.time_base))
    else:
        pts = video.frame_pts
        if len(pts) > 2 and any(right - left != pts[1] - pts[0] for left, right in zip(pts, pts[1:])):
            raise ValueError("Variable frame rate requires an FFmpeg build with -fps_mode support.")
        # FFmpeg 4.2 can discard the final trimmed frame with a fine encoder time base.
        timing = ("-vsync", "0")
    colorbalance_help = run(["ffmpeg", "-hide_banner", "-h", "filter=colorbalance"])
    preserve_lightness = any(line.split()[:1] == ["pl"] for line in colorbalance_help.splitlines())
    return (*timing, "-video_track_timescale", str(video.time_base.denominator)), preserve_lightness


def render(source, output, video, preset, changes, options, has_structured_label):
    timing, preserve_lightness = options
    trim = preset.trim_edges and len(video.frame_pts) >= 4
    start = video.frame_pts[int(trim)] * video.time_base
    end = (video.frame_pts[-1] if trim else video.end_pts) * video.time_base
    left, top, right, bottom = preset.crop
    width = video.width - left - right
    height = video.height - top - bottom
    grade = preset.grade if preserve_lightness else preset.grade.replace(":pl=1", "")
    filters = [f"trim=start_frame=1:end_frame={len(video.frame_pts) - 1}"] if trim else []
    filters.extend([
        "setpts=PTS-STARTPTS", "format=yuv444p",
        f"crop={width}:{height}:{left}:{top}:exact=1", grade,
    ])
    if width % 2 or height % 2:
        filters.extend(["format=yuv444p", "pad=ceil(iw/2)*2:ceil(ih/2)*2:0:0"])
    filters.append(f"setsar={video.sar.numerator}/{video.sar.denominator}:max=10000")
    command = [
        "ffmpeg", "-v", "error", "-nostdin", "-n", "-xerror", "-copyts", "-filter_threads", "2",
        "-i", str(source), "-map", f"0:{video.stream['index']}", "-map_metadata", "0", "-map_chapters", "-1",
        "-vf", ",".join(filters), "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-tag:v", "avc1", "-bf", "0", *timing,
    ]
    selected_tracks = [("v", video.stream)]
    has_audio = audio_overlaps(video.audio, start, end)
    if has_audio:
        lower, upper = f"{float(start):.9f}", f"{float(end):.9f}"
        audio_filter = f"atrim=start={lower}:end={upper},asetpts=PTS-({lower}/TB),volume={preset.gain}"
        command.extend(["-map", f"0:{video.audio['index']}", "-af", audio_filter, "-c:a", "aac", "-b:a", "192k"])
        selected_tracks.append(("a", video.audio))
    for kind, track in selected_tracks:
        tags = track.get("tags", {})
        removed = ("AIGC", "identifier", *AI_STATUS_KEYS) if has_structured_label else ("AIGC", "identifier")
        for name in removed:
            key = metadata_key(tags, name)
            if key in tags:
                command.extend([f"-metadata:s:{kind}:0", f"{key}="])
    for key, value in changes.items():
        command.extend(["-metadata", f"{key}={value if value is not None else ''}"])
    command.extend(["-movflags", "+faststart+use_metadata_tags", str(output)])
    run(command)
    dimensions = (width + width % 2, height + height % 2)
    return dimensions, len(video.frame_pts) - (2 if trim else 0), has_audio


def verify(output, expected_media, expected_tags, has_structured_label):
    if not output.is_file() or not output.stat().st_size:
        raise RuntimeError(f"FFmpeg did not create {output.name}.")
    data = probe(output, "-count_frames", "-show_streams", "-show_format")
    streams = data.get("streams", [])
    video = primary_stream(streams, "video")
    audio = primary_stream(streams, "audio")
    dimensions, frames, has_audio = expected_media
    if (video is None or video["codec_name"] != "h264" or (video["width"], video["height"]) != dimensions
            or int(video.get("nb_read_frames", 0)) != frames):
        raise RuntimeError(f"The video stream did not pass readback in {output.name}.")
    if (audio is not None) != has_audio or (audio and audio["codec_name"] != "aac"):
        raise RuntimeError(f"The audio stream did not pass readback in {output.name}.")
    tags = data.get("format", {}).get("tags", {})
    for name, value in expected_tags.items():
        if tags.get(metadata_key(tags, name)) != value:
            raise RuntimeError(f"The {name} metadata did not pass readback in {output.name}.")
    if metadata_key(tags, "AIGC") != "AIGC" or tags.get("AIGC") != expected_tags.get("AIGC"):
        raise RuntimeError(f"The container AIGC block did not match the source in {output.name}.")
    track_tags = [stream.get("tags", {}) for stream in streams]
    if any(metadata_key(scope, "AIGC") in scope for scope in track_tags):
        raise RuntimeError(f"The AIGC block must be stored once at container level in {output.name}.")
    if has_structured_label and any(metadata_key(scope, name) in scope
                                    for scope in [tags, *track_tags] for name in AI_STATUS_KEYS):
        raise RuntimeError(f"Redundant AI disclosure flags were present with the AIGC block in {output.name}.")


def export_variants(source: Path, destination: Path) -> tuple[list[Path], Path]:
    source, destination = source.resolve(strict=True), destination.resolve()
    if not source.is_file() or source.suffix.lower() != ".mp4":
        raise ValueError("Select a single existing MP4 file.")
    if destination.exists():
        raise FileExistsError(f"The export directory already exists: {destination}")

    source_hash = sha256(source)
    video = inspect_source(source)
    raw_aigc, changes, has_structured_label = delivery_changes(source.name, video.tags)
    expected_tags = {key: value for key, value in changes.items() if value is not None}
    for name in MUXER_TAGS:
        key = metadata_key(video.tags, name)
        if key in video.tags:
            changes[key] = None
    identifier_key = metadata_key(video.tags, "identifier")
    identifiers = {video.tags.get(identifier_key, "").casefold()}
    names = [f"{preset.name}.mp4" for preset in PRESETS]
    options = ffmpeg_options(video)
    destination.parent.mkdir(parents=True, exist_ok=True)

    with TemporaryDirectory(prefix=".aigc-delivery-", dir=destination.parent) as temporary:
        stage = Path(temporary) / "verified"
        stage.mkdir()
        rows = []
        for preset, name in zip(PRESETS, names):
            identifier = str(uuid4())
            while identifier in identifiers:
                identifier = str(uuid4())
            identifiers.add(identifier)
            target = stage / name
            expected_media = render(source, target, video, preset, {**changes, identifier_key: identifier}, options,
                                    has_structured_label)
            verify(target, expected_media, {**expected_tags, identifier_key: identifier}, has_structured_label)
            rows.append((name, identifier, raw_aigc, source_hash, sha256(target), "verified"))

        if sha256(source) != source_hash:
            raise RuntimeError(f"The source file changed during export: {source}")
        if len({row[4] for row in rows}) != len(PRESETS) or any(row[4] == source_hash for row in rows):
            raise RuntimeError("The four variants did not have distinct output hashes.")
        with (stage / REPORT_NAME).open("x", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(REPORT_FIELDS)
            writer.writerows(rows)
        if destination.exists():
            raise FileExistsError(f"The export directory already exists: {destination}")
        stage.rename(destination)

    return [destination / name for name in names], destination / REPORT_NAME
