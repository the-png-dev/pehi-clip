"""Rendu : plan de cadrage et sortie MP4 verticale réelle."""

from __future__ import annotations

from pathlib import Path

import pytest

from pehi.models import Segment
from pehi.pipeline import ingest, reframe, render


def test_plan_crop_centre_sur_du_16_9(sample_video: Path) -> None:
    plan = reframe.plan_crop(
        sample_video, start=0.0, end=3.0, width=640, height=360, aspect="9:16", reframe="center"
    )
    assert plan.mode == "crop"
    assert plan.out_w == 1080 and plan.out_h == 1920
    assert plan.crop_w == 202
    assert plan.start_x == plan.end_x == (640 - 202) // 2


def test_plan_visages_trop_rares_repli_fond_flou(monkeypatch, sample_video: Path) -> None:
    # Quatre détections sur douze secondes, positions incohérentes : suivre ce
    # point couperait le sujet. Le fond flou montre l'image entière.
    monkeypatch.setattr(reframe, "_detect", lambda *args, **kwargs: [0.6, 0.59, 0.75, 0.08])
    plan = reframe.plan_crop(
        sample_video, start=0.0, end=12.0, width=640, height=360, aspect="9:16", reframe="auto"
    )
    assert plan.mode == "blur"


def test_plan_visage_stable_reste_fixe(monkeypatch, sample_video: Path) -> None:
    monkeypatch.setattr(reframe, "_detect", lambda *args, **kwargs: [0.3] * 12)
    plan = reframe.plan_crop(
        sample_video, start=0.0, end=9.0, width=640, height=360, aspect="9:16", reframe="auto"
    )
    assert plan.mode == "crop"
    assert plan.start_x == plan.end_x == 91


def test_plan_force_fond_flou(settings, sample_video: Path) -> None:
    plan = reframe.plan_crop(
        sample_video, start=0.0, end=3.0, width=640, height=360, aspect="9:16", reframe="blur"
    )
    assert plan.mode == "blur"


def test_plan_ne_recadre_pas_un_format_identique(sample_video: Path) -> None:
    plan = reframe.plan_crop(
        sample_video, start=0.0, end=3.0, width=640, height=360, aspect="16:9", reframe="auto"
    )
    assert plan.mode == "fit"


@pytest.mark.slow
def test_render_crop_dynamique_sans_virgule(settings, sample_video: Path, monkeypatch) -> None:
    """Un crop qui suit un visage ne doit pas produire d'expression à virgules.

    `clip(x0+(dx)*t/d,0,max)` était lu par ffmpeg comme trois filtres :
    « No such filter: '0' ».
    """
    settings.ensure_dirs()
    plan = reframe.CropPlan(
        "crop",
        out_w=1080,
        out_h=1920,
        crop_w=202,
        crop_h=360,
        start_x=10,
        end_x=120,
        source_w=640,
        source_h=360,
    )
    monkeypatch.setattr(reframe, "plan_crop", lambda *args, **kwargs: plan)

    project = {
        "id": "p_crop",
        "title": "Crop mobile",
        "source_path": str(sample_video),
        "width": 640,
        "height": 360,
    }
    clip = {
        "id": "c_crop",
        "title": "Crop mobile",
        "start_time": 0.3,
        "end_time": 2.3,
        "aspect": "9:16",
        "reframe": "auto",
        "style": {"subtitle_preset": "impact", "hook": "Test", "progress_bar": False},
    }
    segments = [Segment(idx=0, start=0.1, end=2.5, text="Un test de cadrage mobile.")]

    result = render.render_clip(settings, project=project, clip=clip, segments=segments)
    output = Path(result["output_path"])
    assert output.is_file() and output.stat().st_size > 5_000
    meta = ingest.probe_media(output)
    assert (meta["width"], meta["height"]) == (1080, 1920)


@pytest.mark.slow
def test_render_applique_les_corrections_de_sous_titres(settings, sample_video: Path) -> None:
    settings.ensure_dirs()
    project = {
        "id": "p_edit",
        "title": "Correction",
        "source_path": str(sample_video),
        "width": 640,
        "height": 360,
    }
    clip = {
        "id": "c_edit",
        "title": "Correction",
        "start_time": 0.4,
        "end_time": 3.0,
        "aspect": "9:16",
        "reframe": "blur",
        "style": {"subtitle_preset": "impact", "hook": "", "progress_bar": False},
    }
    segments = [
        Segment(
            idx=0,
            start=0.2,
            end=3.4,
            text="Les gens pensent qu'il faut un diplôme.",
        )
    ]

    result = render.render_clip(
        settings,
        project=project,
        clip=clip,
        segments=segments,
        subtitle_edits=[
            {"start_time": 0.4, "end_time": 1.6, "text": "Tous les gens"},
        ],
    )

    assert Path(result["output_path"]).is_file()
    ass = (settings.clips_dir / "c_edit.ass").read_text(encoding="utf-8").upper()
    assert "TOUS" in ass
    assert "PENSENT" not in ass


@pytest.mark.slow
def test_render_produit_un_mp4_vertical_sous_titre(settings, sample_video: Path) -> None:
    settings.ensure_dirs()
    project = {
        "id": "p_render",
        "title": "Rendu",
        "source_path": str(sample_video),
        "width": 640,
        "height": 360,
    }
    clip = {
        "id": "c_render",
        "title": "Le diplôme ne garantit rien",
        "start_time": 0.4,
        "end_time": 5.6,
        "aspect": "9:16",
        "reframe": "blur",
        "style": {
            "subtitle_preset": "impact",
            "hook": "Le diplôme ne garantit rien",
            "watermark": "@pehi",
            "progress_bar": True,
        },
    }
    segments = [
        Segment(
            idx=0,
            start=0.2,
            end=6.0,
            text="Les gens pensent qu'il faut un diplôme. Pourtant certains réussissent sans école.",
        )
    ]
    steps: list[float] = []
    result = render.render_clip(
        settings,
        project=project,
        clip=clip,
        segments=segments,
        on_progress=lambda ratio, _message: steps.append(ratio),
    )

    output = Path(result["output_path"])
    assert output.is_file()
    assert output.stat().st_size > 10_000
    assert steps and steps[-1] == 1.0
    assert result["subtitles"]

    meta = ingest.probe_media(output)
    assert (meta["width"], meta["height"]) == (1080, 1920)
    assert 4.0 <= meta["duration"] <= 6.5
    assert Path(settings.clips_dir / "c_render.ass").is_file()
    assert result["poster_path"] and Path(result["poster_path"]).is_file()
