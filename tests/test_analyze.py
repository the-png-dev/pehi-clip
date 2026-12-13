"""Fenêtrage de l'analyse et analyse hors-ligne."""

from __future__ import annotations

from pehi.config import AiConfig
from pehi.errors import AiError
from pehi.models import Criteria, MomentCandidate
from pehi.pipeline import prompts
from pehi.pipeline.analyze import (
    _apply_completeness,
    _global_pass,
    analyze,
    build_windows,
    parse_candidates,
)
from pehi.pipeline.select import resolve_candidate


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


def test_prompt_fenetre_exige_sequence_complete() -> None:
    user = prompts.build_window_prompt(
        project_title="Test",
        window_index=0,
        window_count=1,
        start_clock="00:00:00",
        end_clock="00:10:00",
        transcript="[00:00:00.000 → 00:00:04.000] Une phrase.",
        max_moments=3,
        clip_max_s=75,
    )
    assert "SÉQUENCE COMPLÈTE" in prompts.SYSTEM
    assert "RÈGLES DE COMPLÉTUDE" in user
    assert "chute" in user
    assert "75" in user


def test_prompt_completude_demande_les_phrases_manquantes() -> None:
    user = prompts.build_completeness_prompt(
        items=[{"id": 0, "passage": "…", "before": "", "after": "La suite."}],
        clip_max_s=90,
    )
    assert "add_before" in user
    assert "add_after" in user
    assert "mot pour mot" in user


def test_global_pass_complete_les_candidats(segments, settings) -> None:
    settings.max_moments = 4
    criteria = Criteria(
        controverse=8, emotion=7, reaction=7, originality=6, autonomy=8, informative=6
    )
    candidates = []
    for segment in segments[:4]:
        moment = resolve_candidate(
            MomentCandidate(title="Passage", quote=segment.text, criteria=criteria),
            segments,
            settings,
        )
        if moment is not None:
            candidates.append(moment)
    assert len(candidates) == 4

    class FakeClient:
        def chat_json(self, *args, **kwargs) -> dict:
            return {"moments": [{"id": 0, "title": "Titre global"}]}

    kept = _global_pass(FakeClient(), settings, candidates)
    assert len(kept) == 4
    assert kept[0].title == "Titre global"


def test_apply_completeness_etend_la_fin(segments, settings) -> None:
    criteria = Criteria(
        controverse=8, emotion=7, reaction=7, originality=6, autonomy=8, informative=6
    )
    moment = resolve_candidate(
        MomentCandidate(title="Passage", quote=segments[6].text, criteria=criteria),
        segments,
        settings,
    )
    assert moment is not None
    updated = _apply_completeness(
        [moment],
        segments,
        settings,
        {"checks": [{"id": 0, "add_before": "", "add_after": segments[8].text}]},
    )
    assert len(updated) == 1
    assert updated[0].end_time > moment.end_time


def test_analyse_continue_si_une_fenetre_echoue(segments, settings, monkeypatch) -> None:
    from pehi.pipeline import analyze as analyze_mod

    settings.window_chars = 900
    settings.window_overlap_s = 5.0
    settings.ai_completeness_pass = False
    windows = build_windows(segments, char_budget=900, overlap_s=5.0)
    assert len(windows) >= 2

    class DummyClient:
        cfg = AiConfig("custom", "http://localhost", "dummy", "", False, None)
        usage = {"requests": 0, "prompt_tokens": 0, "completion_tokens": 0}

    monkeypatch.setattr(
        analyze_mod, "AiClient", lambda *args, **kwargs: DummyClient()
    )

    def fake_window(client, *, settings, project_title, window, window_count):
        if window.index == 0:
            raise AiError("panne simulée")
        return [
            MomentCandidate(
                title="Passage",
                quote=window.segments[0].text,
                criteria=Criteria(
                    controverse=8,
                    emotion=7,
                    reaction=7,
                    originality=6,
                    autonomy=8,
                    informative=6,
                ),
            )
        ]

    monkeypatch.setattr(analyze_mod, "_analyze_window", fake_window)
    moments = analyze_mod.analyze(
        settings,
        project_title="Test",
        segments=segments,
        ai_config=AiConfig("custom", "http://localhost", "dummy", "", False, None),
    )
    assert moments
    assert moments[0].window_index == 1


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
