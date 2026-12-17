"""Recherche et import de ressources web (icônes, images) pour le Studio Motion.

Fournisseurs : Iconify (icônes open source, sans clé), Openverse (images CC/PD,
sans clé), Wikimedia Commons (images libres, sans clé) et Flaticon (icônes,
clé API optionnelle). Chaque résultat porte sa licence et son attribution,
enregistrées avec l'asset importé. L'import par URL directe est protégé
contre le SSRF (http/https, hôtes publics uniquement, redirections revalidées).
"""

from __future__ import annotations

import html
import ipaddress
import re
import socket
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urljoin, urlparse

import httpx

from ..config import Settings
from ..errors import PehiError
from ..i18n import tr
from .assets import ASSET_SUFFIXES, suffix_for_mime

USER_AGENT = "Pehi-Clip/0.1 (Motion Studio resources)"
TIMEOUT = 12.0
PROVIDERS = ("iconify", "flaticon", "openverse", "wikimedia")
FLATICON_KEY_SETTING = "motion_flaticon_api_key"

_CACHE: dict[tuple, tuple[float, Any]] = {}


class ResourceError(PehiError):
    """Erreur de recherche ou de téléchargement d'une ressource web."""


def _cached(key: tuple, ttl: float, loader):
    now = time.monotonic()
    hit = _CACHE.get(key)
    if hit is not None and hit[0] > now:
        return hit[1]
    value = loader()
    _CACHE[key] = (now + ttl, value)
    return value


# ------------------------------------------------------------------ config clé
def get_flaticon_key(settings: Settings, conn) -> str:
    try:
        row = conn.execute(
            "SELECT value FROM app_settings WHERE key = ?", (FLATICON_KEY_SETTING,)
        ).fetchone()
        if row and str(row["value"] or "").strip():
            return str(row["value"]).strip()
    except Exception:
        pass
    return (settings.motion_flaticon_api_key or "").strip()


def save_flaticon_key(conn, value: str) -> None:
    from ..util import now_iso

    conn.execute(
        """INSERT INTO app_settings (key, value, updated_at) VALUES (?, ?, ?)
           ON CONFLICT(key) DO UPDATE SET value = excluded.value,
                                          updated_at = excluded.updated_at""",
        (FLATICON_KEY_SETTING, value.strip(), now_iso()),
    )


def clear_flaticon_key(conn) -> None:
    conn.execute("DELETE FROM app_settings WHERE key = ?", (FLATICON_KEY_SETTING,))


def provider_catalog(settings: Settings, conn) -> list[dict]:
    return [
        {"id": "iconify", "kind": "icons", "configured": True},
        {
            "id": "flaticon",
            "kind": "icons",
            "configured": bool(get_flaticon_key(settings, conn)),
        },
        {"id": "openverse", "kind": "images", "configured": True},
        {"id": "wikimedia", "kind": "images", "configured": True},
    ]


# ------------------------------------------------------------------- HTTP base
def _http_json(
    provider: str,
    url: str,
    *,
    params: dict | None = None,
    headers: dict | None = None,
    method: str = "GET",
    json_body: dict | None = None,
) -> Any:
    merged = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    merged.update(headers or {})
    try:
        response = httpx.request(
            method,
            url,
            params=params,
            headers=merged,
            json=json_body,
            timeout=TIMEOUT,
            follow_redirects=True,
        )
    except httpx.HTTPError as exc:
        raise ResourceError(
            tr("resources.network_error", provider=provider, detail=str(exc)[:160])
        ) from exc
    if response.status_code >= 400:
        raise ResourceError(
            tr(
                "resources.provider_error",
                provider=provider,
                status=response.status_code,
                detail=(response.text or "")[:160],
            )
        )
    try:
        return response.json()
    except ValueError as exc:
        raise ResourceError(tr("resources.bad_response", provider=provider)) from exc


def _http_bytes(provider: str, url: str, *, max_bytes: int) -> tuple[bytes, str]:
    try:
        with httpx.stream(
            "GET",
            url,
            headers={"User-Agent": USER_AGENT},
            timeout=TIMEOUT,
            follow_redirects=True,
        ) as response:
            if response.status_code >= 400:
                raise ResourceError(
                    tr(
                        "resources.provider_error",
                        provider=provider,
                        status=response.status_code,
                        detail="download",
                    )
                )
            content_type = response.headers.get("content-type", "")
            chunks: list[bytes] = []
            total = 0
            for chunk in response.iter_bytes():
                total += len(chunk)
                if total > max_bytes:
                    raise ResourceError(tr("resources.too_large"))
                chunks.append(chunk)
            return b"".join(chunks), content_type
    except ResourceError:
        raise
    except httpx.HTTPError as exc:
        raise ResourceError(
            tr("resources.network_error", provider=provider, detail=str(exc)[:160])
        ) from exc


def _resolve_host(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [str(info[4][0]).split("%")[0] for info in infos]


def assert_public_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ResourceError(tr("resources.bad_url"))
    host = parsed.hostname
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        addresses = _resolve_host(host, port)
    except OSError as exc:
        raise ResourceError(tr("resources.unresolvable", host=host)) from exc
    if not addresses:
        raise ResourceError(tr("resources.unresolvable", host=host))
    for address in addresses:
        try:
            ip = ipaddress.ip_address(address)
        except ValueError as exc:
            raise ResourceError(tr("resources.bad_url")) from exc
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            raise ResourceError(tr("resources.private_url", host=host))


def download_url(url: str, *, max_bytes: int) -> tuple[bytes, str]:
    """Télécharge une URL publique en revalidant chaque redirection."""
    current = url.strip()
    for _ in range(4):
        assert_public_url(current)
        try:
            with httpx.stream(
                "GET",
                current,
                headers={"User-Agent": USER_AGENT},
                timeout=TIMEOUT,
                follow_redirects=False,
            ) as response:
                if response.status_code in (301, 302, 303, 307, 308):
                    location = response.headers.get("location")
                    if not location:
                        raise ResourceError(tr("resources.download_failed", status=0))
                    current = urljoin(current, location)
                    continue
                if response.status_code >= 400:
                    raise ResourceError(
                        tr("resources.download_failed", status=response.status_code)
                    )
                content_type = response.headers.get("content-type", "")
                chunks: list[bytes] = []
                total = 0
                for chunk in response.iter_bytes():
                    total += len(chunk)
                    if total > max_bytes:
                        raise ResourceError(tr("resources.too_large"))
                    chunks.append(chunk)
                return b"".join(chunks), content_type
        except ResourceError:
            raise
        except httpx.HTTPError as exc:
            raise ResourceError(
                tr("resources.network_error", provider="url", detail=str(exc)[:160])
            ) from exc
    raise ResourceError(tr("resources.too_many_redirects"))


def download_url_asset(url: str, *, max_bytes: int) -> tuple[bytes, str, str]:
    """Télécharge une URL et déduit (octets, nom de fichier, mime) du contenu."""
    data, content_type = download_url(url, max_bytes=max_bytes)
    path_suffix = Path(urlparse(url).path).suffix.lower()
    mime = (content_type or "").split(";")[0].strip().lower()
    if mime == "image/svg+xml":
        suffix = ".svg"
    elif mime in ("image/jpeg", "image/png", "image/webp", "video/mp4", "video/webm",
                  "video/quicktime", "audio/mpeg", "audio/mp4", "audio/wav",
                  "audio/ogg", "audio/flac", "audio/aac", "audio/opus"):
        suffix = suffix_for_mime(mime, ".png")
    elif path_suffix in ASSET_SUFFIXES:
        suffix = path_suffix
    else:
        suffix = suffix_for_mime(mime, ".png")
    detected = ASSET_SUFFIXES.get(suffix)
    if detected is None:
        raise ResourceError(tr("resources.unsupported_download", mime=mime or "?"))
    stem = Path(urlparse(url).path).stem or "asset"
    return data, f"{stem}{suffix}", detected[1]


# -------------------------------------------------------------------- Iconify
def _iconify_collection(prefix: str) -> dict:
    def load() -> dict:
        for endpoint in (
            f"https://api.iconify.design/collections?prefix={prefix}",
            f"https://api.iconify.design/collection?prefix={prefix}",
        ):
            try:
                data = _http_json("iconify", endpoint)
            except ResourceError:
                continue
            if not isinstance(data, dict):
                continue
            if isinstance(data.get(prefix), dict):
                data = data[prefix]
            if isinstance(data.get("info"), dict):
                data = data["info"]
            if data.get("license") or data.get("author") or data.get("name"):
                return data
        return {}

    return _cached(("iconify", prefix), 3600.0, load)


def _iconify_meta(prefix: str) -> tuple[str, str, str]:
    info = _iconify_collection(prefix)
    license_info = info.get("license") or {}
    author_info = info.get("author") or {}
    if not isinstance(license_info, dict):
        license_info = {"title": str(license_info)}
    if not isinstance(author_info, dict):
        author_info = {"name": str(author_info)}
    license_title = str(
        license_info.get("title") or license_info.get("spdx") or ""
    )
    license_url = str(license_info.get("url") or "")
    author = str(author_info.get("name") or author_info.get("url") or "")
    return license_title, license_url, author


def search_iconify(query: str, limit: int = 12) -> list[dict]:
    data = _http_json(
        "iconify",
        "https://api.iconify.design/search",
        params={"query": query, "limit": limit},
    )
    icons = data.get("icons") if isinstance(data, dict) else None
    results: list[dict] = []
    for full in (icons or [])[:limit]:
        full = str(full)
        if ":" not in full:
            continue
        prefix, name = full.split(":", 1)
        license_title, license_url, author = _iconify_meta(prefix)
        title = name.replace("-", " ").replace("_", " ")
        results.append(
            {
                "provider": "iconify",
                "id": full,
                "title": title,
                "kind": "icon",
                "preview_url": f"https://api.iconify.design/{prefix}/{name}.svg?height=96",
                "license": license_title,
                "license_url": license_url,
                "author": author,
                "source_url": f"https://icon-sets.iconify.design/{prefix}/{name}/",
                "attribution": " — ".join(
                    part for part in (f"{title} ({prefix})", author, license_title) if part
                ),
            }
        )
    return results


def fetch_iconify(icon_id: str, *, color: str = "", max_bytes: int) -> dict:
    match = re.fullmatch(r"([A-Za-z0-9_-]+):([A-Za-z0-9_.-]+)", icon_id.strip())
    if not match:
        raise ResourceError(tr("resources.bad_id"))
    prefix, name = match.groups()
    # Sans dimension explicite, Iconify renvoie width="1em" height="1em" :
    # Skia ne sait alors ni mesurer ni dessiner l'icône. On force un viewport
    # concret (512 px, ratio conservé par Iconify).
    params: dict[str, object] = {"height": 512}
    if re.fullmatch(r"#[0-9a-fA-F]{6}", color or ""):
        params["color"] = color
    url = f"https://api.iconify.design/{prefix}/{name}.svg?{urlencode(params)}"
    data, _content_type = _http_bytes("iconify", url, max_bytes=max_bytes)
    license_title, license_url, author = _iconify_meta(prefix)
    title = name.replace("-", " ").replace("_", " ")
    return {
        "data": data,
        "filename": f"{prefix}-{name}.svg",
        "kind": "image",
        "mime": "image/svg+xml",
        "meta": {
            "source": "iconify",
            "source_url": f"https://icon-sets.iconify.design/{prefix}/{name}/",
            "license": license_title,
            "license_url": license_url,
            "author": author,
            "attribution": " — ".join(
                part for part in (f"{title} ({prefix})", author, license_title) if part
            ),
        },
    }


# ------------------------------------------------------------------ Openverse
def _openverse_license(item: dict) -> str:
    raw = str(item.get("license") or "").strip().lower()
    version = str(item.get("license_version") or "").strip()
    if raw in ("cc0", "pdm", "public-domain", "publicdomain"):
        label = "CC0" if raw == "cc0" else "Public domain"
    else:
        suffix = raw[3:] if raw.startswith("cc-") else raw[2:] if raw.startswith("cc") else raw
        label = (
            "CC " + suffix.upper().replace("-", " ") if suffix else "CC"
        )
    return f"{label} {version}".strip()


def search_openverse(query: str, limit: int = 12) -> list[dict]:
    data = _http_json(
        "openverse",
        "https://api.openverse.org/v1/images/",
        params={
            "q": query,
            "page_size": max(1, min(limit, 20)),
            "license_type": "commercial",
        },
    )
    items = data.get("results") if isinstance(data, dict) else []
    results: list[dict] = []
    for item in (items or [])[:limit]:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        title = str(item.get("title") or item.get("id"))
        author = str(item.get("creator") or "")
        license_name = _openverse_license(item)
        source_url = str(
            item.get("foreign_landing_url") or item.get("url") or ""
        )
        results.append(
            {
                "provider": "openverse",
                "id": str(item["id"]),
                "title": title,
                "kind": "image",
                "preview_url": str(
                    item.get("thumbnail") or item.get("url") or ""
                ),
                "license": license_name,
                "license_url": str(
                    item.get("license_url")
                    or "https://creativecommons.org/licenses/"
                ),
                "author": author,
                "source_url": source_url,
                "width": int(item.get("width") or 0),
                "height": int(item.get("height") or 0),
                "attribution": " — ".join(
                    part for part in (title, author, license_name) if part
                ),
            }
        )
    return results


def fetch_openverse(identifier: str, *, color: str = "", max_bytes: int) -> dict:
    url = f"https://api.openverse.org/v1/images/{identifier.strip()}/"
    detail = _http_json("openverse", url)
    if not isinstance(detail, dict) or not detail.get("url"):
        raise ResourceError(tr("resources.bad_id"))
    title = str(detail.get("title") or identifier)
    author = str(detail.get("creator") or "")
    license_name = _openverse_license(detail)
    file_url = str(detail["url"])
    data, content_type = _http_bytes("openverse", file_url, max_bytes=max_bytes)
    mime = (
        (content_type or "").split(";")[0].strip().lower()
        or "image/png"
    )
    path_suffix = Path(urlparse(file_url).path).suffix.lower()
    suffix = suffix_for_mime(mime, path_suffix if path_suffix in ASSET_SUFFIXES else ".jpg")
    if suffix not in (".png", ".jpg", ".jpeg", ".webp"):
        suffix = ".jpg"
    stem = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40] or "image"
    return {
        "data": data,
        "filename": f"{stem}{suffix}",
        "kind": "image",
        "mime": mime,
        "meta": {
            "source": "openverse",
            "source_url": str(
                detail.get("foreign_landing_url") or file_url
            ),
            "license": license_name,
            "license_url": str(
                detail.get("license_url")
                or "https://creativecommons.org/licenses/"
            ),
            "author": author,
            "attribution": " — ".join(
                part for part in (title, author, license_name) if part
            ),
        },
    }


# ------------------------------------------------------------------- Wikimedia
def _strip_html(value: object) -> str:
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _wikimedia_meta(imageinfo: dict) -> tuple[str, str, str, str]:
    ext = imageinfo.get("extmetadata") or {}
    license_name = _strip_html(
        (ext.get("LicenseShortName") or {}).get("value")
        or (ext.get("License") or {}).get("value")
        or ""
    )
    license_url = _strip_html(
        (ext.get("LicenseUrl") or {}).get("value") or ""
    )
    author = _strip_html(
        (ext.get("Artist") or {}).get("value")
        or (ext.get("Credit") or {}).get("value")
        or ""
    )
    description = _strip_html(
        (ext.get("ImageDescription") or {}).get("value") or ""
    )
    return license_name, license_url, author, description


def search_wikimedia(query: str, limit: int = 12) -> list[dict]:
    data = _http_json(
        "wikimedia",
        "https://commons.wikimedia.org/w/api.php",
        params={
            "action": "query",
            "generator": "search",
            "gsrsearch": query,
            "gsrnamespace": 6,
            "gsrlimit": max(1, min(limit, 20)),
            "prop": "imageinfo",
            "iiprop": "url|extmetadata|size|mime",
            "iiurlwidth": 640,
            "format": "json",
            "origin": "*",
        },
    )
    pages = (data.get("query") or {}).get("pages") if isinstance(data, dict) else {}
    results: list[dict] = []
    for page in sorted(
        (pages or {}).values(), key=lambda item: int(item.get("index") or 0)
    )[:limit]:
        infos = page.get("imageinfo") or []
        if not infos:
            continue
        info = infos[0]
        mime = str(info.get("mime") or "")
        if mime and not mime.startswith("image/"):
            continue
        license_name, license_url, author, description = _wikimedia_meta(info)
        title = str(page.get("title") or "").replace("File:", "")
        page_id = int(page.get("pageid") or 0)
        if not page_id:
            continue
        results.append(
            {
                "provider": "wikimedia",
                "id": f"wikimedia:{page_id}",
                "title": title,
                "kind": "image",
                "preview_url": str(info.get("thumburl") or info.get("url") or ""),
                "license": license_name,
                "license_url": license_url,
                "author": author,
                "source_url": str(
                    info.get("descriptionurl")
                    or f"https://commons.wikimedia.org/?curid={page_id}"
                ),
                "width": int(info.get("width") or 0),
                "height": int(info.get("height") or 0),
                "attribution": " — ".join(
                    part
                    for part in (
                        title,
                        author,
                        license_name,
                        description[:80] if description else "",
                    )
                    if part
                ),
            }
        )
    return results


def fetch_wikimedia(resource_id: str, *, color: str = "", max_bytes: int) -> dict:
    match = re.fullmatch(r"(?:wikimedia:)?(\d+)", resource_id.strip())
    if not match:
        raise ResourceError(tr("resources.bad_id"))
    page_id = int(match.group(1))
    data = _http_json(
        "wikimedia",
        "https://commons.wikimedia.org/w/api.php",
        params={
            "action": "query",
            "pageids": page_id,
            "prop": "imageinfo",
            "iiprop": "url|extmetadata|size|mime",
            "iiurlwidth": 1600,
            "format": "json",
        },
    )
    pages = (data.get("query") or {}).get("pages") if isinstance(data, dict) else {}
    page = next(iter((pages or {}).values()), None)
    infos = (page or {}).get("imageinfo") or []
    if not infos:
        raise ResourceError(tr("resources.bad_id"))
    info = infos[0]
    file_url = str(info.get("thumburl") or info.get("url") or "")
    if not file_url:
        raise ResourceError(tr("resources.bad_id"))
    content, content_type = _http_bytes("wikimedia", file_url, max_bytes=max_bytes)
    mime = (content_type or "").split(";")[0].strip().lower() or str(
        info.get("mime") or "image/jpeg"
    )
    path_suffix = Path(urlparse(file_url).path).suffix.lower()
    suffix = suffix_for_mime(mime, path_suffix if path_suffix in ASSET_SUFFIXES else ".jpg")
    if suffix not in (".png", ".jpg", ".jpeg", ".webp", ".svg"):
        suffix = ".jpg"
    license_name, license_url, author, description = _wikimedia_meta(info)
    title = str((page or {}).get("title") or f"commons-{page_id}").replace(
        "File:", ""
    )
    stem = re.sub(r"[^a-z0-9]+", "-", Path(title).stem.lower()).strip("-")[:40] or "image"
    return {
        "data": content,
        "filename": f"{stem}{suffix}",
        "kind": "image",
        "mime": mime,
        "meta": {
            "source": "wikimedia",
            "source_url": str(
                info.get("descriptionurl")
                or f"https://commons.wikimedia.org/?curid={page_id}"
            ),
            "license": license_name,
            "license_url": license_url,
            "author": author,
            "attribution": " — ".join(
                part
                for part in (
                    title,
                    author,
                    license_name,
                    description[:80] if description else "",
                )
                if part
            ),
        },
    }


# ------------------------------------------------------------------- Flaticon
def _flaticon_token(key: str) -> str:
    def load() -> str:
        data = _http_json(
            "flaticon",
            "https://api.flaticon.com/v3/app/authentication",
            method="POST",
            json_body={"apikey": key},
        )
        token = ""
        if isinstance(data, dict):
            token = str(
                data.get("token")
                or data.get("access_token")
                or data.get("data", {}).get("token")
                or ""
            )
        if not token:
            raise ResourceError(tr("resources.flaticon_auth_failed"))
        return token

    return _cached(("flaticon_token", key[-8:]), 3000.0, load)


def _pick_flaticon_url(value: object, preferred=("512", "256", "128", "64")) -> str:
    if isinstance(value, str):
        return value if value.startswith("http") else ""
    if isinstance(value, dict):
        for key in ("png", "svg"):
            if key in value:
                found = _pick_flaticon_url(value[key], preferred)
                if found:
                    return found
        for key in preferred:
            if key in value:
                found = _pick_flaticon_url(value[key], preferred)
                if found:
                    return found
        for item in value.values():
            found = _pick_flaticon_url(item, preferred)
            if found:
                return found
    if isinstance(value, list):
        for item in value:
            found = _pick_flaticon_url(item, preferred)
            if found:
                return found
    return ""


def search_flaticon(
    settings: Settings, conn, query: str, limit: int = 12
) -> list[dict]:
    key = get_flaticon_key(settings, conn)
    if not key:
        raise ResourceError(tr("resources.flaticon_not_configured"))
    token = _flaticon_token(key)
    data = _http_json(
        "flaticon",
        "https://api.flaticon.com/v3/search/icons",
        params={"q": query, "count": max(1, min(limit, 20)), "type": "icon"},
        headers={"Authorization": f"Bearer {token}"},
    )
    items = []
    if isinstance(data, dict):
        items = data.get("data") or data.get("icons") or data.get("items") or []
    elif isinstance(data, list):
        items = data
    results: list[dict] = []
    for item in (items or [])[:limit]:
        if not isinstance(item, dict):
            continue
        icon_id = str(item.get("id") or item.get("icon_id") or "")
        if not icon_id:
            continue
        title = str(item.get("description") or item.get("title") or "icon")
        download_url = _pick_flaticon_url(item.get("images") or item) or str(
            item.get("image") or item.get("url") or ""
        )
        if not download_url:
            continue
        author = str(item.get("author") or item.get("author_name") or "Flaticon")
        source_url = str(
            item.get("link")
            or item.get("permalink")
            or f"https://www.flaticon.com/free-icon/{icon_id}"
        )
        result = {
            "provider": "flaticon",
            "id": icon_id,
            "title": title,
            "kind": "icon",
            "preview_url": download_url,
            "license": "Flaticon License",
            "license_url": "https://www.flaticon.com/license",
            "author": author,
            "source_url": source_url,
            "attribution": f"{title} — {author} — Flaticon License",
            "_download_url": download_url,
        }
        results.append(result)
        _CACHE[("flaticon_item", icon_id)] = (
            time.monotonic() + 900.0,
            {
                "title": title,
                "download_url": download_url,
                "author": author,
                "source_url": source_url,
            },
        )
    return results


def fetch_flaticon(settings: Settings, conn, icon_id: str, *, max_bytes: int) -> dict:
    if not get_flaticon_key(settings, conn):
        raise ResourceError(tr("resources.flaticon_not_configured"))
    hit = _CACHE.get(("flaticon_item", icon_id.strip()))
    if hit is None or hit[0] <= time.monotonic():
        raise ResourceError(tr("resources.flaticon_expired"))
    info = hit[1]
    data, content_type = _http_bytes(
        "flaticon", info["download_url"], max_bytes=max_bytes
    )
    mime = (content_type or "image/png").split(";")[0].strip().lower()
    suffix = suffix_for_mime(mime, ".png")
    if suffix not in (".png", ".svg", ".jpg", ".jpeg", ".webp"):
        suffix = ".png"
    stem = re.sub(r"[^a-z0-9]+", "-", info["title"].lower()).strip("-")[:40] or "icon"
    return {
        "data": data,
        "filename": f"{stem}{suffix}",
        "kind": "image",
        "mime": mime,
        "meta": {
            "source": "flaticon",
            "source_url": info["source_url"],
            "license": "Flaticon License",
            "license_url": "https://www.flaticon.com/license",
            "author": info["author"],
            "attribution": f"{info['title']} — {info['author']} — Flaticon License",
        },
    }


# -------------------------------------------------------------------- façade
def search_resources(
    settings: Settings,
    conn,
    *,
    provider: str,
    query: str,
    limit: int = 12,
) -> dict:
    provider = provider.strip().lower()
    query = re.sub(r"\s+", " ", query or "").strip()
    if len(query) < 2:
        raise ResourceError(tr("resources.query_short"))
    if provider not in PROVIDERS:
        raise ResourceError(tr("resources.unknown_provider", provider=provider))
    limit = max(1, min(int(limit or 12), 24))
    if provider == "iconify":
        results = search_iconify(query, limit)
    elif provider == "openverse":
        results = search_openverse(query, limit)
    elif provider == "wikimedia":
        results = search_wikimedia(query, limit)
    else:
        results = search_flaticon(settings, conn, query, limit)
    for item in results:
        item.pop("_download_url", None)
    return {"provider": provider, "query": query, "results": results}


def fetch_resource(
    settings: Settings,
    conn,
    *,
    provider: str,
    resource_id: str,
    color: str = "",
    max_bytes: int,
) -> dict:
    provider = provider.strip().lower()
    resource_id = str(resource_id or "").strip()
    if not resource_id:
        raise ResourceError(tr("resources.bad_id"))
    if provider == "iconify":
        return fetch_iconify(resource_id, color=color, max_bytes=max_bytes)
    if provider == "openverse":
        return fetch_openverse(resource_id, color=color, max_bytes=max_bytes)
    if provider == "wikimedia":
        return fetch_wikimedia(resource_id, color=color, max_bytes=max_bytes)
    if provider == "flaticon":
        return fetch_flaticon(settings, conn, resource_id, max_bytes=max_bytes)
    raise ResourceError(tr("resources.unknown_provider", provider=provider))


def credits_text(assets: list[dict]) -> str:
    """Feuille de crédits markdown pour les médias externes d'un film."""
    lines = ["# Crédits médias", ""]
    found = False
    for asset in assets:
        source = str(asset.get("source") or "")
        if source in ("", "upload"):
            continue
        found = True
        name = str(asset.get("name") or "")
        author = str(asset.get("author") or "")
        license_name = str(asset.get("license") or "")
        url = str(asset.get("source_url") or "")
        attribution = str(asset.get("attribution") or "")
        detail = attribution or " — ".join(
            part for part in (name, author, license_name) if part
        )
        suffix = f" — {url}" if url else ""
        lines.append(f"- {detail}{suffix}")
    if not found:
        lines.append("Aucun média externe (tous les médias sont des imports personnels).")
    lines.append("")
    return "\n".join(lines)
