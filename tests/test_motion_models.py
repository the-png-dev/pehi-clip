"""Modèles, normalisation et plan hors-ligne du Studio Motion."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from pehi.motion.mock import mock_plan
from pehi.motion.models import MotionScript, Scene, Transition
from pehi.motion.palettes import PALETTES
from pehi.motion.plan import normalize_script_payload, script_to_json


def test_script_total_and_starts():
    script = MotionScript(
        title="Lancement",
        scenes=[
            Scene(id="a", template="kinetic_title", duration=2.0, text="Bonjour"),
            Scene(
                id="b",
                template="stat",
                duration=3.5,
                text="×3",
                subtext="plus vite",
                transition=Transition(type="bands", duration=0.4),
            ),
        ],
    )
    assert script.total_duration == 5.5
    assert script.starts() == [0.0, 2.0]


@pytest.mark.parametrize(
    "scene",
    [
        {"template": "kinetic_title", "text": ""},
        {"template": "brand", "text": ""},
        {"template": "exchange", "text": "Haben Sie Zeit?"},
        {"template": "stat", "text": "×3"},
        {"template": "roll", "text": "Une seule ligne"},
        {"template": "passing_words", "text": ""},
        {"template": "end_card", "text": ""},
    ],
)
def test_template_requirements(scene):
    with pytest.raises(ValidationError):
        Scene(duration=2.0, **scene)


def test_script_font_defaults_to_inter_and_accepts_geist():
    scene = Scene(template="kinetic_title", text="ok", duration=2)
    script = MotionScript(title="x", scenes=[scene])
    assert script.font == "inter"
    with_font = MotionScript(title="x", font="geist", scenes=[scene])
    assert with_font.font == "geist"
    with pytest.raises(ValidationError):
        MotionScript(title="x", font="serif" if False else "papyrus", scenes=[scene])


def test_scene_bounds_and_colors():
    with pytest.raises(ValidationError):
        Scene(template="kinetic_title", text="ok", duration=13)
    assert Scene(template="kinetic_title", text="ok", duration=0.5).duration == 0.5
    with pytest.raises(ValidationError):
        MotionScript(
            title="x",
            scenes=[Scene(template="kinetic_title", text="ok", duration=2)],
            palette={"id": "coral", "ground": "red", "ink": "#000000", "accent": "#ffffff"},
        )


def test_duplicate_scene_ids_rejected():
    with pytest.raises(ValidationError):
        MotionScript(
            title="x",
            scenes=[
                Scene(id="same", template="kinetic_title", text="un", duration=2),
                Scene(id="same", template="kinetic_title", text="deux", duration=2),
            ],
        )


def test_normalize_repairs_messy_ai_payload():
    payload = {
        "title": "",
        "language": "fr",
        "palette": {"id": "coral"},
        "scenes": [
            {
                "template": "headline",
                "duration": 99,
                "text": "Bonjour",
                "transition": {"type": "focus", "duration": 3},
            },
            {"template": "exchange", "duration": 0.2, "text": "Hallo"},
            {"template": "roll", "text": "Une seule ligne", "duration": 2},
            {"template": "passing_words", "duration": 2},
        ],
    }
    script = normalize_script_payload(
        payload,
        title_fallback="Mon film",
        language="fr",
        palette_id="",
        target_duration=10.0,
    )
    assert script.title == "Mon film"
    assert script.palette.id == "coral"
    assert script.palette.ground == PALETTES["coral"]["ground"]
    assert len(script.scenes) == 4
    assert len({scene.id for scene in script.scenes}) == 4
    assert all(0.5 <= scene.duration <= 12.0 for scene in script.scenes)
    assert abs(script.total_duration - 10.0) <= 0.3
    assert script.scenes[0].transition.type == "cut"
    assert script.scenes[0].transition.duration == 0
    # Template inconnu et scènes incomplètes retombent sur un titre valide.
    assert script.scenes[0].template == "kinetic_title"
    assert script.scenes[1].template == "kinetic_title"
    assert script.scenes[3].text == "Mon film"
    assert script.scenes[3].lines  # mots traversants par défaut


def test_explicit_palette_wins_and_roundtrip():
    payload = {
        "title": "Film",
        "palette": {"id": "plum", "ground": "#000000", "ink": "#FFFFFF", "accent": "#FF0000"},
        "scenes": [{"template": "kinetic_title", "duration": 4, "text": "Salut"}],
    }
    script = normalize_script_payload(
        payload,
        title_fallback="Film",
        language="en",
        palette_id="sage",
        target_duration=4,
    )
    assert script.palette.id == "sage"
    assert script.palette.ground == PALETTES["sage"]["ground"]
    again = MotionScript.model_validate_json(script_to_json(script))
    assert again.model_dump() == script.model_dump()


@pytest.mark.parametrize("target", [4, 8, 12, 18, 41, 60])
def test_mock_plan_matches_target_duration(target):
    payload = mock_plan(
        {
            "brief": "Un film de lancement pour la nouvelle version de mon outil de clips.",
            "title": "Lancement v2",
            "language": "fr",
            "duration_s": float(target),
            "palette_id": "coral",
        }
    )
    script = normalize_script_payload(
        payload,
        title_fallback="Lancement v2",
        language="fr",
        palette_id="coral",
        target_duration=float(target),
    )
    assert abs(script.total_duration - target) <= 0.05
    assert script.palette.id == "coral"
    assert 2 <= len(script.scenes) <= 8
    assert {scene.template for scene in script.scenes} >= {"kinetic_title", "end_card"}


def test_mock_plan_is_deterministic_and_speaks_requested_language():
    film = {
        "brief": "Explain why we do not see a solar eclipse every month.",
        "title": "Eclipses",
        "language": "en",
        "duration_s": 12.0,
        "palette_id": "",
    }
    first = mock_plan(film)
    second = mock_plan(film)
    assert first == second
    assert first["language"] == "en"
    texts = " ".join(scene.get("text", "") for scene in first["scenes"])
    assert "One" in texts or "Do you" in texts
    french = mock_plan({**film, "language": "fr"})
    assert french["language"] == "fr"
