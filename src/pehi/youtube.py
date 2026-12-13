"""Client YouTube Data API v3 : OAuth, upload résumable, planification.

Le module ne touche ni à la base ni au worker : il ne manipule que des jetons
déjà valides et lève `PublishError` avec un message lisible en cas d'échec.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx

from .errors import PublishError
from .i18n import tr
from .util import utcnow

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
CHANNELS_URL = "https://www.googleapis.com/youtube/v3/channels"

SCOPES = (
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
)

# YouTube exige des blocs intermédiaires multiples de 256 Kio. Exposé en
# paramètre pour que les tests puissent envoyer de petits morceaux.
CHUNK = 8 * 1024 * 1024
TIMEOUT = httpx.Timeout(300.0, connect=30.0)

Progress = Callable[[float, str], None]


def auth_url(*, client_id: str, redirect_uri: str, state: str) -> str:
    query = urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": " ".join(SCOPES),
            "access_type": "offline",
            # `prompt=consent` garantit un refresh token, même après un premier accord.
            "prompt": "consent",
            "include_granted_scopes": "true",
            "state": state,
        }
    )
    return f"{AUTH_URL}?{query}"


@contextmanager
def _client(existing: httpx.Client | None) -> Iterator[httpx.Client]:
    if existing is not None:
        yield existing
        return
    with httpx.Client(timeout=TIMEOUT) as client:
        yield client


def _auth(access_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {access_token}"}


def _error(response: httpx.Response, fallback: str) -> PublishError:
    try:
        data = response.json()
    except ValueError:
        data = {}
    message = ""
    if isinstance(data, dict):
        error = data.get("error")
        if isinstance(error, dict):
            message = str(error.get("message") or "")
        elif error:
            message = str(error)
        message = message or str(data.get("error_description") or "")
    message = message or f"HTTP {response.status_code}"
    if "quota" in message.lower():
        message += tr("publish.quota_exceeded")
    return PublishError(tr("publish.platform_error", fallback=fallback, detail=message))


def _tokens(data: dict[str, Any], refresh_token: str = "") -> dict[str, Any]:
    access = str(data.get("access_token") or "")
    if not access:
        raise PublishError(tr("publish.youtube_no_token"))
    expires_in = int(data.get("expires_in") or 3600)
    expires_at = utcnow() + timedelta(seconds=max(0, expires_in - 60))
    return {
        "access_token": access,
        "refresh_token": str(data.get("refresh_token") or refresh_token),
        "token_type": str(data.get("token_type") or "Bearer"),
        "scope": str(data.get("scope") or ""),
        "expires_at": expires_at.isoformat(timespec="seconds"),
    }


def exchange_code(
    *,
    client_id: str,
    client_secret: str,
    code: str,
    redirect_uri: str,
    http: httpx.Client | None = None,
) -> dict[str, Any]:
    with _client(http) as client:
        response = client.post(
            TOKEN_URL,
            data={
                "grant_type": "authorization_code",
                "client_id": client_id,
                "client_secret": client_secret,
                "code": code,
                "redirect_uri": redirect_uri,
            },
        )
    if response.status_code != 200:
        raise _error(response, tr("publish.oauth_exchange_rejected"))
    return _tokens(response.json())


def refresh_access_token(
    *,
    client_id: str,
    client_secret: str,
    refresh_token: str,
    http: httpx.Client | None = None,
) -> dict[str, Any]:
    with _client(http) as client:
        response = client.post(
            TOKEN_URL,
            data={
                "grant_type": "refresh_token",
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
            },
        )
    if response.status_code != 200:
        raise _error(response, tr("publish.token_refresh_rejected"))
    return _tokens(response.json(), refresh_token=refresh_token)


def channel_info(access_token: str, *, http: httpx.Client | None = None) -> dict[str, str]:
    """Chaîne liée au jeton. Un échec n'est pas bloquant : titre vide."""
    with _client(http) as client:
        response = client.get(
            CHANNELS_URL,
            params={"part": "snippet", "mine": "true"},
            headers=_auth(access_token),
        )
    if response.status_code != 200:
        return {"id": "", "title": ""}
    try:
        items = response.json().get("items") or []
    except ValueError:
        return {"id": "", "title": ""}
    if not items:
        return {"id": "", "title": ""}
    item = items[0]
    snippet = item.get("snippet") or {}
    return {
        "id": str(item.get("id") or ""),
        "title": str(snippet.get("title") or ""),
    }


def upload_video(
    *,
    access_token: str,
    path: Path,
    title: str,
    description: str = "",
    tags: list[str] | None = None,
    privacy_status: str = "public",
    publish_at: str = "",
    category_id: str = "22",
    made_for_kids: bool = False,
    on_progress: Progress | None = None,
    http: httpx.Client | None = None,
    chunk_size: int = CHUNK,
) -> dict[str, Any]:
    """Envoie un MP4 en upload résumable et renvoie l'identifiant vidéo.

    `publish_at` (RFC 3339) programme la mise en publique côté YouTube : la
    vidéo est envoyée en privé et YouTube la publie à l'heure dite, même si
    Pehi-Clip ne tourne plus.
    """
    path = Path(path)
    if not path.is_file():
        raise PublishError(tr("publish.upload_file_missing"))
    size = path.stat().st_size
    if size <= 0:
        raise PublishError(tr("publish.upload_file_empty"))

    status: dict[str, Any] = {
        "privacyStatus": "private" if publish_at else privacy_status,
        "selfDeclaredMadeForKids": made_for_kids,
    }
    if publish_at:
        status["publishAt"] = publish_at
    body = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags or [],
            "categoryId": category_id,
        },
        "status": status,
    }
    headers = {
        **_auth(access_token),
        "X-Upload-Content-Length": str(size),
        "X-Upload-Content-Type": "video/mp4",
    }

    if on_progress:
        on_progress(0.02, tr("progress.youtube_upload"))

    with _client(http) as client:
        response = client.post(
            UPLOAD_URL,
            params={"uploadType": "resumable", "part": "snippet,status"},
            json=body,
            headers=headers,
        )
        if response.status_code not in (200, 201):
            raise _error(response, tr("publish.youtube_rejected"))
        location = response.headers.get("location")
        if not location:
            raise PublishError(tr("publish.youtube_no_upload_url"))

        step = max(1, min(int(chunk_size), size))
        offset = 0
        with path.open("rb") as handle:
            while offset < size:
                chunk = handle.read(min(step, size - offset))
                if not chunk:
                    break
                end = offset + len(chunk) - 1
                response = client.put(
                    location,
                    content=chunk,
                    headers={
                        **_auth(access_token),
                        "Content-Type": "video/mp4",
                        "Content-Range": f"bytes {offset}-{end}/{size}",
                    },
                )
                if response.status_code in (200, 201):
                    try:
                        data = response.json() if response.content else {}
                    except ValueError:
                        data = {}
                    video_id = str(data.get("id") or "") if isinstance(data, dict) else ""
                    if not video_id:
                        raise PublishError(tr("publish.youtube_no_id"))
                    if on_progress:
                        on_progress(0.96, tr("progress.youtube_processing"))
                    return {
                        "video_id": video_id,
                        "url": f"https://youtu.be/{video_id}",
                        "studio_url": f"https://studio.youtube.com/video/{video_id}/edit",
                        "privacy": status["privacyStatus"],
                        "publish_at": publish_at,
                    }
                if response.status_code == 308:
                    offset += len(chunk)
                    if on_progress:
                        on_progress(
                            0.02 + 0.94 * offset / size,
                            tr("progress.youtube_uploading"),
                        )
                    continue
                raise _error(response, tr("publish.youtube_interrupted"))

    raise PublishError(tr("publish.youtube_incomplete"))
