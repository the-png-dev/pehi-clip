"""Ancrage des citations et cohérence des coupes."""

from __future__ import annotations

from pehi.models import Criteria, MomentCandidate
from pehi.pipeline.select import dedupe, locate_quote, resolve_candidate


def _candidate(quote: str, **kwargs) -> MomentCandidate:
    data = {
        "title": "Passage",
        "quote": quote,
        "criteria": Criteria(controverse=8, emotion=7, reaction=7, originality=6, autonomy=8, informative=6),
        "justification": "test",
        **kwargs,
    }
    return MomentCandidate(**data)


def test_locate_quote_exact(segments) -> None:
    assert locate_quote(segments, "certains négociants font des millions") == (1, 1)


def test_locate_quote_spanning_segments(segments) -> None:
    quote = "identifier les bonnes opportunités et mettre les bonnes personnes en relation"
    assert locate_quote(segments, quote) == (2, 2)


def test_locate_quote_absente(segments) -> None:
    assert locate_quote(segments, "les licornes roses pilotent des navettes spatiales") is None


def test_locate_quote_tolere_ponctuation(segments) -> None:
    quote = "« Moi je trouve ça ridicule de juger quelqu'un sur un bout de papier ! »"
    assert locate_quote(segments, quote) == (3, 3)


def test_resolve_snap_et_marge(segments, settings) -> None:
    moment = resolve_candidate(_candidate(segments[0].text), segments, settings)
    assert moment is not None
    assert moment.first_segment == 0
    # Phrase courte : la durée minimale force l'extension au segment suivant.
    assert moment.last_segment == 1
    assert moment.start_time == 0.0
    assert moment.end_time >= settings.clip_min_s
    assert moment.score == 71.0


def test_resolve_etend_le_contexte_si_non_autonome(segments, settings) -> None:
    quote = segments[6].text
    moment = resolve_candidate(_candidate(quote, standalone=False), segments, settings)
    assert moment is not None
    assert moment.first_segment <= 5
    assert moment.last_segment >= 7


def test_resolve_respecte_la_duree_max(segments, settings) -> None:
    settings.clip_max_s = 10.0
    quote = f"{segments[7].text} {segments[8].text}"
    moment = resolve_candidate(_candidate(quote), segments, settings)
    assert moment is not None
    assert moment.end_time - moment.start_time <= 10.0 + 0.01


def test_dedupe_fusionne_les_doublons(segments, settings) -> None:
    first = resolve_candidate(_candidate(segments[1].text), segments, settings)
    second = resolve_candidate(_candidate(segments[1].text), segments, settings)
    assert first is not None and second is not None
    second.context_before = "contexte"
    kept = dedupe([first, second])
    assert len(kept) == 1
    assert kept[0].context_before == "contexte"


def test_score_pondere() -> None:
    perfect = Criteria(**{key: 10 for key in Criteria.model_fields})
    assert perfect.weighted_score() == 100.0
    empty = Criteria()
    assert empty.weighted_score() == 0.0
