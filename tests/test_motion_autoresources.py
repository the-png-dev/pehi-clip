"""Recherche automatique de ressources web par l'IA."""

from __future__ import annotations

from pathlib import Path

import skia as sk
from fastapi.testclient import TestClient

from pehi.api import create_app
from pehi.config import AiConfig, Settings
from pehi.db import connect, init_db
from pehi.motion import assets as motion_assets
from pehi.motion import autoresources, prompts
from pehi.motion.custom import split_assets
from pehi.motion.models import MotionScript
from pehi.worker import process_until_done


def _png(width: int = 64, height: int = 48) -> bytes:
    surface = sk.Surface(width, height)
    surface.getCanvas().clear(0xFF4EDEA3)
    return bytes(surface.makeImageSnapshot().encodeToData(sk.kPNG, 100))


SVG = (
    b'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">'
    b'<path fill="#4edea3" d="M2 2h20v20H2z"/></svg>'
)


def _client(settings: Settings) -> TestClient:
    return TestClient(create_app(settings, start_worker=False))


def _film(client: TestClient, **overrides) -> dict:
    body = {
        "brief": "Film pour Le Cercle NEGOCEX : un agriculteur rejoint le cercle et profite des avantages.",
        "format": "16:9",
        "duration_s": 4,
        "mode": "templates",
        "auto_plan": False,
    }
    body.update(overrides)
    response = client.post("/api/motion", json=body)
    assert response.status_code == 201, response.text
    return response.json()["film"]


def _conn(settings: Settings):
    init_db(settings.db_path)
    return connect(settings.db_path, check_same_thread=False)


def test_normalize_requests_limits_defaults_and_dedup():
    payload = {
        "resources": [
            {"kind": "icon", "query": "tractor", "name": "tractor", "color": "#4edea3"},
            {"provider": "flaticon", "kind": "icon", "query": "shield", "count": 99},
            {"provider": "iconify", "query": "tractor"},  # doublon
            {"kind": "image", "query": "wheat field", "provider": "openverse"},
            {"provider": "wikimedia", "kind": "image", "query": "maize harvest"},
            {"kind": "image", "query": "logistics port", "count": 2},
            {"kind": "image", "query": "warehouse interior"},
            {"kind": "icon", "query": "certificate"},
            {"kind": "icon", "query": "bank"},
            {"kind": "icon", "query": "handshake"},
            {"kind": "icon", "query": "truck"},
            {"kind": "icon", "query": "x"},
            {"kind": "image", "query": ""},
        ]
    }
    requests = autoresources.normalize_requests(payload)
    assert len(requests) <= autoresources.MAX_REQUESTS
    assert sum(1 for item in requests if item["kind"] == "icon") <= autoresources.MAX_ICONS
    assert sum(1 for item in requests if item["kind"] == "image") <= autoresources.MAX_IMAGES
    first = requests[0]
    assert first == {
        "provider": "iconify",
        "kind": "icon",
        "query": "tractor",
        "name": "tractor",
        "count": 1,
        "color": "#4EDEA3",
    }
    shield = next(item for item in requests if item["query"] == "shield")
    # Flaticon non configuré -> repli sur Iconify.
    assert shield["provider"] == "iconify"
    assert shield["count"] == 2
    assert len({(item["provider"], item["query"]) for item in requests}) == len(requests)
    # Clé Flaticon configurée -> fournisseur conservé.
    with_key = autoresources.normalize_requests(
        {"resources": [{"provider": "flaticon", "kind": "icon", "query": "shield", "name": "shield"}]},
        flaticon_configured=True,
    )
    assert with_key[0]["provider"] == "flaticon"
    # Nom déjà utilisé -> suffixe.
    existing = [{"name": "tractor.svg", "source": "iconify"}]
    renamed = autoresources.normalize_requests(
        {"resources": [{"kind": "icon", "query": "tractor", "name": "tractor"}]},
        existing=existing,
    )
    assert renamed[0]["name"] == "tractor-2"


def test_split_assets_resolves_relative_paths(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "icon.svg").write_text("<svg/>")
    by_name, by_id, summary = split_assets(
        [{"id": "ma_1", "name": "icon.svg", "path": "data/icon.svg", "kind": "image"}]
    )
    assert by_id["ma_1"]["name"] == "icon.svg"
    assert summary[0]["name"] == "icon.svg"
    resolved = Path(by_name["icon.svg"])
    assert resolved.is_absolute()
    assert resolved == (tmp_path / "data" / "icon.svg").resolve()


def test_prompt_announces_visual_assets_in_custom_scenes():
    system = prompts.system_prompt(
        "cinetic", assets=[{"name": "tractor.svg", "kind": "image"}]
    )
    assert "Visual assets in custom scenes" in system
    assert 'ctx.assets["exact-name"]' in system
    assert "SVGDOM.MakeFromStream" in system
    no_visual = prompts.system_prompt(
        "cinetic", assets=[{"name": "hit.wav", "kind": "audio"}]
    )
    assert "Visual assets in custom scenes" not in no_visual


def test_auto_source_resources_selects_fetches_stores_and_dedups(settings):
    client = _client(settings)
    film = _film(
        client,
        brand={
            "name": "NÉGOCEX",
            "baseline": "Le Cercle",
            "proof_points": ["8 contrôles IA"],
        },
    )
    film_id = film["id"]
    conn = _conn(settings)
    seen: dict[str, str] = {}

    class FakeAiClient:
        def __init__(self, _settings, _config):
            pass

        def chat_json(self, system, user, *, max_tokens=1600, temperature=0.4):
            seen["system"] = system
            seen["user"] = user
            return {
                "resources": [
                    {
                        "provider": "iconify",
                        "kind": "icon",
                        "query": "tractor",
                        "name": "tractor",
                        "color": "#4EDEA3",
                    },
                    {
                        "provider": "openverse",
                        "kind": "image",
                        "query": "wheat field",
                        "name": "wheat-field",
                    },
                ]
            }

    def fake_search(_settings, _conn, *, provider, query, limit=12):
        if provider == "iconify":
            return {
                "provider": provider,
                "query": query,
                "results": [
                    {
                        "id": "mdi:tractor",
                        "title": "tractor",
                        "kind": "icon",
                        "source_url": "https://icon-sets.iconify.design/mdi/tractor/",
                    }
                ],
            }
        return {
            "provider": provider,
            "query": query,
            "results": [
                {
                    "id": "ov-1",
                    "title": "Wheat field",
                    "kind": "image",
                    "source_url": "https://example.org/wheat",
                    "width": 1200,
                    "height": 800,
                }
            ],
        }

    def fake_fetch(_settings, _conn, *, provider, resource_id, color="", max_bytes=0):
        if provider == "iconify":
            return {
                "data": SVG,
                "filename": "mdi-tractor.svg",
                "kind": "image",
                "mime": "image/svg+xml",
                "meta": {
                    "source": "iconify",
                    "source_url": "https://icon-sets.iconify.design/mdi/tractor/",
                    "license": "Apache 2.0",
                    "license_url": "https://www.apache.org/licenses/LICENSE-2.0",
                    "author": "Pictogrammers",
                    "attribution": "tractor (mdi) — Pictogrammers — Apache 2.0",
                },
            }
        return {
            "data": _png(),
            "filename": "wheat-field.png",
            "kind": "image",
            "mime": "image/png",
            "meta": {
                "source": "openverse",
                "source_url": "https://example.org/wheat",
                "license": "CC BY 4.0",
                "license_url": "https://creativecommons.org/licenses/by/4.0/",
                "author": "Jane Doe",
                "attribution": "Wheat field — Jane Doe — CC BY 4.0",
            },
        }

    import pehi.motion.autoresources as auto_mod

    orig_search = auto_mod.motion_resources.search_resources
    orig_fetch = auto_mod.motion_resources.fetch_resource
    auto_mod.motion_resources.search_resources = fake_search
    auto_mod.motion_resources.fetch_resource = fake_fetch
    ai_config = AiConfig(
        provider="custom",
        base_url="http://127.0.0.1:9/v1",
        model="fake",
        api_key="key",
        session_header=False,
        effort=None,
    )
    try:
        result = autoresources.auto_source_resources(
            settings,
            conn,
            film,
            context_text="Le Cercle agrège les lots.",
            assets=[],
            ai_config=ai_config,
            client_factory=FakeAiClient,
        )
        assert result["errors"] == []
        assert [request["query"] for request in result["requests"]] == [
            "tractor",
            "wheat field",
        ]
        assert "Brand name: NÉGOCEX" in seen["user"]
        assert "Le Cercle agrège les lots." in seen["user"]
        assert "art director" in seen["system"]
        added = result["assets"]
        assert [asset["name"] for asset in added] == ["tractor.svg", "wheat-field.png"]
        assert added[0]["source"] == "iconify"
        assert added[0]["author"] == "Pictogrammers"
        assert added[0]["license"] == "Apache 2.0"
        assert added[0]["width"] == 24 and added[0]["height"] == 24
        assert added[1]["source"] == "openverse"
        assert added[1]["license"] == "CC BY 4.0"
        assert added[1]["author"] == "Jane Doe"
        assert added[1]["width"] == 64 and added[1]["height"] == 48
        stored = client.get(f"/api/motion/{film_id}").json()["assets"]
        assert {item["name"] for item in stored} == {"tractor.svg", "wheat-field.png"}

        # Un second passage ne réimporte pas les mêmes sources.
        again = autoresources.auto_source_resources(
            settings,
            conn,
            film,
            assets=stored,
            ai_config=ai_config,
            client_factory=FakeAiClient,
        )
        assert again["assets"] == []
        assert again["errors"]
        assert len(client.get(f"/api/motion/{film_id}").json()["assets"]) == 2
    finally:
        auto_mod.motion_resources.search_resources = orig_search
        auto_mod.motion_resources.fetch_resource = orig_fetch
        conn.close()


def test_auto_resources_endpoint_and_mock_skip(settings, monkeypatch):
    client = _client(settings)
    film = _film(client)
    film_id = film["id"]

    # Le fournisseur mock n'appelle ni IA ni réseau.
    mock_response = client.post(f"/api/motion/{film_id}/resources/auto", json={})
    assert mock_response.status_code == 200, mock_response.text
    assert mock_response.json()["requests"] == []
    assert mock_response.json()["assets"] == []

    def fake_auto(_settings, _conn, film_arg, **kwargs):
        return {
            "requests": [
                {
                    "provider": "iconify",
                    "kind": "icon",
                    "query": "tractor",
                    "name": "tractor",
                    "count": 1,
                    "color": "",
                }
            ],
            "assets": [
                {
                    "id": "ma_1",
                    "motion_id": film_arg["id"],
                    "name": "tractor.svg",
                    "kind": "image",
                    "mime": "image/svg+xml",
                    "width": 24,
                    "height": 24,
                    "duration": 0,
                    "size": 10,
                    "source": "iconify",
                    "source_url": "https://icon-sets.iconify.design/mdi/tractor/",
                    "license": "Apache 2.0",
                    "license_url": "",
                    "author": "Pictogrammers",
                    "attribution": "tractor — Pictogrammers — Apache 2.0",
                    "created_at": "2026-01-01T00:00:00",
                }
            ],
            "errors": [],
        }

    monkeypatch.setattr(
        "pehi.api.motion_autoresources.auto_source_resources", fake_auto
    )
    response = client.post(
        f"/api/motion/{film_id}/resources/auto",
        json={"instruction": "ajoute des icônes"},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["requests"][0]["query"] == "tractor"
    assert data["assets"][0]["url"] == f"/api/motion/{film_id}/assets/ma_1"
    assert data["film"]["id"] == film_id


def test_worker_auto_sources_before_plan(tmp_path, monkeypatch):
    settings = Settings(
        data_dir=tmp_path / "data",
        db_path=tmp_path / "data" / "pehi.sqlite",
        ai_provider="custom",
        ai_base_url="http://127.0.0.1:9/v1",
        ai_model="fake-model",
        ai_api_key="key",
        language="fr",
        motion_auto_resources=True,
    )
    client = _client(settings)
    seen: dict = {}
    png = _png(40, 40)

    def fake_source(settings_arg, conn, film_arg, **kwargs):
        asset = motion_assets.store_asset_bytes(
            conn,
            settings_arg,
            film_arg,
            data=png,
            filename="tractor.png",
            meta={
                "source": "iconify",
                "source_url": "https://icon-sets.iconify.design/mdi/tractor/",
                "license": "Apache 2.0",
                "author": "Pictogrammers",
            },
        )
        seen["source_args"] = kwargs
        return {"assets": [asset], "requests": [{"query": "tractor"}], "errors": []}

    def fake_plan(_settings, **kwargs):
        seen["plan_assets"] = kwargs.get("assets") or []
        return MotionScript.model_validate(
            {
                "title": "Test",
                "language": "fr",
                "scenes": [
                    {
                        "id": "s1",
                        "template": "kinetic_title",
                        "duration": 4.0,
                        "text": "Test",
                    }
                ],
            }
        )

    monkeypatch.setattr(
        "pehi.worker.motion_autoresources_mod.auto_source_resources", fake_source
    )
    monkeypatch.setattr(
        "pehi.worker.motion_plan_mod.plan_motion", fake_plan
    )
    created = client.post(
        "/api/motion",
        json={
            "brief": "Film de test pour la recherche automatique de ressources web par l'IA.",
            "format": "16:9",
            "duration_s": 4,
            "mode": "templates",
            "auto_plan": True,
        },
    )
    assert created.status_code == 201, created.text
    film = created.json()["film"]
    job = created.json()["job"]
    done = process_until_done(settings, job_id=job["id"])
    assert done["status"] == "done", done.get("error")
    assert "source_args" in seen
    assert any(asset["name"] == "tractor.png" for asset in seen["plan_assets"])
    stored = client.get(f"/api/motion/{film['id']}").json()
    assert any(asset["name"] == "tractor.png" for asset in stored["assets"])
    assert stored["film"]["status"] == "planned"
