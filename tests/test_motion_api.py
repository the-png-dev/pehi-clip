"""API, file de travaux et worker du Studio Motion."""

from __future__ import annotations

import io
import wave

import numpy as np
import pytest
from fastapi.testclient import TestClient

from pehi import jobs, repo
from pehi import worker as worker_mod
from pehi.api import create_app
from pehi.db import connect
from pehi.worker import process_until_done


def _wav_bytes(seconds: float = 1.0, rate: int = 48000) -> bytes:
    samples = (np.sin(2 * np.pi * 220 * np.arange(int(rate * seconds)) / rate) * 3000).astype(
        "<i2"
    )
    stereo = np.stack((samples, samples), axis=1)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(stereo.tobytes())
    return buffer.getvalue()


@pytest.fixture
def client(settings):
    app = create_app(settings, start_worker=False)
    return TestClient(app)


def _fake_render(settings_arg, *, film, script, audio_path=None, on_progress=None, **kwargs):
    out = settings_arg.motion_dir / f"{film['id']}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(b"\x00" * 2048)
    poster = settings_arg.motion_dir / f"{film['id']}.jpg"
    poster.write_bytes(b"\xff\xd8\xff\xd9")
    if on_progress:
        on_progress(0.5, "half")
        on_progress(1.0, "done")
    return {
        "output_path": str(out),
        "poster_path": str(poster),
        "duration": script.total_duration,
    }


def _create(client, **overrides):
    body = {
        "brief": "Un film de huit secondes pour lancer la version deux de l'outil.",
        "format": "16:9",
        "duration_s": 8,
        "fps": 30,
        "palette_id": "coral",
        "language": "fr",
    }
    body.update(overrides)
    return client.post("/api/motion", json=body)


def test_settings_exposes_motion_catalog(client):
    response = client.get("/api/settings")
    assert response.status_code == 200
    motion = response.json()["motion"]
    assert [item["id"] for item in motion["formats"]] == ["16:9", "9:16", "1:1"]
    assert motion["fps"] == [30, 60]
    assert len(motion["templates"]) == 8
    assert [item["id"] for item in motion["fonts"]] == ["inter", "geist"]
    assert all(item["label"] and item["description"] for item in motion["templates"])
    assert len(motion["palettes"]) == 6
    assert [item["id"] for item in motion["transitions"]] == [
        "cut",
        "resolution_cut",
        "bands",
        "seam",
        "matte",
        "rack",
    ]
    assert motion["defaults"]["duration_s"] == 18.0
    assert motion["max_audio_mb"] == 25


def test_create_validation(client, settings):
    assert _create(client, brief="trop court").status_code == 422
    assert _create(client, duration_s=1).status_code == 422
    assert _create(client, duration_s=99).status_code == 400
    assert _create(client, format="21:9").status_code == 422
    assert _create(client, palette_id="nope").status_code == 400
    assert _create(client, fps=25).status_code == 422
    assert _create(client, source_project_id="p_missing").status_code == 404
    # Sans IA auto, le film existe en brouillon et aucun job n'est créé.
    created = _create(client, auto_plan=False)
    assert created.status_code == 201
    data = created.json()
    assert data["job"] is None
    assert data["film"]["status"] == "draft"
    assert data["film"]["title"].startswith("Un film de huit secondes")
    assert data["film"]["script"] is None


def test_full_motion_lifecycle(client, settings, monkeypatch):
    monkeypatch.setattr(worker_mod.motion_render_mod, "render_motion", _fake_render)

    created = _create(client, duration_s=8, palette_id="coral")
    assert created.status_code == 201
    payload = created.json()
    film = payload["film"]
    job = payload["job"]
    assert film["status"] == "planning"
    assert job["kind"] == "motion_plan"
    assert job["motion_id"] == film["id"]
    assert job["project_id"] is None

    done = process_until_done(settings, job_id=job["id"])
    assert done["status"] == "done", done.get("error")

    response = client.get(f"/api/motion/{film['id']}")
    assert response.status_code == 200
    data = response.json()
    film = data["film"]
    assert film["status"] == "planned"
    assert film["script"]["palette"]["id"] == "coral"
    assert film["total_duration"] == 8.0
    assert 2 <= len(film["script"]["scenes"]) <= 8
    script = film["script"]

    # Édition du titre, du script et de la palette.
    script["scenes"][0]["text"] = "Nouveau titre."
    script["scenes"][0]["emphasis"] = ["Nouveau"]
    script["palette"] = {
        "id": "sage",
        "ground": "#101010",
        "ink": "#FFFFFF",
        "accent": "#FF0000",
    }
    patched = client.patch(
        f"/api/motion/{film['id']}",
        json={"title": "Titre édité", "script": script},
    )
    assert patched.status_code == 200, patched.text
    edited = patched.json()
    assert edited["title"] == "Titre édité"
    assert edited["palette_id"] == "sage"
    assert edited["script"]["scenes"][0]["text"] == "Nouveau titre."
    assert edited["script"]["palette"]["ground"] == "#101010"

    # Script invalide refusé proprement (422) sans écraser l'existant.
    bad = dict(edited["script"])
    bad["scenes"] = [dict(bad["scenes"][0])]
    bad["scenes"][0].update({"template": "exchange", "text": "Une seule", "subtext": ""})
    rejected = client.patch(f"/api/motion/{film['id']}", json={"script": bad})
    assert rejected.status_code == 422
    assert client.get(f"/api/motion/{film['id']}").json()["film"]["script"]["scenes"][0][
        "text"
    ] == "Nouveau titre."

    # Logo : upload SVG valide, refus des contenus invalides, suppression.
    svg_logo = b'<svg xmlns="http://www.w3.org/2000/svg" width="48" height="46"><rect width="48" height="46" fill="#4edea3"/></svg>'
    logo_upload = client.post(
        f"/api/motion/{film['id']}/logo",
        files={"file": ("logo.svg", svg_logo, "image/svg+xml")},
    )
    assert logo_upload.status_code == 200, logo_upload.text
    logo_film = logo_upload.json()["film"]
    assert logo_film["has_logo"] is True
    assert logo_film["logo_url"] == f"/api/motion/{film['id']}/logo"
    logo_get = client.get(logo_film["logo_url"])
    assert logo_get.status_code == 200
    assert logo_get.headers["content-type"].startswith("image/svg+xml")
    assert logo_get.content == svg_logo
    assert client.post(
        f"/api/motion/{film['id']}/logo",
        files={"file": ("logo.txt", b"<svg/>", "text/plain")},
    ).status_code == 400
    assert client.post(
        f"/api/motion/{film['id']}/logo",
        files={"file": ("logo.svg", b"not an svg", "image/svg+xml")},
    ).status_code == 400
    assert client.post(
        f"/api/motion/{film['id']}/logo",
        files={"file": ("logo.png", b"not a png", "image/png")},
    ).status_code == 400
    # Le logo SVG valide précédent reste en place après un rejet.
    assert client.get(f"/api/motion/{film['id']}").json()["film"]["has_logo"] is True

    # Musique : upload valide, remplacement, refus des formats/contenus invalides.
    uploaded = client.post(
        f"/api/motion/{film['id']}/audio",
        files={"file": ("music.wav", _wav_bytes(1.0), "audio/wav")},
    )
    assert uploaded.status_code == 200, uploaded.text
    assert uploaded.json()["film"]["has_audio"] is True
    audio_get = client.get(f"/api/motion/{film['id']}/audio")
    assert audio_get.status_code == 200
    assert audio_get.headers["content-type"].startswith("audio/")
    wrong_suffix = client.post(
        f"/api/motion/{film['id']}/audio",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert wrong_suffix.status_code == 400
    wrong_content = client.post(
        f"/api/motion/{film['id']}/audio",
        files={"file": ("fake.mp3", b"not really audio", "audio/mpeg")},
    )
    assert wrong_content.status_code == 400
    # L'audio valide précédent n'a pas été perdu.
    assert client.get(f"/api/motion/{film['id']}").json()["film"]["has_audio"] is True

    # Régénération avec instruction (mock).
    planned = client.post(
        f"/api/motion/{film['id']}/plan", json={"instruction": "Plus court"}
    )
    assert planned.status_code == 200
    plan_job = planned.json()["job"]
    assert plan_job["kind"] == "motion_plan"
    assert plan_job["payload"]["instruction"] == "Plus court"
    assert process_until_done(settings, job_id=plan_job["id"])["status"] == "done"
    regenerated = client.get(f"/api/motion/{film['id']}").json()["film"]
    assert regenerated["status"] == "planned"
    assert abs(regenerated["total_duration"] - 8.0) <= 0.1

    # Rendu : verrouillage pendant le rendu, puis sortie prête.
    rendered = client.post(f"/api/motion/{film['id']}/render")
    assert rendered.status_code == 200
    render_job = rendered.json()["job"]
    assert render_job["kind"] == "motion_render"
    assert rendered.json()["film"]["status"] == "rendering"

    assert client.patch(f"/api/motion/{film['id']}", json={"title": "x"}).status_code == 409
    assert client.post(f"/api/motion/{film['id']}/plan", json={}).status_code == 409
    assert client.post(f"/api/motion/{film['id']}/render").status_code == 409
    assert client.post(
        f"/api/motion/{film['id']}/audio",
        files={"file": ("music.wav", _wav_bytes(1.0), "audio/wav")},
    ).status_code == 409

    result = process_until_done(settings, job_id=render_job["id"])
    assert result["status"] == "done", result.get("error")
    ready = client.get(f"/api/motion/{film['id']}").json()["film"]
    assert ready["status"] == "ready"
    assert ready["output_url"] == f"/api/motion/{film['id']}/file"
    assert ready["poster_url"] == f"/api/motion/{film['id']}/poster"
    assert ready["duration"] == 8.0
    assert ready["rendered_at"]
    file_response = client.get(ready["output_url"])
    assert file_response.status_code == 200
    assert file_response.headers["content-type"] == "video/mp4"
    poster_response = client.get(ready["poster_url"])
    assert poster_response.status_code == 200

    listed = client.get("/api/motion").json()["films"]
    assert [item["id"] for item in listed] == [film["id"]]

    # Retirer la musique ou le logo marque le film comme à re-rendre.
    removed = client.delete(f"/api/motion/{film['id']}/audio")
    assert removed.status_code == 200
    assert removed.json()["film"]["has_audio"] is False
    assert removed.json()["film"]["status"] == "planned"
    removed_logo = client.delete(f"/api/motion/{film['id']}/logo")
    assert removed_logo.status_code == 200
    assert removed_logo.json()["film"]["has_logo"] is False
    assert removed_logo.json()["film"]["status"] == "planned"

    deleted = client.delete(f"/api/motion/{film['id']}")
    assert deleted.status_code == 200
    assert client.get(f"/api/motion/{film['id']}").status_code == 404
    assert client.get("/api/motion").json()["films"] == []
    assert not (settings.motion_dir / f"{film['id']}.mp4").exists()


def test_audio_too_large_is_rejected(client, settings):
    film = _create(client, auto_plan=False).json()["film"]
    settings.motion_audio_max_mb = 1
    big = b"RIFF" + b"\x00" * (1_100_000)
    response = client.post(
        f"/api/motion/{film['id']}/audio",
        files={"file": ("huge.wav", big, "audio/wav")},
    )
    assert response.status_code == 413
    assert client.get(f"/api/motion/{film['id']}").json()["film"]["has_audio"] is False


def test_worker_render_failure_marks_film_failed(client, settings, monkeypatch):
    def broken_render(*args, **kwargs):
        raise RuntimeError("boom motion")

    monkeypatch.setattr(worker_mod.motion_render_mod, "render_motion", broken_render)
    film = _create(client, auto_plan=False).json()["film"]
    script = {
        "title": "Test",
        "language": "en",
        "palette": {"id": "midnight", "ground": "#0A0E1A", "ink": "#F5F2EA", "accent": "#4C7DFF"},
        "scenes": [{"id": "s1", "template": "kinetic_title", "duration": 4, "text": "Hello"}],
    }
    patched = client.patch(f"/api/motion/{film['id']}", json={"script": script})
    assert patched.status_code == 200, patched.text
    # Le script est trop court pour le minimum configuré (4 s est accepté).
    rendered = client.post(f"/api/motion/{film['id']}/render")
    if rendered.status_code != 200:
        # Si la durée min est > 4, on ajuste la scène en conséquence.
        script["scenes"][0]["duration"] = 6
        client.patch(f"/api/motion/{film['id']}", json={"script": script})
        rendered = client.post(f"/api/motion/{film['id']}/render")
    assert rendered.status_code == 200
    result = process_until_done(settings, job_id=rendered.json()["job"]["id"])
    assert result["status"] == "failed"
    failed = client.get(f"/api/motion/{film['id']}").json()["film"]
    assert failed["status"] == "failed"
    assert "boom motion" in failed["error"]


def test_jobs_migration_adds_motion_id_and_nullable_project(tmp_path):
    db_path = tmp_path / "old.sqlite"
    conn = connect(db_path)
    conn.execute(
        "INSERT INTO projects (id, title, created_at, updated_at) VALUES ('p1', 'Projet', 't', 't')"
    )
    conn.execute("DROP TABLE jobs")
    conn.executescript(
        """
        CREATE TABLE jobs (
            id          TEXT PRIMARY KEY,
            kind        TEXT NOT NULL,
            project_id  TEXT NOT NULL,
            clip_id     TEXT NOT NULL DEFAULT '',
            status      TEXT NOT NULL DEFAULT 'queued',
            stage       TEXT NOT NULL DEFAULT '',
            progress    REAL NOT NULL DEFAULT 0,
            message     TEXT NOT NULL DEFAULT '',
            payload     TEXT NOT NULL DEFAULT '{}',
            attempts    INTEGER NOT NULL DEFAULT 0,
            error       TEXT NOT NULL DEFAULT '',
            created_at  TEXT NOT NULL,
            started_at  TEXT NOT NULL DEFAULT '',
            finished_at TEXT NOT NULL DEFAULT '',
            FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
        );
        CREATE INDEX idx_jobs_status ON jobs(status, created_at);
        INSERT INTO jobs (id, kind, project_id, status, created_at)
        VALUES ('j_old', 'analyze', 'p1', 'done', 't');
        """
    )
    conn.close()

    migrated = connect(db_path)
    columns = {row["name"]: row for row in migrated.execute("PRAGMA table_info(jobs)")}
    assert "motion_id" in columns
    assert columns["project_id"]["notnull"] == 0
    old = migrated.execute("SELECT project_id FROM jobs WHERE id = 'j_old'").fetchone()
    assert old["project_id"] == "p1"

    film = repo.create_motion_film(
        migrated, title="T", brief="Un brief assez long pour un film motion.", language="en"
    )
    job = jobs.enqueue(migrated, kind="motion_plan", motion_id=film["id"])
    assert job["motion_id"] == film["id"]
    assert job["project_id"] is None
    assert jobs.active_motion_job(migrated, film["id"])["kind"] == "motion_plan"
    migrated.close()
