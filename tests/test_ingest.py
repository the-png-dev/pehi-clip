"""Import : métadonnées, audio, poster, sans déplacer le fichier source."""

from __future__ import annotations

from pathlib import Path

from pehi import repo
from pehi.pipeline import ingest


def test_ingest_prepare_les_fichiers(settings, conn, sample_video: Path) -> None:
    project = repo.create_project(
        conn,
        title="Import",
        source_kind="file",
        source_path=str(sample_video),
        language="fr",
    )
    meta = ingest.ingest(settings, project)

    video = Path(meta["video_path"])
    assert video.is_symlink()
    assert video.resolve() == sample_video.resolve()
    assert Path(meta["audio_path"]).is_file()
    assert Path(meta["poster_path"]).is_file()
    assert 11.5 <= meta["duration"] <= 12.5
    assert (meta["width"], meta["height"]) == (640, 360)
    assert meta["fps"] > 25


def test_probe_refuse_un_fichier_sans_video(settings, tmp_path: Path) -> None:
    import subprocess

    audio = tmp_path / "audio.m4a"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=duration=2", str(audio)],
        check=True,
    )
    try:
        ingest.probe_media(audio)
    except ingest.MediaError as exc:
        assert "video stream" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("un fichier audio seul doit être refusé")
