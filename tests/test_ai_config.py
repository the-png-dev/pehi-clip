"""Configuration IA à chaud : priorité base, masquage, endpoints libres."""

from __future__ import annotations

import json

import pytest

from pehi import ai_config
from pehi.config import Settings
from pehi.errors import ConfigError


def test_resolve_utilise_le_env_par_defaut(settings: Settings) -> None:
    settings.ai_provider = "opencode-go"
    settings.opencode_api_key = "sk-env"
    config = ai_config.resolve(settings, None)
    assert config.provider == "opencode-go"
    assert config.model == "deepseek-v4.1-flash"
    assert config.api_key == "sk-env"
    assert config.session_header is True


def test_save_puis_resolve_donne_priorite_a_la_base(settings: Settings, conn) -> None:
    settings.ai_provider = "opencode-go"
    settings.opencode_api_key = "sk-env"
    ai_config.save(
        settings,
        conn,
        provider="deepseek",
        model="deepseek-reasoner",
        base_url="",
        api_key="sk-db-1234",
    )
    config = ai_config.resolve(settings, conn)
    assert config.provider == "deepseek"
    assert config.model == "deepseek-reasoner"
    assert config.api_key == "sk-db-1234"

    describe = ai_config.describe(settings, conn)
    assert describe["source"] == "database"
    assert describe["configured"] is True
    assert describe["api_key_hint"] == "…1234"
    assert "api_key" not in describe


def test_describe_ne_divulgue_jamais_la_cle(settings: Settings, conn) -> None:
    ai_config.save(
        settings,
        conn,
        provider="deepseek",
        model="deepseek-chat",
        base_url="",
        api_key="sk-123456789",
    )
    describe = ai_config.describe(settings, conn)
    serialized = json.dumps(describe)
    assert "123456789" not in serialized
    assert describe["api_key_set"] is True
    assert describe["api_key_hint"] == "…6789"


def test_cle_effacee_ne_reprend_pas_celle_du_env(settings: Settings, conn) -> None:
    settings.ai_provider = "deepseek"
    settings.deepseek_api_key = "sk-env"
    ai_config.save(
        settings,
        conn,
        provider="deepseek",
        model="deepseek-chat",
        base_url="",
        api_key="sk-db",
    )
    ai_config.save(
        settings,
        conn,
        provider="deepseek",
        model="deepseek-chat",
        base_url="",
        clear_api_key=True,
    )
    with pytest.raises(ConfigError, match="API key required"):
        ai_config.resolve(settings, conn)
    describe = ai_config.describe(settings, conn)
    assert describe["configured"] is False
    assert describe["api_key_set"] is False
    assert "key" in describe["error"].lower()


def test_fournisseur_custom_sans_cle_pour_un_endpoint_local(settings: Settings, conn) -> None:
    config = ai_config.save(
        settings,
        conn,
        provider="custom",
        model="llama3.2",
        base_url="http://127.0.0.1:11434/v1",
    )
    assert config.api_key == ""
    assert ai_config.resolve(settings, conn).base_url.endswith("/v1")


def test_fournisseur_custom_refuse_sans_url(settings: Settings, conn) -> None:
    with pytest.raises(ConfigError, match="URL"):
        ai_config.save(settings, conn, provider="custom", model="llama3", base_url="")


def test_candidate_ne_modifie_pas_la_base(settings: Settings, conn) -> None:
    ai_config.save(
        settings, conn, provider="deepseek", model="deepseek-chat", base_url="", api_key="sk-db"
    )
    candidate = ai_config.candidate(
        settings,
        conn,
        {"provider": "custom", "base_url": "https://openrouter.ai/api/v1", "model": "x/y"},
    )
    assert candidate.provider == "custom"
    assert candidate.api_key == "sk-db"
    assert ai_config.resolve(settings, conn).provider == "deepseek"


def test_reset_revient_au_env(settings: Settings, conn) -> None:
    ai_config.save(
        settings, conn, provider="mock", model="", base_url=""
    )
    assert ai_config.resolve(settings, conn).provider == "mock"
    ai_config.reset(conn)
    assert ai_config.resolve(settings, conn).provider == settings.ai_provider == "mock"
