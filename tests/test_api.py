"""API HTTP : import, lecture vidéo par plage, passages et clips."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pehi import repo
from pehi.api import create_app
from pehi.db import connect
from pehi.models import Criteria, MomentCandidate
from pehi.pipeline.select import resolve_candidate


@pytest.fixture
def client(settings):
    application = create_app(settings, start_worker=False)
    with TestClient(application) as test_client:
        yield test_client


@pytest.fixture
def project(client, sample_video: Path) -> dict:
    payload = sample_video.read_bytes()
    response = client.post(
        "/api/projects",
        data={"title": "Démo", "language": "fr"},
        files={"file": ("sample.mp4", payload, "video/mp4")},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_health_et_settings(client) -> None:
    health = client.get("/api/health")
    assert health.status_code == 200
    body = health.json()
    assert body["ok"] is True
    assert body["ffmpeg"] is True
    assert body["ai"]["provider"] == "mock"
    assert body["ai"]["configured"] is True

    settings = client.get("/api/settings").json()
    assert "9:16" in settings["aspects"]
    assert "impact" in settings["subtitle_presets"]
    assert "karaoke" in settings["subtitle_animations"]
    assert "halo" in settings["subtitle_highlights"]
    assert "middle" in settings["subtitle_positions"]
    preset_ids = {item["id"] for item in settings["subtitle_presets_detail"]}
    assert {"impact", "hormozi", "karaoke", "neon", "vivid"} <= preset_ids
    assert all(item["label"] and item["description"] for item in settings["subtitle_presets_detail"])


def test_import_cree_un_projet_et_un_travail(project) -> None:
    body = project
    assert body["project"]["title"] == "Démo"
    assert body["project"]["status"] == "queued"
    assert body["project"]["video_url"].endswith("/video")
    assert body["job"]["kind"] == "analyze"
    assert body["job"]["status"] == "queued"


def test_liste_des_projets(client, project) -> None:
    listing = client.get("/api/projects").json()
    assert listing["stats"]["projects"] == 1
    assert listing["stats"]["moments"] == 0
    assert listing["projects"][0]["id"] == project["project"]["id"]


def test_import_refuse_deux_sources(client) -> None:
    response = client.post(
        "/api/projects",
        data={"title": "X", "source_url": "https://example.com/v"},
        files={"file": ("a.mp4", b"1234", "video/mp4")},
    )
    assert response.status_code == 400


def test_import_refuse_un_lien_invalide(client) -> None:
    response = client.post("/api/projects", data={"source_url": "ftp://exemple"})
    assert response.status_code == 400


def test_flux_video_par_plage(client, project) -> None:
    url = project["project"]["video_url"]
    response = client.get(url, headers={"Range": "bytes=0-99"})
    assert response.status_code == 206
    assert len(response.content) == 100
    assert response.headers["content-range"].startswith("bytes 0-99/")


def test_transcription_passages_et_clip(client, project, settings, segments) -> None:
    project_id = project["project"]["id"]
    conn = __import__("pehi.db", fromlist=["connect"]).connect(settings.db_path, check_same_thread=False)
    try:
        repo.insert_segments(conn, project_id, segments)
        candidate = MomentCandidate(
            title="Le diplôme ne garantit rien",
            quote=segments[0].text,
            criteria=Criteria(controverse=9, emotion=7, reaction=8, originality=6, autonomy=8, informative=5),
            justification="Remise en question d'une croyance.",
        )
        moment = resolve_candidate(candidate, segments, settings)
        assert moment is not None
        repo.replace_moments(conn, project_id, [moment])
        repo.set_progress(conn, project_id, status="ready", stage="Prêt", progress=1.0)
        moment_id = repo.list_moments(conn, project_id)[0]["id"]
    finally:
        conn.close()

    transcript = client.get(f"/api/projects/{project_id}/transcript").json()
    assert transcript["total"] == len(segments)

    detail = client.get(f"/api/projects/{project_id}").json()
    assert detail["project"]["status"] == "ready"
    assert len(detail["moments"]) == 1
    assert detail["moments"][0]["score"] > 50
    assert detail["moments"][0]["start_clock"]

    patched = client.patch(f"/api/moments/{moment_id}", json={"selected": False})
    assert patched.status_code == 200
    assert patched.json()["selected"] is False

    created = client.post(
        f"/api/projects/{project_id}/clips",
        json={"moment_id": moment_id, "aspect": "9:16", "auto_render": False},
    )
    assert created.status_code == 201, created.text
    clip = created.json()["clip"]
    assert clip["status"] == "draft"
    assert clip["title"].startswith("Le diplôme")
    assert clip["style"]["subtitle_preset"]

    updated = client.patch(
        f"/api/clips/{clip['id']}",
        json={"title": "Nouveau titre", "end_time": clip["start_time"] + 8},
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "Nouveau titre"

    render = client.post(f"/api/clips/{clip['id']}/render")
    assert render.status_code == 200
    assert render.json()["job"]["kind"] == "render"

    deleted = client.delete(f"/api/clips/{clip['id']}")
    assert deleted.status_code == 200
    assert client.get(f"/api/clips/{clip['id']}").status_code == 404


def test_sous_titres_editables(client, project, settings, segments) -> None:
    project_id = project["project"]["id"]
    conn = connect(settings.db_path, check_same_thread=False)
    try:
        repo.insert_segments(conn, project_id, segments)
        clip = repo.create_clip(
            conn,
            project_id=project_id,
            moment_id="",
            title="Correction",
            start_time=0.0,
            end_time=10.0,
        )
    finally:
        conn.close()

    url = f"/api/clips/{clip['id']}/subtitles"
    state = client.get(url)
    assert state.status_code == 200, state.text
    lines = state.json()["lines"]
    assert lines
    first = lines[0]

    corrected = "Tous les gens"
    saved = client.put(
        url,
        json={"edits": [{"start": 0.0, "end": first["end"], "text": corrected}]},
    )
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["edited"] is True
    assert body["lines"][0]["text"] == corrected
    assert body["lines"][0]["source_text"] == first["text"]
    assert body["lines"][0]["edited"] is True

    fetched = client.get(url).json()
    assert fetched["edits"][0]["text"] == corrected

    outside = client.put(
        url,
        json={"edits": [{"start": 9.0, "end": 20.0, "text": "trop loin"}]},
    )
    assert outside.status_code == 400

    overlap = client.put(
        url,
        json={
            "edits": [
                {"start": 0.0, "end": 2.0, "text": "a"},
                {"start": 1.0, "end": 3.0, "text": "b"},
            ]
        },
    )
    assert overlap.status_code == 422

    reset = client.delete(url)
    assert reset.status_code == 200
    assert reset.json()["edited"] is False
    assert reset.json()["lines"][0]["text"] == first["text"]


def test_clip_refuse_des_bornes_invalides(client, project, settings, segments) -> None:
    project_id = project["project"]["id"]
    conn = __import__("pehi.db", fromlist=["connect"]).connect(settings.db_path, check_same_thread=False)
    try:
        repo.insert_segments(conn, project_id, segments)
        candidate = MomentCandidate(
            title="T",
            quote=segments[0].text,
            criteria=Criteria(
                controverse=9, emotion=8, reaction=8, originality=6, autonomy=7, informative=5
            ),
        )
        moment = resolve_candidate(candidate, segments, settings)
        repo.replace_moments(conn, project_id, [moment])  # type: ignore[list-item]
        moment_id = repo.list_moments(conn, project_id)[0]["id"]
    finally:
        conn.close()

    created = client.post(
        f"/api/projects/{project_id}/clips",
        json={"moment_id": moment_id, "auto_render": False},
    ).json()
    response = client.patch(
        f"/api/clips/{created['clip']['id']}",
        json={"start_time": 10.0, "end_time": 5.0},
    )
    assert response.status_code == 400


def test_config_ia_modifiable_et_masquee(client) -> None:
    response = client.put(
        "/api/settings/ai",
        json={
            "provider": "custom",
            "model": "llama3.2",
            "base_url": "http://127.0.0.1:11434/v1",
            "api_key": "sk-secret-9876",
        },
    )
    assert response.status_code == 200, response.text
    assert "sk-secret-9876" not in response.text
    ai = response.json()["ai"]
    assert ai["provider"] == "custom"
    assert ai["model"] == "llama3.2"
    assert ai["api_key_set"] is True
    assert ai["api_key_hint"] == "…9876"
    assert ai["source"] == "database"

    saved = client.get("/api/settings").json()["ai"]
    assert saved["provider"] == "custom"
    assert saved["configured"] is True

    reset = client.delete("/api/settings/ai")
    assert reset.status_code == 200
    assert reset.json()["ai"]["provider"] == "mock"
    assert reset.json()["ai"]["source"] == "environnement"


def test_config_ia_refuse_une_url_invalide(client) -> None:
    response = client.put(
        "/api/settings/ai",
        json={"provider": "custom", "model": "m", "base_url": "ftp://exemple"},
    )
    assert response.status_code == 400
    assert "URL" in response.json()["detail"]


def test_test_ia_et_modeles_en_mode_mock(client) -> None:
    saved = client.put(
        "/api/settings/ai",
        json={"provider": "mock", "model": "", "base_url": ""},
    )
    assert saved.status_code == 200

    probe = client.post("/api/settings/ai/test", json={})
    assert probe.status_code == 200
    assert probe.json()["ok"] is True
    assert "offline" in probe.json()["detail"]

    models = client.post("/api/settings/ai/models", json={})
    assert models.status_code == 200
    assert models.json()["models"] == ["mock"]


def test_health_reflete_la_config_ia_enregistree(client) -> None:
    client.put(
        "/api/settings/ai",
        json={
            "provider": "custom",
            "model": "mistral",
            "base_url": "http://localhost:1234/v1",
        },
    )
    health = client.get("/api/health").json()
    assert health["ai"]["provider"] == "custom"
    assert health["ai"]["model"] == "mistral"
    assert health["ai"]["configured"] is True


def test_page_accueil_sert_le_build_ou_un_hint(client) -> None:
    response = client.get("/")
    assert response.status_code == 200
    # Selon que `web/dist` existe ou non, l'API sert le build React ou explique
    # comment le compiler.
    assert '<div id="root">' in response.text or "interface non compilée" in response.text


def test_route_spa_retombe_sur_l_index(client) -> None:
    response = client.get("/p/inconnu")
    assert response.status_code == 200
    assert response.text.lstrip().startswith("<!doctype html") or "interface non compilée" in response.text
