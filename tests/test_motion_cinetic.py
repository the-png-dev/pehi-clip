"""Toolkit Cinetic Studio v3 complet : imports, primitives et outils."""

from __future__ import annotations

import importlib

import numpy as np
import pytest

from pehi.motion import fonts
from pehi.motion.cinetic import fx, motion, stage, tempo
from pehi.motion.cinetic import lettering as lt


@pytest.mark.parametrize(
    "name",
    [
        "lettering",
        "kinetic",
        "fx",
        "stage",
        "motion",
        "rhythm",
        "sound",
        "review",
        "study",
        "listen",
        "tempo",
        "fx_preview",
    ],
)
def test_full_cinetic_toolkit_imports(name):
    module = importlib.import_module(f"pehi.motion.cinetic.{name}")
    assert module is not None


def test_lettering_field_and_metrics_with_scipy():
    line = lt.shape(fonts.GEIST_FONT, "NÉGOCEX", axes={"wght": 700})
    run = line.place(120, 400, 300, align=0.5, center_ink=True)
    field = run.field(96)
    assert field.data.ndim == 2
    assert field.data.shape[0] > 4 and field.data.shape[1] > 4
    assert float(field.data.min()) < 0 and float(field.data.max()) > 0
    report = lt.font_report(fonts.GEIST_FONT)
    assert report.family == "Geist"
    assert not report.blocked
    caption = lt.caption(fonts.GEIST_FONT, "Un prix vérifiable", size=60)
    assert caption.fits((0, 0, 1920, 1080))


def test_motion_and_stage_primitives():
    pose = stage.Pose.focus((960, 540), (960, 540), 1.5)
    assert pose.point((960, 540)) == pytest.approx((960.0, 540.0))
    assert pose.point((0, 0)) == pytest.approx((-480.0, -270.0))
    assert stage.frame(4, 120, 60) == 120
    assert stage.arrive(0, 0.0, 1.0) == 0.0
    assert stage.arrive(1.0, 0.0, 1.0) == 1.0
    row = motion.row([10, 20], center=100, gap=8)
    assert len(row) == 2
    polyline = motion.Polyline([(0, 0), (100, 0), (100, 50)])
    assert polyline.length == pytest.approx(150.0)
    assert polyline.at(75) == pytest.approx((75.0, 0.0))
    assert polyline.at(125) == pytest.approx((100.0, 25.0))
    contour = motion.contour(
        [(0, 0), (100, 0), (100, 100)],
        [(0, 50), (100, 50), (100, 150)],
        pins=((0, 0),),
    )
    mid = contour.at(0.5)
    assert mid.shape[0] >= 3 and 0 <= float(mid[0][0]) <= 100


def test_fx_front_and_matte_fast():
    rng = np.random.default_rng(1)
    a = rng.integers(0, 255, (48, 64, 3), dtype=np.uint8)
    b = rng.integers(0, 255, (48, 64, 3), dtype=np.uint8)
    mask = np.zeros((48, 64), dtype=np.float32)
    mask[12:36, 20:44] = 1.0
    front = fx.Front.from_mask(mask, cell=4)
    out = front.cut(a, b, 0.5)
    assert out.shape == a.shape and out.dtype == np.uint8
    assert np.array_equal(fx.matte(a, b, np.zeros((48, 64), np.float32)), a)


@pytest.mark.slow
def test_tempo_analyze_on_generated_clip(sample_video, tmp_path):
    report = tempo.analyze(sample_video)
    assert report["seconds"] > 0
    assert report["frames"] > 0
    assert "quiet_runs" in report and "samples" in report
