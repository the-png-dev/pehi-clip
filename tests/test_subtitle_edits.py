"""Corrections manuelles des sous-titres : ancrage, rendu et persistance."""

from __future__ import annotations

from pehi import repo
from pehi.pipeline.subtitles import apply_edits, join_tokens
from pehi.subtitle_editing import clip_subtitles

WORDS = [
    {"w": "Les", "start": 0.0, "end": 0.2},
    {"w": "gens", "start": 0.2, "end": 0.5},
    {"w": "pensent", "start": 0.5, "end": 0.9},
    {"w": "faux", "start": 0.9, "end": 1.2},
    {"w": "Ensuite", "start": 2.0, "end": 2.5},
    {"w": "on", "start": 2.5, "end": 2.7},
]


def test_apply_edits_remplace_les_mots_de_l_intervalle() -> None:
    edited = apply_edits(
        WORDS,
        [{"start_time": 0.0, "end_time": 1.2, "text": "Tout le monde le sait"}],
        clip_start=0.0,
        duration=10.0,
    )
    assert join_tokens([word["w"] for word in edited]) == (
        "Tout le monde le sait Ensuite on"
    )
    assert [word["w"] for word in edited][-2:] == ["Ensuite", "on"]
    corrected = edited[:4]
    assert corrected[0]["start"] == 0.0
    assert corrected[-1]["end"] <= 1.2
    assert all(word["start"] < word["end"] for word in corrected)


def test_apply_edits_tient_compte_du_decalage_du_clip() -> None:
    edited = apply_edits(
        WORDS,
        [{"start_time": 100.0, "end_time": 101.2, "text": "autre chose"}],
        clip_start=100.0,
        duration=10.0,
    )
    assert [word["w"] for word in edited][:2] == ["autre", "chose"]
    assert edited[0]["start"] == 0.0
    assert edited[1]["end"] <= 1.2


def test_apply_edits_vide_supprime_la_ligne() -> None:
    edited = apply_edits(
        WORDS,
        [{"start_time": 0.0, "end_time": 1.2, "text": ""}],
        clip_start=0.0,
        duration=10.0,
    )
    assert [word["w"] for word in edited] == ["Ensuite", "on"]


def test_apply_edits_jamais_au_dela_de_la_duree() -> None:
    edited = apply_edits(
        [{"w": "fin", "start": 9.0, "end": 9.5}],
        [{"start_time": 8.0, "end_time": 12.0, "text": "une fin corrigée"}],
        clip_start=0.0,
        duration=10.0,
    )
    assert edited[-1]["end"] <= 10.0
    assert edited[-1]["start"] < edited[-1]["end"]


def test_apply_edits_sans_correction_ne_change_rien() -> None:
    assert apply_edits(WORDS, None, clip_start=0.0, duration=10.0) == WORDS
    assert apply_edits(WORDS, [], clip_start=0.0, duration=10.0) == WORDS


def test_clip_subtitles_reflete_une_correction(segments) -> None:
    base = clip_subtitles(segments, start=0.0, end=10.0, preset="impact")
    first = base["lines"][0]
    corrected = "Tous les gens"

    state = clip_subtitles(
        segments,
        start=0.0,
        end=10.0,
        preset="impact",
        edits=[
            {
                "start_time": 0.0,
                "end_time": float(first["end"]),
                "text": corrected,
            }
        ],
    )

    assert state["edited"] is True
    assert state["lines"][0]["text"] == corrected
    assert state["lines"][0]["source_text"] == first["text"]
    assert state["lines"][0]["edited"] is True
    assert state["edits"][0]["text"] == corrected


def test_clip_subtitles_sans_correction_identique(segments) -> None:
    base = clip_subtitles(segments, start=0.0, end=10.0, preset="impact")
    same = clip_subtitles(
        segments,
        start=0.0,
        end=10.0,
        preset="impact",
        edits=[],
    )
    assert same["lines"] == base["lines"]
    assert same["edited"] is False


def test_corrections_persistees_et_remplacees(conn) -> None:
    project = repo.create_project(conn, title="Test", source_kind="file")
    clip = repo.create_clip(
        conn,
        project_id=project["id"],
        moment_id="",
        title="Clip",
        start_time=10.0,
        end_time=40.0,
    )
    repo.replace_subtitle_edits(
        conn,
        clip["id"],
        [
            {"start_time": 12.0, "end_time": 14.0, "text": "première correction"},
            {"start_time": 20.0, "end_time": 21.5, "text": "seconde"},
        ],
    )
    stored = repo.list_subtitle_edits(conn, clip["id"])
    assert [item["text"] for item in stored] == ["première correction", "seconde"]

    repo.replace_subtitle_edits(
        conn,
        clip["id"],
        [{"start_time": 30.0, "end_time": 31.0, "text": "remplacée"}],
    )
    assert [item["text"] for item in repo.list_subtitle_edits(conn, clip["id"])] == [
        "remplacée"
    ]

    repo.delete_subtitle_edits(conn, clip["id"])
    assert repo.list_subtitle_edits(conn, clip["id"]) == []
