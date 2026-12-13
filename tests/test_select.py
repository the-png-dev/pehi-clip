"""Ancrage des citations et cohérence des coupes."""

from __future__ import annotations

from pehi.models import Criteria, MomentCandidate, ResolvedMoment, Segment, Word
from pehi.pipeline.select import (
    dedupe,
    extend_moment,
    locate_quote,
    resolve_candidate,
)


def _candidate(quote: str, **kwargs) -> MomentCandidate:
    data = {
        "title": "Passage",
        "quote": quote,
        "criteria": Criteria(controverse=8, emotion=7, reaction=7, originality=6, autonomy=8, informative=6),
        "justification": "test",
        **kwargs,
    }
    return MomentCandidate(**data)


def _custom_segments(*parts: tuple[float, float, str]) -> list[Segment]:
    built: list[Segment] = []
    for index, (start, end, text) in enumerate(parts):
        tokens = text.split()
        span = (end - start) / max(1, len(tokens))
        words = [
            Word(
                w=token,
                start=round(start + position * span, 3),
                end=round(start + (position + 1) * span, 3),
            )
            for position, token in enumerate(tokens)
        ]
        built.append(
            Segment(idx=index, start=start, end=end, text=text, words=words)
        )
    return built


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
    # Phrase courte : la durée minimale force l'extension à la phrase suivante.
    assert moment.last_segment == 1
    assert moment.start_time == 0.0
    assert moment.end_time >= settings.clip_min_s
    assert moment.score == 71.0


def test_resolve_utilise_le_contexte_si_non_autonome(segments, settings) -> None:
    quote = segments[6].text
    moment = resolve_candidate(
        _candidate(quote, standalone=False, context_before=segments[5].text),
        segments,
        settings,
    )
    assert moment is not None
    assert moment.first_segment <= 5
    assert moment.last_segment >= 6


def test_resolve_respecte_la_duree_max(segments, settings) -> None:
    settings.clip_max_s = 10.0
    quote = f"{segments[7].text} {segments[8].text}"
    moment = resolve_candidate(_candidate(quote), segments, settings)
    assert moment is not None
    # La séquence tient dans la cible : on retire les marges plutôt que de
    # couper la fin.
    assert moment.end_time - moment.start_time <= 10.0 + 0.01


def test_resolve_debut_au_debut_de_la_phrase(settings) -> None:
    settings.clip_min_s = 8.0
    segments = _custom_segments(
        (0.0, 2.0, "Il y a vingt ans, j'ai monté ma"),
        (2.0, 5.0, "première affaire avec 300 euros en poche."),
        (5.4, 8.0, "Un jour, un client m'a dit que j'étais fou."),
    )
    moment = resolve_candidate(
        _candidate("première affaire avec 300 euros en poche."),
        segments,
        settings,
    )
    assert moment is not None
    assert moment.start_time == 0.0
    assert moment.text.startswith("Il y a vingt ans")
    assert moment.text.endswith("fou.")
    assert moment.end_time >= 8.0


def test_resolve_finit_la_phrase_commencee(settings) -> None:
    settings.clip_min_s = 4.0
    segments = _custom_segments(
        (0.0, 4.0, "Le Real a payé six fois le prix."),
        (4.4, 8.0, "Cette revalorisation oblige à se demander ce que les clubs qui"),
        (8.4, 12.0, "l'ont approché n'ont pas su voir."),
    )
    moment = resolve_candidate(
        _candidate("Cette revalorisation oblige à se demander ce que les clubs qui"),
        segments,
        settings,
    )
    assert moment is not None
    assert moment.last_segment == 2
    assert moment.text.endswith("l'ont approché n'ont pas su voir.")
    assert moment.end_time >= 12.0


def test_resolve_inclut_la_chute_collee(settings) -> None:
    settings.clip_min_s = 4.0
    segments = _custom_segments(
        (0.0, 4.0, "Personne n'en parle, parce que ça arrange ceux qui vendent des formations."),
        (4.4, 8.0, "Donc si tu attends la permission, tu vas attendre longtemps."),
    )
    moment = resolve_candidate(_candidate(segments[0].text), segments, settings)
    assert moment is not None
    assert moment.text.endswith("longtemps.")
    assert moment.end_time >= 8.0


def test_resolve_utilise_context_before(settings) -> None:
    settings.clip_min_s = 4.0
    segments = _custom_segments(
        (0.0, 4.0, "Il y a vingt ans, j'ai monté ma première affaire."),
        (4.4, 8.0, "Un jour, un client m'a dit que j'étais fou."),
        (
            8.4,
            16.0,
            "j'avais peur, mais la peur n'est pas une raison pour rester immobile.",
        ),
    )
    quote = "j'avais peur, mais la peur n'est pas une raison pour rester immobile."
    without = resolve_candidate(_candidate(quote), segments, settings)
    assert without is not None
    assert without.start_time >= 8.0

    with_context = resolve_candidate(
        _candidate(
            quote,
            standalone=False,
            context_before=(
                "Il y a vingt ans, j'ai monté ma première affaire. "
                "Un jour, un client m'a dit que j'étais fou."
            ),
        ),
        segments,
        settings,
    )
    assert with_context is not None
    assert with_context.start_time == 0.0
    assert with_context.text.startswith("Il y a vingt ans")


def test_resolve_refuse_une_sequence_trop_longue(settings) -> None:
    settings.clip_max_s = 10.0
    segments = _custom_segments(
        (0.0, 8.0, "Première phrase complète."),
        (8.4, 16.0, "Deuxième phrase complète."),
        (16.4, 24.0, "Troisième phrase complète."),
    )
    quote = (
        "Première phrase complète. Deuxième phrase complète. "
        "Troisième phrase complète."
    )
    assert resolve_candidate(_candidate(quote), segments, settings) is None


def test_extend_moment_ajoute_la_chute(settings) -> None:
    settings.clip_min_s = 4.0
    segments = _custom_segments(
        (0.0, 4.0, "Le Real a payé six fois le prix."),
        (4.4, 8.0, "Cette méthode marche mieux que tout."),
        (8.4, 12.0, "Donc attends longtemps."),
    )
    moment = resolve_candidate(_candidate(segments[0].text), segments, settings)
    assert moment is not None
    extended = extend_moment(
        moment,
        segments,
        settings,
        add_after="Cette méthode marche mieux que tout. Donc attends longtemps.",
    )
    assert extended is not None
    assert extended.text.endswith("longtemps.")
    assert extended.end_time > moment.end_time

    unchanged = extend_moment(
        moment,
        segments,
        settings,
        add_after="Une phrase qui n'existe pas dans la transcription.",
    )
    assert unchanged is not None
    assert unchanged.end_time == moment.end_time


def test_extend_moment_ecarte_une_sequence_trop_longue(settings) -> None:
    settings.clip_max_s = 10.0
    segments = _custom_segments(
        (0.0, 4.0, "Le début de l'histoire."),
        (20.0, 30.0, "Une conclusion très lointaine qui ne tient pas dans le budget."),
    )
    moment = resolve_candidate(_candidate(segments[0].text), segments, settings)
    assert moment is not None
    assert (
        extend_moment(
            moment,
            segments,
            settings,
            add_after=segments[1].text,
        )
        is None
    )


def test_dedupe_fusionne_les_bornes() -> None:
    criteria = Criteria(controverse=8, emotion=7, reaction=7, originality=6, autonomy=8, informative=6)
    first = ResolvedMoment(
        title="Version courte",
        quote="citation",
        criteria=criteria,
        score=70.0,
        start_time=10.0,
        end_time=40.0,
        first_segment=0,
        last_segment=1,
    )
    second = ResolvedMoment(
        title="Version complète",
        quote="citation",
        criteria=criteria,
        score=60.0,
        start_time=20.0,
        end_time=50.0,
        first_segment=1,
        last_segment=2,
    )
    kept = dedupe([first, second], hard_max_s=60.0)
    assert len(kept) == 1
    assert kept[0].title == "Version courte"
    assert kept[0].start_time == 10.0
    assert kept[0].end_time == 50.0
    assert kept[0].first_segment == 0
    assert kept[0].last_segment == 2


def test_score_pondere() -> None:
    perfect = Criteria(**{key: 10 for key in Criteria.model_fields})
    assert perfect.weighted_score() == 100.0
    empty = Criteria()
    assert empty.weighted_score() == 0.0
