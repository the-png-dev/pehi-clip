"""Scènes Cinetic custom, assets, mixage audio, aperçu et plan IA complet."""

from __future__ import annotations

import io
import wave
from pathlib import Path

import numpy as np
import pytest
import skia as sk
from fastapi.testclient import TestClient
from pydantic import ValidationError

from pehi import worker as worker_mod
from pehi.api import create_app
from pehi.config import AiConfig
from pehi.errors import RenderError
from pehi.motion import plan as plan_mod
from pehi.motion.custom import run_custom_test, validate_custom_script
from pehi.motion.models import AudioCue, MotionScript, Scene, Transition
from pehi.motion.palettes import palette_colors
from pehi.motion.plan import normalize_script_payload
from pehi.motion.render import render_motion, render_preview
from pehi.pipeline.ingest import ffprobe
from pehi.worker import process_until_done

CODE_OK = '''import numpy as np

def render_frame(t, i, ctx):
    frame = np.zeros((ctx.height, ctx.width, 3), dtype=np.uint8)
    frame[:, :, 1] = min(255, int(40 + 180 * t / max(ctx.duration, 0.01)))
    return frame
'''


def _wav_bytes(seconds: float = 0.6, rate: int = 48000, freq: float = 220.0) -> bytes:
    samples = (
        np.sin(2 * np.pi * freq * np.arange(int(rate * seconds)) / rate) * 4000
    ).astype("<i2")
    stereo = np.stack((samples, samples), axis=1)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(stereo.tobytes())
    return buffer.getvalue()


def _png_bytes(width: int = 64, height: int = 64) -> bytes:
    surface = sk.Surface(width, height)
    surface.getCanvas().clear(0xFF4EDEA3)
    return bytes(surface.makeImageSnapshot().encodeToData(sk.kPNG, 100))


def test_custom_scene_model_validation():
    ok = Scene(template="custom", duration=2, code=CODE_OK)
    assert ok.template == "custom" and "render_frame" in ok.code
    with pytest.raises(ValidationError):
        Scene(template="custom", duration=2, code="")
    with pytest.raises(ValidationError):
        Scene(template="custom", duration=2, code="def render_frame(:\n pass")
    with pytest.raises(ValidationError):
        Scene(template="custom", duration=2, code="x = 1\n")
    with pytest.raises(ValidationError):
        Scene(template="custom", duration=2, code="def frame(t, i, ctx):\n    return None\n" + "x = 1\n" * 20000)
    assert Scene(template="custom", duration=0.5, code=CODE_OK).duration == 0.5
    assert AudioCue(asset="ma_1", at=1.2, gain_db=-3, loop=True).loop is True
    with pytest.raises(ValidationError):
        AudioCue(asset="", at=0)


def test_motion_script_limits_and_audio_cues():
    scenes = [
        Scene(template="custom", duration=2, code=CODE_OK) for _ in range(12)
    ]
    script = MotionScript(title="Douze", scenes=scenes, audio=[AudioCue(asset="ma_1")])
    assert len(script.scenes) == 12 and script.audio[0].asset == "ma_1"
    with pytest.raises(ValidationError):
        MotionScript(
            title="Trop",
            scenes=[Scene(template="custom", duration=2, code=CODE_OK) for _ in range(13)],
        )


def test_normalize_preserves_code_and_filters_audio_assets():
    payload = {
        "title": "Cinetic",
        "font": "geist",
        "scenes": [
            {"template": "python", "duration": 1.5, "code": CODE_OK},
            {"template": "kinetic_title", "duration": 1.5, "text": "Bonjour"},
        ],
        "audio": [
            {"asset": "sfx_1", "at": 0.5, "gain_db": -4, "loop": False},
            {"asset": "missing", "at": 0},
            {"asset": "image_1", "at": 0},
            {"asset": "music-name", "at": 0, "loop": True},
        ],
    }
    assets = [
        {"id": "sfx_1", "name": "hit.wav", "kind": "audio"},
        {"id": "image_1", "name": "shot.png", "kind": "image"},
        {"id": "music_1", "name": "music-name", "kind": "audio"},
    ]
    script = normalize_script_payload(
        payload,
        title_fallback="T",
        language="fr",
        target_duration=4.0,
        assets=assets,
    )
    assert script.font == "geist"
    assert script.scenes[0].template == "custom"
    assert script.scenes[0].code == CODE_OK.strip()
    cues = [(cue.asset, cue.at, cue.loop) for cue in script.audio]
    assert cues == [("sfx_1", 0.5, False), ("music_1", 0.0, True)]
    # Le mode templates refuse le code custom.
    templates_only = normalize_script_payload(
        payload, title_fallback="T", language="fr", allow_custom=False
    )
    assert templates_only.scenes[0].template == "kinetic_title"


def test_custom_runner_valid_error_and_timeout(settings, tmp_path):
    palette = palette_colors("midnight")
    script = MotionScript(
        title="Test custom",
        palette={"id": "midnight", **palette},
        scenes=[
            Scene(id="c1", template="custom", duration=1.0, code=CODE_OK),
            Scene(
                id="c2",
                template="custom",
                duration=1.0,
                code="def render_frame(t, i, ctx):\n    raise RuntimeError('boom custom')\n",
            ),
            Scene(
                id="c3",
                template="custom",
                duration=1.0,
                code="import time\ndef render_frame(t, i, ctx):\n    time.sleep(2)\n    return None\n",
            ),
        ],
    )
    film = {"id": "mf_custom_runner", "format": "16:9", "fps": 30}
    ok, error, frames = run_custom_test(
        settings,
        film=film,
        script=script,
        scene=script.scenes[0],
        width=160,
        height=90,
        fps=30,
        test_times=[0.2, 0.6],
    )
    assert ok and not error and len(frames) == 2
    assert frames[0].startswith(b"\x89PNG")
    bad_ok, bad_error, _ = run_custom_test(
        settings,
        film=film,
        script=script,
        scene=script.scenes[1],
        width=160,
        height=90,
        fps=30,
    )
    assert not bad_ok and "boom custom" in bad_error
    timed_ok, timed_error, _ = run_custom_test(
        settings,
        film=film,
        script=script,
        scene=script.scenes[2],
        width=160,
        height=90,
        fps=30,
        timeout=1.0,
    )
    assert not timed_ok
    assert "timed out" in timed_error.lower() or "délai" in timed_error.lower()
    assert validate_custom_script(settings, film=film, script=script) != ""


def test_preview_builtin_and_custom(settings):
    script = MotionScript(
        title="Preview",
        palette={"id": "midnight", **palette_colors("midnight")},
        scenes=[
            Scene(id="s1", template="kinetic_title", duration=1.0, text="Aperçu"),
            Scene(id="c1", template="custom", duration=1.0, code=CODE_OK),
        ],
    )
    film = {"id": "mf_preview", "format": "16:9", "fps": 30}
    builtin = render_preview(settings, film=film, script=script, scene_index=0, t=0.5)
    custom = render_preview(settings, film=film, script=script, scene_index=1, t=0.5)
    assert builtin.startswith(b"\x89PNG") and custom.startswith(b"\x89PNG")
    assert builtin != custom
    with pytest.raises(RenderError):
        render_preview(settings, film=film, script=script, scene_index=5)


def test_plan_motion_repairs_invalid_custom_code(settings, monkeypatch):
    calls: list[str] = []

    class FakeClient:
        def __init__(self, settings_arg, config):
            pass

        def chat_json(self, system, user, *, max_tokens=1600, temperature=0.4):
            calls.append(user)
            if len(calls) == 1:
                return {
                    "title": "Test",
                    "language": "fr",
                    "scenes": [
                        {
                            "template": "custom",
                            "duration": 4,
                            "code": "def nope(t, i, ctx):\n    return None\n",
                        }
                    ],
                }
            return {
                "title": "Test",
                "language": "fr",
                "font": "geist",
                "scenes": [
                    {"template": "custom", "duration": 4, "code": CODE_OK},
                ],
            }

    monkeypatch.setattr(plan_mod, "AiClient", FakeClient)
    config = AiConfig(
        provider="custom",
        base_url="http://127.0.0.1:9",
        model="fake",
        api_key="",
        session_header=False,
        effort=None,
    )
    film = {
        "id": "mf_plan_custom",
        "title": "Test",
        "brief": "Un brief suffisamment long pour un film Cinetic.",
        "language": "fr",
        "format": "16:9",
        "duration_s": 4.0,
        "fps": 30,
        "mode": "cinetic",
    }
    script = plan_mod.plan_motion(settings, film=film, ai_config=config)
    assert len(calls) == 2
    assert "It was rejected" in calls[1]
    assert script.scenes[0].template == "custom"
    assert script.scenes[0].code == CODE_OK.strip()
    # En mode templates, le code custom n'est pas autorisé.
    calls.clear()
    call_count = {"n": 0}

    class TemplateClient:
        def __init__(self, settings_arg, config):
            pass

        def chat_json(self, system, user, *, max_tokens=1600, temperature=0.4):
            call_count["n"] += 1
            assert "CUSTOM SCENES" not in system
            return {
                "title": "T",
                "language": "fr",
                "scenes": [
                    {"template": "custom", "duration": 4, "code": CODE_OK},
                ],
            }

    monkeypatch.setattr(plan_mod, "AiClient", TemplateClient)
    script = plan_mod.plan_motion(
        settings, film={**film, "mode": "templates"}, ai_config=config
    )
    assert call_count["n"] == 1
    assert all(scene.template != "custom" for scene in script.scenes)


@pytest.mark.slow
def test_render_custom_scene_with_transition_and_audio_cues(settings, tmp_path):
    music = tmp_path / "music.wav"
    music.write_bytes(_wav_bytes(0.8, freq=110.0))
    sfx = tmp_path / "hit.wav"
    sfx.write_bytes(_wav_bytes(0.2, freq=880.0))
    assets = [
        {
            "id": "ma_music",
            "motion_id": "mf_cue_render",
            "name": "music.wav",
            "kind": "audio",
            "path": str(music),
        },
        {
            "id": "ma_sfx",
            "motion_id": "mf_cue_render",
            "name": "hit.wav",
            "kind": "audio",
            "path": str(sfx),
        },
    ]
    script = MotionScript(
        title="Custom + audio",
        palette={"id": "midnight", **palette_colors("midnight")},
        audio=[
            AudioCue(asset="ma_music", at=0, loop=True),
            AudioCue(asset="ma_sfx", at=0.6, gain_db=-6),
        ],
        scenes=[
            Scene(id="c1", template="custom", duration=1.0, code=CODE_OK),
            Scene(
                id="s2",
                template="kinetic_title",
                duration=1.0,
                text="Après",
                transition=Transition(type="bands", duration=0.3),
            ),
        ],
    )
    film = {"id": "mf_cue_render", "format": "16:9", "fps": 30}
    result = render_motion(
        settings,
        film=film,
        script=script,
        assets=assets,
        size=(320, 180),
    )
    output = Path(result["output_path"])
    info = ffprobe(output)
    streams = {item["codec_type"]: item for item in info.get("streams", [])}
    assert streams["video"]["codec_name"] == "h264"
    assert streams["audio"]["codec_name"] == "aac"
    assert float(info["format"]["duration"]) == pytest.approx(2.0, abs=0.15)
    # Une cue pointant un asset inconnu échoue clairement.
    broken = script.model_copy(
        update={"audio": [AudioCue(asset="ma_missing", at=0)]}
    )
    with pytest.raises(RenderError):
        render_motion(
            settings,
            film={"id": "mf_missing_cue", "format": "16:9", "fps": 30},
            script=broken,
            assets=assets,
            size=(160, 90),
        )


def test_api_assets_preview_and_mode(settings, monkeypatch):
    app = create_app(settings, start_worker=False)
    client = TestClient(app)
    body = {
        "brief": "Un film Cinetic avec médias et scènes sur mesure pour le test.",
        "format": "16:9",
        "duration_s": 6,
        "fps": 30,
        "mode": "cinetic",
        "auto_plan": False,
    }
    created = client.post("/api/motion", json=body)
    assert created.status_code == 201, created.text
    film = created.json()["film"]
    assert film["mode"] == "cinetic"
    film_id = film["id"]

    # Upload image
    image = client.post(
        f"/api/motion/{film_id}/assets",
        files={"file": ("shot one.png", _png_bytes(), "image/png")},
    )
    assert image.status_code == 201, image.text
    asset = image.json()["asset"]
    assert asset["name"] == "shot-one.png"
    assert asset["kind"] == "image" and asset["width"] == 64 and asset["height"] == 64
    # Nom dupliqué → suffixe unique
    duplicate = client.post(
        f"/api/motion/{film_id}/assets",
        files={"file": ("shot one.png", _png_bytes(), "image/png")},
    )
    assert duplicate.status_code == 201
    assert duplicate.json()["asset"]["name"] == "shot-one-2.png"
    # Upload audio
    audio = client.post(
        f"/api/motion/{film_id}/assets",
        files={"file": ("music.wav", _wav_bytes(0.4), "audio/wav")},
    )
    assert audio.status_code == 201, audio.text
    audio_asset = audio.json()["asset"]
    assert audio_asset["kind"] == "audio" and audio_asset["duration"] > 0
    # Refus
    bad_suffix = client.post(
        f"/api/motion/{film_id}/assets",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert bad_suffix.status_code == 400
    bad_image = client.post(
        f"/api/motion/{film_id}/assets",
        files={"file": ("fake.png", b"not an image", "image/png")},
    )
    assert bad_image.status_code == 400
    bad_video = client.post(
        f"/api/motion/{film_id}/assets",
        files={"file": ("fake.mp4", b"not a video", "video/mp4")},
    )
    assert bad_video.status_code == 400
    # Lecture
    served = client.get(f"/api/motion/{film_id}/assets/{asset['id']}")
    assert served.status_code == 200
    assert served.headers["content-type"].startswith("image/png")
    ranged = client.get(f"/api/motion/{film_id}/assets/{audio_asset['id']}")
    assert ranged.status_code == 200
    assert ranged.headers["content-type"].startswith("audio/")
    detail = client.get(f"/api/motion/{film_id}")
    assert detail.status_code == 200
    assert len(detail.json()["assets"]) == 3

    # Script avec scène custom + cue audio valide
    script = {
        "title": "Cinetic test",
        "language": "fr",
        "font": "geist",
        "palette": {"id": "midnight", **palette_colors("midnight")},
        "audio": [{"asset": audio_asset["id"], "at": 0.5, "gain_db": -3, "loop": False}],
        "scenes": [{"id": "c1", "template": "custom", "duration": 6, "code": CODE_OK}],
    }
    patched = client.patch(f"/api/motion/{film_id}", json={"script": script})
    assert patched.status_code == 200, patched.text
    assert patched.json()["script"]["audio"][0]["asset"] == audio_asset["id"]
    # Cue vers asset inconnu / non audio → 422
    bad_script = dict(script)
    bad_script["audio"] = [{"asset": asset["id"], "at": 0, "gain_db": 0, "loop": False}]
    rejected = client.patch(f"/api/motion/{film_id}", json={"script": bad_script})
    assert rejected.status_code == 422
    # Aperçu PNG (custom)
    preview = client.get(f"/api/motion/{film_id}/preview?scene=0&t=1.0")
    assert preview.status_code == 200, preview.text
    assert preview.headers["content-type"] == "image/png"
    assert preview.content.startswith(b"\x89PNG")
    assert client.get(f"/api/motion/{film_id}/preview?scene=9").status_code == 400
    # Supprimer l'asset audio nettoie les cues
    deleted = client.delete(f"/api/motion/{film_id}/assets/{audio_asset['id']}")
    assert deleted.status_code == 200
    remaining = client.get(f"/api/motion/{film_id}").json()["film"]
    assert remaining["script"]["audio"] == []
    # Mode templates accepté aussi
    patch_mode = client.patch(f"/api/motion/{film_id}", json={"mode": "templates"})
    assert patch_mode.status_code == 200
    assert patch_mode.json()["mode"] == "templates"


def test_worker_render_passes_assets(settings, monkeypatch):
    captured: dict = {}

    def fake_render(settings_arg, *, film, script, audio_path=None, assets=None, on_progress=None, **kw):
        captured["assets"] = assets or []
        out = settings_arg.motion_dir / f"{film['id']}.mp4"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"\x00" * 2048)
        return {"output_path": str(out), "poster_path": "", "duration": script.total_duration}

    monkeypatch.setattr(worker_mod.motion_render_mod, "render_motion", fake_render)
    app = create_app(settings, start_worker=False)
    client = TestClient(app)
    film = client.post(
        "/api/motion",
        json={
            "brief": "Un film Cinetic avec un média pour vérifier le passage des assets.",
            "format": "16:9",
            "duration_s": 6,
            "mode": "cinetic",
            "auto_plan": False,
        },
    ).json()["film"]
    client.post(
        f"/api/motion/{film['id']}/assets",
        files={"file": ("shot.png", _png_bytes(), "image/png")},
    )
    script = {
        "title": "Assets",
        "language": "fr",
        "palette": {"id": "midnight", **palette_colors("midnight")},
        "scenes": [{"id": "s1", "template": "kinetic_title", "duration": 6, "text": "Salut"}],
    }
    assert client.patch(f"/api/motion/{film['id']}", json={"script": script}).status_code == 200
    rendered = client.post(f"/api/motion/{film['id']}/render")
    assert rendered.status_code == 200
    assert process_until_done(settings, job_id=rendered.json()["job"]["id"])["status"] == "done"
    assert captured["assets"] and captured["assets"][0]["name"] == "shot.png"
