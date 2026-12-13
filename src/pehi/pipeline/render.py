"""Montage final : découpe, recadrage, sous-titres brûlés, export MP4.

Une seule passe ffmpeg par clip. La progression est lue sur `-progress pipe:1`
pour alimenter l'interface sans bloquer le worker.
"""

from __future__ import annotations

import logging
import subprocess
from collections.abc import Callable
from pathlib import Path

from ..config import Settings
from ..errors import RenderError
from ..i18n import tr
from ..models import Segment
from ..util import friendly_duration
from . import reframe, subtitles
from .ingest import ffprobe, grab_poster

log = logging.getLogger("pehi.render")

Progress = Callable[[float, str], None]


def _filter_path(path: Path) -> str:
    text = str(path.resolve())
    for char in ("\\", "'", ":", ",", "[", "]"):
        text = text.replace(char, f"\\{char}")
    return text


def _video_chain(plan: reframe.CropPlan, duration: float) -> str:
    out_w, out_h = plan.out_w, plan.out_h
    if plan.mode == "fit":
        return (
            f"scale={out_w}:{out_h}:force_original_aspect_ratio=decrease,"
            f"pad={out_w}:{out_h}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1"
        )
    if plan.mode == "crop":
        if plan.start_x == plan.end_x:
            x_expression = str(plan.start_x)
        else:
            delta = plan.end_x - plan.start_x
            # Pas de `clip(...)` ici : ses virgules seraient lues par ffmpeg
            # comme des séparateurs de filtres (« No such filter: '0' »).
            # Les deux bornes sont déjà clampées dans [0, max_x] par
            # `plan_crop`, donc l'interpolation linéaire reste dans le cadre.
            x_expression = (
                f"{plan.start_x}+({delta})*t/{max(duration, 0.001):.3f}"
            )
        return (
            f"crop={plan.crop_w}:{plan.crop_h}:{x_expression}:0,"
            f"scale={out_w}:{out_h}:flags=lanczos,setsar=1"
        )
    # Fond flou : la vidéo entière reste visible, centrée.
    return (
        f"split=2[bg][fg];"
        f"[bg]scale={out_w}:{out_h}:force_original_aspect_ratio=increase,"
        f"crop={out_w}:{out_h},gblur=sigma=32[blurred];"
        f"[fg]scale={out_w}:{out_h}:force_original_aspect_ratio=decrease[front];"
        f"[blurred][front]overlay=(W-w)/2:(H-h)/2,setsar=1"
    )


def _probe_duration(path: Path) -> float:
    data = ffprobe(path)
    try:
        return float(data.get("format", {}).get("duration") or 0)
    except (TypeError, ValueError):
        return 0.0


def render_clip(
    settings: Settings,
    *,
    project: dict,
    clip: dict,
    segments: list[Segment],
    subtitle_edits: list[dict] | None = None,
    on_progress: Progress | None = None,
) -> dict:
    video = Path(project.get("source_path") or "")
    if not video.is_file():
        raise RenderError(tr("render.source_missing"))
    start = float(clip["start_time"])
    end = float(clip["end_time"])
    duration = end - start
    if duration < 1.0:
        raise RenderError(tr("render.clip_too_short"))
    if duration > settings.clip_hard_max_s:
        raise RenderError(
            tr(
                "render.clip_too_long",
                duration=friendly_duration(duration),
                max=f"{settings.clip_max_s:.0f}",
            )
        )

    style = dict(clip.get("style") or {})
    aspect = str(clip.get("aspect") or "9:16")
    reframe_mode = str(clip.get("reframe") or "auto")
    width = int(project.get("width") or 0)
    height = int(project.get("height") or 0)

    if on_progress:
        on_progress(0.02, tr("progress.reframe"))
    plan = reframe.plan_crop(
        video,
        start=start,
        end=end,
        width=width,
        height=height,
        aspect=aspect,
        reframe=reframe_mode,
    )

    if on_progress:
        on_progress(0.08, tr("progress.subtitles"))
    words = subtitles.words_for_range(segments, start, end)
    words = subtitles.apply_edits(
        words,
        subtitle_edits,
        clip_start=start,
        duration=duration,
    )
    ass_text, subtitle_lines = subtitles.build_ass(
        words,
        duration=duration,
        output_w=plan.out_w,
        output_h=plan.out_h,
        font=str(style.get("font") or settings.font_family),
        preset=str(style.get("subtitle_preset") or settings.subtitle_preset),
        hook=str(style.get("hook") or clip.get("title") or ""),
        watermark=str(style.get("watermark") or ""),
        progress_bar=bool(style.get("progress_bar", True)),
        style_overrides=style.get("subtitle_style") or {},
    )
    ass_path = settings.clips_dir / f"{clip['id']}.ass"
    ass_path.write_text(ass_text, encoding="utf-8")

    chain = _video_chain(plan, duration)
    if plan.mode == "blur":
        graph = (
            f"[0:v]{chain}[pre];[pre]ass={_filter_path(ass_path)}[vout]"
        )
    else:
        graph = (
            f"[0:v]{chain},ass={_filter_path(ass_path)}[vout]"
        )

    output = settings.clips_dir / f"{clip['id']}.mp4"
    command = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-ss",
        f"{start:.3f}",
        "-t",
        f"{duration:.3f}",
        "-i",
        str(video),
        "-filter_complex",
        graph,
        "-map",
        "[vout]",
        "-map",
        "0:a:0",
        "-c:v",
        "libx264",
        "-preset",
        settings.render_preset,
        "-crf",
        str(settings.render_crf),
        "-pix_fmt",
        "yuv420p",
        "-profile:v",
        "high",
        "-level",
        "4.2",
        "-r",
        "30",
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-af",
        "loudnorm=I=-16:TP=-1.5:LRA=11",
        "-movflags",
        "+faststart",
        "-max_muxing_queue_size",
        "1024",
        "-progress",
        "pipe:1",
        "-nostats",
        str(output),
    ]

    if on_progress:
        on_progress(0.12, tr("progress.rendering"))
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert process.stdout is not None
    for line in process.stdout:
        line = line.strip()
        if not line.startswith("out_time_us="):
            continue
        raw = line.split("=", 1)[1]
        if not raw.isdigit():
            continue
        ratio = int(raw) / 1_000_000 / max(duration, 0.001)
        if on_progress and ratio - 0.0 > 0:
            on_progress(min(0.97, 0.12 + ratio * 0.85), tr("progress.rendering"))
    stderr = (process.stderr.read() if process.stderr else "") or ""
    code = process.wait()
    if code != 0:
        tail = " / ".join(stderr.strip().splitlines()[-4:])
        raise RenderError(tr("render.ffmpeg_failed", detail=tail or f"code {code}"))

    if not output.is_file() or output.stat().st_size < 1024:
        raise RenderError(tr("render.no_output"))

    poster = settings.clips_dir / f"{clip['id']}.jpg"
    try:
        grab_poster(output, poster, at=min(0.8, duration / 3))
    except Exception as exc:  # le poster est un confort, pas un critère de succès
        log.warning("poster du clip non généré : %s", exc)

    if on_progress:
        on_progress(1.0, tr("progress.clip_ready"))
    return {
        "output_path": str(output),
        "poster_path": str(poster) if poster.is_file() else "",
        "duration": round(_probe_duration(output) or duration, 3),
        "subtitles": subtitle_lines,
        "plan": plan,
    }


def words_fallback(segments: list[Segment], start: float, end: float) -> list[dict]:
    return subtitles.words_for_range(segments, start, end)
