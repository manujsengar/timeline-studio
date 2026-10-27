"""FCPXML 1.9 exporter for DaVinci Resolve Free, Final Cut Pro, and compatible NLEs."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from .media import probe_video


def build_fcpxml(project_dir: Path, timeline: dict[str, Any]) -> str:
    fps = int(round(float(timeline.get("fps") or 30)))
    fps = fps if fps > 0 else 30
    aspect = timeline.get("aspect", "9:16")
    width, height = (1080, 1920) if aspect == "9:16" else (1920, 1080)

    def to_fcp_time(sec: float) -> str:
        return f"{max(0, round(sec * fps))}/{fps}s"

    ranges = timeline.get("ranges") or []
    sources = timeline.get("sources") or {}

    fcpxml = ET.Element("fcpxml", version="1.9")
    resources = ET.SubElement(fcpxml, "resources")
    ET.SubElement(
        resources, "format", id="r1", name=f"FFVideoFormat{height}p{fps}",
        frameDuration=f"1/{fps}s", width=str(width), height=str(height),
    )

    asset_ids: dict[str, str] = {}
    asset_counter = 2
    for seg in ranges:
        src_key = seg.get("source", "")
        if not src_key or src_key in asset_ids:
            continue
        rel = sources.get(src_key, f"../{src_key}")
        src_path = (project_dir / "edit" / rel).resolve() if not Path(rel).is_absolute() else Path(rel)
        if not src_path.is_file():
            alt = project_dir / src_key
            if alt.is_file():
                src_path = alt.resolve()
        info = probe_video(src_path) if src_path.is_file() else {"duration": 10.0, "hasAudio": True}
        aid = f"r{asset_counter}"
        asset_counter += 1
        asset_ids[src_key] = aid
        asset = ET.SubElement(
            resources, "asset", id=aid, name=src_path.name, src=src_path.as_uri(),
            start="0s", duration=to_fcp_time(float(info.get("duration") or 10.0)),
            hasVideo="1", hasAudio="1" if info.get("hasAudio") else "0", format="r1",
        )
        ET.SubElement(asset, "media-rep", kind="original-media", src=src_path.as_uri())

    lib = ET.SubElement(fcpxml, "library")
    event = ET.SubElement(lib, "event", name=project_dir.name)
    proj = ET.SubElement(event, "project", name=timeline.get("title") or project_dir.name)
    total_dur = sum(
        max(0.0, (float(r.get("end", 0)) - float(r.get("start", 0))) / max(0.25, float(r.get("speed") or 1.0)))
        for r in ranges
    )
    seq = ET.SubElement(proj, "sequence", format="r1", duration=to_fcp_time(total_dur), tcStart="0s", tcFormat="NDF")
    spine = ET.SubElement(seq, "spine")

    offset = 0.0
    for seg in ranges:
        src_key = seg.get("source", "")
        start = float(seg.get("start") or 0.0)
        end = float(seg.get("end") or start)
        dur = max(0.0, end - start)
        if dur <= 0.0 or src_key not in asset_ids:
            continue
        clip_el = ET.SubElement(
            spine, "asset-clip", name=seg.get("label") or src_key, ref=asset_ids[src_key],
            offset=to_fcp_time(offset), start=to_fcp_time(start), duration=to_fcp_time(dur), tcFormat="NDF",
        )
        if seg.get("note"):
            ET.SubElement(clip_el, "note").text = str(seg["note"])
        offset += dur

    ET.indent(fcpxml, space="  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n' + ET.tostring(fcpxml, encoding="unicode")
