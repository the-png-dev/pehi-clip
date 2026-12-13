"""Configuration IA à chaud.

Ordre de priorité : réglages enregistrés depuis l'interface (table
`app_settings`) puis `.env`. Une configuration enregistrée est un instantané
complet : une clé vide veut dire « pas de clé », pas « reprends celle du .env ».
"""

from __future__ import annotations

import json
from typing import Any

from .config import AI_PROVIDERS, AiConfig, Settings
from .errors import ConfigError
from .i18n import tr
from .util import now_iso

SETTING_KEY = "ai"


def _provider_label(provider_id: str, fallback: str) -> str:
    key = f"provider.{provider_id}"
    label = tr(key)
    return fallback if label == key else label


def provider_catalog() -> list[dict[str, Any]]:
    """Ce que l'interface a besoin de connaître pour proposer les fournisseurs."""
    return [
        {
            "id": provider_id,
            "label": _provider_label(provider_id, str(meta["label"])),
            "default_base_url": str(meta["base_url"]),
            "default_model": str(meta["default_model"]),
            "key_required": bool(meta.get("key_required")),
            "session_header": bool(meta.get("session_header")),
        }
        for provider_id, meta in AI_PROVIDERS.items()
    ]


def load(conn) -> dict | None:
    if conn is None:
        return None
    row = conn.execute(
        "SELECT value FROM app_settings WHERE key = ?", (SETTING_KEY,)
    ).fetchone()
    if row is None:
        return None
    try:
        data = json.loads(row["value"])
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def reset(conn) -> None:
    conn.execute("DELETE FROM app_settings WHERE key = ?", (SETTING_KEY,))


def _env_key(settings: Settings, provider: str) -> str:
    meta = AI_PROVIDERS.get(provider) or {}
    field = str(meta.get("key_field") or "")
    generic = settings.ai_api_key.strip()
    if generic:
        return generic
    return str(getattr(settings, field, "") or "") if field else ""


def _meta(provider: str) -> dict[str, object]:
    meta = AI_PROVIDERS.get(provider)
    if meta is None:
        raise ConfigError(
            tr(
                "config.unknown_provider",
                provider=repr(provider),
                expected=", ".join(AI_PROVIDERS),
            )
        )
    return meta


def _validate(
    provider: str,
    meta: dict[str, object],
    base_url: str,
    model: str,
    key: str,
    *,
    require_key: bool = True,
) -> None:
    if provider == "mock":
        return
    if not base_url:
        raise ConfigError(tr("config.base_url_required"))
    if not base_url.startswith(("http://", "https://")):
        raise ConfigError(tr("config.base_url_invalid"))
    if not model:
        raise ConfigError(tr("config.model_required"))
    if require_key and bool(meta.get("key_required")) and not key:
        raise ConfigError(tr("config.api_key_required", provider=provider))


def _build(
    settings: Settings,
    values: dict[str, Any],
    *,
    authoritative: bool,
    require_key: bool = True,
) -> AiConfig:
    provider = str(values.get("provider") or settings.ai_provider)
    meta = _meta(provider)
    if provider == "mock":
        return AiConfig("mock", "", "mock", "", False, None)

    base_url = str(values.get("base_url") or "").strip() or str(meta["base_url"])
    model = str(values.get("model") or "").strip() or str(meta["default_model"])
    key = str(values.get("api_key") or "").strip()
    if not authoritative and not key:
        key = _env_key(settings, provider)
    _validate(provider, meta, base_url, model, key, require_key=require_key)
    return AiConfig(
        provider=provider,
        base_url=base_url,
        model=model,
        api_key=key,
        session_header=bool(meta.get("session_header")),
        effort=meta.get("effort"),  # type: ignore[arg-type]
    )


def resolve(settings: Settings, conn=None) -> AiConfig:
    """Configuration effective : base si elle existe, sinon environnement."""
    stored = load(conn)
    if stored is not None:
        return _build(settings, stored, authoritative=True)
    return _build(
        settings,
        {
            "provider": settings.ai_provider,
            "base_url": settings.ai_base_url,
            "model": settings.ai_model,
        },
        authoritative=False,
    )


def candidate(settings: Settings, conn, overrides: dict[str, Any]) -> AiConfig:
    """Configuration proposée par le formulaire, sans l'enregistrer."""
    stored = load(conn) or {}
    provider = str(overrides.get("provider") or stored.get("provider") or settings.ai_provider)
    same_provider = bool(stored) and provider == stored.get("provider")

    def pick(field: str, fallback: str) -> str:
        value = overrides.get(field)
        # Un champ vide dans le formulaire n'est pas une valeur : on retombe
        # sur la configuration enregistrée (même fournisseur) ou le défaut.
        if value is not None and str(value).strip():
            return str(value).strip()
        if same_provider:
            return str(stored.get(field) or "")
        return fallback

    values: dict[str, Any] = {
        "provider": provider,
        "base_url": pick("base_url", settings.ai_base_url),
        "model": pick("model", settings.ai_model),
    }
    if overrides.get("clear_api_key"):
        values["api_key"] = ""
    elif overrides.get("api_key") is not None:
        values["api_key"] = str(overrides.get("api_key") or "")
    elif stored:
        values["api_key"] = stored.get("api_key") or ""
    return _build(
        settings,
        values,
        authoritative=bool(stored) or values.get("api_key") is not None,
    )


def save(
    settings: Settings,
    conn,
    *,
    provider: str,
    model: str,
    base_url: str,
    api_key: str | None = None,
    clear_api_key: bool = False,
) -> AiConfig:
    stored = load(conn) or {}
    if clear_api_key:
        key = ""
    elif api_key is not None and api_key != "":
        key = api_key.strip()
    elif stored:
        key = str(stored.get("api_key") or "")
    else:
        key = _env_key(settings, provider)

    config = _build(
        settings,
        {"provider": provider, "base_url": base_url, "model": model, "api_key": key},
        authoritative=True,
        # On peut enregistrer une configuration sans clé (pour la compléter
        # plus tard) : `describe` signalera alors qu'elle n'est pas utilisable.
        require_key=False,
    )
    payload = {
        "provider": config.provider,
        "model": model.strip(),
        "base_url": base_url.strip(),
        "api_key": config.api_key,
    }
    conn.execute(
        """INSERT INTO app_settings (key, value, updated_at) VALUES (?, ?, ?)
           ON CONFLICT(key) DO UPDATE
           SET value = excluded.value, updated_at = excluded.updated_at""",
        (SETTING_KEY, json.dumps(payload, ensure_ascii=False), now_iso()),
    )
    return config


def _key_hint(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 6:
        return "…"
    return f"…{key[-4:]}"


def describe(settings: Settings, conn=None) -> dict[str, Any]:
    """Vue jamais secrète de la configuration, pour l'API et l'interface."""
    stored = load(conn)
    provider = str((stored or {}).get("provider") or settings.ai_provider)
    try:
        config = resolve(settings, conn)
        error = ""
    except ConfigError as exc:
        config = None
        error = str(exc)
    key = config.api_key if config else ""
    return {
        "provider": config.provider if config else provider,
        "model": config.model if config else str((stored or {}).get("model") or ""),
        "base_url": config.base_url if config else str((stored or {}).get("base_url") or ""),
        "configured": config is not None,
        "error": error,
        "api_key_set": bool(key),
        "api_key_hint": _key_hint(key),
        "source": "database" if stored is not None else "environnement",
        "providers": provider_catalog(),
    }
