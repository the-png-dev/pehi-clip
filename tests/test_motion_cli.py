"""CLI `pehi motion` en mode hors-ligne."""

from __future__ import annotations

from typer.testing import CliRunner

from pehi import repo
from pehi import worker as worker_mod
from pehi.cli import app
from pehi.db import connect


def _fake_render(settings, *, film, script, audio_path=None, on_progress=None, **kwargs):
    out = settings.motion_dir / f"{film['id']}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(b"\x00" * 2048)
    if on_progress:
        on_progress(1.0, "done")
    return {"output_path": str(out), "poster_path": "", "duration": script.total_duration}


def test_cli_motion_create_render_delete(tmp_path, monkeypatch):
    data = tmp_path / "data"
    monkeypatch.setenv("DATA_DIR", str(data))
    monkeypatch.setenv("DB_PATH", str(data / "pehi.sqlite"))
    monkeypatch.setenv("AI_PROVIDER", "mock")
    monkeypatch.setenv("PEHI_LANG", "en")
    monkeypatch.setattr(worker_mod.motion_render_mod, "render_motion", _fake_render)

    runner = CliRunner()
    result = runner.invoke(
        app,
        [
            "--db",
            str(data / "pehi.sqlite"),
            "motion",
            "create",
            "Un film de lancement pour la version deux avec un message clair.",
            "--format",
            "16:9",
            "--duration",
            "6",
            "--palette",
            "coral",
        ],
    )
    assert result.exit_code == 0, result.output
    conn = connect(data / "pehi.sqlite")
    try:
        films = repo.list_motion_films(conn)
        assert len(films) == 1
        film = films[0]
        film_id = film["id"]
        assert film["status"] == "planned"
        assert film["palette_id"] == "coral"
        assert film["format"] == "16:9"
        assert film["duration_s"] == 6.0
        assert film["script"]
    finally:
        conn.close()

    listed = runner.invoke(app, ["--db", str(data / "pehi.sqlite"), "motion", "list"])
    assert listed.exit_code == 0, listed.output
    assert film_id in listed.output

    shown = runner.invoke(app, ["--db", str(data / "pehi.sqlite"), "motion", "show", film_id])
    assert shown.exit_code == 0, shown.output
    assert "kinetic_title" in shown.output

    rendered = runner.invoke(
        app, ["--db", str(data / "pehi.sqlite"), "motion", "render", film_id]
    )
    assert rendered.exit_code == 0, rendered.output
    assert "mf_" in rendered.output
    conn = connect(data / "pehi.sqlite")
    try:
        assert repo.get_motion_film(conn, film_id)["status"] == "ready"
    finally:
        conn.close()

    deleted = runner.invoke(
        app, ["--db", str(data / "pehi.sqlite"), "motion", "delete", film_id]
    )
    assert deleted.exit_code == 0, deleted.output
    conn = connect(data / "pehi.sqlite")
    try:
        assert repo.get_motion_film(conn, film_id) is None
    finally:
        conn.close()
