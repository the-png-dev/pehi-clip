"""Publications YouTube et TikTok : OAuth, jetons et exécution.

Les secrets (client secret, access/refresh tokens) vivent dans `app_settings`,
donc dans la base SQLite locale du projet, et ne sont jamais renvoyés par
l'API. La publication elle-même est un travail du worker, comme le rendu.

YouTube publie via `publishAt` : l'envoi part tout de suite, YouTube gère
l'heure. TikTok n'a pas d'équivalent : une publication programmée reste en base
et le worker déclenche l'envoi à l'échéance.
"""

from __future__ import annotations

import json
import logging
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from . import jobs, repo, tiktok, youtube
from .config import Settings
from .errors import ConfigError, PehiError, PublishError
from .util import now_iso, utcnow

CONFIG_KEY = "youtube_config"
TOKENS_KEY = "youtube_tokens"
STATE_KEY = "youtube_oauth_state"

TIKTOK_CONFIG_KEY = "tiktok_config"
TIKTOK_TOKENS_KEY = "tiktok_tokens"
TIKTOK_STATE_KEY = "tiktok_oauth_state"

STATE_TTL = timedelta(minutes=15)
POLL_COOLDOWN = timedelta(seconds=5)

log = logging.getLogger("pehi.publications")

Progress = Callable[[float, str], None]


@dataclass(frozen=True)
class YoutubeConfig:
    client_id: str
    client_secret: str


@dataclass(frozen=True)
class TiktokConfig:
    client_key: str
    client_secret: str


# --------------------------------------------------------------------- stockage
def _load(conn, key: str) -> dict[str, Any] | None:
    if conn is None:
        return None
    row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
    if row is None:
        return None
    try:
        data = json.loads(row["value"])
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _save(conn, key: str, payload: dict[str, Any]) -> None:
    conn.execute(
        """INSERT INTO app_settings (key, value, updated_at) VALUES (?, ?, ?)
           ON CONFLICT(key) DO UPDATE
           SET value = excluded.value, updated_at = excluded.updated_at""",
        (key, json.dumps(payload, ensure_ascii=False), now_iso()),
    )


def _delete(conn, key: str) -> None:
    conn.execute("DELETE FROM app_settings WHERE key = ?", (key,))


def _secret_hint(secret: str) -> str:
    if not secret:
        return ""
    return f"…{secret[-4:]}" if len(secret) > 6 else "…"


def _state_valid(stored: dict[str, Any] | None, state: str) -> bool:
    if not stored or not state or stored.get("state") != state:
        return False
    try:
        created = datetime.fromisoformat(str(stored.get("created_at") or ""))
    except ValueError:
        return False
    return utcnow() - created <= STATE_TTL


def _token_expired(stored: dict[str, Any]) -> bool:
    try:
        expires = datetime.fromisoformat(str(stored.get("expires_at") or ""))
    except ValueError:
        return True
    return expires <= utcnow()


# ------------------------------------------------------------------- YouTube
def redirect_uri(settings: Settings) -> str:
    return f"{settings.public_base_url.rstrip('/')}/api/oauth/youtube/callback"


def resolve_config(settings: Settings, conn) -> YoutubeConfig | None:
    stored = _load(conn, CONFIG_KEY) or {}
    client_id = str(stored.get("client_id") or settings.youtube_client_id or "").strip()
    client_secret = str(
        stored.get("client_secret") or settings.youtube_client_secret or ""
    ).strip()
    if not client_id or not client_secret:
        return None
    return YoutubeConfig(client_id=client_id, client_secret=client_secret)


def save_config(
    settings: Settings,
    conn,
    *,
    client_id: str,
    client_secret: str | None = None,
    clear_secret: bool = False,
) -> YoutubeConfig:
    client_id = client_id.strip()
    if not client_id:
        raise ConfigError("identifiant client OAuth requis")
    stored = _load(conn, CONFIG_KEY) or {}
    if clear_secret:
        secret = ""
    elif client_secret:
        secret = client_secret.strip()
    else:
        secret = str(stored.get("client_secret") or settings.youtube_client_secret or "")
    _save(conn, CONFIG_KEY, {"client_id": client_id, "client_secret": secret})
    return YoutubeConfig(client_id=client_id, client_secret=secret)


def disconnect(conn, *, forget_config: bool = False) -> None:
    _delete(conn, TOKENS_KEY)
    _delete(conn, STATE_KEY)
    if forget_config:
        _delete(conn, CONFIG_KEY)


def save_tokens(conn, tokens: dict[str, Any]) -> None:
    _save(conn, TOKENS_KEY, tokens)


def describe(settings: Settings, conn) -> dict[str, Any]:
    """Vue jamais secrète de la connexion YouTube."""
    config = resolve_config(settings, conn)
    stored = _load(conn, TOKENS_KEY) or {}
    secret = config.client_secret if config else ""
    channel = str(stored.get("channel_title") or "")
    return {
        "configured": config is not None,
        "client_id": config.client_id if config else "",
        "client_secret_set": bool(secret),
        "client_secret_hint": _secret_hint(secret),
        "connected": bool(stored.get("refresh_token") or stored.get("access_token")),
        "channel": channel,
        "channel_id": str(stored.get("channel_id") or ""),
        "account": channel,
        "account_id": str(stored.get("channel_id") or ""),
        "redirect_uri": redirect_uri(settings),
        "source": "database" if _load(conn, CONFIG_KEY) is not None else "environnement",
    }


def start_auth(settings: Settings, conn) -> str:
    config = resolve_config(settings, conn)
    if config is None:
        raise ConfigError(
            "identifiants OAuth YouTube absents — renseignez l'identifiant et le "
            "secret client dans Réglages → Publication"
        )
    state = secrets.token_urlsafe(24)
    _save(conn, STATE_KEY, {"state": state, "created_at": now_iso()})
    return youtube.auth_url(
        client_id=config.client_id,
        redirect_uri=redirect_uri(settings),
        state=state,
    )


def handle_callback(settings: Settings, conn, *, state: str, code: str) -> dict[str, Any]:
    stored = _load(conn, STATE_KEY)
    # Usage unique, même si l'échange échoue ensuite.
    _delete(conn, STATE_KEY)
    if not _state_valid(stored, state):
        raise PublishError("retour OAuth invalide ou déjà utilisé — relancez la connexion")
    if not code:
        raise PublishError("Google n'a pas renvoyé de code d'autorisation")
    config = resolve_config(settings, conn)
    if config is None:
        raise ConfigError("identifiants OAuth YouTube absents")
    tokens = youtube.exchange_code(
        client_id=config.client_id,
        client_secret=config.client_secret,
        code=code,
        redirect_uri=redirect_uri(settings),
    )
    info = youtube.channel_info(tokens["access_token"])
    tokens.update({"channel_id": info["id"], "channel_title": info["title"]})
    _save(conn, TOKENS_KEY, tokens)
    return tokens


def access_token(settings: Settings, conn) -> str:
    """Jeton d'accès YouTube valide, rafraîchi si nécessaire."""
    stored = _load(conn, TOKENS_KEY) or {}
    access = str(stored.get("access_token") or "")
    if not access:
        raise PublishError(
            "YouTube n'est pas connecté — Réglages → Publication → Connecter YouTube"
        )
    if not _token_expired(stored):
        return access

    refresh_token = str(stored.get("refresh_token") or "")
    if not refresh_token:
        raise PublishError(
            "jeton YouTube expiré et aucun refresh token — reconnectez le compte"
        )
    config = resolve_config(settings, conn)
    if config is None:
        raise PublishError("identifiants OAuth YouTube absents")
    try:
        fresh = youtube.refresh_access_token(
            client_id=config.client_id,
            client_secret=config.client_secret,
            refresh_token=refresh_token,
        )
    except PublishError as exc:
        raise PublishError(f"{exc} — reconnectez YouTube depuis les Réglages") from exc
    fresh["channel_id"] = str(stored.get("channel_id") or "")
    fresh["channel_title"] = str(stored.get("channel_title") or "")
    _save(conn, TOKENS_KEY, fresh)
    return str(fresh["access_token"])


# ------------------------------------------------------------------- TikTok
def tiktok_redirect_uri(settings: Settings) -> str:
    explicit = settings.tiktok_redirect_uri.strip()
    if explicit:
        return explicit
    return f"{settings.public_base_url.rstrip('/')}/api/oauth/tiktok/callback"


def resolve_tiktok_config(settings: Settings, conn) -> TiktokConfig | None:
    stored = _load(conn, TIKTOK_CONFIG_KEY) or {}
    client_key = str(
        stored.get("client_key") or settings.tiktok_client_key or ""
    ).strip()
    client_secret = str(
        stored.get("client_secret") or settings.tiktok_client_secret or ""
    ).strip()
    if not client_key or not client_secret:
        return None
    return TiktokConfig(client_key=client_key, client_secret=client_secret)


def save_tiktok_config(
    settings: Settings,
    conn,
    *,
    client_key: str,
    client_secret: str | None = None,
    clear_secret: bool = False,
) -> TiktokConfig:
    client_key = client_key.strip()
    if not client_key:
        raise ConfigError("client key TikTok requis")
    stored = _load(conn, TIKTOK_CONFIG_KEY) or {}
    if clear_secret:
        secret = ""
    elif client_secret:
        secret = client_secret.strip()
    else:
        secret = str(
            stored.get("client_secret") or settings.tiktok_client_secret or ""
        )
    _save(conn, TIKTOK_CONFIG_KEY, {"client_key": client_key, "client_secret": secret})
    return TiktokConfig(client_key=client_key, client_secret=secret)


def disconnect_tiktok(conn, *, forget_config: bool = False) -> None:
    _delete(conn, TIKTOK_TOKENS_KEY)
    _delete(conn, TIKTOK_STATE_KEY)
    if forget_config:
        _delete(conn, TIKTOK_CONFIG_KEY)


def save_tiktok_tokens(conn, tokens: dict[str, Any]) -> None:
    _save(conn, TIKTOK_TOKENS_KEY, tokens)


def describe_tiktok(settings: Settings, conn) -> dict[str, Any]:
    """Vue jamais secrète de la connexion TikTok."""
    config = resolve_tiktok_config(settings, conn)
    stored = _load(conn, TIKTOK_TOKENS_KEY) or {}
    secret = config.client_secret if config else ""
    username = str(stored.get("username") or "")
    display_name = str(stored.get("display_name") or "")
    return {
        "configured": config is not None,
        "client_id": config.client_key if config else "",
        "client_secret_set": bool(secret),
        "client_secret_hint": _secret_hint(secret),
        "connected": bool(stored.get("refresh_token") or stored.get("access_token")),
        "account": display_name or username,
        "account_username": username,
        "account_id": str(stored.get("open_id") or ""),
        "redirect_uri": tiktok_redirect_uri(settings),
        "source": (
            "database"
            if _load(conn, TIKTOK_CONFIG_KEY) is not None
            else "environnement"
        ),
    }


def start_tiktok_auth(settings: Settings, conn) -> str:
    config = resolve_tiktok_config(settings, conn)
    if config is None:
        raise ConfigError(
            "identifiants OAuth TikTok absents — renseignez le client key et le "
            "secret dans Réglages → Publication"
        )
    verifier, challenge = tiktok.pkce_pair()
    state = secrets.token_urlsafe(24)
    _save(
        conn,
        TIKTOK_STATE_KEY,
        {"state": state, "verifier": verifier, "created_at": now_iso()},
    )
    return tiktok.auth_url(
        client_key=config.client_key,
        redirect_uri=tiktok_redirect_uri(settings),
        state=state,
        code_challenge=challenge,
    )


def handle_tiktok_callback(
    settings: Settings, conn, *, state: str, code: str
) -> dict[str, Any]:
    stored = _load(conn, TIKTOK_STATE_KEY)
    _delete(conn, TIKTOK_STATE_KEY)
    if not _state_valid(stored, state):
        raise PublishError("retour OAuth invalide ou déjà utilisé — relancez la connexion")
    if not code:
        raise PublishError("TikTok n'a pas renvoyé de code d'autorisation")
    verifier = str((stored or {}).get("verifier") or "")
    if not verifier:
        raise PublishError("vérificateur PKCE absent — relancez la connexion")
    config = resolve_tiktok_config(settings, conn)
    if config is None:
        raise ConfigError("identifiants OAuth TikTok absents")
    tokens = tiktok.exchange_code(
        client_key=config.client_key,
        client_secret=config.client_secret,
        code=code,
        redirect_uri=tiktok_redirect_uri(settings),
        code_verifier=verifier,
    )
    profile = tiktok.user_info(tokens["access_token"])
    tokens.update(
        {
            "open_id": profile["open_id"] or tokens.get("open_id", ""),
            "username": profile["username"],
            "display_name": profile["display_name"],
        }
    )
    _save(conn, TIKTOK_TOKENS_KEY, tokens)
    return tokens


def tiktok_access_token(settings: Settings, conn) -> str:
    """Jeton d'accès TikTok valide, rafraîchi si nécessaire."""
    stored = _load(conn, TIKTOK_TOKENS_KEY) or {}
    access = str(stored.get("access_token") or "")
    if not access:
        raise PublishError(
            "TikTok n'est pas connecté — Réglages → Publication → Connecter TikTok"
        )
    if not _token_expired(stored):
        return access

    refresh_token = str(stored.get("refresh_token") or "")
    if not refresh_token:
        raise PublishError(
            "jeton TikTok expiré et aucun refresh token — reconnectez le compte"
        )
    config = resolve_tiktok_config(settings, conn)
    if config is None:
        raise PublishError("identifiants OAuth TikTok absents")
    try:
        fresh = tiktok.refresh_access_token(
            client_key=config.client_key,
            client_secret=config.client_secret,
            refresh_token=refresh_token,
        )
    except PublishError as exc:
        raise PublishError(f"{exc} — reconnectez TikTok depuis les Réglages") from exc
    fresh["username"] = str(stored.get("username") or "")
    fresh["display_name"] = str(stored.get("display_name") or "")
    if not fresh.get("open_id"):
        fresh["open_id"] = str(stored.get("open_id") or "")
    _save(conn, TIKTOK_TOKENS_KEY, fresh)
    return str(fresh["access_token"])


# -------------------------------------------------------------------- exécution
def run_publish(
    settings: Settings,
    conn,
    job: dict,
    *,
    on_progress: Progress | None = None,
) -> None:
    """Travail `publish` : envoie le clip sur la plateforme de la publication."""
    payload = job.get("payload") or {}
    publication_id = str(payload.get("publication_id") or "")
    publication = repo.get_publication(conn, publication_id)
    if publication is None:
        raise PublishError("publication introuvable")
    if publication["status"] in (
        "cancelled",
        "published",
        "uploaded",
        "processing",
        "scheduled",
    ):
        return

    clip = repo.get_clip(conn, publication["clip_id"])
    if clip is None:
        raise PublishError("clip introuvable")
    path = Path(clip.get("output_path") or "")
    if clip.get("status") != "ready" or not path.is_file():
        raise PublishError("le clip n'est plus disponible — relancez son rendu")

    repo.update_publication(conn, publication_id, status="uploading", error="")
    if publication.get("platform") == "tiktok":
        _publish_tiktok(
            settings, conn, publication, path, on_progress=on_progress
        )
    else:
        _publish_youtube(
            settings, conn, publication, path, on_progress=on_progress
        )


def _publish_youtube(
    settings: Settings,
    conn,
    publication: dict,
    path: Path,
    *,
    on_progress: Progress | None,
) -> None:
    publication_id = publication["id"]
    try:
        token = access_token(settings, conn)
        result = youtube.upload_video(
            access_token=token,
            path=path,
            title=publication["title"],
            description=publication["description"],
            tags=list(publication["tags"]),
            privacy_status=publication["privacy"],
            publish_at=publication["publish_at"],
            category_id=settings.youtube_category_id,
            on_progress=on_progress,
        )
    except PehiError as exc:
        repo.update_publication(
            conn, publication_id, status="failed", error=str(exc)[:800]
        )
        raise

    stored = _load(conn, TOKENS_KEY) or {}
    status = (
        "scheduled"
        if publication["mode"] == "schedule" and publication["publish_at"]
        else "published"
    )
    repo.update_publication(
        conn,
        publication_id,
        status=status,
        video_id=result["video_id"],
        video_url=result["url"],
        channel=str(stored.get("channel_title") or ""),
        uploaded_at=now_iso(),
        error="",
    )
    if on_progress:
        on_progress(1.0, "Publié" if status == "published" else "Programmé sur YouTube")


def _publish_tiktok(
    settings: Settings,
    conn,
    publication: dict,
    path: Path,
    *,
    on_progress: Progress | None,
) -> None:
    publication_id = publication["id"]
    delivery = str(publication.get("delivery") or "direct")
    try:
        token = tiktok_access_token(settings, conn)
        result = tiktok.upload_video(
            access_token=token,
            path=path,
            title=publication["title"],
            delivery=delivery,
            privacy=publication["privacy"],
            on_progress=on_progress,
        )
    except PehiError as exc:
        repo.update_publication(
            conn, publication_id, status="failed", error=str(exc)[:800]
        )
        raise

    stored = _load(conn, TIKTOK_TOKENS_KEY) or {}
    # Brouillon : le clip est dans la boîte de réception TikTok. Direct : TikTok
    # transcode encore, le statut définitif arrive par `poll_tiktok`.
    status = "uploaded" if delivery == "draft" else "processing"
    repo.update_publication(
        conn,
        publication_id,
        status=status,
        video_id=result["publish_id"],
        channel=str(stored.get("display_name") or stored.get("username") or ""),
        uploaded_at=now_iso(),
        error="",
    )
    if on_progress:
        on_progress(
            1.0,
            "Déposé dans TikTok" if status == "uploaded" else "Traitement par TikTok",
        )


def mark_published(conn) -> int:
    """YouTube : bascule les publications programmées dont l'heure est passée."""
    stamp = now_iso()
    cursor = conn.execute(
        """UPDATE publications SET status = 'published', updated_at = ?
           WHERE platform = 'youtube' AND status = 'scheduled'
             AND publish_at != '' AND publish_at <= ?""",
        (stamp, stamp),
    )
    return cursor.rowcount or 0


def enqueue_due_tiktok(conn) -> int:
    """TikTok : met en file les publications programmées arrivées à échéance."""
    stamp = now_iso()
    rows = conn.execute(
        """SELECT p.id, p.clip_id, c.project_id AS project_id
           FROM publications p
           JOIN clips c ON c.id = p.clip_id
           WHERE p.platform = 'tiktok' AND p.status = 'scheduled'
             AND p.publish_at != '' AND p.publish_at <= ?
           ORDER BY p.publish_at
           LIMIT 20""",
        (stamp,),
    ).fetchall()
    count = 0
    for row in rows:
        # Bascule atomique : deux processus ne peuvent pas enfiler deux fois.
        cursor = conn.execute(
            """UPDATE publications SET status = 'queued', updated_at = ?
               WHERE id = ? AND status = 'scheduled'""",
            (stamp, row["id"]),
        )
        if not cursor.rowcount:
            continue
        jobs.enqueue(
            conn,
            kind="publish",
            project_id=row["project_id"],
            clip_id=row["clip_id"],
            payload={"publication_id": row["id"]},
        )
        count += 1
    return count


def poll_tiktok(settings: Settings, conn) -> int:
    """Interroge TikTok pour les envois directs en cours de traitement."""
    cooldown = (utcnow() - POLL_COOLDOWN).isoformat(timespec="seconds")
    rows = conn.execute(
        """SELECT id FROM publications
           WHERE platform = 'tiktok' AND status = 'processing' AND updated_at <= ?
           ORDER BY updated_at LIMIT 5""",
        (cooldown,),
    ).fetchall()
    count = 0
    for row in rows:
        publication = repo.get_publication(conn, row["id"])
        if publication is None:
            continue
        try:
            token = tiktok_access_token(settings, conn)
            state = tiktok.fetch_status(
                access_token=token, publish_id=str(publication["video_id"])
            )
        except PehiError as exc:
            # Erreur passagère : on repousse simplement la prochaine interrogation.
            log.warning("statut TikTok %s indisponible : %s", row["id"], exc)
            repo.update_publication(conn, row["id"], status="processing")
            continue

        state_name = state["status"]
        if state_name == tiktok.STATUS_COMPLETE:
            stored = _load(conn, TIKTOK_TOKENS_KEY) or {}
            username = str(stored.get("username") or "")
            video_url = ""
            if username and state["post_ids"]:
                video_url = f"https://www.tiktok.com/@{username}/video/{state['post_ids'][0]}"
            repo.update_publication(
                conn,
                row["id"],
                status="published",
                video_url=video_url,
                error="",
            )
            count += 1
        elif state_name == tiktok.STATUS_FAILED:
            repo.update_publication(
                conn,
                row["id"],
                status="failed",
                error=(state["fail_reason"] or "TikTok a refusé la vidéo")[:800],
            )
            count += 1
        else:
            repo.update_publication(conn, row["id"], status="processing")
    return count


def mark_orphaned(conn) -> int:
    """Un worker tué laisse une ligne `uploading` : on la signale en échec."""
    active: set[str] = set()
    rows = conn.execute(
        "SELECT payload FROM jobs WHERE kind = 'publish' AND status IN ('queued', 'running')"
    ).fetchall()
    for row in rows:
        try:
            publication_id = json.loads(row["payload"] or "{}").get("publication_id")
        except (TypeError, ValueError):
            continue
        if publication_id:
            active.add(str(publication_id))
    count = 0
    for row in conn.execute(
        "SELECT id FROM publications WHERE status = 'uploading'"
    ).fetchall():
        if row["id"] in active:
            continue
        repo.update_publication(
            conn,
            row["id"],
            status="failed",
            error="envoi interrompu — relancez la publication",
        )
        count += 1
    return count


def enqueue(conn, publication: dict, *, project_id: str, clip_id: str) -> dict:
    return jobs.enqueue(
        conn,
        kind="publish",
        project_id=project_id,
        clip_id=clip_id,
        payload={"publication_id": publication["id"]},
    )
