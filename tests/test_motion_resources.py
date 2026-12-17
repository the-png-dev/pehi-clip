"""Ressources web (Iconify, Openverse, Wikimedia, Flaticon, URL) et crédits."""

from __future__ import annotations

import pytest
import skia as sk
from fastapi.testclient import TestClient

from pehi.api import create_app
from pehi.motion import resources


def _png_bytes(width: int = 48, height: int = 32) -> bytes:
    surface = sk.Surface(width, height)
    surface.getCanvas().clear(0xFF4EDEA3)
    return bytes(surface.makeImageSnapshot().encodeToData(sk.kPNG, 100))


SVG_ICON = (
    b'<svg xmlns="http://www.w3.org/2000/svg" width="1em" height="1em" viewBox="0 0 24 24">'
    b'<path fill="#4edea3" d="M2 2h20v20H2z"/></svg>'
)


@pytest.fixture
def client(settings):
    return TestClient(create_app(settings, start_worker=False))


def _film(client, **overrides):
    body = {
        "brief": "Un film de test pour importer des icones et images depuis le web.",
        "format": "16:9",
        "duration_s": 6,
        "mode": "templates",
        "auto_plan": False,
    }
    body.update(overrides)
    response = client.post("/api/motion", json=body)
    assert response.status_code == 201, response.text
    return response.json()["film"]


def test_iconify_search_and_import(client, monkeypatch):
    calls: list[str] = []

    def fake_json(provider, url, **kwargs):
        calls.append(url)
        if "api.iconify.design/search" in url:
            assert kwargs["params"]["query"] == "tractor"
            return {"icons": ["mdi:tractor", "mdi:home"], "total": 2}
        if "collections" in url or "collection" in url:
            return {
                "mdi": {
                    "name": "Material Design Icons",
                    "license": {"title": "Apache 2.0", "url": "https://apache.org"},
                    "author": {"name": "Pictogrammers"},
                }
            }
        raise AssertionError(url)

    def fake_bytes(provider, url, **kwargs):
        if url.startswith("https://api.iconify.design/mdi/tractor.svg"):
            assert "height=512" in url
            assert kwargs["max_bytes"] > 0
            return SVG_ICON, "image/svg+xml"
        raise AssertionError(url)

    monkeypatch.setattr(resources, "_http_json", fake_json)
    monkeypatch.setattr(resources, "_http_bytes", fake_bytes)

    response = client.get(
        "/api/motion/resources/search", params={"provider": "iconify", "q": "tractor"}
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["provider"] == "iconify" and len(data["results"]) == 2
    first = data["results"][0]
    assert first["id"] == "mdi:tractor"
    assert first["license"] == "Apache 2.0"
    assert first["author"] == "Pictogrammers"
    assert "icon-sets.iconify.design" in first["source_url"]
    assert first["preview_url"].startswith("https://api.iconify.design/mdi/tractor.svg")

    film = _film(client)
    imported = client.post(
        f"/api/motion/{film['id']}/resources/import",
        json={"provider": "iconify", "id": "mdi:tractor", "color": "#4EDEA3", "name": "tractor"},
    )
    assert imported.status_code == 201, imported.text
    asset = imported.json()["asset"]
    assert asset["name"] == "tractor.svg"
    assert asset["source"] == "iconify"
    assert asset["license"] == "Apache 2.0"
    assert asset["author"] == "Pictogrammers"
    assert asset["width"] == 24 and asset["height"] == 24
    assert asset["source_url"].endswith("/mdi/tractor/")
    served = client.get(asset["url"])
    assert served.status_code == 200
    assert served.headers["content-type"].startswith("image/svg+xml")

    credits = client.get(f"/api/motion/{film['id']}/credits")
    assert credits.status_code == 200
    assert "tractor" in credits.text and "Apache 2.0" in credits.text
    assert "Pictogrammers" in credits.text


def test_openverse_and_wikimedia_search_import(client, monkeypatch):
    def fake_json(provider, url, **kwargs):
        if provider == "openverse" and url.endswith("/v1/images/"):
            return {
                "results": [
                    {
                        "id": "ov-1",
                        "title": "Farmer field",
                        "creator": "Jane Doe",
                        "license": "by",
                        "license_version": "4.0",
                        "license_url": "https://creativecommons.org/licenses/by/4.0/",
                        "foreign_landing_url": "https://example.org/photo",
                        "thumbnail": "https://example.org/thumb.jpg",
                        "url": "https://example.org/full.jpg",
                        "width": 1200,
                        "height": 800,
                    }
                ]
            }
        if provider == "openverse" and url.endswith("/v1/images/ov-1/"):
            return {
                "id": "ov-1",
                "title": "Farmer field",
                "creator": "Jane Doe",
                "license": "by",
                "license_version": "4.0",
                "license_url": "https://creativecommons.org/licenses/by/4.0/",
                "foreign_landing_url": "https://example.org/photo",
                "url": "https://example.org/full.jpg",
            }
        if provider == "wikimedia":
            if kwargs.get("params", {}).get("generator") == "search":
                return {
                    "query": {
                        "pages": {
                            "42": {
                                "pageid": 42,
                                "index": 1,
                                "title": "File:Maize field.jpg",
                                "imageinfo": [
                                    {
                                        "url": "https://upload.wikimedia.org/maize.jpg",
                                        "thumburl": "https://upload.wikimedia.org/thumb/maize.jpg",
                                        "descriptionurl": "https://commons.wikimedia.org/wiki/File:Maize_field.jpg",
                                        "width": 1600,
                                        "height": 1200,
                                        "mime": "image/jpeg",
                                        "extmetadata": {
                                            "LicenseShortName": {"value": "CC BY-SA 4.0"},
                                            "LicenseUrl": {"value": "https://creativecommons.org/licenses/by-sa/4.0/"},
                                            "Artist": {"value": "<a href='#'>A. Photographer</a>"},
                                            "ImageDescription": {"value": "A maize field"},
                                        },
                                    }
                                ],
                            }
                        }
                    }
                }
            return {
                "query": {
                    "pages": {
                        "42": {
                            "pageid": 42,
                            "title": "File:Maize field.jpg",
                            "imageinfo": [
                                {
                                    "thumburl": "https://upload.wikimedia.org/thumb/maize-1600.jpg",
                                    "descriptionurl": "https://commons.wikimedia.org/wiki/File:Maize_field.jpg",
                                    "mime": "image/jpeg",
                                    "extmetadata": {
                                        "LicenseShortName": {"value": "CC BY-SA 4.0"},
                                        "LicenseUrl": {"value": "https://creativecommons.org/licenses/by-sa/4.0/"},
                                        "Artist": {"value": "<a href='#'>A. Photographer</a>"},
                                        "ImageDescription": {"value": "A maize field"},
                                    },
                                }
                            ],
                        }
                    }
                }
            }
        raise AssertionError((provider, url))

    def fake_bytes(provider, url, **kwargs):
        return _png_bytes(), "image/png"

    monkeypatch.setattr(resources, "_http_json", fake_json)
    monkeypatch.setattr(resources, "_http_bytes", fake_bytes)

    response = client.get(
        "/api/motion/resources/search", params={"provider": "openverse", "q": "farmer"}
    )
    assert response.status_code == 200, response.text
    result = response.json()["results"][0]
    assert result["provider"] == "openverse" and result["license"] == "CC BY 4.0"
    film = _film(client)
    imported = client.post(
        f"/api/motion/{film['id']}/resources/import",
        json={"provider": "openverse", "id": "ov-1"},
    )
    assert imported.status_code == 201, imported.text
    asset = imported.json()["asset"]
    assert asset["source"] == "openverse"
    assert asset["license"] == "CC BY 4.0"
    assert asset["author"] == "Jane Doe"
    assert asset["width"] == 48 and asset["height"] == 32

    wiki = client.get(
        "/api/motion/resources/search", params={"provider": "wikimedia", "q": "maize"}
    )
    assert wiki.status_code == 200, wiki.text
    wresult = wiki.json()["results"][0]
    assert wresult["id"] == "wikimedia:42"
    assert wresult["author"] == "A. Photographer"
    assert wresult["license"] == "CC BY-SA 4.0"
    wimported = client.post(
        f"/api/motion/{film['id']}/resources/import",
        json={"provider": "wikimedia", "id": "wikimedia:42"},
    )
    assert wimported.status_code == 201, wimported.text
    wasset = wimported.json()["asset"]
    assert wasset["source"] == "wikimedia"
    assert "commons.wikimedia.org" in wasset["source_url"]


def test_flaticon_requires_key_and_uses_configured_key(client, monkeypatch):
    film = _film(client)
    missing = client.get(
        "/api/motion/resources/search",
        params={"provider": "flaticon", "q": "farmer"},
    )
    assert missing.status_code == 400
    assert "Flaticon" in missing.json()["detail"] or "configur" in missing.json()["detail"].lower()

    saved = client.put(
        "/api/settings/motion-providers", json={"flaticon_api_key": "test-key-123"}
    )
    assert saved.status_code == 200
    providers = saved.json()["motion"]["providers"]
    assert next(p for p in providers if p["id"] == "flaticon")["configured"] is True
    settings = client.get("/api/settings").json()
    assert settings["motion"]["providers"]
    assert "test-key-123" not in str(settings)

    def fake_json(provider, url, **kwargs):
        if url.endswith("/v3/app/authentication"):
            assert kwargs["json_body"] == {"apikey": "test-key-123"}
            return {"token": "tok"}
        if url.endswith("/v3/search/icons"):
            assert kwargs["headers"]["Authorization"] == "Bearer tok"
            return {
                "data": [
                    {
                        "id": 555,
                        "description": "tractor icon",
                        "author": "Freepik",
                        "link": "https://www.flaticon.com/free-icon/tractor_555",
                        "images": {"png": {"512": "https://cdn.flaticon.com/png/512/555.png"}},
                    }
                ]
            }
        raise AssertionError(url)

    monkeypatch.setattr(resources, "_http_json", fake_json)
    monkeypatch.setattr(
        resources, "_http_bytes", lambda provider, url, **kw: (_png_bytes(), "image/png")
    )
    resources._CACHE.clear()
    found = client.get(
        "/api/motion/resources/search",
        params={"provider": "flaticon", "q": "tractor"},
    )
    assert found.status_code == 200, found.text
    item = found.json()["results"][0]
    assert item["id"] == "555" and item["license"] == "Flaticon License"
    imported = client.post(
        f"/api/motion/{film['id']}/resources/import",
        json={"provider": "flaticon", "id": "555"},
    )
    assert imported.status_code == 201, imported.text
    asset = imported.json()["asset"]
    assert asset["source"] == "flaticon" and asset["license"] == "Flaticon License"
    cleared = client.delete("/api/settings/motion-providers")
    assert cleared.status_code == 200
    assert next(
        p for p in cleared.json()["motion"]["providers"] if p["id"] == "flaticon"
    )["configured"] is False


def test_url_import_and_ssrf_guard(client, monkeypatch):
    film = _film(client)

    def fake_resolve(host, port):
        if host in ("127.0.0.1", "localhost"):
            return ["127.0.0.1"]
        if host == "10.0.0.5":
            return ["10.0.0.5"]
        if host == "internal.local":
            return ["192.168.1.4"]
        return ["93.184.216.34"]

    monkeypatch.setattr(resources, "_resolve_host", fake_resolve)
    with pytest.raises(resources.ResourceError):
        resources.assert_public_url("http://127.0.0.1/image.png")
    with pytest.raises(resources.ResourceError):
        resources.assert_public_url("http://10.0.0.5/image.png")
    with pytest.raises(resources.ResourceError):
        resources.assert_public_url("http://internal.local/image.png")
    with pytest.raises(resources.ResourceError):
        resources.assert_public_url("file:///etc/passwd")
    resources.assert_public_url("https://example.com/image.png")

    monkeypatch.setattr(
        resources,
        "download_url",
        lambda url, max_bytes: (_png_bytes(), "image/png"),
    )
    imported = client.post(
        f"/api/motion/{film['id']}/assets/from-url",
        json={"url": "https://example.com/photo.png", "name": "field shot"},
    )
    assert imported.status_code == 201, imported.text
    asset = imported.json()["asset"]
    assert asset["name"] == "field-shot.png"
    assert asset["source"] == "url"
    assert asset["source_url"] == "https://example.com/photo.png"
    assert "example.com" in client.get(f"/api/motion/{film['id']}/credits").text

    def failing_download(url, max_bytes):
        raise resources.ResourceError("nope")

    monkeypatch.setattr(resources, "download_url", failing_download)
    failed = client.post(
        f"/api/motion/{film['id']}/assets/from-url",
        json={"url": "https://example.com/broken.png"},
    )
    assert failed.status_code == 400


def test_resource_validation_errors(client):
    assert client.get("/api/motion/resources/search", params={"provider": "iconify", "q": "a"}).status_code == 400
    assert client.get("/api/motion/resources/search", params={"provider": "nope", "q": "farm"}).status_code == 400
    film = _film(client)
    bad = client.post(
        f"/api/motion/{film['id']}/resources/import",
        json={"provider": "iconify", "id": "no-colon"},
    )
    assert bad.status_code == 400


def test_credits_text_for_mixed_assets():
    text = resources.credits_text(
        [
            {"name": "local.png", "source": "upload"},
            {
                "name": "tractor.svg",
                "source": "iconify",
                "author": "Pictogrammers",
                "license": "Apache 2.0",
                "source_url": "https://icon-sets.iconify.design/mdi/tractor/",
                "attribution": "tractor (mdi) — Pictogrammers — Apache 2.0",
            },
        ]
    )
    assert "tractor" in text and "Pictogrammers" in text and "Apache 2.0" in text
    assert "local.png" not in text
