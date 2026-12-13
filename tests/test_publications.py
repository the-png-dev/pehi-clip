"""Publications YouTube : jetons, OAuth, API et exécution par le worker."""

from __future__ import annotations

from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from pehi import jobs, publications, repo
from pehi.api import create_app
from pehi.errors import PehiError, PublishError
from pehi.util import now_iso, to_utc_iso, utcnow
from pehi.worker import run_job_now

FUTURE = "2099-01-01T00:00:00+00:00"


@pytest.fixture
def client(settings):
    application = create_app(settings, start_worker=False)
    with TestClient(application) as test_client:
        yield test_client


def _clip(settings, conn) -> dict:
    project = repo.create_project(
        conn, title="Projet", source_kind="file", source_path="/tmp/x.mp4"
    )
    output = settings.clips_dir / "clip.mp4"
    output.write_bytes(b"video")
    clip = repo.create_clip(
        conn,
        project_id=project["id"],
        moment_id="m_x",
        title="Clip",
        start_time=0,
        end_time=10,
    )
    repo.update_clip(
        conn, clip["id"], status="ready", output_path=str(output), duration=10.0
    )
    return repo.get_clip(conn, clip["id"])  # type: ignore[return-value]


def _connect(conn) -> None:
    publications.save_tokens(
        conn,
        {
            "access_token": "token",
            "refresh_token": "refresh",
            "expires_at": FUTURE,
            "channel_id": "ch",
            "channel_title": "Ma chaîne",
        },
    )


# ------------------------------------------------------------------ configuration
def test_configuration_et_description(settings, conn) -> None:
    assert publications.describe(settings, conn)["configured"] is False

    publications.save_config(settings, conn, client_id="client-id", client_secret="secret-1234")
    info = publications.describe(settings, conn)
    assert info["configured"] is True
    assert info["client_secret_set"] is True
    assert info["client_secret_hint"] == "…1234"
    assert info["source"] == "database"
    assert info["redirect_uri"].endswith("/api/oauth/youtube/callback")
    assert info["connected"] is False

    # Un secret vide conserve celui déjà enregistré.
    publications.save_config(settings, conn, client_id="client-2")
    assert publications.resolve_config(settings, conn).client_secret == "secret-1234"

    publications.disconnect(conn, forget_config=True)
    assert publications.resolve_config(settings, conn) is None


def test_configuration_depuis_lenvironnement(settings, conn) -> None:
    settings.youtube_client_id = "env-id"
    settings.youtube_client_secret = "env-secret"
    config = publications.resolve_config(settings, conn)
    assert config is not None
    assert config.client_id == "env-id"
    assert publications.describe(settings, conn)["source"] == "environnement"


def test_oauth_state_usage_unique(settings, conn, monkeypatch) -> None:
    publications.save_config(settings, conn, client_id="cid", client_secret="cs")
    url = publications.start_auth(settings, conn)
    state = parse_qs(urlparse(url).query)["state"][0]

    monkeypatch.setattr(
        publications.youtube,
        "exchange_code",
        lambda **_: {
            "access_token": "a",
            "refresh_token": "r",
            "expires_at": FUTURE,
            "scope": "",
        },
    )
    monkeypatch.setattr(
        publications.youtube,
        "channel_info",
        lambda _token: {"id": "ch", "title": "Ma chaîne"},
    )
    tokens = publications.handle_callback(settings, conn, state=state, code="code")
    assert tokens["channel_title"] == "Ma chaîne"
    assert publications.describe(settings, conn)["connected"] is True

    with pytest.raises(PehiError):
        publications.handle_callback(settings, conn, state=state, code="again")


def test_jeton_expire_sans_refresh(settings, conn) -> None:
    publications.save_tokens(
        conn,
        {"access_token": "old", "expires_at": "2020-01-01T00:00:00+00:00"},
    )
    with pytest.raises(PublishError):
        publications.access_token(settings, conn)


def test_jeton_expire_rafraichi(settings, conn, monkeypatch) -> None:
    publications.save_config(settings, conn, client_id="cid", client_secret="cs")
    publications.save_tokens(
        conn,
        {
            "access_token": "old",
            "refresh_token": "refresh",
            "expires_at": "2020-01-01T00:00:00+00:00",
            "channel_title": "Ma chaîne",
        },
    )
    seen: dict = {}

    def fake_refresh(**kwargs):
        seen.update(kwargs)
        return {"access_token": "new", "refresh_token": "refresh", "expires_at": FUTURE}

    monkeypatch.setattr(publications.youtube, "refresh_access_token", fake_refresh)
    assert publications.access_token(settings, conn) == "new"
    assert seen["refresh_token"] == "refresh"
    stored = publications._load(conn, publications.TOKENS_KEY)
    assert stored["channel_title"] == "Ma chaîne"


# ---------------------------------------------------------------------- bascules
def test_mark_published_ne_touche_que_les_echeances_passees(settings, conn) -> None:
    clip = _clip(settings, conn)
    past = repo.create_publication(
        conn,
        clip_id=clip["id"],
        title="Passée",
        mode="schedule",
        publish_at=to_utc_iso(utcnow() - timedelta(minutes=5)),
        status="scheduled",
    )
    future = repo.create_publication(
        conn,
        clip_id=clip["id"],
        title="Future",
        mode="schedule",
        publish_at=to_utc_iso(utcnow() + timedelta(hours=2)),
        status="scheduled",
    )
    assert publications.mark_published(conn) == 1
    assert repo.get_publication(conn, past["id"])["status"] == "published"
    assert repo.get_publication(conn, future["id"])["status"] == "scheduled"


# --------------------------------------------------------------------------- API
def test_api_cycle_de_vie_publication(client, settings, conn) -> None:
    clip = _clip(settings, conn)
    when = to_utc_iso(utcnow() + timedelta(hours=2))
    body = {
        "clip_id": clip["id"],
        "title": "Le diplôme ne garantit rien",
        "description": "Extrait",
        "tags": ["#business", "interview", "business"],
        "mode": "schedule",
        "publish_at": when,
    }

    assert client.post("/api/publications", json=body).status_code == 400

    publications.save_config(settings, conn, client_id="cid", client_secret="cs")
    assert client.post("/api/publications", json=body).status_code == 400  # non connecté

    _connect(conn)
    response = client.post("/api/publications", json=body)
    assert response.status_code == 201, response.text
    payload = response.json()
    publication = payload["publication"]
    assert publication["status"] == "queued"
    assert publication["privacy"] == "public"
    assert publication["publish_at"] == when
    assert publication["tags"] == ["business", "interview"]
    assert payload["job"]["kind"] == "publish"

    # Une deuxième publication active pour le même clip est refusée.
    assert client.post("/api/publications", json=body).status_code == 409

    listing = client.get(f"/api/publications?clip_id={clip['id']}").json()
    assert len(listing["publications"]) == 1
    assert listing["publications"][0]["clip_title"] == "Clip"
    assert listing["publications"][0]["project_title"] == "Projet"
    assert listing["youtube"]["connected"] is True
    assert listing["youtube"]["channel"] == "Ma chaîne"

    cancelled = client.delete(f"/api/publications/{publication['id']}")
    assert cancelled.status_code == 200
    assert cancelled.json()["publication"]["status"] == "cancelled"
    assert repo.has_active_publication(conn, clip["id"]) is False


def test_api_refuse_un_clip_non_rendu(client, settings, conn) -> None:
    project = repo.create_project(
        conn, title="Projet", source_kind="file", source_path="/tmp/x.mp4"
    )
    clip = repo.create_clip(
        conn,
        project_id=project["id"],
        moment_id="m",
        title="Brouillon",
        start_time=0,
        end_time=5,
    )
    publications.save_config(settings, conn, client_id="cid", client_secret="cs")
    _connect(conn)
    response = client.post(
        "/api/publications",
        json={"clip_id": clip["id"], "title": "Trop tôt", "mode": "now"},
    )
    assert response.status_code == 409


def test_api_refuse_une_date_passee(client, settings, conn) -> None:
    clip = _clip(settings, conn)
    publications.save_config(settings, conn, client_id="cid", client_secret="cs")
    _connect(conn)
    response = client.post(
        "/api/publications",
        json={
            "clip_id": clip["id"],
            "title": "Trop tard",
            "mode": "schedule",
            "publish_at": to_utc_iso(utcnow() - timedelta(minutes=5)),
        },
    )
    assert response.status_code == 422


def test_api_mode_maintenant_publie_avec_visibilite(client, settings, conn) -> None:
    clip = _clip(settings, conn)
    publications.save_config(settings, conn, client_id="cid", client_secret="cs")
    _connect(conn)
    response = client.post(
        "/api/publications",
        json={
            "clip_id": clip["id"],
            "title": "Tout de suite",
            "mode": "now",
            "privacy": "unlisted",
        },
    )
    assert response.status_code == 201
    publication = response.json()["publication"]
    assert publication["publish_at"] == ""
    assert publication["privacy"] == "unlisted"


# ------------------------------------------------------------------------ worker
def test_worker_envoie_et_programme(settings, conn, monkeypatch) -> None:
    clip = _clip(settings, conn)
    publications.save_config(settings, conn, client_id="cid", client_secret="cs")
    _connect(conn)
    when = to_utc_iso(utcnow() + timedelta(hours=3))
    publication = repo.create_publication(
        conn,
        clip_id=clip["id"],
        title="Titre",
        description="Desc",
        tags=["x"],
        mode="schedule",
        publish_at=when,
    )
    job = jobs.enqueue(
        conn,
        kind="publish",
        project_id=clip["project_id"],
        clip_id=clip["id"],
        payload={"publication_id": publication["id"]},
    )
    captured: dict = {}

    def fake_upload(**kwargs):
        captured.update(kwargs)
        return {
            "video_id": "vid",
            "url": "https://youtu.be/vid",
            "privacy": "private",
            "publish_at": kwargs["publish_at"],
        }

    monkeypatch.setattr(publications.youtube, "upload_video", fake_upload)
    result = run_job_now(settings, job["id"])
    assert result["status"] == "done"

    refreshed = repo.get_publication(conn, publication["id"])
    assert refreshed["status"] == "scheduled"
    assert refreshed["video_id"] == "vid"
    assert refreshed["video_url"] == "https://youtu.be/vid"
    assert refreshed["channel"] == "Ma chaîne"
    assert refreshed["uploaded_at"]
    assert captured["publish_at"] == when
    assert captured["privacy_status"] == "public"


def test_worker_echec_ne_invalide_pas_le_clip(settings, conn, monkeypatch) -> None:
    clip = _clip(settings, conn)
    publications.save_config(settings, conn, client_id="cid", client_secret="cs")
    _connect(conn)
    publication = repo.create_publication(
        conn, clip_id=clip["id"], title="Échec", mode="now"
    )
    job = jobs.enqueue(
        conn,
        kind="publish",
        project_id=clip["project_id"],
        clip_id=clip["id"],
        payload={"publication_id": publication["id"]},
    )

    def fake_upload(**_kwargs):
        raise PublishError("envoi refusé")

    monkeypatch.setattr(publications.youtube, "upload_video", fake_upload)
    result = run_job_now(settings, job["id"])
    assert result["status"] == "failed"
    assert "envoi refusé" in result["error"]
    assert repo.get_publication(conn, publication["id"])["status"] == "failed"
    # Le clip rendu reste intact et peut être republié.
    assert repo.get_clip(conn, clip["id"])["status"] == "ready"


def test_mark_orphaned_signale_un_envoi_sans_travail(settings, conn) -> None:
    clip = _clip(settings, conn)
    publication = repo.create_publication(
        conn, clip_id=clip["id"], title="Orpheline", status="uploading"
    )
    assert publications.mark_orphaned(conn) == 1
    refreshed = repo.get_publication(conn, publication["id"])
    assert refreshed["status"] == "failed"
    assert "interrompu" in refreshed["error"]
    assert now_iso() >= refreshed["updated_at"]


# ----------------------------------------------------------------------- TikTok
def _connect_tiktok(conn) -> None:
    publications.save_tiktok_tokens(
        conn,
        {
            "access_token": "token",
            "refresh_token": "refresh",
            "expires_at": FUTURE,
            "open_id": "open-1",
            "username": "pehi",
            "display_name": "Pehi Studio",
        },
    )


def test_configuration_tiktok(settings, conn) -> None:
    assert publications.describe_tiktok(settings, conn)["configured"] is False
    publications.save_tiktok_config(
        settings, conn, client_key="client-key", client_secret="secret-9876"
    )
    info = publications.describe_tiktok(settings, conn)
    assert info["configured"] is True
    assert info["client_id"] == "client-key"
    assert info["client_secret_hint"] == "…9876"
    assert info["source"] == "database"

    _connect_tiktok(conn)
    info = publications.describe_tiktok(settings, conn)
    assert info["connected"] is True
    assert info["account"] == "Pehi Studio"
    assert info["account_username"] == "pehi"

    publications.disconnect_tiktok(conn, forget_config=True)
    assert publications.resolve_tiktok_config(settings, conn) is None


def test_oauth_tiktok_state_et_verifier(settings, conn, monkeypatch) -> None:
    publications.save_tiktok_config(settings, conn, client_key="key", client_secret="secret")
    url = publications.start_tiktok_auth(settings, conn)
    query = parse_qs(urlparse(url).query)
    state = query["state"][0]
    assert query["code_challenge"][0]
    assert query["code_challenge_method"] == ["S256"]
    stored = publications._load(conn, publications.TIKTOK_STATE_KEY)
    assert stored is not None and stored["verifier"]

    monkeypatch.setattr(
        publications.tiktok,
        "exchange_code",
        lambda **_: {
            "access_token": "a",
            "refresh_token": "r",
            "expires_at": FUTURE,
            "open_id": "open-1",
        },
    )
    monkeypatch.setattr(
        publications.tiktok,
        "user_info",
        lambda _token: {"open_id": "open-1", "username": "pehi", "display_name": "Pehi Studio"},
    )
    tokens = publications.handle_tiktok_callback(settings, conn, state=state, code="code")
    assert tokens["username"] == "pehi"
    assert publications.describe_tiktok(settings, conn)["account"] == "Pehi Studio"
    with pytest.raises(PehiError):
        publications.handle_tiktok_callback(settings, conn, state=state, code="again")


def test_api_publication_tiktok_programmee(client, settings, conn) -> None:
    clip = _clip(settings, conn)
    publications.save_tiktok_config(settings, conn, client_key="key", client_secret="secret")
    _connect_tiktok(conn)
    when = to_utc_iso(utcnow() + timedelta(hours=2))
    response = client.post(
        "/api/publications",
        json={
            "clip_id": clip["id"],
            "platform": "tiktok",
            "title": "Légende #test",
            "mode": "schedule",
            "publish_at": when,
            "privacy": "private",
            "delivery": "direct",
        },
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["publication"]["platform"] == "tiktok"
    assert payload["publication"]["status"] == "scheduled"
    assert payload["publication"]["delivery"] == "direct"
    assert payload["job"] is None

    listing = client.get(f"/api/publications?clip_id={clip['id']}").json()
    assert listing["tiktok"]["connected"] is True
    assert len(listing["publications"]) == 1

    cancelled = client.delete(f"/api/publications/{payload['publication']['id']}")
    assert cancelled.status_code == 200
    assert cancelled.json()["publication"]["status"] == "cancelled"


def test_enqueue_due_tiktok(settings, conn) -> None:
    clip = _clip(settings, conn)
    publication = repo.create_publication(
        conn,
        clip_id=clip["id"],
        platform="tiktok",
        title="Due",
        mode="schedule",
        publish_at=to_utc_iso(utcnow() - timedelta(minutes=1)),
        status="scheduled",
    )
    future = repo.create_publication(
        conn,
        clip_id=clip["id"],
        platform="tiktok",
        title="Future",
        mode="schedule",
        publish_at=to_utc_iso(utcnow() + timedelta(hours=1)),
        status="scheduled",
    )
    assert publications.enqueue_due_tiktok(conn) == 1
    assert repo.get_publication(conn, publication["id"])["status"] == "queued"
    assert repo.get_publication(conn, future["id"])["status"] == "scheduled"
    job = jobs.active_job(conn, clip["project_id"])
    assert job is not None
    assert job["kind"] == "publish"
    assert job["payload"]["publication_id"] == publication["id"]


def test_worker_tiktok_direct_puis_statut(settings, conn, monkeypatch) -> None:
    clip = _clip(settings, conn)
    publications.save_tiktok_config(settings, conn, client_key="key", client_secret="secret")
    _connect_tiktok(conn)
    publication = repo.create_publication(
        conn,
        clip_id=clip["id"],
        platform="tiktok",
        title="Direct",
        mode="now",
        privacy="private",
        delivery="direct",
    )
    job = jobs.enqueue(
        conn,
        kind="publish",
        project_id=clip["project_id"],
        clip_id=clip["id"],
        payload={"publication_id": publication["id"]},
    )
    captured: dict = {}

    def fake_upload(**kwargs):
        captured.update(kwargs)
        return {"publish_id": "pub-1", "privacy": "SELF_ONLY", "delivery": "direct"}

    monkeypatch.setattr(publications.tiktok, "upload_video", fake_upload)
    result = run_job_now(settings, job["id"])
    assert result["status"] == "done"
    refreshed = repo.get_publication(conn, publication["id"])
    assert refreshed["status"] == "processing"
    assert refreshed["video_id"] == "pub-1"
    assert refreshed["channel"] == "Pehi Studio"
    assert captured["delivery"] == "direct"
    assert captured["privacy"] == "private"

    conn.execute(
        "UPDATE publications SET updated_at = '2020-01-01T00:00:00+00:00' WHERE id = ?",
        (publication["id"],),
    )
    monkeypatch.setattr(
        publications.tiktok,
        "fetch_status",
        lambda **_: {
            "status": "PUBLISH_COMPLETE",
            "post_ids": ["999"],
            "fail_reason": "",
            "uploaded_bytes": 100,
        },
    )
    assert publications.poll_tiktok(settings, conn) == 1
    refreshed = repo.get_publication(conn, publication["id"])
    assert refreshed["status"] == "published"
    assert refreshed["video_url"] == "https://www.tiktok.com/@pehi/video/999"


def test_worker_tiktok_brouillon(settings, conn, monkeypatch) -> None:
    clip = _clip(settings, conn)
    publications.save_tiktok_config(settings, conn, client_key="key", client_secret="secret")
    _connect_tiktok(conn)
    publication = repo.create_publication(
        conn,
        clip_id=clip["id"],
        platform="tiktok",
        title="Brouillon",
        mode="now",
        delivery="draft",
    )
    job = jobs.enqueue(
        conn,
        kind="publish",
        project_id=clip["project_id"],
        clip_id=clip["id"],
        payload={"publication_id": publication["id"]},
    )
    monkeypatch.setattr(
        publications.tiktok,
        "upload_video",
        lambda **_: {"publish_id": "pub-draft", "privacy": "", "delivery": "draft"},
    )
    result = run_job_now(settings, job["id"])
    assert result["status"] == "done"
    refreshed = repo.get_publication(conn, publication["id"])
    assert refreshed["status"] == "uploaded"
    assert refreshed["video_id"] == "pub-draft"


def test_poll_tiktok_marque_un_echec(settings, conn, monkeypatch) -> None:
    clip = _clip(settings, conn)
    publications.save_tiktok_config(settings, conn, client_key="key", client_secret="secret")
    _connect_tiktok(conn)
    publication = repo.create_publication(
        conn,
        clip_id=clip["id"],
        platform="tiktok",
        title="Échec",
        mode="now",
        status="processing",
    )
    repo.update_publication(conn, publication["id"], video_id="pub-ko")
    conn.execute(
        "UPDATE publications SET updated_at = '2020-01-01T00:00:00+00:00' WHERE id = ?",
        (publication["id"],),
    )
    monkeypatch.setattr(
        publications.tiktok,
        "fetch_status",
        lambda **_: {
            "status": "FAILED",
            "post_ids": [],
            "fail_reason": "video_rejected",
            "uploaded_bytes": 0,
        },
    )
    assert publications.poll_tiktok(settings, conn) == 1
    refreshed = repo.get_publication(conn, publication["id"])
    assert refreshed["status"] == "failed"
    assert "video_rejected" in refreshed["error"]
