"""Génération des sous-titres ASS et découpage en mots."""

from __future__ import annotations

import re

from pehi.pipeline.subtitles import (
    ass_time,
    build_ass,
    group_words,
    join_tokens,
    preset_catalog,
    resolve_style,
    words_for_range,
)
from pehi.pipeline.transcribe import clean_stutters


def test_join_tokens_colle_apostrophe_et_ponctuation() -> None:
    assert join_tokens(["C", "'est", "faux", "."]) == "C'est faux."
    assert join_tokens(["les", "gens", "pensent"]) == "les gens pensent"


def test_clean_stutters_uniquement_mots_outils() -> None:
    assert clean_stutters("Il il avait raison") == "Il avait raison"
    assert clean_stutters("Les les gens pensent") == "Les gens pensent"
    assert clean_stutters("C'est c'est faux") == "C'est faux"
    assert clean_stutters("très très bien") == "très très bien"
    assert clean_stutters("un problème de de gestion") == "un problème de gestion"


def test_ass_time() -> None:
    assert ass_time(0) == "0:00:00.00"
    assert ass_time(65.5) == "0:01:05.50"
    assert ass_time(3725.04) == "1:02:05.04"


def test_group_words_respecte_pauses_et_ponctuation() -> None:
    words = [
        {"w": "Bonjour", "start": 0.0, "end": 0.4},
        {"w": "tout", "start": 0.4, "end": 0.6},
        {"w": "le", "start": 0.6, "end": 0.8},
        {"w": "monde.", "start": 0.8, "end": 1.2},
        {"w": "Ensuite", "start": 2.4, "end": 2.9},
        {"w": "on", "start": 2.9, "end": 3.1},
        {"w": "continue.", "start": 3.1, "end": 3.6},
    ]
    lines = group_words(words, max_words=3, max_chars=20)
    assert [len(line["words"]) for line in lines] == [3, 1, 2, 1]


def test_build_ass_contient_style_accroche_et_mot_actif() -> None:
    words = [
        {"w": "le", "start": 0.2, "end": 0.4},
        {"w": "diplôme", "start": 0.4, "end": 0.9},
        {"w": "ne", "start": 0.9, "end": 1.0},
        {"w": "garantit", "start": 1.0, "end": 1.4},
        {"w": "rien", "start": 1.4, "end": 1.8},
    ]
    text, lines = build_ass(
        words,
        duration=6.0,
        output_w=1080,
        output_h=1920,
        preset="impact",
        hook="Le diplôme ne garantit rien",
        watermark="@pehi",
        progress_bar=True,
    )
    assert "[Script Info]" in text
    assert "[V4+ Styles]" in text
    assert "Style: Hook" in text
    assert "Style: Watermark" in text
    assert "LE DIPLÔME" in text
    assert "\\fscx106" in text
    assert "Dialogue:" in text
    assert lines
    assert lines[0]["start"] == 0.2
    assert lines[-1]["end"] == 1.8
    assert len(lines) == 2


def test_words_for_range_decale_et_tronque(segments) -> None:
    start, end = 6.0, 10.0
    words = words_for_range(segments, start, end)
    assert words
    assert all(0 <= word["start"] <= end - start + 0.01 for word in words)
    assert all(word["end"] > 0 for word in words)
    assert any("vingt" in word["w"] or "ans" in word["w"] for word in words)


def test_ass_echappe_les_accolades_et_les_caracteres_speciaux() -> None:
    words = [{"w": "salut{toi}", "start": 0.1, "end": 0.6}]
    text, _ = build_ass(
        words,
        duration=2.0,
        output_w=1080,
        output_h=1920,
        hook="Titre {brut}",
        progress_bar=False,
    )
    assert "{toi}" not in text
    assert "(TOI)" in text
    assert "(BRUT)" in text


def _words(*tokens: str) -> list[dict]:
    return [
        {"w": token, "start": index * 0.4, "end": index * 0.4 + 0.32}
        for index, token in enumerate(tokens)
    ]


def test_catalogue_presets_complet() -> None:
    catalog = preset_catalog()
    ids = [item["id"] for item in catalog]
    assert ids[:3] == ["impact", "clean", "punch"]
    assert {"hormozi", "karaoke", "neon", "bounce", "cinema", "vivid"} <= set(ids)
    assert all(item["label"] and item["description"] for item in catalog)
    assert all(item["colors"]["active"] for item in catalog)


def test_surcharges_invalides_retombent_sur_le_preset() -> None:
    style = resolve_style(
        "clean",
        {"size": "grand", "animation": "explosion", "active": "rouge", "max_words": -4},
    )
    assert style["size"] == 60
    assert style["animation"] == "zoom"
    assert style["active"] == "#9BE7C4"
    assert style["max_words"] == 1
    assert resolve_style("inexistant")["active"] == "#FFC24B"


def test_karaoke_utilise_le_remplissage_natif() -> None:
    text, _ = build_ass(
        _words("le", "diplôme", "ne", "garantit", "rien"),
        duration=4.0,
        output_w=1080,
        output_h=1920,
        preset="karaoke",
        progress_bar=False,
    )
    assert "Style: Karaoke" in text
    assert "\\kf" in text
    assert "Karaoke,,0,0,0" in text


def test_animations_et_halo_du_mot_actif() -> None:
    text, _ = build_ass(
        _words("ça", "change", "tout"),
        duration=2.0,
        output_w=1080,
        output_h=1920,
        preset="hormozi",
        progress_bar=False,
    )
    assert "\\bord14" in text
    assert "\\3c" in text

    bounce, _ = build_ass(
        _words("ça", "change", "tout"),
        duration=2.0,
        output_w=1080,
        output_h=1920,
        preset="bounce",
        progress_bar=False,
    )
    assert "\\t(0,90" in bounce

    zoom, _ = build_ass(
        _words("ça", "change", "tout"),
        duration=2.0,
        output_w=1080,
        output_h=1920,
        preset="neon",
        progress_bar=False,
    )
    assert "\\alpha&H78&" in zoom


def test_position_et_surcharges_bornees() -> None:
    text, _ = build_ass(
        _words(*"un deux trois quatre cinq six sept huit".split()),
        duration=4.0,
        output_w=1080,
        output_h=1920,
        preset="impact",
        style_overrides={
            "position": "middle",
            "size": 9999,
            "animation": "inconnu",
            "max_words": 99,
        },
        progress_bar=False,
    )
    base = next(line for line in text.splitlines() if line.startswith("Style: Base"))
    fields = base.split(",")
    assert fields[2] == "150"
    assert fields[18] == "5"
    assert fields[21] == "0"
    assert "\\t(0,110" in text  # animation inconnue -> pop


def test_palette_alterne_les_couleurs() -> None:
    text, _ = build_ass(
        _words(*"un deux trois quatre cinq six".split()),
        duration=4.0,
        output_w=1080,
        output_h=1920,
        preset="vivid",
        progress_bar=False,
    )
    colors = set(re.findall(r"\\c(&H[0-9A-F]{8})&", text))
    assert len(colors) >= 3
