"""Négociation de langue : en-têtes, réglage stocké et dictionnaires."""

from __future__ import annotations

from string import Formatter

from fastapi.testclient import TestClient

from pehi import i18n
from pehi.api import create_app


def test_normalize_locale() -> None:
    assert i18n.normalize_locale("fr-FR") == "fr"
    assert i18n.normalize_locale("EN") == "en"
    assert i18n.normalize_locale("de-DE") is None
    assert i18n.normalize_locale("") is None
    assert i18n.normalize_locale(None) is None


def test_locale_from_header() -> None:
    assert i18n.locale_from_header("fr-FR,fr;q=0.9,en;q=0.8") == "fr"
    assert i18n.locale_from_header("de, fr;q=0.5, en;q=0.4") == "fr"
    assert i18n.locale_from_header("de-DE") is None
    assert i18n.locale_from_header(None) is None


def test_dictionaries_are_in_sync() -> None:
    english = i18n.MESSAGES["en"]
    french = i18n.MESSAGES["fr"]
    assert set(english) == set(french)
    assert all(value.strip() for value in english.values())
    assert all(value.strip() for value in french.values())

    formatter = Formatter()
    for key in english:
        en_fields = {name for _, name, _, _ in formatter.parse(english[key]) if name}
        fr_fields = {name for _, name, _, _ in formatter.parse(french[key]) if name}
        assert en_fields == fr_fields, key


def test_tr_follows_locale_scope() -> None:
    try:
        i18n.set_locale("en")
        assert i18n.tr("api.project_not_found") == "project not found"
        with i18n.locale_scope("fr"):
            assert i18n.tr("api.project_not_found") == "projet introuvable"
        assert i18n.tr("api.project_not_found") == "project not found"
    finally:
        i18n.set_locale(i18n.DEFAULT_LOCALE)


def test_ui_language_is_stored(settings, conn) -> None:
    assert i18n.get_ui_language(conn) == "en"
    assert i18n.set_ui_language(conn, "fr-FR") == "fr"
    assert i18n.get_ui_language(conn) == "fr"
    assert i18n.set_ui_language(conn, "de") == "en"


def test_api_negotiates_language(settings) -> None:
    application = create_app(settings, start_worker=False)
    with TestClient(application) as client:
        english = client.get("/api/projects/inconnu")
        french = client.get(
            "/api/projects/inconnu", headers={"Accept-Language": "fr-FR,fr;q=0.9"}
        )
        saved = client.put("/api/settings/language", json={"language": "fr"})
        current = client.get("/api/settings").json()

    assert english.status_code == 404
    assert english.json()["detail"] == "project not found"
    assert french.json()["detail"] == "projet introuvable"
    assert saved.status_code == 200
    assert saved.json()["language"] == "fr"
    assert current["language"] == "fr"
