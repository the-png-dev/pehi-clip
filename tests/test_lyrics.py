"""Studio Lyrics : timeline Whisper, styles, rendu ffmpeg, API et CLI."""

from __future__ import annotations

import io
import wave
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from pehi import repo
from pehi import worker as worker_mod
from pehi.api import create_app
from pehi.cli import app as cli_app
from pehi.db import connect
from pehi.lyrics import timeline as lyric_timeline
from pehi.lyrics.audio import waveform_peaks
from pehi.lyrics.models import LyricLine, LyricsScript
from pehi.lyrics.presets import STYLE_ORDER, style_preset
from pehi.lyrics.render import LyricsRenderer, analyze_audio, analyze_beats, render_lyrics
from pehi.models import Segment, Word
from pehi.motion.fonts import font_paths
from pehi.pipeline.ingest import ffprobe
from pehi.worker import process_until_done


def _wav_bytes(seconds: float = 1.4, rate: int = 48000) -> bytes:
    samples = (
        np.sin(2 * np.pi * 220 * np.arange(int(rate * seconds)) / rate) * 3500
    ).astype("<i2")
    stereo = np.stack((samples, samples), axis=1)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(stereo.tobytes())
    return buffer.getvalue()


def _write_wav(path: Path, seconds: float = 1.4) -> Path:
    path.write_bytes(_wav_bytes(seconds))
    return path


def _fake_segments() -> list[Segment]:
    return [
        Segment(
            idx=0,
            start=0.0,
            end=1.2,
            text="Hello world on the beat",
            words=[
                Word(w="Hello", start=0.05, end=0.35),
                Word(w="world", start=0.4, end=0.7),
                Word(w="on", start=0.75, end=0.85),
                Word(w="the", start=0.88, end=0.98),
                Word(w="beat", start=1.0, end=1.25),
            ],
        )
    ]


# ------------------------------------------------------------------- timeline
def test_segments_to_lines_cleans_and_splits():
    words = [
        Word(w="Bonjour", start=0.0, end=0.4),
        Word(w="le", start=0.4, end=0.55),
        Word(w="monde", start=0.55, end=0.9),
        Word(w=",", start=0.9, end=0.92),
        Word(w="c", start=0.95, end=1.05),
        Word(w="'est", start=1.05, end=1.2),
        Word(w="beau", start=1.2, end=1.5),
        Word(w=".", start=1.5, end=1.52),
        Word(w="Encore", start=3.0, end=3.4),
        Word(w="là", start=3.4, end=3.7),
    ]
    segments = [Segment(idx=0, start=0.0, end=4.0, text="peu importe", words=words)]
    lines = lyric_timeline.segments_to_lines(segments, max_words=4, max_chars=22)
    texts = [line.text for line in lines]
    assert texts[0] == "Bonjour le monde,"
    assert texts[1] == "c'est beau."
    assert texts[2] == "Encore là"
    assert lines[0].start == pytest.approx(0.0)
    assert lines[1].words[0].text == "c'est"
    # Silent gap: the second sentence starts its own line.
    assert lines[2].start == pytest.approx(3.0)
    for line in lines:
        assert line.end > line.start
        assert line.words


def test_segments_to_lines_falls_back_to_segment_text_when_no_words():
    segments = [Segment(idx=0, start=1.0, end=3.0, text="Une deux trois")]  # no words
    lines = lyric_timeline.segments_to_lines(segments, max_words=2, max_chars=20)
    assert [line.text for line in lines] == ["Une deux", "trois"]
    assert lines[0].start == pytest.approx(1.0)
    assert lines[-1].end == pytest.approx(3.0)


def test_retime_script_keeps_word_timings_when_text_is_unchanged():
    script = LyricsScript(
        title="Test",
        style="viral",
        duration=4.0,
        lines=[LyricLine(text="Hello world", start=1.0, end=2.0)],
    )
    original = script.lines[0].words
    assert len(original) == 2
    f0 = (original[0].start - 1.0) / 1.0
    updated = lyric_timeline.retime_script(
        script,
        [{"text": "Hello world", "start": 1.5, "end": 2.5}],
        title="Test",
        style="viral",
        duration=4.0,
    )
    words = updated.lines[0].words
    assert [word.text for word in words] == ["Hello", "world"]
    assert words[0].start == pytest.approx(1.5 + f0, abs=0.01)
    assert words[-1].end == pytest.approx(2.5, abs=0.01)

    changed = lyric_timeline.retime_script(
        script,
        [{"text": "Hello big world", "start": 0.5, "end": 2.0}],
        title="Test",
        style="viral",
        duration=4.0,
    )
    texts = [word.text for word in changed.lines[0].words]
    assert texts == ["Hello", "big", "world"]
    assert changed.lines[0].words[0].start == pytest.approx(0.5, abs=0.02)
    assert changed.lines[0].words[-1].end == pytest.approx(2.0, abs=0.01)


def test_script_rejects_unknown_style():
    with pytest.raises(ValueError):
        LyricsScript(title="x", style="nope", lines=[])


def test_sequences_normalize_and_remap_lines():
    assert lyric_timeline.normalize_sequences(
        [{"start": -2, "end": 1}, {"start": 1.02, "end": 3}], 10
    ) == [{"start": 0.0, "end": 3.0}]
    assert lyric_timeline.normalize_sequences([{"start": 0, "end": 10}], 10) == []
    assert lyric_timeline.normalize_sequences("bad", 10) == []
    assert lyric_timeline.normalize_sequences([{"start": 5, "end": 5.1}], 10) == []
    assert lyric_timeline.sequences_duration([{"start": 1, "end": 3}, {"start": 6, "end": 7}], 10) == 3.0
    assert lyric_timeline.sequences_duration([], 10) == 10.0

    script = LyricsScript(
        title="Coupes",
        style="viral",
        duration=10.0,
        lines=[
            LyricLine(text="Hello world", start=1.0, end=3.0),
            LyricLine(text="Second line", start=5.0, end=7.0),
        ],
    )
    cut = lyric_timeline.apply_sequences(
        script, [{"start": 1.5, "end": 3.5}, {"start": 5.2, "end": 6.5}], 10.0
    )
    assert cut.duration == pytest.approx(3.3)
    assert [line.text for line in cut.lines] == ["Hello world", "Second line"]
    assert cut.lines[0].start == pytest.approx(0.0)
    assert cut.lines[1].start == pytest.approx(2.0)
    assert cut.lines[1].end == pytest.approx(3.3)
    # Empty sequence list means the whole track is kept unchanged.
    full = lyric_timeline.apply_sequences(script, [], 10.0)
    assert full.duration == pytest.approx(10.0)
    assert len(full.lines) == 2


# --------------------------------------------------------------------- rendu
@pytest.mark.parametrize("style", STYLE_ORDER)
def test_each_lyric_style_draws_animated_frames(settings, tmp_path, style):
    audio = _write_wav(tmp_path / "beat.wav", 1.2)
    envelope = analyze_audio(audio, 1.2, 30)
    bpm, beats = analyze_beats(audio, 1.2, 30)
    script = LyricsScript(
        title="Style test",
        duration=1.2,
        style=style,
        lines=[
            LyricLine(text="Hello world tonight", start=0.05, end=0.6),
            LyricLine(text="Second line", start=0.7, end=1.1),
        ],
    )
    display, label = font_paths(settings, style_preset(style)["font"])
    renderer = LyricsRenderer(
        script=script,
        width=240,
        height=240,
        fps=30,
        font=display,
        label_font=label,
        envelope=envelope,
        beats=beats,
        bpm=bpm,
    )
    frames = []
    for t in (0.08, 0.3, 0.62, 1.02):
        frame = renderer.draw(t)
        assert frame.shape == (240, 240, 3)
        assert frame.dtype == np.uint8
        assert int(frame.std()) > 1
        frames.append(frame.astype(np.int16))
    assert not np.array_equal(frames[0], frames[2])
    assert not np.array_equal(frames[2], frames[3])


def test_render_lyrics_writes_mp4_with_audio_and_poster(settings, tmp_path):
    audio = _write_wav(tmp_path / "song.wav", 1.4)
    script = LyricsScript(
        title="Rendu test",
        duration=1.4,
        style="viral",
        lines=[
            LyricLine(text="Hello world", start=0.1, end=0.65),
            LyricLine(text="On the beat", start=0.7, end=1.3),
        ],
    )
    progress: list[float] = []
    result = render_lyrics(
        settings,
        lyric={"id": "lv_render_test", "format": "9:16", "fps": 30},
        script=script,
        audio_path=audio,
        size=(180, 320),
        fps=30,
        on_progress=lambda ratio, _message: progress.append(ratio),
    )
    output = Path(result["output_path"])
    poster = Path(result["poster_path"])
    assert output.is_file() and output.stat().st_size > 1024
    assert poster.is_file()
    assert result["duration"] == pytest.approx(1.4, abs=0.05)
    assert progress and progress[-1] == 1.0
    assert all(b >= a for a, b in zip(progress, progress[1:], strict=False))
    info = ffprobe(output)
    streams = {stream.get("codec_type"): stream for stream in info.get("streams", [])}
    assert streams["video"]["codec_name"] == "h264"
    assert int(streams["video"]["width"]) == 180
    assert int(streams["video"]["height"]) == 320
    assert streams["audio"]["codec_name"] == "aac"
    assert float(info["format"]["duration"]) == pytest.approx(1.4, abs=0.1)


def test_render_lyrics_with_sequences_concatenates_and_remaps(settings, tmp_path):
    audio = _write_wav(tmp_path / "song.wav", 2.4)
    script = LyricsScript(
        title="Coupes",
        duration=2.4,
        style="neon",
        lines=[
            LyricLine(text="Hello world", start=0.1, end=0.9),
            LyricLine(text="Second line", start=1.2, end=2.0),
        ],
    )
    result = render_lyrics(
        settings,
        lyric={"id": "lv_seq_test", "format": "1:1", "fps": 30},
        script=script,
        audio_path=audio,
        sequences=[{"start": 0.1, "end": 0.8}, {"start": 1.3, "end": 2.0}],
        size=(160, 160),
        fps=30,
    )
    assert result["duration"] == pytest.approx(1.4, abs=0.05)
    info = ffprobe(Path(result["output_path"]))
    assert float(info["format"]["duration"]) == pytest.approx(1.4, abs=0.1)
    assert not list(settings.lyrics_dir.glob(".lv_seq_test.render-audio.wav"))

    # Waveform peaks are normalized between 0 and 1.
    peaks = waveform_peaks(audio, points=80)
    assert len(peaks) == 80
    assert all(0.0 <= value <= 1.0 for value in peaks)
    assert max(peaks) > 0.5


# ----------------------------------------------------------------------- API
@pytest.fixture
def client(settings):
    application = create_app(settings, start_worker=False)
    return TestClient(application)


def _fake_transcribe(_settings, _audio, *, duration, language=None, on_progress=None):
    if on_progress:
        on_progress(0.5, "half")
        on_progress(1.0, "done")
    return _fake_segments(), "en"


def _fake_render(
    settings_arg, *, lyric, script, audio_path=None, sequences=None, on_progress=None, **kwargs
):
    applied = script
    selected = lyric_timeline.normalize_sequences(sequences or [], script.duration)
    if selected:
        applied = lyric_timeline.apply_sequences(script, selected, script.duration)
    out = settings_arg.lyrics_dir / f"{lyric['id']}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(b"\x00" * 2048)
    poster = settings_arg.lyrics_dir / f"{lyric['id']}.jpg"
    poster.write_bytes(b"\xff\xd8\xff\xd9")
    if on_progress:
        on_progress(0.5, "half")
        on_progress(1.0, "done")
    return {
        "output_path": str(out),
        "poster_path": str(poster),
        "duration": applied.duration,
        "bpm": 120.0,
    }


def test_lyric_api_full_lifecycle(client, settings, monkeypatch):
    monkeypatch.setattr(worker_mod.transcribe_mod, "transcribe", _fake_transcribe)
    monkeypatch.setattr(worker_mod.lyric_render_mod, "render_lyrics", _fake_render)

    created = client.post(
        "/api/lyrics",
        data={
            "title": "Ma chanson",
            "style": "neon",
            "format": "9:16",
            "fps": "30",
            "language": "fr",
            "start_s": "0",
            "end_s": "0",
            "auto_render": "true",
        },
        files={"file": ("song.wav", _wav_bytes(1.4), "audio/wav")},
    )
    assert created.status_code == 201, created.text
    payload = created.json()
    lyric = payload["lyric"]
    job = payload["job"]
    lyric_id = lyric["id"]
    assert lyric["status"] == "queued"
    assert lyric["style"] == "neon"
    assert lyric["format"] == "9:16"
    assert lyric["duration_s"] == pytest.approx(1.4, abs=0.05)
    assert job["kind"] == "lyrics_transcribe"
    assert job["lyric_id"] == lyric_id

    done = process_until_done(settings, job_id=job["id"])
    assert done["status"] == "done", done.get("error")
    data = client.get(f"/api/lyrics/{lyric_id}").json()
    assert data["lyric"]["script"]["lines"][0]["text"] == "Hello world on the"
    assert data["lyric"]["script"]["lines"][1]["text"] == "beat"
    assert data["lyric"]["line_count"] == 2
    assert data["lyric"]["word_count"] == 5
    assert data["lyric"]["status"] == "rendering"
    assert data["job"]["kind"] == "lyrics_render"

    rendered = process_until_done(settings, job_id=data["job"]["id"])
    assert rendered["status"] == "done", rendered.get("error")
    data = client.get(f"/api/lyrics/{lyric_id}").json()
    assert data["lyric"]["status"] == "ready"
    assert data["lyric"]["output_url"] == f"/api/lyrics/{lyric_id}/file"
    assert data["lyric"]["poster_url"] == f"/api/lyrics/{lyric_id}/poster"
    assert client.get(f"/api/lyrics/{lyric_id}/file").status_code == 200
    assert client.get(f"/api/lyrics/{lyric_id}/poster").status_code == 200
    assert client.get(f"/api/lyrics/{lyric_id}/audio").status_code == 200

    # Manual line edit: keeps word timings, marks the video as planned.
    patched = client.patch(
        f"/api/lyrics/{lyric_id}",
        json={
            "lines": [
                {"text": "Hello world on the beat", "start": 0.1, "end": 1.3},
            ]
        },
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["lyric"]["status"] == "planned"
    words = patched.json()["lyric"]["script"]["lines"][0]["words"]
    assert len(words) == 5
    assert words[0]["start"] >= 0.1
    assert words[-1]["end"] <= 1.3

    # Style + format change update the script and still require a render.
    patched = client.patch(
        f"/api/lyrics/{lyric_id}", json={"style": "aura", "format": "1:1", "title": "Nouveau"}
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["lyric"]["style"] == "aura"
    assert patched.json()["lyric"]["script"]["style"] == "aura"
    assert patched.json()["lyric"]["script"]["title"] == "Nouveau"
    assert patched.json()["lyric"]["status"] == "planned"

    # Sequences to keep: the stored script stays full-length, render_duration shrinks.
    seq_patched = client.patch(
        f"/api/lyrics/{lyric_id}",
        json={"sequences": [{"start": 0.9, "end": 0.4}, {"start": 0.1, "end": 0.5}, {"start": 0.8, "end": 1.2}]},
    )
    assert seq_patched.status_code == 422
    seq_patched = client.patch(
        f"/api/lyrics/{lyric_id}",
        json={"sequences": [{"start": 0.8, "end": 1.2}, {"start": 0.1, "end": 0.5}]},
    )
    assert seq_patched.status_code == 200, seq_patched.text
    seq_lyric = seq_patched.json()["lyric"]
    assert seq_lyric["status"] == "planned"
    assert seq_lyric["sequences"] == [{"start": 0.1, "end": 0.5}, {"start": 0.8, "end": 1.2}]
    assert seq_lyric["render_duration"] == pytest.approx(0.8, abs=0.01)
    assert seq_lyric["script"]["lines"][0]["text"] == "Hello world on the beat"  # full script kept

    waveform = client.get(f"/api/lyrics/{lyric_id}/waveform?points=80")
    assert waveform.status_code == 200
    assert len(waveform.json()["peaks"]) == 80

    again = client.post(f"/api/lyrics/{lyric_id}/render")
    assert again.status_code == 200
    done = process_until_done(settings, job_id=again.json()["job"]["id"])
    assert done["status"] == "done", done.get("error")
    ready = client.get(f"/api/lyrics/{lyric_id}").json()["lyric"]
    assert ready["status"] == "ready"
    assert ready["duration"] == pytest.approx(0.8, abs=0.05)
    assert ready["render_duration"] == pytest.approx(0.8, abs=0.01)

    # Back to the whole track.
    whole = client.patch(f"/api/lyrics/{lyric_id}", json={"sequences": []})
    assert whole.status_code == 200
    assert whole.json()["lyric"]["sequences"] == []
    assert whole.json()["lyric"]["render_duration"] == pytest.approx(1.4, abs=0.05)

    # Re-transcription rebuilds the lines from Whisper.
    retranscribe = client.post(f"/api/lyrics/{lyric_id}/transcribe")
    assert retranscribe.status_code == 200
    assert retranscribe.json()["job"]["kind"] == "lyrics_transcribe"
    done = process_until_done(settings, job_id=retranscribe.json()["job"]["id"])
    assert done["status"] == "done", done.get("error")
    assert client.get(f"/api/lyrics/{lyric_id}").json()["lyric"]["status"] == "planned"

    listed = client.get("/api/lyrics").json()["lyrics"]
    assert [item["id"] for item in listed] == [lyric_id]
    settings_payload = client.get("/api/settings").json()["lyrics"]
    assert len(settings_payload["styles"]) == 7
    assert settings_payload["defaults"]["format"] == "9:16"
    assert settings_payload["max_audio_mb"] == 80

    deleted = client.delete(f"/api/lyrics/{lyric_id}")
    assert deleted.status_code == 200
    assert client.get(f"/api/lyrics/{lyric_id}").status_code == 404
    assert client.get("/api/lyrics").json()["lyrics"] == []


def test_lyric_api_validation_and_manual_lines(client, settings, monkeypatch):
    monkeypatch.setattr(worker_mod.lyric_render_mod, "render_lyrics", _fake_render)
    bad_style = client.post(
        "/api/lyrics",
        data={"style": "unknown", "format": "9:16", "fps": "30"},
        files={"file": ("song.wav", _wav_bytes(1.2), "audio/wav")},
    )
    assert bad_style.status_code == 400
    assert client.get("/api/lyrics").json()["lyrics"] == []

    bad_suffix = client.post(
        "/api/lyrics",
        data={"style": "viral", "format": "9:16", "fps": "30"},
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert bad_suffix.status_code == 400

    # Optional initial sequence: the whole audio is still transcribed and kept for the studio.
    monkeypatch.setattr(worker_mod.transcribe_mod, "transcribe", _fake_transcribe)
    initial = client.post(
        "/api/lyrics",
        data={
            "title": "Extrait initial",
            "style": "viral",
            "format": "9:16",
            "fps": "30",
            "start_s": "0.2",
            "end_s": "0.9",
        },
        files={"file": ("song.wav", _wav_bytes(1.4), "audio/wav")},
    )
    assert initial.status_code == 201, initial.text
    initial_lyric = initial.json()["lyric"]
    assert initial_lyric["duration_s"] == pytest.approx(1.4, abs=0.05)
    assert initial_lyric["sequences"] == [{"start": 0.2, "end": 0.9}]
    assert initial_lyric["render_duration"] == pytest.approx(0.7, abs=0.01)
    initial_done = process_until_done(settings, job_id=initial.json()["job"]["id"])
    assert initial_done["status"] == "done", initial_done.get("error")
    # Cancel/render job created by auto_render may still be queued: render is faked.
    monkeypatch.setattr(worker_mod.lyric_render_mod, "render_lyrics", _fake_render)
    data = client.get(f"/api/lyrics/{initial_lyric['id']}").json()
    if data.get("job") and data["job"]["status"] == "queued":
        process_until_done(settings, job_id=data["job"]["id"])
    assert client.delete(f"/api/lyrics/{initial_lyric['id']}").status_code == 200

    # Let transcription fail (no speech) then write the lyrics manually.
    def _no_speech(*_args, **_kwargs):
        raise worker_mod.TranscribeError("no speech detected in the video")

    monkeypatch.setattr(worker_mod.transcribe_mod, "transcribe", _no_speech)
    created = client.post(
        "/api/lyrics",
        data={"title": "Manuel", "style": "viral", "format": "9:16", "fps": "30"},
        files={"file": ("song.wav", _wav_bytes(1.2), "audio/wav")},
    )
    assert created.status_code == 201, created.text
    lyric_id = created.json()["lyric"]["id"]
    done = process_until_done(settings, job_id=created.json()["job"]["id"])
    assert done["status"] == "failed"
    failed = client.get(f"/api/lyrics/{lyric_id}").json()["lyric"]
    assert failed["status"] == "failed"
    assert "no lyrics" in failed["error"].lower()

    manual = client.patch(
        f"/api/lyrics/{lyric_id}",
        json={"lines": [{"text": "Écrit à la main", "start": 0.2, "end": 1.0}]},
    )
    assert manual.status_code == 200, manual.text
    assert manual.json()["lyric"]["status"] == "planned"
    assert manual.json()["lyric"]["script"]["lines"][0]["words"][0]["text"] == "Écrit"

    started = client.post(f"/api/lyrics/{lyric_id}/render")
    assert started.status_code == 200
    done = process_until_done(settings, job_id=started.json()["job"]["id"])
    assert done["status"] == "done", done.get("error")
    assert client.get(f"/api/lyrics/{lyric_id}").json()["lyric"]["status"] == "ready"


# ----------------------------------------------------------------------- CLI
def test_cli_lyrics_create_render_delete(tmp_path, monkeypatch):
    data = tmp_path / "data"
    monkeypatch.setenv("DATA_DIR", str(data))
    monkeypatch.setenv("DB_PATH", str(data / "pehi.sqlite"))
    monkeypatch.setenv("AI_PROVIDER", "mock")
    monkeypatch.setenv("PEHI_LANG", "en")
    monkeypatch.setattr(worker_mod.transcribe_mod, "transcribe", _fake_transcribe)
    monkeypatch.setattr(worker_mod.lyric_render_mod, "render_lyrics", _fake_render)
    audio = _write_wav(tmp_path / "song.wav", 1.4)

    runner = CliRunner()
    result = runner.invoke(
        cli_app,
        [
            "--db",
            str(data / "pehi.sqlite"),
            "lyrics",
            "create",
            str(audio),
            "--title",
            "CLI lyrics",
            "--style",
            "aura",
            "--format",
            "1:1",
        ],
    )
    assert result.exit_code == 0, result.output
    conn = connect(data / "pehi.sqlite")
    try:
        rows = repo.list_lyric_videos(conn)
        assert len(rows) == 1
        lyric_id = rows[0]["id"]
        assert rows[0]["status"] == "ready"
        assert rows[0]["style"] == "aura"
        assert rows[0]["format"] == "1:1"
        assert rows[0]["title"] == "CLI lyrics"
        assert Path(rows[0]["output_path"]).is_file()
    finally:
        conn.close()

    listed = runner.invoke(cli_app, ["--db", str(data / "pehi.sqlite"), "lyrics", "list"])
    assert listed.exit_code == 0, listed.output
    assert lyric_id in listed.output

    shown = runner.invoke(cli_app, ["--db", str(data / "pehi.sqlite"), "lyrics", "show", lyric_id])
    assert shown.exit_code == 0, shown.output
    assert "Hello world" in shown.output

    deleted = runner.invoke(cli_app, ["--db", str(data / "pehi.sqlite"), "lyrics", "delete", lyric_id])
    assert deleted.exit_code == 0, deleted.output
    conn = connect(data / "pehi.sqlite")
    try:
        assert repo.get_lyric_video(conn, lyric_id) is None
    finally:
        conn.close()
