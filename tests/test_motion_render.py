"""Rendu motion : templates, transitions et sortie ffmpeg."""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np
import pytest
import skia as sk

from pehi.errors import RenderError
from pehi.motion.fonts import font_path, font_paths
from pehi.motion.models import MotionPalette, MotionScript, Scene, Transition
from pehi.motion.palettes import palette_colors
from pehi.motion.render import load_logo, render_motion
from pehi.motion.templates import RenderContext, compile_scene
from pehi.motion.transitions import TransitionRunner
from pehi.pipeline.ingest import ffprobe

TEMPLATES = (
    "kinetic_title",
    "brand",
    "exchange",
    "roll",
    "stat",
    "passing_words",
    "end_card",
)


def _context(settings, width=320, height=180) -> RenderContext:
    palette = MotionPalette(**palette_colors("coral"))
    return RenderContext(
        width=width,
        height=height,
        fps=30,
        font=font_path(settings),
        palette=palette,
        language="fr",
    )


def _scene_for(template: str) -> Scene:
    duration = 2.0
    if template == "kinetic_title":
        return Scene(
            id="s",
            template=template,
            duration=duration,
            kicker="Nouveau",
            text="Une idée claire.",
            subtext="En deux secondes.",
            emphasis=["idée"],
        )
    if template == "brand":
        return Scene(
            id="s",
            template=template,
            duration=duration,
            kicker="Terminal de négoce agro",
            text="NÉGOCEX",
            emphasis=[],
        )
    if template == "exchange":
        return Scene(
            id="s",
            template=template,
            duration=duration,
            text="Vous avez le temps ?",
            subtext="T'as le temps ?",
        )
    if template == "roll":
        return Scene(
            id="s",
            template=template,
            duration=duration,
            text="Trois idées",
            lines=["Une seule scène.", "Un seul mouvement."],
        )
    if template == "stat":
        return Scene(
            id="s",
            template=template,
            duration=duration,
            kicker="Résultat",
            text="×3",
            subtext="plus vite à publier",
        )
    if template == "passing_words":
        return Scene(
            id="s",
            template=template,
            duration=duration,
            kicker="Toujours lisible",
            text="Une seule ligne",
            lines=["idée", "preuve", "rythme", "silence"],
        )
    return Scene(
        id="s",
        template=template,
        duration=duration,
        kicker="Disponible",
        text="Pehi-Clip",
        subtext="Des clips qui tiennent debout.",
    )


@pytest.mark.parametrize("template", TEMPLATES)
def test_each_template_draws_animated_frames(settings, template):
    ctx = _context(settings)
    scene = _scene_for(template)
    drawer = compile_scene(scene, ctx)
    surface = sk.Surface(ctx.width, ctx.height)
    frames = []
    for fraction in (0.05, 0.45, 0.9):
        drawer.draw(surface.getCanvas(), scene.duration * fraction)
        array = surface.makeImageSnapshot().toarray()
        assert array.shape == (ctx.height, ctx.width, 4)
        rgb = array[..., :3].astype(np.int16)
        frames.append(rgb)
        # La scène n'est pas un aplat : le fond et/ou le texte varient.
        assert int(rgb.std()) > 0.5
    # Deux instants différents ne produisent pas exactement la même image.
    assert not np.array_equal(frames[0], frames[2])


def test_short_canvas_and_long_text_do_not_crash(settings):
    ctx = _context(settings, width=180, height=320)
    scene = Scene(
        template="kinetic_title",
        duration=2.0,
        kicker="Un kicker long pour un cadre étroit",
        text="Un texte vraiment très long qui doit se replier proprement sans déborder du cadre",
        subtext="Sous-texte tout aussi bavard que le titre principal.",
        emphasis=["jamais"],
        ground="grid",
    )
    drawer = compile_scene(scene, ctx)
    surface = sk.Surface(ctx.width, ctx.height)
    drawer.draw(surface.getCanvas(), 0.6)
    array = surface.makeImageSnapshot().toarray()
    assert array.shape == (320, 180, 4)


@pytest.mark.parametrize(
    "kind", ["cut", "resolution_cut", "bands", "seam", "matte", "rack"]
)
def test_transitions_endpoints_and_shape(settings, kind):
    ctx = _context(settings)
    runner = TransitionRunner(Transition(type=kind, duration=0.4), ctx)
    rng = np.random.default_rng(7)
    first = rng.integers(0, 255, (ctx.height, ctx.width, 3), dtype=np.uint8)
    second = rng.integers(0, 255, (ctx.height, ctx.width, 3), dtype=np.uint8)
    at_zero = runner.apply(first, second, 0.0)
    assert np.array_equal(at_zero, first)
    at_one = runner.apply(first, second, 1.0)
    assert np.array_equal(at_one, second)
    middle = runner.apply(first, second, 0.5)
    assert middle.shape == first.shape
    assert middle.dtype == np.uint8
    if kind not in ("cut",):
        assert not np.array_equal(middle, first)
        assert not np.array_equal(middle, second)


def _write_wav(path: Path, seconds: float = 2.0, rate: int = 48000) -> Path:
    samples = (np.sin(2 * np.pi * 220 * np.arange(int(rate * seconds)) / rate) * 4000).astype(
        "<i2"
    )
    stereo = np.stack((samples, samples), axis=1)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(stereo.tobytes())
    return path


@pytest.mark.slow
def test_render_motion_writes_mp4_with_audio_and_poster(settings, tmp_path):
    script = MotionScript(
        title="Test rendu",
        palette=MotionPalette(**palette_colors("midnight")),
        scenes=[
            Scene(
                id="s1",
                template="kinetic_title",
                duration=1.2,
                kicker="Nouveau",
                text="Une idée claire.",
                subtext="En deux secondes.",
                emphasis=["idée"],
            ),
            Scene(
                id="s2",
                template="end_card",
                duration=1.2,
                text="Pehi",
                subtext="Fait maison.",
                transition=Transition(type="bands", duration=0.4),
            ),
        ],
    )
    music = _write_wav(tmp_path / "music.wav")
    progress: list[float] = []
    result = render_motion(
        settings,
        film={"id": "mf_render_test", "format": "16:9", "fps": 30},
        script=script,
        audio_path=music,
        size=(320, 180),
        on_progress=lambda ratio, _message: progress.append(ratio),
    )
    output = Path(result["output_path"])
    poster = Path(result["poster_path"])
    assert output.is_file() and output.stat().st_size > 1024
    assert poster.is_file()
    assert result["duration"] == pytest.approx(2.4, abs=0.05)
    assert progress and progress[-1] == 1.0
    assert all(b >= a for a, b in zip(progress, progress[1:], strict=False))

    info = ffprobe(output)
    streams = {stream.get("codec_type"): stream for stream in info.get("streams", [])}
    assert streams["video"]["codec_name"] == "h264"
    assert int(streams["video"]["width"]) == 320
    assert int(streams["video"]["height"]) == 180
    assert streams["audio"]["codec_name"] == "aac"
    assert float(info["format"]["duration"]) == pytest.approx(2.4, abs=0.1)


def test_brand_and_end_card_use_logo_and_geist_fonts(settings, tmp_path):
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="48" height="46" viewBox="0 0 48 46">'
        '<path fill="#4edea3" d="M8 0h24l-6 14h10L14 46l6-20H4z"/></svg>'
    )
    logo_path = tmp_path / "logo.svg"
    logo_path.write_text(svg, encoding="utf-8")
    logo = load_logo(logo_path)
    assert logo.width() > 0 and logo.height() > 0
    display, label = font_paths(settings, "geist")
    assert display.name == "Geist.ttf" and label.name == "JetBrainsMono.ttf"
    ctx = RenderContext(
        width=960,
        height=540,
        fps=30,
        font=display,
        palette=MotionPalette(**palette_colors("midnight")),
        language="fr",
        label_font=label,
        logo=logo,
    )
    surface = sk.Surface(ctx.width, ctx.height)
    for template, scene in (
        (
            "brand",
            Scene(
                id="s",
                template="brand",
                duration=2.0,
                kicker="Terminal de négoce agro",
                text="NÉGOCEX",
            ),
        ),
        (
            "end_card",
            Scene(
                id="s",
                template="end_card",
                duration=2.0,
                kicker="negocex.app",
                text="NÉGOCEX",
                subtext="Données citées, jamais devinées.",
            ),
        ),
    ):
        drawer = compile_scene(scene, ctx)
        frames = []
        for fraction in (0.1, 0.5, 0.95):
            drawer.draw(surface.getCanvas(), scene.duration * fraction)
            array = surface.makeImageSnapshot().toarray()[..., :3].astype(np.int16)
            assert array.std() > 1
            frames.append(array)
        assert not np.array_equal(frames[0], frames[2])
        # Le mint du logo est bien présent dans l'image.
        mint = (frames[2][..., 0] < 120) & (frames[2][..., 1] > 180) & (frames[2][..., 2] > 120)
        assert mint.any(), template


def test_load_logo_rejects_invalid_file(settings, tmp_path):
    bad = tmp_path / "logo.svg"
    bad.write_text("<not-svg/>", encoding="utf-8")
    with pytest.raises(RenderError):
        load_logo(bad)
    with pytest.raises(RenderError):
        load_logo(tmp_path / "missing.png")


def test_render_motion_reports_missing_font(settings):
    settings.motion_font = "/nope/does-not-exist.ttf"
    script = MotionScript(
        title="x",
        scenes=[Scene(template="kinetic_title", duration=2, text="Salut")],
    )
    with pytest.raises(RenderError):
        render_motion(
            settings,
            film={"id": "mf_font", "format": "16:9", "fps": 30},
            script=script,
            size=(160, 90),
        )
