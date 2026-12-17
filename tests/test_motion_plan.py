"""Génération IA du script motion (prompts, réparation, repli)."""

from __future__ import annotations

import pytest

from pehi.config import AiConfig
from pehi.errors import AiError
from pehi.motion import plan as plan_mod
from pehi.motion import prompts


def test_prompts_include_catalog_and_context():
    system = prompts.system_prompt()
    for template in ("kinetic_title", "exchange", "roll", "stat", "passing_words", "end_card"):
        assert template in system
    assert "resolution_cut" in system and "bands" in system
    user = prompts.user_prompt(
        {
            "brief": "Lancement de la v2",
            "title": "v2",
            "language": "fr",
            "format": "9:16",
            "duration_s": 12.0,
            "fps": 30,
            "palette_id": "coral",
        },
        context_text="Transcription du produit",
        previous_script='{"scenes": []}',
        instruction="Plus court",
    )
    assert "Lancement de la v2" in user
    assert "Transcription du produit" in user
    assert "Plus court" in user
    assert "Previous script" in user
    assert "9:16" in user
    assert "12.0" in user


def test_plan_motion_uses_mock_without_network(settings):
    film = {
        "id": "mf_x",
        "title": "Lancement",
        "brief": "Un film court pour lancer la version deux de l'outil.",
        "language": "fr",
        "format": "16:9",
        "duration_s": 8.0,
        "fps": 30,
        "palette_id": "",
    }
    script = plan_mod.plan_motion(settings, film=film)
    assert script.total_duration == 8.0
    assert script.scenes


def test_plan_motion_retries_once_and_repairs(settings, monkeypatch):
    calls: list[tuple[str, str]] = []

    class FakeClient:
        def __init__(self, settings_arg, config):
            self.settings = settings_arg
            self.config = config

        def chat_json(self, system, user, *, max_tokens=1600, temperature=0.4):
            calls.append((system, user))
            if len(calls) == 1:
                raise AiError("invalid JSON from the model")
            return {
                "title": "Version 2",
                "language": "fr",
                "scenes": [
                    {"template": "kinetic_title", "duration": 4, "text": "Écrivez moins."},
                    {
                        "template": "end_card",
                        "duration": 4,
                        "text": "Pehi",
                        "subtext": "Dites mieux.",
                    },
                ],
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
        "id": "mf_retry",
        "title": "Départ",
        "brief": "Un film de huit secondes pour montrer la nouvelle version.",
        "language": "fr",
        "format": "16:9",
        "duration_s": 8.0,
        "fps": 30,
        "palette_id": "",
    }
    script = plan_mod.plan_motion(
        settings,
        film=film,
        context_text="Contexte",
        instruction="Sois plus direct",
        ai_config=config,
    )
    assert len(calls) == 2
    assert "Your previous answer was rejected" in calls[1][1]
    assert "Sois plus direct" in calls[0][1]
    assert script.title == "Version 2"
    assert abs(script.total_duration - 8.0) <= 0.2


def test_plan_motion_fails_after_two_invalid_answers(settings, monkeypatch):
    class BadClient:
        def __init__(self, settings_arg, config):
            pass

        def chat_json(self, system, user, *, max_tokens=1600, temperature=0.4):
            raise AiError("invalid JSON from the model")

    monkeypatch.setattr(plan_mod, "AiClient", BadClient)
    config = AiConfig(
        provider="custom",
        base_url="http://127.0.0.1:9",
        model="fake",
        api_key="",
        session_header=False,
        effort=None,
    )
    with pytest.raises(AiError):
        plan_mod.plan_motion(
            settings,
            film={
                "id": "mf_bad",
                "title": "x",
                "brief": "Un brief suffisamment long pour passer la validation.",
                "language": "en",
                "duration_s": 6.0,
            },
            ai_config=config,
        )
