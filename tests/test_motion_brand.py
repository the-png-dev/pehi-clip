"""Contexte de marque, kits réutilisables et prompt IA."""

from __future__ import annotations

import json

import pytest
import skia as sk
from fastapi.testclient import TestClient

from pehi.api import create_app
from pehi.config import AiConfig
from pehi.motion import plan as plan_mod
from pehi.motion import prompts
from pehi.motion.models import BrandContext
from pehi.motion.palettes import palette_colors
from pehi.worker import process_until_done


def _png() -> bytes:
    surface = sk.Surface(32, 32)
    surface.getCanvas().clear(0xFF080B10)
    return bytes(surface.makeImageSnapshot().encodeToData(sk.kPNG, 100))


@pytest.fixture
def client(settings):
    return TestClient(create_app(settings, start_worker=False))


def _film(client, **overrides):
    body = {
        "brief": "Un film de marque pour presenter le Cercle de NEGOCEX.",
        "format": "16:9",
        "duration_s": 6,
        "mode": "templates",
        "auto_plan": False,
    }
    body.update(overrides)
    response = client.post("/api/motion", json=body)
    assert response.status_code == 201, response.text
    return response.json()["film"]


def test_brand_context_model_trims_and_limits():
    brand = BrandContext(
        name="  NÉGOCEX  ",
        baseline=" Le Cercle ",
        proof_points=["  8 contrôles  ", "", "Score 0–100"],
        offers=["Cercle", "Cercle"],
        links=[" https://negocex.app "],
    )
    assert brand.name == "NÉGOCEX" and brand.baseline == "Le Cercle"
    assert brand.proof_points == ["8 contrôles", "Score 0–100"]
    assert brand.offers == ["Cercle"]
    assert brand.links == ["https://negocex.app"]


def test_patch_brand_and_prompt_context(settings):
    app = create_app(settings, start_worker=False)
    client = TestClient(app)
    film = _film(client)
    brand = {
        "name": "NÉGOCEX",
        "baseline": "Les prix réels du négoce agro, dans un seul terminal.",
        "positioning": "Terminal d'intelligence commerciale pour le négoce agricole.",
        "audience": "Producteurs et négociants",
        "tone": "Sobre, factuel, crédible",
        "proof_points": ["8 contrôles IA", "Règlement bank to bank", "Commission après réussite"],
        "offers": ["Le Cercle"],
        "cta": "Découvrir Le Cercle",
        "legal": "NÉGOCEX ne détient jamais les fonds.",
        "website": "https://negocex.app",
        "links": ["https://negocex.app/cercle"],
    }
    patched = client.patch(
        f"/api/motion/{film['id']}",
        json={
            "brand": brand,
            "brief": "Un film de marque pour le Cercle, ton sobre.",
            "context": "Le Cercle agrège les stocks des membres.",
        },
    )
    assert patched.status_code == 200, patched.text
    data = patched.json()
    assert data["brand"]["name"] == "NÉGOCEX"
    assert data["brand"]["proof_points"] == brand["proof_points"]
    assert data["brief"].startswith("Un film")
    assert data["context"].startswith("Le Cercle")
    prompts_user = prompts.user_prompt(
        {**film, "brand": json.dumps(brand, ensure_ascii=False), "brief": data["brief"]}
    )
    assert "Brand context (authoritative" in prompts_user
    assert "NÉGOCEX" in prompts_user and "Découvrir Le Cercle" in prompts_user
    assert "8 contrôles IA" in prompts_user
    assert "Bank to bank" not in prompts_user


def test_plan_motion_receives_brand_context(settings, monkeypatch):
    seen: list[str] = []

    class FakeClient:
        def __init__(self, settings_arg, config):
            pass

        def chat_json(self, system, user, *, max_tokens=1600, temperature=0.4):
            seen.append(user)
            return {
                "title": "NÉGOCEX",
                "language": "fr",
                "scenes": [{"template": "kinetic_title", "duration": 4, "text": "Le Cercle"}],
            }

    monkeypatch.setattr(plan_mod, "AiClient", FakeClient)
    config = AiConfig(
        provider="custom",
        base_url="http://127.0.0.1:9",
        model="fake",
        api_key="",
        session_header=False,
        effort=None,
    )
    film = {
        "id": "mf_brand_prompt",
        "title": "NÉGOCEX",
        "brief": "Un film pour Le Cercle.",
        "language": "fr",
        "format": "16:9",
        "duration_s": 4,
        "mode": "cinetic",
        "brand": json.dumps(
            {"name": "NÉGOCEX", "cta": "Découvrir Le Cercle"}, ensure_ascii=False
        ),
    }
    script = plan_mod.plan_motion(settings, film=film, ai_config=config)
    assert script.scenes[0].text == "Le Cercle"
    assert "Brand context (authoritative" in seen[0]
    assert "Découvrir Le Cercle" in seen[0]


def test_brand_kits_crud_apply_and_logo(client, settings):
    source = _film(client)
    logo = client.post(
        f"/api/motion/{source['id']}/logo",
        files={"file": ("brand.svg", b'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24"><rect width="24" height="24" fill="#4edea3"/></svg>', "image/svg+xml")},
    )
    assert logo.status_code == 200
    script_source = {
        "title": "Kit source",
        "language": "fr",
        "font": "inter",
        "palette": {"id": "midnight", **palette_colors("midnight")},
        "scenes": [{"id": "s1", "template": "kinetic_title", "duration": 6, "text": "Source"}],
    }
    assert client.patch(f"/api/motion/{source['id']}", json={"script": script_source}).status_code == 200
    brand = {"name": "NÉGOCEX", "cta": "Découvrir Le Cercle", "proof_points": ["8 contrôles"]}
    created = client.post(
        "/api/brand-kits",
        json={
            "name": "NÉGOCEX",
            "brand": brand,
            "palette": {"id": "negoce", "ground": "#080B10", "ink": "#DFE1E9", "accent": "#4EDEA3"},
            "font": "geist",
            "logo_from_motion_id": source["id"],
        },
    )
    assert created.status_code == 201, created.text
    kit = created.json()["kit"]
    assert kit["name"] == "NÉGOCEX" and kit["logo_url"].endswith("/logo")
    assert kit["brand"]["cta"] == "Découvrir Le Cercle"
    assert kit["palette"]["accent"] == "#4EDEA3"
    listed = client.get("/api/brand-kits")
    assert listed.status_code == 200 and len(listed.json()["kits"]) == 1
    kit_logo = client.get(kit["logo_url"])
    assert kit_logo.status_code == 200
    assert kit_logo.headers["content-type"].startswith("image/svg+xml")

    # Application à un second film
    target = _film(client)
    script_target = {
        "title": "Cible",
        "language": "fr",
        "font": "inter",
        "palette": {"id": "midnight", **palette_colors("midnight")},
        "scenes": [{"id": "s1", "template": "kinetic_title", "duration": 6, "text": "Cible"}],
    }
    assert client.patch(f"/api/motion/{target['id']}", json={"script": script_target}).status_code == 200
    applied = client.post(f"/api/motion/{target['id']}/brand-kit", json={"kit_id": kit["id"]})
    assert applied.status_code == 200, applied.text
    film = applied.json()["film"]
    assert film["brand"]["name"] == "NÉGOCEX"
    assert film["brand_kit_id"] == kit["id"]
    assert film["has_logo"] is True
    assert film["script"]["font"] == "geist"
    assert film["script"]["palette"]["accent"] == "#4EDEA3"

    # PATCH et logo du kit
    patched = client.patch(f"/api/brand-kits/{kit['id']}", json={"name": "NÉGOCEX officiel"})
    assert patched.status_code == 200
    assert patched.json()["kit"]["name"] == "NÉGOCEX officiel"
    new_logo = client.post(
        f"/api/brand-kits/{kit['id']}/logo",
        files={"file": ("brand.png", _png(), "image/png")},
    )
    assert new_logo.status_code == 200
    assert new_logo.json()["kit"]["logo_url"].endswith("/logo")
    deleted_logo = client.delete(f"/api/brand-kits/{kit['id']}/logo")
    assert deleted_logo.status_code == 200
    assert deleted_logo.json()["kit"]["logo_url"] == ""

    deleted = client.delete(f"/api/brand-kits/{kit['id']}")
    assert deleted.status_code == 200
    assert client.get("/api/brand-kits").json()["kits"] == []


def test_create_film_with_brand_kit_applies_palette_and_font(settings, monkeypatch):
    app = create_app(settings, start_worker=False)
    client = TestClient(app)
    kit = client.post(
        "/api/brand-kits",
        json={
            "name": "NÉGOCEX auto",
            "brand": {"name": "NÉGOCEX", "baseline": "Le Cercle"},
            "palette": {"id": "negoce", "ground": "#080B10", "ink": "#DFE1E9", "accent": "#4EDEA3"},
            "font": "geist",
        },
    ).json()["kit"]
    created = client.post(
        "/api/motion",
        json={
            "brief": "Un film de marque pour le Cercle avec kit applique.",
            "format": "16:9",
            "duration_s": 6,
            "mode": "templates",
            "brand_kit_id": kit["id"],
            "auto_plan": True,
        },
    )
    assert created.status_code == 201, created.text
    film = created.json()["film"]
    job = created.json()["job"]
    assert film["brand_kit_id"] == kit["id"]
    assert film["brand"]["name"] == "NÉGOCEX"
    done = process_until_done(settings, job_id=job["id"])
    assert done["status"] == "done", done.get("error")
    stored = client.get(f"/api/motion/{film['id']}").json()["film"]
    assert stored["script"]["font"] == "geist"
    assert stored["script"]["palette"]["accent"] == "#4EDEA3"
    assert stored["brand"]["baseline"] == "Le Cercle"
