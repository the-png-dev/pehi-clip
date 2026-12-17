"""Recherche automatique de ressources web par l'IA pour un film motion.

L'IA directrice choisit elle-même les icônes/images utiles (requête, genre,
nom, couleur), le studio interroge les fournisseurs ouverts (Iconify,
Openverse, Wikimedia, Flaticon si une clé est configurée), télécharge le
meilleur résultat et l'ajoute à la bibliothèque du film avec licence et
attribution. Le plan suivant voit les assets réels et peut les utiliser dans
ses scènes custom.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .. import repo
from ..ai import AiClient
from ..config import AiConfig, Settings
from ..i18n import tr
from . import assets as motion_assets
from . import prompts as motion_prompts
from . import resources as motion_resources

log = logging.getLogger("pehi.motion.autoresources")

MAX_REQUESTS = 6
MAX_ICONS = 4
MAX_IMAGES = 3
MAX_COUNT_PER_REQUEST = 2
PROVIDERS_BY_KIND = {"icon": ("iconify", "flaticon"), "image": ("openverse", "wikimedia")}
DEFAULT_PROVIDER = {"icon": "iconify", "image": "openverse"}

SYSTEM = """You are the motion design art director choosing web resources (icons and photographs) for a short typographic film.
You decide yourself which visuals would make the film clearer and more striking: do not ask the user.
Return ONLY strict JSON:
{"resources": [
  {"provider": "iconify" | "flaticon" | "openverse" | "wikimedia",
   "kind": "icon" | "image",
   "query": "short concrete English search query",
   "name": "short-lowercase-slug",
   "count": 1,
   "color": "#RRGGBB"}
]}

Rules:
- Ask for 0 to 5 resources that genuinely serve the brief, brand context or scenes. Empty list is fine for abstract text-only films.
- Prefer Iconify icons for concepts, objects and symbols (tractor, shield, handshake, certificate, bank, truck, field, chart...).
- Use Openverse or Wikimedia for concrete photographs (field, harvest, warehouse, port, market...). Use Iconify for vector icons.
- Queries: 1-4 concrete English words, no brand names or trademarks, no text/letters, no faces of real people, no NSFW or violent content.
- Do not request assets already present in "Available assets" (match their names/purposes).
- For icons set color to the film accent hex if it fits on a dark or light ground; otherwise omit color.
- name must be lowercase letters/digits/hyphens only (2-24 chars), describing the asset.
- count is 1 unless two different visuals of the same idea are clearly useful (max 2).
"""


def _clean_query(value: object) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:80]


def _slug(value: object, fallback: str = "asset") -> str:
    text = str(value or "").strip().lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return (text or fallback)[:32]


def _kind_provider(raw_provider: object, raw_kind: object) -> tuple[str, str]:
    kind = str(raw_kind or "").strip().lower()
    provider = str(raw_provider or "").strip().lower()
    if kind not in PROVIDERS_BY_KIND:
        kind = "image" if provider in PROVIDERS_BY_KIND["image"] else "icon"
    if provider in PROVIDERS_BY_KIND[kind]:
        return kind, provider
    return kind, DEFAULT_PROVIDER[kind]


def normalize_requests(
    payload: Any,
    *,
    existing: list[dict] | None = None,
    flaticon_configured: bool = False,
) -> list[dict]:
    """Valide et borne les demandes de ressources proposées par l'IA."""
    items: Any = payload
    if isinstance(payload, dict):
        items = (
            payload.get("resources")
            or payload.get("requests")
            or payload.get("assets")
            or []
        )
    if not isinstance(items, list):
        return []
    used_names = {
        _slug(Path(str(item.get("name") or "")).stem) for item in (existing or [])
    }
    requests: list[dict] = []
    icons = 0
    images = 0
    seen_queries: set[tuple[str, str]] = set()
    for raw in items:
        if not isinstance(raw, dict) or len(requests) >= MAX_REQUESTS:
            break
        kind, provider = _kind_provider(raw.get("provider"), raw.get("kind"))
        if provider == "flaticon" and not flaticon_configured:
            provider = "iconify"
        if kind == "icon" and icons >= MAX_ICONS:
            continue
        if kind == "image" and images >= MAX_IMAGES:
            continue
        query = _clean_query(
            raw.get("query") or raw.get("q") or raw.get("search") or raw.get("name")
        )
        if len(query) < 2:
            continue
        key = (provider, query.lower())
        if key in seen_queries:
            continue
        seen_queries.add(key)
        name = _slug(raw.get("name") or query)
        if name in used_names:
            counter = 2
            base = name
            while name in used_names:
                name = f"{base}-{counter}"[:32]
                counter += 1
        used_names.add(name)
        raw_count = raw.get("count", 1)
        try:
            count = int(raw_count)
        except (TypeError, ValueError):
            count = 1
        count = max(1, min(MAX_COUNT_PER_REQUEST, count))
        color = ""
        if kind == "icon":
            raw_color = str(raw.get("color") or "").strip()
            if re.fullmatch(r"#[0-9a-fA-F]{6}", raw_color):
                color = raw_color.upper()
        requests.append(
            {
                "provider": provider,
                "kind": kind,
                "query": query,
                "name": name,
                "count": count,
                "color": color,
            }
        )
        if kind == "icon":
            icons += 1
        else:
            images += 1
    return requests


def _resource_prompt(film: dict, *, assets: list[dict], context_text: str, instruction: str) -> str:
    language = str(film.get("language") or "en")
    lines = [
        f"Brief: {str(film.get('brief') or '').strip()}",
        f"Working title: {str(film.get('title') or '').strip()}",
        f"Language: {language}",
        f"Format: {film.get('format') or '16:9'}",
        f"Target duration: {float(film.get('duration_s') or 18):.1f} s",
        f"Mode: {film.get('mode') or 'cinetic'}",
    ]
    context = " ".join(str(context_text or "").split())
    if context:
        lines.append(f"Context / transcript:\n{context[:3500]}")
    brand = motion_prompts._brand_block(film).strip()
    if brand:
        lines.append(brand)
    if instruction.strip():
        lines.append(f"Revision instruction: {instruction.strip()[:600]}")
    asset_rows = [
        {
            "name": item.get("name"),
            "kind": item.get("kind"),
            "source": item.get("source"),
        }
        for item in (assets or [])
    ]
    lines.append(
        "Available assets: "
        + (
            json.dumps(asset_rows, ensure_ascii=False)
            if asset_rows
            else "none (procedural only)"
        )
    )
    lines.append(
        "Choose the web resources to fetch now (0-5 max) and return ONLY the JSON object."
    )
    return "\n\n".join(lines)


def _candidate_order(results: list[dict], kind: str) -> list[dict]:
    if kind != "image":
        return list(results)
    sane: list[dict] = []
    other: list[dict] = []
    for item in results:
        width = int(item.get("width") or 0)
        height = int(item.get("height") or 0)
        if not width or not height or (
            400 <= width <= 4096 and 300 <= height <= 4096
        ):
            sane.append(item)
        else:
            other.append(item)
    return sane + other


def _fetch_one(
    settings: Settings,
    conn,
    film: dict,
    request: dict,
    *,
    existing_sources: set[tuple[str, str]],
    max_bytes: int,
) -> tuple[list[dict], list[str]]:
    provider = request["provider"]
    query = request["query"]
    kind = request["kind"]

    def search(query_text: str) -> list[dict]:
        payload = motion_resources.search_resources(
            settings, conn, provider=provider, query=query_text, limit=4
        )
        return payload.get("results") or []

    candidates = _candidate_order(search(query), kind)
    if not candidates and " " in query:
        # Les recherches d'icônes multi-mots ne trouvent souvent rien : on
        # réessaie avec les mots principaux avant d'abandonner la requête.
        words = query.split()
        fallbacks: list[str] = []
        if len(words) > 2:
            fallbacks.append(" ".join(words[:2]))
        fallbacks.extend([words[0], words[-1]])
        for alt in dict.fromkeys(fallbacks):
            if len(alt) < 2:
                continue
            try:
                alt_results = search(alt)
            except motion_resources.ResourceError:
                continue
            if alt_results:
                candidates = _candidate_order(alt_results, kind)
                break
    added: list[dict] = []
    errors: list[str] = []
    for result in candidates:
        if len(added) >= request["count"]:
            break
        result_id = str(result.get("id") or "").strip()
        if not result_id:
            continue
        source_url = str(result.get("source_url") or "")
        if (provider, source_url) in existing_sources and source_url:
            continue
        try:
            payload = motion_resources.fetch_resource(
                settings,
                conn,
                provider=provider,
                resource_id=result_id,
                color=request.get("color") or "",
                max_bytes=max_bytes,
            )
            meta = dict(payload.get("meta") or {})
            fetched_source = str(meta.get("source_url") or source_url)
            if fetched_source and (str(meta.get("source") or provider), fetched_source) in existing_sources:
                continue
            suffix = Path(str(payload.get("filename") or "")).suffix.lower() or ".png"
            filename = f"{request['name']}{suffix}"
            asset = motion_assets.store_asset_bytes(
                conn,
                settings,
                film,
                data=payload["data"],
                filename=filename,
                meta={**meta, "mime": payload.get("mime") or meta.get("mime") or ""},
            )
        except motion_resources.ResourceError as exc:
            errors.append(str(exc))
            continue
        except motion_assets.AssetError as exc:
            errors.append(str(exc))
            continue
        added.append(asset)
        existing_sources.add((str(meta.get("source") or provider), fetched_source))
    if not added and not errors:
        errors.append(tr("resources.no_results", query=query))
    return added, errors


def auto_source_resources(
    settings: Settings,
    conn,
    film: dict,
    *,
    context_text: str = "",
    instruction: str = "",
    assets: list[dict] | None = None,
    ai_config: AiConfig | None = None,
    client_factory: Callable[[Settings, AiConfig], AiClient] | None = None,
    max_requests: int = MAX_REQUESTS,
) -> dict:
    """Laisse l'IA choisir et télécharger les ressources web utiles au film.

    Ne lève pas pour une erreur réseau/fournisseur : renvoie les demandes
    retenues, les assets ajoutés et les erreurs par ressource.
    """
    config = ai_config or settings.ai()
    existing = assets if assets is not None else repo.list_motion_assets(conn, film["id"])
    if config.provider == "mock":
        return {"requests": [], "assets": [], "errors": [], "provider": "mock"}
    client = (
        client_factory(settings, config)
        if client_factory is not None
        else AiClient(settings, config)
    )
    user = _resource_prompt(
        film, assets=existing, context_text=context_text, instruction=instruction
    )
    payload = client.chat_json(SYSTEM, user, max_tokens=1200, temperature=0.25)
    flaticon_configured = bool(
        motion_resources.get_flaticon_key(settings, conn)
    )
    requests = normalize_requests(
        payload, existing=existing, flaticon_configured=flaticon_configured
    )[:max_requests]
    if not requests:
        return {"requests": [], "assets": [], "errors": [], "provider": config.provider}
    max_bytes = max(1, int(settings.motion_asset_max_mb)) * 1024 * 1024
    existing_sources = {
        (str(item.get("source") or ""), str(item.get("source_url") or ""))
        for item in existing
    }
    added: list[dict] = []
    errors: list[str] = []
    for request in requests:
        try:
            new_assets, fetch_errors = _fetch_one(
                settings,
                conn,
                film,
                request,
                existing_sources=existing_sources,
                max_bytes=max_bytes,
            )
            added.extend(new_assets)
            errors.extend(fetch_errors)
        except motion_resources.ResourceError as exc:
            errors.append(f"{request['query']}: {exc}")
        except Exception as exc:  # une ressource ne doit jamais bloquer le plan
            log.warning("ressource auto %s échouée : %s", request["query"], exc)
            errors.append(f"{request['query']}: {exc}")
    return {
        "requests": requests,
        "assets": added,
        "errors": errors,
        "provider": config.provider,
    }
