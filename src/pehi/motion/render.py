"""Rendu d'un film motion : images Skia/scènes custom → ffmpeg (H.264 + AAC)."""

from __future__ import annotations

import io
import json
import logging
import shutil
import subprocess
import sys
import tempfile
import threading
from collections import deque
from collections.abc import Callable
from pathlib import Path

import numpy as np
import skia as sk

from ..config import Settings
from ..errors import RenderError
from ..i18n import tr
from ..pipeline.ingest import grab_poster
from .catalog import FORMATS
from .custom import preview_dimensions, run_custom_test, runner_env, split_assets
from .fonts import font_paths
from .models import MotionScript, Scene
from .templates import RenderContext, compile_scene
from .transitions import TransitionRunner

log = logging.getLogger("pehi.motion.render")

Progress = Callable[[float, str], None]


def load_logo(path: str | Path) -> sk.Image:
    """Charge un logo PNG ou SVG en image Skia (SVG rastérisé à 512 px)."""
    file = Path(path)
    if not file.is_file():
        raise RenderError(tr("motion.logo_invalid"))
    try:
        data = file.read_bytes()
    except OSError as exc:
        raise RenderError(tr("motion.logo_invalid")) from exc
    suffix = file.suffix.lower()
    if suffix == ".svg":
        try:
            # Garder les objets Skia vivants pendant toute la lecture du flux.
            sk_data = sk.Data.MakeWithCopy(data)
            stream = sk.MemoryStream(sk_data)
            dom = sk.SVGDOM.MakeFromStream(stream)
        except Exception as exc:
            raise RenderError(tr("motion.logo_invalid")) from exc
        if dom is None:
            raise RenderError(tr("motion.logo_invalid"))
        size = dom.containerSize()
        width, height = float(size.width()), float(size.height())
        if width <= 0 or height <= 0:
            raise RenderError(tr("motion.logo_invalid"))
        scale = 512.0 / max(width, height)
        surface = sk.Surface(
            max(8, round(width * scale)), max(8, round(height * scale))
        )
        canvas = surface.getCanvas()
        canvas.clear(0)
        canvas.scale(scale, scale)
        dom.render(canvas)
        return surface.makeImageSnapshot()
    try:
        image = sk.Image.MakeFromEncoded(sk.Data.MakeWithCopy(data))
    except Exception as exc:
        raise RenderError(tr("motion.logo_invalid")) from exc
    if image is None:
        raise RenderError(tr("motion.logo_invalid"))
    return image


def _drain(stream, sink: deque) -> None:
    try:
        for line in iter(stream.readline, ""):
            sink.append(line.rstrip())
    except Exception:  # fermeture concurrente du flux : on garde ce qu'on a
        pass
    finally:
        try:
            stream.close()
        except Exception:
            pass


class _CustomStream:
    """Sous-processus de scène custom streamant des frames RGB24."""

    def __init__(
        self,
        settings: Settings,
        *,
        film: dict,
        script: MotionScript,
        scene: Scene,
        scene_index: int,
        width: int,
        height: int,
        fps: int,
        assets: list[dict] | None,
        logo_path: str,
    ):
        self.scene = scene
        self.width = width
        self.height = height
        folder = settings.motion_dir / str(film.get("id") or "tmp") / ".render"
        folder.mkdir(parents=True, exist_ok=True)
        self.root = folder
        self.tmp = Path(
            tempfile.mkdtemp(prefix=f"scene_{scene_index}_{scene.id}_", dir=str(folder))
        )
        code_path = self.tmp / "scene.py"
        code_path.write_text(scene.code, encoding="utf-8")
        display, label = font_paths(settings, script.font)
        by_name, _by_id, summary = split_assets(assets)
        config = {
            "width": int(width),
            "height": int(height),
            "fps": int(fps),
            "duration": float(scene.duration),
            "frames": max(1, round(scene.duration * fps)),
            "code_path": str(code_path),
            "assets": by_name,
            "asset_list": summary,
            "palette": script.palette.model_dump(),
            "fonts": {"sans": str(display), "label": str(label)},
            "logo": str(Path(logo_path).resolve()) if logo_path and Path(logo_path).is_file() else None,
            "language": script.language,
            "title": script.title,
            "scene_id": scene.id,
            "mode": "stream",
        }
        config_path = self.tmp / "config.json"
        config_path.write_text(json.dumps(config), encoding="utf-8")
        self.timeout = max(
            30.0,
            float(getattr(settings, "motion_scene_timeout_s", 300.0)),
            float(scene.duration * fps) * 1.5 + 30.0,
        )
        self.timed_out = False
        self.tail: deque = deque(maxlen=40)
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "pehi.motion.custom_runner", str(config_path)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=runner_env(),
            cwd=str(self.tmp),
        )
        assert self.proc.stderr is not None
        stderr_text = io.TextIOWrapper(
            self.proc.stderr, encoding="utf-8", errors="replace"
        )
        self.reader = threading.Thread(
            target=_drain,
            args=(stderr_text, self.tail),
            name=f"pehi-motion-custom-{scene.id}",
            daemon=True,
        )
        self.reader.start()
        self.timer = threading.Timer(self.timeout, self._kill_on_timeout)
        self.timer.daemon = True
        self.timer.start()

    def _kill_on_timeout(self) -> None:
        self.timed_out = True
        if self.proc.poll() is None:
            self.proc.kill()

    def _error(self) -> str:
        if self.timed_out:
            return tr(
                "motion.custom_timeout",
                scene=self.scene.id,
                timeout=int(self.timeout),
            )
        lines = list(self.tail)[-6:]
        detail = " / ".join(lines)[:600] if lines else f"code {self.proc.returncode}"
        return tr("motion.custom_failed", scene=self.scene.id, detail=detail)

    def read_frame(self) -> np.ndarray:
        need = self.width * self.height * 3
        assert self.proc.stdout is not None
        chunks: list[bytes] = []
        remaining = need
        while remaining > 0:
            chunk = self.proc.stdout.read(remaining)
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        data = b"".join(chunks)
        if len(data) != need:
            self.timer.cancel()
            try:
                self.proc.wait(timeout=5)
            except Exception:
                self.proc.kill()
            self.reader.join(timeout=2)
            raise RenderError(self._error())
        return (
            np.frombuffer(data, dtype=np.uint8)
            .reshape(self.height, self.width, 3)
            .copy()
        )

    def finish(self) -> None:
        self.timer.cancel()
        try:
            if self.proc.stdout is not None:
                self.proc.stdout.close()
        except Exception:
            pass
        try:
            code = self.proc.wait(timeout=max(10.0, self.timeout))
        except Exception:
            self.proc.kill()
            code = self.proc.wait()
        self.reader.join(timeout=2)
        if code != 0 and not self.timed_out:
            raise RenderError(self._error())

    def abort(self) -> None:
        self.timer.cancel()
        try:
            if self.proc.poll() is None:
                self.proc.kill()
            self.proc.wait(timeout=5)
        except Exception:
            pass
        try:
            if self.proc.stdout is not None:
                self.proc.stdout.close()
        except Exception:
            pass
        self.reader.join(timeout=1)


def _audio_cues(
    script: MotionScript,
    *,
    audio_path: str | Path | None,
    assets_by_id: dict[str, dict],
) -> list[dict]:
    cues: list[dict] = []
    legacy = Path(str(audio_path)) if audio_path else None
    if legacy is not None and legacy.is_file():
        cues.append({"path": legacy, "at": 0.0, "gain_db": 0.0, "loop": True})
    assets_by_name = {
        str(asset.get("name") or ""): asset for asset in assets_by_id.values()
    }
    for cue in script.audio:
        asset = assets_by_id.get(cue.asset) or assets_by_name.get(cue.asset)
        path = Path(str(asset.get("path") or "")) if asset else Path("")
        if (
            asset is None
            or asset.get("kind") != "audio"
            or not path.is_file()
        ):
            raise RenderError(tr("motion.audio_asset_missing", asset=cue.asset))
        cues.append(
            {
                "path": path,
                "at": float(cue.at),
                "gain_db": float(cue.gain_db),
                "loop": bool(cue.loop),
            }
        )
    return cues


def _build_ffmpeg_command(
    settings: Settings,
    *,
    width: int,
    height: int,
    fps: int,
    duration: float,
    cues: list[dict],
    output: Path,
) -> list[str]:
    video_filter = (
        "scale=in_range=full:out_color_matrix=bt709:out_range=tv,setsar=1"
    )
    command = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{width}x{height}",
        "-r",
        str(fps),
        "-i",
        "pipe:0",
    ]
    for cue in cues:
        if cue["loop"]:
            command += ["-stream_loop", "-1"]
        command += ["-i", str(cue["path"])]
    if cues:
        parts = [f"[0:v]{video_filter}[vout]"]
        labels: list[str] = []
        for index, cue in enumerate(cues, start=1):
            delay = round(max(0.0, float(cue["at"])) * 1000)
            gain = f"{float(cue['gain_db']):.2f}"
            parts.append(
                f"[{index}:a]aresample=48000,aformat=channel_layouts=stereo,"
                f"atrim=0:{duration:.3f},asetpts=PTS-STARTPTS,"
                f"volume={gain}dB,adelay={delay}:all=1[a{index}]"
            )
            labels.append(f"[a{index}]")
        if len(labels) == 1:
            parts.append(
                f"{labels[0]}loudnorm=I=-15:TP=-1.5:LRA=11,aresample=48000[aout]"
            )
        else:
            parts.append(
                f"{''.join(labels)}amix=inputs={len(labels)}:normalize=0:"
                f"duration=longest,loudnorm=I=-15:TP=-1.5:LRA=11,"
                f"aresample=48000[aout]"
            )
        command += [
            "-filter_complex",
            ";".join(parts),
            "-map",
            "[vout]",
            "-map",
            "[aout]",
        ]
    else:
        command += ["-map", "0:v:0", "-vf", video_filter]
    command += [
        "-c:v",
        "libx264",
        "-preset",
        settings.render_preset,
        "-crf",
        str(min(int(settings.render_crf), 20)),
        "-pix_fmt",
        "yuv420p",
        "-profile:v",
        "high",
        "-level",
        "4.2",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-colorspace",
        "bt709",
    ]
    if cues:
        command += ["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"]
    else:
        command += ["-an"]
    command += [
        "-t",
        f"{duration:.3f}",
        "-movflags",
        "+faststart",
        "-max_muxing_queue_size",
        "1024",
        str(output),
    ]
    return command


def render_motion(
    settings: Settings,
    *,
    film: dict,
    script: MotionScript,
    audio_path: str | Path | None = None,
    assets: list[dict] | None = None,
    on_progress: Progress | None = None,
    size: tuple[int, int] | None = None,
    fps: int | None = None,
) -> dict:
    """Rend un film motion en MP4 et retourne ``{output_path, poster_path, duration}``."""
    if size is None:
        width, height = FORMATS.get(str(film.get("format") or "16:9"), FORMATS["16:9"])
    else:
        width, height = int(size[0]), int(size[1])
    if width < 16 or height < 16:
        raise RenderError(tr("motion.render_failed", detail="invalid size"))
    render_fps = int(fps or film.get("fps") or settings.motion_fps or 30)
    if render_fps not in (30, 60):
        render_fps = 30

    display_font, label_font = font_paths(settings, script.font)
    logo = None
    logo_path = str(film.get("logo_path") or "").strip()
    if logo_path and Path(logo_path).is_file():
        logo = load_logo(logo_path)
    palette = script.palette
    ctx = RenderContext(
        width=width,
        height=height,
        fps=render_fps,
        font=display_font,
        palette=palette,
        language=script.language,
        label_font=label_font,
        logo=logo,
    )
    try:
        drawers = [
            None if scene.template == "custom" else compile_scene(scene, ctx)
            for scene in script.scenes
        ]
    except Exception as exc:
        raise RenderError(tr("motion.render_failed", detail=str(exc)[:240])) from exc
    runners = [
        TransitionRunner(scene.transition, ctx) if index > 0 else None
        for index, scene in enumerate(script.scenes)
    ]

    # Découpage en images entières : la durée réelle est la somme des scènes.
    scene_frames = [max(1, round(scene.duration * render_fps)) for scene in script.scenes]
    starts: list[int] = []
    cursor = 0
    for count in scene_frames:
        starts.append(cursor)
        cursor += count
    total_frames = cursor
    duration = total_frames / render_fps

    motion_dir = settings.motion_dir
    motion_dir.mkdir(parents=True, exist_ok=True)
    film_id = str(film["id"])
    output = motion_dir / f"{film_id}.mp4"
    temp = motion_dir / f"{film_id}.tmp.mp4"
    poster = motion_dir / f"{film_id}.jpg"
    render_folder = motion_dir / film_id / ".render"

    _by_name, assets_by_id, _summary = split_assets(assets)
    try:
        cues = _audio_cues(script, audio_path=audio_path, assets_by_id=assets_by_id)
    except RenderError:
        raise
    command = _build_ffmpeg_command(
        settings,
        width=width,
        height=height,
        fps=render_fps,
        duration=duration,
        cues=cues,
        output=temp,
    )

    if on_progress:
        on_progress(0.01, tr("progress.motion_rendering"))

    try:
        process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
    except OSError as exc:
        raise RenderError(tr("motion.render_failed", detail=str(exc)[:200])) from exc

    tail: deque = deque(maxlen=10)
    assert process.stderr is not None
    stderr_text = io.TextIOWrapper(process.stderr, encoding="utf-8", errors="replace")
    reader = threading.Thread(
        target=_drain, args=(stderr_text, tail), name="pehi-motion-stderr", daemon=True
    )
    reader.start()

    surface = sk.Surface(width, height)
    canvas = surface.getCanvas()
    previous_plate: np.ndarray | None = None
    custom_stream: _CustomStream | None = None
    custom_scene = -1
    last_report = -1.0
    broken = False
    scene_index = 0
    assert process.stdin is not None

    def finish_custom() -> None:
        nonlocal custom_stream
        if custom_stream is not None:
            stream = custom_stream
            custom_stream = None
            stream.finish()

    try:
        for frame_index in range(total_frames):
            while (
                scene_index + 1 < len(starts)
                and frame_index >= starts[scene_index + 1]
            ):
                scene_index += 1
            scene = script.scenes[scene_index]
            if scene.template == "custom" and custom_scene != scene_index:
                finish_custom()
                custom_scene = scene_index
                custom_stream = _CustomStream(
                    settings,
                    film=film,
                    script=script,
                    scene=scene,
                    scene_index=scene_index,
                    width=width,
                    height=height,
                    fps=render_fps,
                    assets=assets,
                    logo_path=logo_path,
                )
            elif scene.template != "custom" and custom_scene != scene_index:
                finish_custom()
                custom_scene = scene_index

            local_frame = frame_index - starts[scene_index]
            local_t = local_frame / render_fps
            if scene.template == "custom":
                assert custom_stream is not None
                scene_plate = custom_stream.read_frame()
            else:
                assert drawers[scene_index] is not None
                drawers[scene_index].draw(canvas, local_t)
                scene_plate = np.ascontiguousarray(
                    surface.makeImageSnapshot().toarray()[..., :3]
                )

            plate = scene_plate
            runner = runners[scene_index]
            transition_frames = 0
            if runner is not None and scene.transition.type != "cut":
                transition_frames = round(scene.transition.duration * render_fps)
                transition_frames = max(
                    0, min(transition_frames, scene_frames[scene_index] // 2)
                )
            if (
                runner is not None
                and local_frame < transition_frames
                and previous_plate is not None
            ):
                progress = (local_frame + 1) / transition_frames
                plate = np.ascontiguousarray(
                    runner.apply(previous_plate, scene_plate, progress)[..., :3]
                )
            try:
                process.stdin.write(plate.tobytes())
            except (BrokenPipeError, OSError):
                broken = True
                break
            previous_plate = scene_plate
            ratio = (frame_index + 1) / total_frames
            if on_progress and (
                ratio - last_report >= 0.01 or frame_index == total_frames - 1
            ):
                last_report = ratio
                on_progress(0.02 + 0.93 * ratio, tr("progress.motion_rendering"))
        finish_custom()
    except Exception:
        if custom_stream is not None:
            custom_stream.abort()
            custom_stream = None
        try:
            process.kill()
            process.wait(timeout=5)
        except Exception:
            pass
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass
        shutil.rmtree(render_folder, ignore_errors=True)
        raise
    finally:
        try:
            process.stdin.close()
        except Exception:
            pass
    code = process.wait()
    reader.join(timeout=5)
    shutil.rmtree(render_folder, ignore_errors=True)

    if code != 0 or broken:
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass
        detail = " / ".join(list(tail)[-4:]) or f"code {code}"
        raise RenderError(tr("motion.render_failed", detail=detail[:400]))

    if not temp.is_file() or temp.stat().st_size < 1024:
        raise RenderError(tr("render.no_output"))
    temp.replace(output)

    try:
        grab_poster(
            output,
            poster,
            at=min(max(duration * 0.55, 0.4), max(0.1, duration - 0.15)),
        )
    except Exception as exc:  # le poster est un confort, pas un critère de succès
        log.warning("poster du film motion non généré : %s", exc)

    if on_progress:
        on_progress(1.0, tr("progress.motion_done"))
    return {
        "output_path": str(output),
        "poster_path": str(poster) if poster.is_file() else "",
        "duration": round(duration, 3),
    }


def render_preview(
    settings: Settings,
    *,
    film: dict,
    script: MotionScript,
    scene_index: int,
    t: float | None = None,
    assets: list[dict] | None = None,
    max_side: int = 960,
) -> bytes:
    """Rend une image PNG d'une scène (template ou code custom)."""
    if scene_index < 0 or scene_index >= len(script.scenes):
        raise RenderError(tr("motion.preview_bad_scene"))
    scene = script.scenes[scene_index]
    orig_w, orig_h = FORMATS.get(str(film.get("format") or "16:9"), FORMATS["16:9"])
    width, height = preview_dimensions(orig_w, orig_h, max_side=max_side)
    local_t = max(
        0.0,
        min(
            float(t) if t is not None else scene.duration * 0.6,
            max(0.001, scene.duration - 1.0 / 60.0),
        ),
    )
    if scene.template == "custom":
        fps = int(film.get("fps") or settings.motion_fps or 30)
        ok, error, frames = run_custom_test(
            settings,
            film=film,
            script=script,
            scene=scene,
            scene_index=scene_index,
            width=width,
            height=height,
            fps=fps,
            assets=assets,
            test_times=[local_t],
        )
        if not ok or not frames:
            raise RenderError(
                error or tr("motion.custom_failed", scene=scene.id, detail="")
            )
        return frames[0]
    display_font, label_font = font_paths(settings, script.font)
    logo_path = str(film.get("logo_path") or "").strip()
    logo = load_logo(logo_path) if logo_path and Path(logo_path).is_file() else None
    ctx = RenderContext(
        width=width,
        height=height,
        fps=int(film.get("fps") or settings.motion_fps or 30),
        font=display_font,
        palette=script.palette,
        language=script.language,
        label_font=label_font,
        logo=logo,
    )
    try:
        drawer = compile_scene(scene, ctx)
    except Exception as exc:
        raise RenderError(tr("motion.render_failed", detail=str(exc)[:240])) from exc
    surface = sk.Surface(width, height)
    drawer.draw(surface.getCanvas(), local_t)
    data = surface.makeImageSnapshot().encodeToData(sk.kPNG, 100)
    if not data:
        raise RenderError(tr("motion.preview_failed"))
    return bytes(data)
