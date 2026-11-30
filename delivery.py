"""Create verified MP4 delivery copies with separate source provenance."""

from __future__ import annotations

import csv
import hashlib
import json
import os
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from uuid import RFC_4122, UUID, uuid4


REPORT_NAME = "aigc-provenance.csv"
REPORT_FIELDS = ("file", "identifier", "original_aigc", "source_sha256", "output_sha256", "metadata_check")
PROVENANCE_FIELDS = ("ContentProducer", "ProduceID", "ReservedCode1")
MUXER_TAGS = {"major_brand", "minor_version", "compatible_brands", "encoder"}
TRACK_FIELDS = ("codec_type", "codec_name", "extradata_hash", "time_base", "start_pts", "duration_ts")


def run(command):
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    result = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace", creationflags=flags)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"{command[0]} exited with status {result.returncode}")
    return result.stdout


def probe(path):
    return json.loads(run([
        "ffprobe", "-v", "error", "-show_format", "-show_streams", "-show_packets",
        "-show_data_hash", "sha256", "-of", "json", str(path),
    ]))


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def selected_files(files, output):
    if not files:
        raise ValueError("Select at least one MP4")
    sources = set()
    destinations = set()
    folders = set()
    selections = []
    for source, relative in files:
        source, relative = Path(source), Path(relative)
        if not source.is_absolute() or source.suffix.lower() != ".mp4":
            raise ValueError(f"Expected an absolute source MP4 path: {source}")
        source = source.resolve(strict=True)
        if not source.is_file() or source.is_relative_to(output):
            raise ValueError(f"Source is not a file or lies inside the output: {source}")
        source_key = os.path.normcase(str(source))
        if source_key in sources:
            raise ValueError(f"Source selected more than once: {source}")
        sources.add(source_key)

        if relative.anchor or relative.suffix.lower() != ".mp4" or any(
            part == ".." or part.endswith((" ", ".")) or PureWindowsPath(part).is_reserved()
            or any(char in '<>:"\\|?*' or ord(char) < 32 for char in part)
            for part in relative.parts
        ):
            raise ValueError(f"Expected a safe relative MP4 destination: {relative}")
        key = relative.as_posix().casefold()
        parents = {parent.as_posix().casefold() for parent in relative.parents if parent != Path(".")}
        if key in destinations or key in folders or parents & destinations:
            raise ValueError(f"Conflicting relative MP4 destination: {relative}")
        destinations.add(key)
        folders.update(parents)
        selections.append((source, relative))
    return selections


def no_duplicate_json_keys(items):
    fields = {}
    for key, value in items:
        if key in fields:
            raise ValueError(f"Duplicate AIGC JSON key: {key}")
        fields[key] = value
    return fields


def invalid_json_number(value):
    raise ValueError(f"Unsupported JSON number: {value}")


def metadata_key(tags, name):
    keys = [key for key in tags if key.casefold() == name.casefold()]
    if len(keys) > 1:
        raise ValueError(f"Ambiguous MP4 tag spelling: {name}")
    return keys[0] if keys else name


def delivery_changes(relative, tags):
    key = metadata_key(tags, "AIGC")
    if key not in tags:
        return "", {}
    raw = tags[key]
    try:
        aigc = json.loads(raw, object_pairs_hook=no_duplicate_json_keys, parse_constant=invalid_json_number)
    except (TypeError, ValueError) as error:
        raise ValueError(f"Malformed AIGC metadata in {relative}: {error}") from error
    if not isinstance(aigc, dict) or any(not isinstance(aigc.get(field), str) for field in PROVENANCE_FIELDS):
        raise ValueError(f"Original AIGC provenance fields are incomplete or malformed: {relative}")

    changes = {key: None}
    if "Label" not in aigc:
        return raw, changes
    label = aigc["Label"]
    if type(label) not in (str, int) or str(label) not in ("1", "2", "3"):
        raise ValueError(f"Unsupported AIGC Label in {relative}")
    name, value = ("ai_generated", "true") if str(label) == "1" else ("ai_content_label", str(label))
    name = metadata_key(tags, name)
    if name in tags and tags[name].casefold() != value:
        raise ValueError(f"Existing {name} conflicts with the AIGC Label in {relative}")
    if name not in tags:
        changes[name] = value
    return raw, changes


def stream_data(media):
    streams = {track["index"]: tuple(track.get(field) for field in TRACK_FIELDS) for track in media["streams"]}
    packets = {index: [] for index in streams}
    for packet in media.get("packets", []):
        if "data_hash" not in packet:
            raise RuntimeError("No digest returned for an encoded media packet")
        packets[packet["stream_index"]].append({key: value for key, value in packet.items() if key != "pos"})
    return streams, packets


def remux(source, destination, original, changes):
    destination.parent.mkdir(parents=True, exist_ok=True)
    command = [
        "ffmpeg", "-v", "error", "-nostdin", "-n", "-copyts", "-i", str(source),
        "-map", "0", "-map_metadata", "0", "-map_chapters", "0", "-c", "copy",
        "-metadata", "major_brand=", "-metadata", "minor_version=", "-metadata", "compatible_brands=",
    ]
    for key, value in changes.items():
        command.extend(["-metadata", f"{key}={value if value is not None else ''}"])
    if any(track["codec_name"] == "mov_text" for track in original["streams"]):
        command.extend(["-write_btrt", "0"])
    run([*command, "-movflags", "+faststart+use_metadata_tags", str(destination)])

    current = probe(destination)
    expected = dict(original["format"].get("tags", {}))
    for key, value in changes.items():
        if value is None:
            expected.pop(key, None)
        else:
            expected[key] = value
    tags = current["format"].get("tags", {})
    if ({key: val for key, val in tags.items() if key not in MUXER_TAGS}
            != {key: val for key, val in expected.items() if key not in MUXER_TAGS}):
        raise RuntimeError(f"MP4 metadata readback failed: {source.name}")
    if stream_data(current) != stream_data(original):
        raise RuntimeError(f"Encoded streams or packet timestamps changed: {source.name}")


@dataclass
class DeliveryFile:
    source: Path
    relative: Path
    source_hash: str
    original: dict
    original_aigc: str
    changes: dict
    identifier: str
    identifier_key: str


def prepare_files(files):
    identifiers = set()
    jobs = []
    for source, relative in files:
        source_hash = sha256(source)
        original = probe(source)
        tags = original["format"].get("tags", {})
        raw, changes = delivery_changes(relative, tags)
        identifier_key = metadata_key(tags, "identifier")
        identifier = tags.get(identifier_key, "")
        if identifier:
            try:
                identity = UUID(identifier)
            except ValueError as error:
                raise ValueError(f"Invalid export UUID in {relative}") from error
            if identity.variant != RFC_4122 or identity in identifiers:
                raise ValueError(f"Invalid or duplicate export UUID in {relative}")
            identifiers.add(identity)
        jobs.append(DeliveryFile(source, relative, source_hash, original, raw, changes, identifier, identifier_key))

    for job in jobs:
        if not job.identifier:
            identity = uuid4()
            while identity in identifiers:
                identity = uuid4()
            identifiers.add(identity)
            job.identifier = str(identity)
            job.changes[job.identifier_key] = job.identifier
    return jobs


def export_files(files: list[tuple[Path, Path]], output: Path) -> Path:
    """Export only the selected source/destination pairs and return the verified CSV path."""
    output = Path(output)
    if os.path.lexists(output):
        raise FileExistsError(f"The output path already exists: {output}")
    output = output.resolve()
    jobs = prepare_files(selected_files(files, output))
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".aigc-delivery-", dir=output.parent) as temporary:
        stage = Path(temporary) / "verified"
        stage.mkdir()
        rows = []
        for job in jobs:
            target = stage / job.relative
            remux(job.source, target, job.original, job.changes)
            if sha256(job.source) != job.source_hash:
                raise RuntimeError(f"Source file changed during export: {job.source}")
            rows.append((job.relative.as_posix(), job.identifier, job.original_aigc, job.source_hash,
                         sha256(target), "verified"))
        with (stage / REPORT_NAME).open("x", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(REPORT_FIELDS)
            writer.writerows(rows)
        if os.path.lexists(output):
            raise FileExistsError(f"The output path already exists: {output}")
        stage.rename(output)
    return output / REPORT_NAME
