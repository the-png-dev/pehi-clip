"""Prompts d'analyse.

Deux passes : locale (un bloc de transcription à la fois) puis globale
(comparer, dédupliquer, garder les meilleurs). Les consignes insistent sur la
citation verbatim : c'est elle qui permet de retrouver les timecodes exacts et
d'empêcher le modèle d'inventer un passage. Elles insistent aussi sur la
complétude : une citation doit raconter la séquence entière, pas seulement la
phrase la plus forte.
"""

from __future__ import annotations

import json

CATEGORY_LIST = "controverse | emotion | pedagogie | anecdote | humour | reaction | autre"

SYSTEM = (
    "Tu es monteur éditorial pour Pehi-Clip, un outil qui transforme des lives et "
    "podcasts en clips courts. Tu reçois la transcription horodatée d'un extrait. "
    "Tu repères les passages qui feraient un bon clip social : controverses, "
    "émotions fortes, révélations, anecdotes, explications utiles, humour.\n\n"
    "Règles absolues :\n"
    "1. `quote` doit être un extrait COPIÉ MOT POUR MOT de la transcription fournie, "
    "sans rien ajouter ni reformuler. Un extrait absent du texte sera rejeté.\n"
    "2. Ne fabrique jamais de controverse : si une phrase est polémique seulement "
    "hors contexte, garde le contexte ou ne la retiens pas.\n"
    "3. Un bon moment se comprend seul. Si ce n'est pas le cas, mets `standalone` à "
    "false et recopie dans `context_before` / `context_after` les phrases exactes "
    "nécessaires à la compréhension. Ces phrases seront incluses dans le clip : "
    "elles doivent être adjacentes au passage (mise en situation avant, conclusion "
    "après), pas un résumé.\n"
    "4. Ne propose que des passages réellement présents dans CET extrait.\n"
    "5. Réponds uniquement par un objet JSON valide, sans commentaire ni balise.\n"
    "6. La citation couvre la SÉQUENCE COMPLÈTE : elle commence au premier mot de la "
    "mise en situation et se termine au dernier mot de la conclusion ou de la chute. "
    "Ne cite pas seulement la phrase la plus forte et ne t'arrête pas au milieu d'une "
    "idée. Pour une anecdote ou un récit, la chute fait partie de la citation.\n"
    "7. Vérifie la ligne suivante de la transcription : si l'histoire ou l'argument "
    "continue, la citation est incomplète. Ne commence pas sur un mot de liaison isolé "
    "(« et », « mais », « donc », « alors ») qui appartient à la phrase précédente.\n"
    "8. Écris `title`, `description` et `justification` dans la langue de la "
    "transcription, jamais dans une autre langue.\n"
)

SCHEMA_HINT = (
    '{"moments": [{"title": "titre accrocheur, dans la langue de la transcription, '
    '60 caractères max", '
    '"description": "une phrase de synthèse, dans la même langue", '
    f'"category": "{CATEGORY_LIST}", '
    '"quote": "séquence complète, mot pour mot", '
    '"criteria": {"controverse": 0, "emotion": 0, "reaction": 0, '
    '"originality": 0, "autonomy": 0, "informative": 0}, '
    '"justification": "pourquoi ce passage peut marcher, en 1-2 phrases, dans la '
    'même langue", '
    '"standalone": true, "context_before": "", "context_after": ""}]}'
)

CRITERIA_GUIDE = (
    "Note chaque critère de 0 à 10 (0 = absent, 5 = correct, 8 = très fort, 10 = exceptionnel) :\n"
    "- controverse : opinion clivante, affirmation radicale, désaccord réel.\n"
    "- emotion : intensité émotionnelle perceptible (colère, joie, gêne, surprise).\n"
    "- reaction : capacité à déclencher des commentaires ou des partages.\n"
    "- originality : surprise, angle inhabituel, information inattendue.\n"
    "- autonomy : le passage se comprend sans le reste de la vidéo.\n"
    "- informative : valeur concrète apportée au spectateur.\n"
    "Ne mets pas 9-10 partout : la note doit distinguer les passages entre eux."
)

COMPLETENESS_GUIDE = (
    "RÈGLES DE COMPLÉTUDE — à respecter avant de répondre :\n"
    "- `quote` doit former une séquence autonome et complète. Le premier mot ouvre "
    "la séquence, le dernier mot la clôt.\n"
    "- Anecdote ou récit : commence à la phrase qui installe l'histoire (« Il y a "
    "vingt ans… », « Un jour… », « Quand j'étais… ») et va jusqu'à la chute incluse.\n"
    "- Opinion ou controverse : prends l'affirmation, sa justification et sa "
    "conclusion. Pédagogie : prends la question, les étapes et le résultat.\n"
    "- Ne t'arrête jamais sur une phrase qui appelle une suite (virgule, « mais », "
    "« donc », « et », « parce que »). Si la phrase suivante termine l'idée, inclue-la.\n"
    "- Si tu hésites entre deux bornes, prends la version la plus complète : mieux "
    "vaut une séquence un peu plus longue qu'une histoire coupée.\n"
    "- Budget : le clip final fait au maximum {max_s:.0f} s. Si la séquence complète "
    "ne tient pas dans ce budget, choisis un autre passage complet plutôt que de "
    "couper le début ou la fin.\n"
)


def build_window_prompt(
    *,
    project_title: str,
    window_index: int,
    window_count: int,
    start_clock: str,
    end_clock: str,
    transcript: str,
    max_moments: int,
    clip_max_s: float = 90.0,
) -> str:
    return (
        f"Vidéo : « {project_title} ».\n"
        f"Extrait {window_index + 1}/{window_count}, de {start_clock} à {end_clock}.\n"
        f"Repère entre 1 et {max_moments} passages forts dans cet extrait, classés du "
        "plus fort au plus faible. Mieux vaut 2 séquences complètes que 6 extraits "
        "coupés.\n\n"
        f"{CRITERIA_GUIDE}\n\n"
        f"{COMPLETENESS_GUIDE.format(max_s=clip_max_s)}\n"
        f"Format de réponse attendu :\n{SCHEMA_HINT}\n\n"
        "TRANSCRIPTION (chaque ligne commence par ses timecodes) :\n"
        "-----\n"
        f"{transcript}\n"
        "-----\n"
        "Réponds maintenant avec le JSON."
    )


def build_global_prompt(*, candidates: list[dict], max_moments: int) -> str:
    payload = json.dumps(candidates, ensure_ascii=False, indent=1)
    return (
        "Voici des passages candidats extraits de plusieurs blocs d'une même vidéo.\n"
        "Ta tâche : supprimer les doublons (deux candidats qui racontent la même chose), "
        "garder les plus forts et harmoniser les titres pour qu'ils ne se ressemblent pas. "
        f"Conserve au maximum {max_moments} passages.\n\n"
        "Chaque candidat donne le début (`quote_start`) et la fin (`quote_end`) de sa "
        "citation. Si deux candidats racontent la même chose, conserve la version la "
        "plus complète (celle qui commence le plus tôt et finit le plus tard), pas "
        "seulement celle qui a le meilleur score. Ne retiens jamais une version dont "
        "la fin est coupée.\n"
        "Quand plusieurs blocs sont représentés, ne supprime pas tous les passages "
        "d'un bloc qui contient un passage fort.\n\n"
        "Ne renvoie que les identifiants retenus, avec un titre éventuellement amélioré "
        "(60 caractères max) et une justification courte. Tu peux réécrire les titres, "
        "mais pas les citations.\n\n"
        'Format : {"moments": [{"id": 0, "title": "...", "justification": "..."}]}\n\n'
        f"CANDIDATS :\n{payload}"
    )


def build_completeness_prompt(*, items: list[dict], clip_max_s: float) -> str:
    payload = json.dumps(items, ensure_ascii=False, indent=1)
    return (
        "Voici des passages déjà découpés dans une transcription. Pour chacun, vérifie "
        "que le texte commence au début de la séquence et se termine à la fin de la "
        "séquence.\n\n"
        "Règles :\n"
        "- Si le début est coupé, recopie dans `add_before` les phrases EXACTES "
        "manquantes, copiées mot pour mot dans le champ `before`. Sinon laisse "
        "`add_before` vide.\n"
        "- Si la fin est coupée (idée en suspens, chute manquante), recopie dans "
        "`add_after` les phrases EXACTES manquantes, copiées mot pour mot dans le "
        "champ `after`. Sinon laisse `add_after` vide.\n"
        "- Ne recopie jamais une phrase déjà présente dans `passage`. N'invente rien, "
        "ne reformule rien, ne résume rien.\n"
        "- N'ajoute que ce qui est nécessaire pour finir l'idée, sans dépasser le "
        "budget total.\n"
        f"- Le clip complet fait au maximum {clip_max_s:.0f} s ; si l'ajout nécessaire "
        "le dépasse, laisse le champ vide.\n\n"
        'Format : {"checks": [{"id": 0, "add_before": "", "add_after": ""}]}\n\n'
        f"PASSAGES :\n{payload}"
    )


def build_transcript_lines(segments, *, with_speaker: bool = False) -> str:
    from ..util import fmt_timecode_ms

    lines: list[str] = []
    for segment in segments:
        speaker = f" [{segment.speaker_id}]" if with_speaker and segment.speaker_id else ""
        lines.append(
            f"[{fmt_timecode_ms(segment.start)} → {fmt_timecode_ms(segment.end)}]{speaker} "
            f"{segment.text}"
        )
    return "\n".join(lines)
