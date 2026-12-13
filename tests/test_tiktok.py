"""Client TikTok : PKCE, jetons, init direct/inbox, upload et statut."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from pehi import tiktok
from pehi.errors import PublishError


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_pkce_et_url_oauth() -> None:
    verifier, challenge = tiktok.pkce_pair()
    expected = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .rstrip(b"=")
        .decode()
    )
    assert challenge == expected
    assert 43 <= len(verifier) <= 128

    url = tiktok.auth_url(
        client_key="key",
        redirect_uri="https://example.test/api/oauth/tiktok/callback",
        state="state-1",
        code_challenge=challenge,
    )
    query = parse_qs(urlparse(url).query)
    assert url.startswith(tiktok.AUTHORIZE_URL)
    assert query["client_key"] == ["key"]
    assert query["state"] == ["state-1"]
    assert query["code_challenge"] == [challenge]
    assert query["code_challenge_method"] == ["S256"]
    assert "video.publish" in query["scope"][0]


def test_echange_code_et_rafraichissement() -> None:
    grants: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        grant = request.content.decode()
        grants.append(grant)
        if "authorization_code" in grant:
            return httpx.Response(
                200,
                json={
                    "access_token": "a1",
                    "refresh_token": "r1",
                    "open_id": "open-1",
                    "expires_in": 86400,
                    "refresh_expires_in": 31536000,
                    "scope": "user.info.basic,video.publish",
                },
            )
        return httpx.Response(
            200,
            json={
                "access_token": "a2",
                "refresh_token": "r2",
                "open_id": "open-1",
                "expires_in": 86400,
            },
        )

    with _client(handler) as client:
        tokens = tiktok.exchange_code(
            client_key="key",
            client_secret="secret",
            code="code",
            redirect_uri="https://example.test/cb",
            code_verifier="verifier",
            http=client,
        )
        assert tokens["access_token"] == "a1"
        assert tokens["refresh_token"] == "r1"
        assert tokens["open_id"] == "open-1"
        assert tokens["refresh_expires_at"]

        refreshed = tiktok.refresh_access_token(
            client_key="key",
            client_secret="secret",
            refresh_token="r1",
            http=client,
        )
        assert refreshed["access_token"] == "a2"
        assert refreshed["refresh_token"] == "r2"

    assert len(grants) == 2


def test_profil_utilisateur() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer token"
        return httpx.Response(
            200,
            json={
                "data": {
                    "user": {
                        "open_id": "open-1",
                        "username": "pehi",
                        "display_name": "Pehi Studio",
                    }
                },
                "error": {"code": "ok", "message": ""},
            },
        )

    with _client(handler) as client:
        profile = tiktok.user_info("token", http=client)
    assert profile == {
        "open_id": "open-1",
        "username": "pehi",
        "display_name": "Pehi Studio",
    }


def test_upload_direct_chunk_et_privacy(tmp_path: Path) -> None:
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"x" * 100)
    calls: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        if request.method == "POST":
            body = json.loads(request.content)
            assert body["post_info"]["title"] == "Légende"
            assert body["post_info"]["privacy_level"] == "SELF_ONLY"
            assert body["source_info"]["video_size"] == 100
            assert body["source_info"]["chunk_size"] == 100
            assert body["source_info"]["total_chunk_count"] == 1
            assert request.headers["authorization"] == "Bearer token"
            return httpx.Response(
                200,
                json={
                    "data": {
                        "publish_id": "pub-1",
                        "upload_url": "https://upload.example/video",
                    },
                    "error": {"code": "ok", "message": ""},
                },
            )
        assert request.headers["content-range"] == "bytes 0-99/100"
        assert request.headers["content-type"] == "video/mp4"
        return httpx.Response(201)

    with _client(handler) as client:
        result = tiktok.upload_video(
            access_token="token",
            path=path,
            title="Légende",
            privacy="private",
            http=client,
        )

    assert result["publish_id"] == "pub-1"
    assert result["privacy"] == "SELF_ONLY"
    assert calls == [
        ("POST", "/v2/post/publish/video/init/"),
        ("PUT", "/video"),
    ]


def test_upload_brouillon_utilise_la_boite_de_reception(tmp_path: Path) -> None:
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"y" * 50)
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            seen["path"] = request.url.path
            seen["body"] = json.loads(request.content)
            return httpx.Response(
                200,
                json={
                    "data": {
                        "publish_id": "pub-draft",
                        "upload_url": "https://upload.example/draft",
                    },
                    "error": {"code": "ok", "message": ""},
                },
            )
        return httpx.Response(201)

    with _client(handler) as client:
        result = tiktok.upload_video(
            access_token="token",
            path=path,
            title="ignorée",
            delivery="draft",
            http=client,
        )

    assert result["publish_id"] == "pub-draft"
    assert seen["path"] == "/v2/post/publish/inbox/video/init/"
    assert "post_info" not in seen["body"]


def test_statut_complet_avec_champ_mal_orthographie() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": {
                    "status": "PUBLISH_COMPLETE",
                    "publicaly_available_post_id": ["123"],
                },
                "error": {"code": "ok", "message": ""},
            },
        )

    with _client(handler) as client:
        status = tiktok.fetch_status(
            access_token="token", publish_id="pub-1", http=client
        )
    assert status["status"] == "PUBLISH_COMPLETE"
    assert status["post_ids"] == ["123"]


def test_erreur_metier_dans_une_reponse_200(tmp_path: Path) -> None:
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"z")

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "error": {
                    "code": "spam_risk_too_many_posts",
                    "message": "Too many posts today",
                }
            },
        )

    with _client(handler) as client:
        with pytest.raises(PublishError) as excinfo:
            tiktok.upload_video(
                access_token="token", path=path, title="Trop", http=client
            )
    assert "spam_risk_too_many_posts" in str(excinfo.value)


def test_blocs_multiples(tmp_path: Path) -> None:
    path = tmp_path / "clip.mp4"
    size = 12 * 1024 * 1024
    path.write_bytes(b"b" * size)
    ranges: list[str] = []
    init: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            init.update(json.loads(request.content))
            return httpx.Response(
                200,
                json={
                    "data": {
                        "publish_id": "pub-2",
                        "upload_url": "https://upload.example/video",
                    },
                    "error": {"code": "ok", "message": ""},
                },
            )
        ranges.append(request.headers["content-range"])
        return httpx.Response(201)

    with _client(handler) as client:
        tiktok.upload_video(
            access_token="token", path=path, title="Long", http=client, chunk_size=tiktok.CHUNK
        )

    assert init["source_info"]["total_chunk_count"] == 2
    assert ranges == [
        f"bytes 0-{tiktok.CHUNK - 1}/{size}",
        f"bytes {tiktok.CHUNK}-{size - 1}/{size}",
    ]
