"""Client TikTok Content Posting API v2 : OAuth PKCE, upload et statut.

Deux modes d'envoi :

- `direct` : la vidéo est publiée sur le compte (visibility selon l'audit de
  l'application TikTok) ;
- `draft` : la vidéo est déposée dans la boîte de réception TikTok, où
  l'utilisateur finalise la publication.

TikTok n'a pas d'équivalent à `publishAt` : la programmation est assurée par
Pehi-Clip, qui déclenche l'envoi à l'échéance.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import timedelta
from math import ceil
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx

from .errors import PublishError
from .i18n import tr
from .util import utcnow

AUTHORIZE_URL = "https://www.tiktok.com/v2/auth/authorize/"
TOKEN_URL = "https://open.tiktokapis.com/v2/oauth/token/"
USER_INFO_URL = "https://open.tiktokapis.com/v2/user/info/"
DIRECT_INIT_URL = "https://open.tiktokapis.com/v2/post/publish/video/init/"
INBOX_INIT_URL = "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/"
STATUS_URL = "https://open.tiktokapis.com/v2/post/publish/status/fetch/"

SCOPES = ("user.info.basic", "video.upload", "video.publish")

# TikTok accepte des blocs de 5 à 64 Mio ; en dessous de 5 Mio, un seul bloc.
MIN_CHUNK = 5 * 1024 * 1024
CHUNK = 10 * 1024 * 1024
TIMEOUT = httpx.Timeout(300.0, connect=30.0)

PRIVACY = {
    "public": "PUBLIC_TO_EVERYONE",
    "friends": "MUTUAL_FOLLOW_FRIENDS",
    "private": "SELF_ONLY",
    # TikTok n'a pas de « non répertorié » ; repli prudent.
    "unlisted": "SELF_ONLY",
}

STATUS_COMPLETE = "PUBLISH_COMPLETE"
STATUS_FAILED = "FAILED"

Progress = Callable[[float, str], None]


def pkce_pair() -> tuple[str, str]:
    """Vérouilleur et challenge S256 pour l'OAuth TikTok."""
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
    return verifier, challenge


def auth_url(
    *, client_key: str, redirect_uri: str, state: str, code_challenge: str
) -> str:
    query = urlencode(
        {
            "client_key": client_key,
            "response_type": "code",
            "scope": ",".join(SCOPES),
            "redirect_uri": redirect_uri,
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
    )
    return f"{AUTHORIZE_URL}?{query}"


@contextmanager
def _client(existing: httpx.Client | None) -> Iterator[httpx.Client]:
    if existing is not None:
        yield existing
        return
    with httpx.Client(timeout=TIMEOUT) as client:
        yield client


def _auth(access_token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json; charset=UTF-8",
    }


def _error(response: httpx.Response, fallback: str) -> PublishError:
    try:
        data = response.json()
    except ValueError:
        data = {}
    code = ""
    message = ""
    if isinstance(data, dict):
        error = data.get("error")
        if isinstance(error, dict):
            code = str(error.get("code") or "")
            message = str(error.get("message") or "")
        elif error:
            code = str(error)
            message = str(data.get("error_description") or "")
        if not message:
            message = str(data.get("message") or "")
    if code in ("ok", "OK"):
        code = ""
    detail = " — ".join(part for part in (code, message) if part)
    if not detail:
        detail = f"HTTP {response.status_code}"
    return PublishError(tr("publish.platform_error", fallback=fallback, detail=detail))


def _business(response: httpx.Response, fallback: str) -> dict[str, Any]:
    """Ces API renvoient parfois 200 avec `error.code` renseigné."""
    if response.status_code >= 400:
        raise _error(response, fallback)
    try:
        payload = response.json()
    except ValueError as exc:
        raise PublishError(
            tr("publish.platform_error", fallback=fallback, detail=tr("publish.tiktok_unreadable"))
        ) from exc
    if not isinstance(payload, dict):
        raise PublishError(
            tr("publish.platform_error", fallback=fallback, detail=tr("publish.tiktok_unexpected"))
        )
    error = payload.get("error")
    if isinstance(error, dict) and error.get("code") not in (None, "", "ok", "OK"):
        raise _error(response, fallback)
    data = payload.get("data")
    return data if isinstance(data, dict) else {}


def _tokens(data: dict[str, Any], refresh_token: str = "") -> dict[str, Any]:
    access = str(data.get("access_token") or "")
    if not access:
        raise PublishError(tr("publish.tiktok_no_token"))
    expires_in = int(data.get("expires_in") or 86400)
    refresh_expires_in = int(data.get("refresh_expires_in") or 0)
    now = utcnow()
    return {
        "access_token": access,
        "refresh_token": str(data.get("refresh_token") or refresh_token),
        "open_id": str(data.get("open_id") or ""),
        "scope": str(data.get("scope") or ""),
        "token_type": str(data.get("token_type") or "Bearer"),
        "expires_at": (now + timedelta(seconds=max(0, expires_in - 60))).isoformat(
            timespec="seconds"
        ),
        "refresh_expires_at": (
            now + timedelta(seconds=refresh_expires_in)
        ).isoformat(timespec="seconds")
        if refresh_expires_in
        else "",
    }


def exchange_code(
    *,
    client_key: str,
    client_secret: str,
    code: str,
    redirect_uri: str,
    code_verifier: str,
    http: httpx.Client | None = None,
) -> dict[str, Any]:
    with _client(http) as client:
        response = client.post(
            TOKEN_URL,
            data={
                "client_key": client_key,
                "client_secret": client_secret,
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": redirect_uri,
                "code_verifier": code_verifier,
            },
        )
    if response.status_code != 200:
        raise _error(response, tr("publish.oauth_exchange_rejected"))
    return _tokens(response.json())


def refresh_access_token(
    *,
    client_key: str,
    client_secret: str,
    refresh_token: str,
    http: httpx.Client | None = None,
) -> dict[str, Any]:
    with _client(http) as client:
        response = client.post(
            TOKEN_URL,
            data={
                "client_key": client_key,
                "client_secret": client_secret,
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            },
        )
    if response.status_code != 200:
        raise _error(response, tr("publish.token_refresh_rejected"))
    return _tokens(response.json(), refresh_token=refresh_token)


def user_info(access_token: str, *, http: httpx.Client | None = None) -> dict[str, str]:
    """Profil lié au jeton. Un échec n'est pas bloquant : champs vides."""
    with _client(http) as client:
        response = client.get(
            USER_INFO_URL,
            params={"fields": "open_id,display_name,username,avatar_url"},
            headers=_auth(access_token),
        )
    try:
        data = _business(response, tr("publish.tiktok_profile_unavailable"))
    except PublishError:
        return {"open_id": "", "username": "", "display_name": ""}
    user = data.get("user") if isinstance(data.get("user"), dict) else {}
    return {
        "open_id": str(user.get("open_id") or ""),
        "username": str(user.get("username") or ""),
        "display_name": str(user.get("display_name") or ""),
    }


def upload_video(
    *,
    access_token: str,
    path: Path,
    title: str,
    delivery: str = "direct",
    privacy: str = "public",
    on_progress: Progress | None = None,
    http: httpx.Client | None = None,
    chunk_size: int = CHUNK,
) -> dict[str, Any]:
    """Dépose un MP4 sur TikTok et renvoie `publish_id`.

    En mode `draft`, le clip arrive dans la boîte de réception de l'application
    TikTok et l'utilisateur termine la publication. En mode `direct`, TikTok
    traite la vidéo : le statut définitif se lit avec `fetch_status`.
    """
    path = Path(path)
    if not path.is_file():
        raise PublishError(tr("publish.upload_file_missing"))
    size = path.stat().st_size
    if size <= 0:
        raise PublishError(tr("publish.upload_file_empty"))

    # Un seul bloc si le fichier est plus petit que le minimum TikTok.
    chunk = size if size < MIN_CHUNK else min(max(int(chunk_size), MIN_CHUNK), size)
    total = max(1, ceil(size / chunk))
    source = {
        "source": "FILE_UPLOAD",
        "video_size": size,
        "chunk_size": chunk,
        "total_chunk_count": total,
    }
    if delivery == "draft":
        body: dict[str, Any] = {"source_info": source}
        endpoint = INBOX_INIT_URL
    else:
        body = {
            "post_info": {
                "title": title,
                "privacy_level": PRIVACY.get(privacy, "SELF_ONLY"),
                "disable_duet": False,
                "disable_comment": False,
                "disable_stitch": False,
                "video_cover_timestamp_ms": 1000,
            },
            "source_info": source,
        }
        endpoint = DIRECT_INIT_URL

    if on_progress:
        on_progress(0.02, tr("progress.tiktok_upload"))

    with _client(http) as client:
        response = client.post(endpoint, json=body, headers=_auth(access_token))
        data = _business(response, tr("publish.tiktok_upload_rejected"))
        upload_url = str(data.get("upload_url") or "")
        publish_id = str(data.get("publish_id") or "")
        if not upload_url or not publish_id:
            raise PublishError(tr("publish.tiktok_no_upload_url"))

        offset = 0
        with path.open("rb") as handle:
            while offset < size:
                block = handle.read(min(chunk, size - offset))
                if not block:
                    break
                end = offset + len(block) - 1
                response = client.put(
                    upload_url,
                    content=block,
                    headers={
                        "Content-Type": "video/mp4",
                        "Content-Range": f"bytes {offset}-{end}/{size}",
                    },
                )
                if response.status_code not in (200, 201, 206):
                    raise _error(response, tr("publish.tiktok_interrupted"))
                offset += len(block)
                if on_progress:
                    on_progress(
                        0.02 + 0.93 * offset / size,
                        tr("progress.tiktok_uploading"),
                    )

    if on_progress:
        on_progress(
            0.96,
            tr("progress.tiktok_processing")
            if delivery == "direct"
            else tr("progress.tiktok_done"),
        )
    return {
        "publish_id": publish_id,
        "privacy": PRIVACY.get(privacy, "SELF_ONLY") if delivery != "draft" else "",
        "delivery": "draft" if delivery == "draft" else "direct",
        "chunks": total,
    }


def fetch_status(
    *, access_token: str, publish_id: str, http: httpx.Client | None = None
) -> dict[str, Any]:
    """État d'une publication directe : traitement, terminé ou échec."""
    with _client(http) as client:
        response = client.post(
            STATUS_URL,
            json={"publish_id": publish_id},
            headers=_auth(access_token),
        )
    data = _business(response, tr("publish.tiktok_status_unavailable"))
    # TikTok orthographie `publicaly_available_post_id` dans sa réponse.
    post_ids = (
        data.get("publicaly_available_post_id")
        or data.get("publicly_available_post_id")
        or []
    )
    if not isinstance(post_ids, list):
        post_ids = [post_ids]
    return {
        "status": str(data.get("status") or "").upper(),
        "post_ids": [str(value) for value in post_ids if value],
        "fail_reason": str(data.get("fail_reason") or ""),
        "uploaded_bytes": int(data.get("uploaded_bytes") or 0),
    }
