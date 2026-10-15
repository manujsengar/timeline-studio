"""FFmpeg FX/transition render engine (speed, zoom, grades, effects, xfade, drawtext)."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from .config import FONT_PATH, VALID_TRANSITION_IDS, resolve_grade_ffmpeg
from .logging_service import log_event
from .media import probe_video
from .storage import append_activity, safe_media_file

_render_jobs: dict[str, dict[str, Any]] = {}
_render_lock = threading.Lock()


def build_atempo_chain(speed: float) -> str:
    speed = max(0.25, min(4.0, speed))
    parts: list[str] = []
    rem = speed
    while rem > 2.0:
        parts.append("atempo=2.0")
        rem /= 2.0
    while rem < 0.5:
        parts.append("atempo=0.5")
        rem *= 2.0
    parts.append(f"atempo={rem:.4f}")
    return ",".join(parts)


def escape_drawtext(text: str) -> str:
    return text.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'").replace("%", "\\%")


def get_render_status(project_name: str) -> dict[str, Any]:
    with _render_lock:
        return dict(_render_jobs.get(project_name, {"status": "idle"}))


def render_timeline_with_fx(project_dir: Path, job: dict[str, Any]) -> None:
    edit_dir = project_dir / "edit"
    timeline_path = edit_dir / "timeline.json"
    if not timeline_path.is_file():
        raise RuntimeError("No edit/timeline.json saved yet.")
    timeline = json.loads(timeline_path.read_text(encoding="utf-8"))
    ranges = timeline.get("ranges") or []
    if not ranges:
        raise RuntimeError("Timeline has no clips on V1.")

    aspect = timeline.get("aspect", "9:16")
    out_w, out_h = (1080, 1920) if aspect == "9:16" else (1920, 1080)
    fps = max(24, min(60, int(round(float(timeline.get("fps") or 30)))))
    global_grade = str(timeline.get("grade") or "none")

    out_path = edit_dir / "timeline_studio_render.mp4"
    tmp_dir = Path(tempfile.mkdtemp(prefix="ts_render_", dir=str(edit_dir)))
    seg_files: list[Path] = []
    seg_durs: list[float] = []
    seg_trans: list[tuple[str, float]] = []

    try:
        total_clips = len(ranges)
        log_event("info", f"render_start project={project_dir.name} clips={total_clips} aspect={aspect} grade={global_grade}")
        for i, seg in enumerate(ranges):
            src_name = seg.get("source", "")
            src_path = safe_media_file(project_dir, src_name)
            if not src_path:
                raise RuntimeError(f"Source file not found: {src_name}")
            src_info = probe_video(src_path)
            start = max(0.0, float(seg.get("start") or 0.0))
            end = min(float(src_info.get("duration") or 300.0), float(seg.get("end") or start))
            raw_dur = max(0.1, end - start)
            speed = max(0.25, min(4.0, float(seg.get("speed") or 1.0)))
            zoom = max(1.0, min(2.2, float(seg.get("zoom") or 1.0)))
            fx = seg.get("effects") or {}

            job["step"] = f"Processing clip {i + 1}/{total_clips}: {src_name}"
            append_activity(project_dir, "ai", f"Rendering clip {i + 1}/{total_clips}: {src_name}", status="working", current_task=job["step"])

            vf: list[str] = [
                f"scale={out_w}:{out_h}:force_original_aspect_ratio=increase",
                f"crop={out_w}:{out_h}",
                "setsar=1",
            ]
            if zoom > 1.005:
                zw = int(round(out_w * zoom / 2)) * 2
                zh = int(round(out_h * zoom / 2)) * 2
                vf.append(f"scale={zw}:{zh},crop={out_w}:{out_h}")
            if fx.get("flipH"):
                vf.append("hflip")

            grade_key = str(fx.get("grade") or global_grade or "none")
            grade_flt = resolve_grade_ffmpeg(grade_key, src_path, start, raw_dur)
            if grade_flt:
                vf.append(grade_flt)

            bri = float(fx.get("brightness") or 0.0)
            con = float(fx.get("contrast") if fx.get("contrast") is not None else 1.0)
            sat = float(fx.get("saturation") if fx.get("saturation") is not None else 1.0)
            if abs(bri) > 0.005 or abs(con - 1.0) > 0.005 or abs(sat - 1.0) > 0.005:
                vf.append(f"eq=brightness={bri:.3f}:contrast={con:.3f}:saturation={sat:.3f}")
            if fx.get("bw"):
                vf.append("hue=s=0")
            blur = float(fx.get("blur") or 0.0)
            if blur > 0.1:
                vf.append(f"boxblur={min(20, max(1, int(round(blur))))}:1")
            if fx.get("vignette"):
                vf.append("vignette=PI/4")
            if fx.get("grain"):
                vf.append("noise=alls=14:allf=t+u")
            if abs(speed - 1.0) > 0.01:
                vf.append(f"setpts=PTS/{speed:.4f}")
            vf.extend([f"fps={fps}", "format=yuv420p"])

            out_dur = raw_dur / speed
            seg_out = tmp_dir / f"seg_{i:03d}.mp4"
            fade_out_st = max(0.0, out_dur - 0.03)
            if src_info.get("hasAudio"):
                af = f"{build_atempo_chain(speed)},aresample=48000,aformat=channel_layouts=stereo,afade=t=in:st=0:d=0.03,afade=t=out:st={fade_out_st:.3f}:d=0.03"
                cmd = [
                    "ffmpeg", "-y", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{raw_dur:.3f}",
                    "-i", str(src_path), "-vf", ",".join(vf), "-af", af,
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                    "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", str(seg_out),
                ]
            else:
                cmd = [
                    "ffmpeg", "-y", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{raw_dur:.3f}",
                    "-i", str(src_path), "-f", "lavfi", "-t", f"{out_dur:.3f}", "-i", "anullsrc=r=48000:cl=stereo",
                    "-vf", ",".join(vf), "-map", "0:v:0", "-map", "1:a:0",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                    "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest", "-movflags", "+faststart", str(seg_out),
                ]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=180, check=False)
            if res.returncode != 0 or not seg_out.is_file():
                raise RuntimeError(f"Clip {i + 1} failed: {res.stderr[-500:]}")

            seg_files.append(seg_out)
            seg_durs.append(float(probe_video(seg_out).get("duration") or out_dur))
            tr = seg.get("transitionOut") or {}
            tr_type = str(tr.get("type") or "none")
            seg_trans.append((tr_type if tr_type in VALID_TRANSITION_IDS else "none", max(0.0, min(2.0, float(tr.get("duration") or 0.4)))))

        has_any_xfade = any(t != "none" and d > 0.05 for t, d in seg_trans[:-1])
        base_out = tmp_dir / "base.mp4"

        if len(seg_files) == 1:
            shutil.copy2(seg_files[0], base_out)
        elif not has_any_xfade:
            job["step"] = "Joining clips…"
            concat_txt = tmp_dir / "concat.txt"
            concat_txt.write_text("\n".join(f"file '{sf.as_posix()}'" for sf in seg_files) + "\n", encoding="utf-8")
            res = subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(base_out)],
                capture_output=True, text=True, timeout=180, check=False,
            )
            if res.returncode != 0:
                raise RuntimeError(f"Concat failed: {res.stderr[-500:]}")
        else:
            job["step"] = "Applying xfade transitions…"
            append_activity(project_dir, "ai", "Applying FFmpeg xfade transitions", status="working", current_task=job["step"])
            inputs: list[str] = []
            for sf in seg_files:
                inputs.extend(["-i", str(sf)])
            fc_parts: list[str] = []
            cur_v, cur_a, cum_dur = "[0:v]", "[0:a]", seg_durs[0]
            for i in range(1, len(seg_files)):
                tr_type, tr_dur = seg_trans[i - 1]
                safe_d = min(tr_dur, seg_durs[i - 1] * 0.45, seg_durs[i] * 0.45) if tr_type != "none" else 0.0
                out_v, out_a = f"[v{i}]", f"[a{i}]"
                if tr_type != "none" and safe_d >= 0.05:
                    offset = max(0.0, cum_dur - safe_d)
                    fc_parts.append(f"{cur_v}[{i}:v]xfade=transition={tr_type}:duration={safe_d:.3f}:offset={offset:.3f}{out_v}")
                    fc_parts.append(f"{cur_a}[{i}:a]acrossfade=d={safe_d:.3f}{out_a}")
                    cum_dur = cum_dur + seg_durs[i] - safe_d
                else:
                    fc_parts.append(f"{cur_v}{cur_a}[{i}:v][{i}:a]concat=n=2:v=1:a=1{out_v}{out_a}")
                    cum_dur += seg_durs[i]
                cur_v, cur_a = out_v, out_a
            cmd = [
                "ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(fc_parts),
                "-map", cur_v, "-map", cur_a,
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", str(base_out),
            ]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=300, check=False)
            if res.returncode != 0 or not base_out.is_file():
                raise RuntimeError(f"Transitions failed: {res.stderr[-800:]}")

        text_cards = [o for o in (timeline.get("overlays") or []) if o.get("kind") == "text" and o.get("text")]
        if text_cards:
            job["step"] = "Burning V2 title cards…"
            font_arg = f"fontfile='{FONT_PATH.replace(':', r'\:')}':" if FONT_PATH else ""
            dt_filters = []
            for card in text_cards:
                txt = escape_drawtext(str(card["text"]))
                at = max(0.0, float(card.get("at") or 0.0))
                end_t = at + max(0.2, float(card.get("duration") or 2.5))
                fsize = max(18, min(140, int(card.get("fontSize") or (58 if aspect == "9:16" else 64))))
                pos = str(card.get("position") or "center")
                y_expr = "h*0.14" if pos == "top" else ("h*0.72" if pos == "bottom" else "(h-text_h)/2")
                dt_filters.append(
                    f"drawtext={font_arg}text='{txt}':fontsize={fsize}:fontcolor=white:"
                    f"borderw=4:bordercolor=black@0.75:x=(w-text_w)/2:y={y_expr}:enable='between(t,{at:.2f},{end_t:.2f})'"
                )
            cmd = [
                "ffmpeg", "-y", "-v", "error", "-i", str(base_out), "-vf", ",".join(dt_filters),
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                "-c:a", "copy", "-movflags", "+faststart", str(out_path),
            ]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=180, check=False)
            if res.returncode != 0 or not out_path.is_file():
                raise RuntimeError(f"Title cards failed: {res.stderr[-500:]}")
        else:
            shutil.copy2(base_out, out_path)

        append_activity(project_dir, "ai", f"Render finished: edit/{out_path.name}", status="idle", current_task="")
        log_event("info", f"render_done project={project_dir.name} output={out_path.name}")
        with _render_lock:
            job.update({"status": "done", "output": out_path.name, "step": "Complete", "error": ""})
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def start_render_job(project_dir: Path) -> dict[str, Any]:
    pname = project_dir.name
    with _render_lock:
        existing = _render_jobs.get(pname)
        if existing and existing.get("status") == "running":
            return dict(existing)
        job = {"status": "running", "output": "", "step": "Preparing render…", "startedAt": time.time(), "error": ""}
        _render_jobs[pname] = job

    def _run() -> None:
        try:
            render_timeline_with_fx(project_dir, job)
        except Exception as exc:
            log_event("error", f"render_error project={pname} err={exc}")
            append_activity(project_dir, "ai", f"Render error: {exc}", status="idle", current_task="")
            with _render_lock:
                job.update({"status": "error", "error": str(exc), "step": "Failed"})

    threading.Thread(target=_run, daemon=True).start()
    return dict(job)
