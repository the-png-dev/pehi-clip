"""Client YouTube : OAuth, jetons et upload résumable (HTTP simulé)."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from pehi import youtube
from pehi.errors import PublishError


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_auth_url_demande_offline_consentement_et_state() -> None:
    url = youtube.auth_url(
        client_id="cid",
        redirect_uri="http://127.0.0.1:8720/api/oauth/youtube/callback",
        state="abc",
    )
    assert url.startswith(youtube.AUTH_URL + "?")
    assert "access_type=offline" in url
    assert "prompt=consent" in url
    assert "state=abc" in url
    assert "youtube.upload" in url


def test_echange_code_puis_rafraichissement_conserve_le_refresh_token() -> None:
    grants: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        grant = request.content.decode()
        grants.append(grant)
        if "authorization_code" in grant:
            return httpx.Response(
                200,
                json={"access_token": "a1", "refresh_token": "r1", "expires_in": 3600},
            )
        return httpx.Response(200, json={"access_token": "a2", "expires_in": 3600})

    with _client(handler) as client:
        tokens = youtube.exchange_code(
            client_id="c",
            client_secret="s",
            code="code",
            redirect_uri="http://x/cb",
            http=client,
        )
        assert tokens["access_token"] == "a1"
        assert tokens["refresh_token"] == "r1"
        assert tokens["expires_at"]

        refreshed = youtube.refresh_access_token(
            client_id="c", client_secret="s", refresh_token="r1", http=client
        )
        assert refreshed["access_token"] == "a2"
        # YouTube ne renvoie pas le refresh token au rafraîchissement.
        assert refreshed["refresh_token"] == "r1"

    assert len(grants) == 2


def test_upload_resumable_programme_la_publication(tmp_path: Path) -> None:
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"x" * 100)
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "POST":
            assert request.url.params["uploadType"] == "resumable"
            assert request.headers["authorization"] == "Bearer token"
            body = json.loads(request.content)
            assert body["snippet"]["title"] == "Titre"
            assert body["snippet"]["tags"] == ["a", "b"]
            assert body["status"]["privacyStatus"] == "private"
            assert body["status"]["publishAt"] == "2026-12-20T18:00:00+00:00"
            return httpx.Response(200, headers={"Location": "https://upload.example/session"})
        assert request.headers["content-range"] == "bytes 0-99/100"
        return httpx.Response(200, json={"id": "vid123"})

    with _client(handler) as client:
        result = youtube.upload_video(
            access_token="token",
            path=path,
            title="Titre",
            description="Desc",
            tags=["a", "b"],
            publish_at="2026-12-20T18:00:00+00:00",
            http=client,
        )

    assert result["video_id"] == "vid123"
    assert result["url"] == "https://youtu.be/vid123"
    assert result["privacy"] == "private"
    assert len(requests) == 2


def test_upload_par_blocs_accepte_les_308(tmp_path: Path) -> None:
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"y" * 10)
    ranges: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(200, headers={"Location": "https://upload.example/session"})
        ranges.append(request.headers["content-range"])
        if len(ranges) < 3:
            return httpx.Response(308, headers={"Range": "bytes=0-3"})
        return httpx.Response(201, json={"id": "v2"})

    progress: list[float] = []
    with _client(handler) as client:
        result = youtube.upload_video(
            access_token="token",
            path=path,
            title="Blocs",
            chunk_size=4,
            on_progress=lambda ratio, _message: progress.append(ratio),
            http=client,
        )

    assert ranges == ["bytes 0-3/10", "bytes 4-7/10", "bytes 8-9/10"]
    assert result["video_id"] == "v2"
    assert progress == sorted(progress)


def test_upload_sans_publish_at_publie_immediatement(tmp_path: Path) -> None:
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"z" * 8)
    body: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            body.update(json.loads(request.content))
            return httpx.Response(200, headers={"Location": "https://upload.example/session"})
        return httpx.Response(200, json={"id": "v3"})

    with _client(handler) as client:
        youtube.upload_video(
            access_token="token",
            path=path,
            title="Maintenant",
            privacy_status="unlisted",
            http=client,
        )

    assert body["status"]["privacyStatus"] == "unlisted"
    assert "publishAt" not in body["status"]


def test_erreur_de_quota_expliquee(tmp_path: Path) -> None:
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"z")

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403,
            json={
                "error": {
                    "code": 403,
                    "message": "The request cannot be completed because you have exceeded your quota.",
                }
            },
        )

    with _client(handler) as client:
        with pytest.raises(PublishError) as excinfo:
            youtube.upload_video(
                access_token="token", path=path, title="Quota", http=client
            )
    assert "quota" in str(excinfo.value).lower()


def test_chaine_vide_si_l_api_refuse() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "invalid token"}})

    with _client(handler) as client:
        assert youtube.channel_info("token", http=client) == {"id": "", "title": ""}
