"""Fenêtrage de l'analyse et analyse hors-ligne."""

from __future__ import annotations

from pehi.pipeline.analyze import analyze, build_windows, parse_candidates


def test_build_windows_couvre_tout_et_chevauche(segments) -> None:
    windows = build_windows(segments, char_budget=260, overlap_s=6.0)
    assert len(windows) > 1
    covered = {index for window in windows for index in range(window.segments[0].idx, window.segments[-1].idx + 1)}
    assert covered == set(range(len(segments)))
    for left, right in zip(windows, windows[1:], strict=False):
        assert right.start < left.end
        assert right.segments[0].idx > left.segments[0].idx


def test_parse_candidates_traduit_les_criteres() -> None:
    payload = {
        "moments": [
            {
                "title": "Un titre",
                "quote": "une citation présente",
                "category": "Controversé",
                "criteria": {
                    "controverse": 9,
                    "émotion": 8,
                    "réactions": 7,
                    "originalité": 6,
                    "autonomie": 5,
                    "informatif": 4,
                },
                "standalone": False,
            },
            {"title": "", "quote": "citation sans titre"},
            "pas un objet",
        ]
    }
    candidates = parse_candidates(payload)
    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.category == "controverse"
    assert candidate.criteria.emotion == 8
    assert candidate.criteria.reaction == 7
    assert candidate.criteria.originality == 6
    assert candidate.criteria.autonomy == 5
    assert candidate.criteria.informative == 4
    assert candidate.standalone is False


def test_analyse_mock_produit_des_passages_valides(segments, settings) -> None:
    settings.max_moments = 4
    moments = analyze(settings, project_title="Test", segments=segments)
    assert 1 <= len(moments) <= 4
    previous = -1.0
    for moment in moments:
        assert moment.start_time < moment.end_time
        assert moment.start_time >= 0
        assert moment.end_time <= segments[-1].end + 1
        assert 0 <= moment.score <= 100
        assert moment.quote
        assert moment.first_segment <= moment.last_segment
        # classement décroissant
        assert moment.score <= previous or previous == -1.0
        previous = moment.score
