"""Read source provenance and run the local FFmpeg tools."""


import hashlib
import json
import os
import subprocess


REPORT_NAME = "aigc-provenance.csv"
REPORT_FIELDS = ("file", "identifier", "original_aigc", "source_sha256", "output_sha256", "metadata_check")
PROVENANCE_FIELDS = ("ContentProducer", "ProduceID", "ReservedCode1")
AI_STATUS_KEYS = ("ai_generated", "ai_content_label")


def run(command):
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    result = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace", creationflags=flags)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"{command[0]} exited with status {result.returncode}")
    return result.stdout


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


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
    status = {}
    for name in AI_STATUS_KEYS:
        status_key = metadata_key(tags, name)
        if status_key in tags:
            status[status_key] = tags[status_key]
    key = metadata_key(tags, "AIGC")
    if key not in tags:
        return "", status, False
    raw = tags[key]
    try:
        aigc = json.loads(raw, object_pairs_hook=no_duplicate_json_keys, parse_constant=invalid_json_number)
    except (TypeError, ValueError) as error:
        raise ValueError(f"Malformed AIGC metadata in {relative}: {error}") from error
    if not isinstance(aigc, dict) or any(not isinstance(aigc.get(field), str) for field in PROVENANCE_FIELDS):
        raise ValueError(f"Original AIGC provenance fields are incomplete or malformed: {relative}")

    changes = {} if key == "AIGC" else {key: None}
    changes["AIGC"] = raw
    if "Label" not in aigc:
        return raw, {**status, **changes}, False
    label = aigc["Label"]
    if type(label) not in (str, int) or str(label) not in ("1", "2", "3"):
        raise ValueError(f"Unsupported AIGC Label in {relative}")
    name, value = ("ai_generated", "true") if str(label) == "1" else ("ai_content_label", str(label))
    name = metadata_key(tags, name)
    if name in tags and tags[name].casefold() != value:
        raise ValueError(f"Existing {name} conflicts with the AIGC Label in {relative}")
    for status_name in AI_STATUS_KEYS:
        changes[metadata_key(tags, status_name)] = None
    return raw, changes, True
