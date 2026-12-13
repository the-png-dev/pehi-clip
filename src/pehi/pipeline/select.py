"""Ancrage des propositions du modèle sur la transcription.

Le modèle ne donne qu'une citation. On la retrouve dans le texte réel, on
récupère les mots couverts, puis on ajuste les bornes : jamais au milieu d'une
phrase, avec un peu d'air avant et après, et une durée exploitable. Les bornes
sont calculées au mot près grâce aux horodatages de Whisper : un segment peut
en effet commencer ou finir au milieu d'une phrase.
"""

from __future__ import annotations

import difflib
import logging
import math
import re
from dataclasses import dataclass

from ..config import Settings
from ..models import MomentCandidate, ResolvedMoment, Segment
from ..util import clamp, normalize_text

log = logging.getLogger("pehi.select")

# Une phrase qui commence par un de ces marqueurs conclut généralement celle
# qui précède. Si elle est collée à la citation, on l'inclut : c'est souvent la
# chute de l'anecdote (« … les formations. Donc si tu attends… »).
CLOSING_STARTS = (
    "donc",
    "voilà",
    "bref",
    "au final",
    "en conclusion",
    "pour conclure",
    "c'est pour ça",
    "pour toutes ces raisons",
    "résultat",
    "finalement",
)

TERMINAL = (".", "!", "?", "…")

# Un silence de plus d'une seconde est une frontière naturelle quand Whisper
# n'a pas ponctué la fin d'une phrase.
PAUSE_S = 1.2
# Bornes de sécurité pour les transcriptions sans ponctuation : on ne remonte
# pas indéfiniment dans le texte.
MAX_LOOKBACK_S = 20.0
MAX_LOOKAHEAD_S = 20.0
CONTEXT_GAP_S = 5.0
# La passe de complétude peut proposer une phrase un peu plus loin (le modèle
# n'a recopié que la chute) : on remplit alors tout l'intervalle.
COMPLETENESS_GAP_S = 20.0


@dataclass(frozen=True)
class Token:
    """Un mot horodaté, rattaché à son segment d'origine."""

    segment: int
    word: int
    start: float
    end: float
    raw: str


def _tokens(segments: list[Segment]) -> list[Token]:
    tokens: list[Token] = []
    for segment_index, segment in enumerate(segments):
        words = [word for word in segment.words if (word.w or "").strip()]
        if words:
            for word_index, word in enumerate(words):
                start = float(word.start)
                end = max(float(word.end), start + 0.01)
                tokens.append(
                    Token(segment_index, word_index, start, end, word.w.strip())
                )
            continue
        # Repli : segments sans mots horodatés (import ancien ou fixture).
        fallback = [item for item in re.split(r"\s+", segment.text.strip()) if item]
        span = max(0.01, (segment.end - segment.start) / max(1, len(fallback)))
        for word_index, raw in enumerate(fallback):
            start = segment.start + word_index * span
            tokens.append(
                Token(segment_index, word_index, start, start + span * 0.92, raw)
            )
    return tokens


def _needs_space(previous: str, raw: str) -> bool:
    """Espacement du texte lisible : la ponctuation reste collée au mot."""
    if not previous:
        return False
    if raw[:1] in "'’.,;:!?%)]}»-":
        return False
    if previous[-1:] in "'’(-[{«":
        return False
    return True


def _norm_needs_space(previous: str, raw: str) -> bool:
    """Espacement du texte normalisé.

    `normalize_text` transforme la virgule de « 6,69 » en espace et garde le
    trait d'union de « peut-être ». On reproduit donc un espace devant la
    ponctuation qui devient un séparateur, mais pas devant une apostrophe ou
    un trait d'union, pour que la citation du modèle se retrouve exactement.
    """
    if not previous:
        return False
    if raw[:1] in "'’-":
        return False
    if previous[-1:] in "'’-":
        return False
    return True


def _joined_tokens(tokens: list[Token]) -> tuple[str, list[int]]:
    """Texte normalisé + table caractère → indice de token."""
    chunks: list[str] = []
    mapping: list[int] = []
    previous = ""
    for index, token in enumerate(tokens):
        normalized = normalize_text(token.raw)
        if not normalized:
            previous = token.raw
            continue
        if chunks and chunks[-1] != " " and _norm_needs_space(previous, token.raw):
            chunks.append(" ")
            mapping.append(-1)
        chunks.append(normalized)
        mapping.extend([index] * len(normalized))
        previous = token.raw
    return "".join(chunks), mapping


def _join_raw(tokens: list[Token]) -> str:
    chunks: list[str] = []
    previous = ""
    for token in tokens:
        if chunks and _needs_space(previous, token.raw):
            chunks.append(" ")
        chunks.append(token.raw)
        previous = token.raw
    return "".join(chunks).strip()


def _quote_spans(tokens: list[Token], quote: str) -> list[tuple[int, int]]:
    """Toutes les occurrences exactes de la citation, en indices de tokens."""
    normalized = normalize_text(quote)
    if len(normalized) < 6:
        return []
    text, mapping = _joined_tokens(tokens)
    if not text:
        return []

    spans: list[tuple[int, int]] = []
    start = 0
    while True:
        found = text.find(normalized, start)
        if found == -1:
            break
        indices = [
            mapping[position]
            for position in range(found, min(len(mapping), found + len(normalized)))
            if mapping[position] >= 0
        ]
        if indices:
            spans.append((min(indices), max(indices)))
        start = found + 1
    return spans


def _fuzzy_span(tokens: list[Token], quote: str) -> tuple[int, int] | None:
    """Repli tolérant pour une citation légèrement reformulée par le modèle."""
    normalized = normalize_text(quote)
    if len(normalized) < 6:
        return None
    text, mapping = _joined_tokens(tokens)
    if not text:
        return None
    matcher = difflib.SequenceMatcher(None, text, normalized, autojunk=False)
    match = matcher.find_longest_match(0, len(text), 0, len(normalized))
    if match.size < max(20, int(len(normalized) * 0.7)):
        return None
    indices = [
        mapping[position]
        for position in range(match.a, min(len(mapping), match.a + match.size))
        if mapping[position] >= 0
    ]
    if not indices:
        return None
    return min(indices), max(indices)


def _span_time(tokens: list[Token], span: tuple[int, int]) -> float:
    first, last = span
    return (tokens[first].start + tokens[last].end) / 2


def _locate_near(
    tokens: list[Token], text: str, around: float
) -> tuple[int, int] | None:
    """Occurrence la plus proche d'un instant (évite les phrases répétées)."""
    spans = _quote_spans(tokens, text)
    if spans:
        return min(spans, key=lambda span: abs(_span_time(tokens, span) - around))
    return _fuzzy_span(tokens, text)


def locate_quote(segments: list[Segment], quote: str) -> tuple[int, int] | None:
    """Retrouve la citation et renvoie les positions de segments couvertes."""
    tokens = _tokens(segments)
    span = _locate_near(tokens, quote, around=0.0)
    if span is None:
        return None
    return tokens[span[0]].segment, tokens[span[1]].segment


def _ends_sentence(raw: str) -> bool:
    cleaned = raw.rstrip("\"'»)]}”’")
    if not cleaned:
        return False
    return cleaned.endswith(TERMINAL)


def _walk_start(tokens: list[Token], index: int) -> int:
    """Remonte au premier mot de la phrase ou de l'utterance."""
    limit = tokens[index].start - MAX_LOOKBACK_S
    while index > 0:
        previous = tokens[index - 1]
        if _ends_sentence(previous.raw):
            break
        if tokens[index].start - previous.end > PAUSE_S:
            break
        if previous.start < limit:
            break
        index -= 1
    return index


def _walk_end(tokens: list[Token], index: int, ceiling: float) -> int | None:
    """Descend au mot qui termine la phrase, sans dépasser le plafond."""
    limit = tokens[index].end + MAX_LOOKAHEAD_S
    while index + 1 < len(tokens):
        if _ends_sentence(tokens[index].raw):
            break
        following = tokens[index + 1]
        if following.start - tokens[index].end > PAUSE_S:
            break
        if following.end > ceiling or following.end > limit:
            return None
        index += 1
    return index


def _closing_end(tokens: list[Token], index: int, ceiling: float) -> int:
    """Inclut une phrase de conclusion collée à la citation (« Donc… »)."""
    if not _ends_sentence(tokens[index].raw):
        return index
    following = index + 1
    if following >= len(tokens):
        return index
    if tokens[following].start - tokens[index].end > PAUSE_S:
        return index
    head = _join_raw(tokens[following : following + 4])
    low = normalize_text(head)
    if not any(low == marker or low.startswith(marker + " ") for marker in CLOSING_STARTS):
        return index
    end = _walk_end(tokens, following, ceiling)
    return index if end is None else end


def _context_start(
    tokens: list[Token],
    text: str,
    quote_first: int,
    *,
    max_gap: float = CONTEXT_GAP_S,
) -> int | None:
    if not text.strip():
        return None
    span = _locate_near(tokens, text, around=tokens[quote_first].start)
    if span is None:
        return None
    first, last = span
    if last >= quote_first:
        return None
    if tokens[quote_first].start - tokens[last].end > max_gap:
        return None
    return _walk_start(tokens, first)


def _context_end(
    tokens: list[Token],
    text: str,
    quote_last: int,
    ceiling: float,
    *,
    max_gap: float = CONTEXT_GAP_S,
) -> int | None:
    if not text.strip():
        return None
    span = _locate_near(tokens, text, around=tokens[quote_last].end)
    if span is None:
        return None
    first, last = span
    if first <= quote_last:
        return None
    if tokens[first].start - tokens[quote_last].end > max_gap:
        return None
    return _walk_end(tokens, last, ceiling)


def resolve_candidate(
    candidate: MomentCandidate,
    segments: list[Segment],
    settings: Settings,
    *,
    context_gap_s: float = CONTEXT_GAP_S,
) -> ResolvedMoment | None:
    if not segments:
        return None
    tokens = _tokens(segments)
    if not tokens:
        return None
    span = _locate_near(
        tokens,
        candidate.quote,
        around=candidate.start_hint if candidate.start_hint is not None else 0.0,
    )
    if span is None:
        return None
    quote_first, quote_last = span

    max_s = max(8.0, settings.clip_max_s)
    hard_max = max(max_s, settings.clip_hard_max_s)
    min_s = max(4.0, settings.clip_min_s)

    first = _walk_start(tokens, quote_first)
    ceiling = tokens[first].start + hard_max
    last = _walk_end(tokens, quote_last, ceiling)
    if last is None:
        log.info(
            "passage ignoré : la phrase complète dépasse le plafond de %.1f s",
            hard_max,
        )
        return None

    # La conclusion collée fait partie de l'anecdote.
    last = _closing_end(tokens, last, ceiling)
    ceiling = min(ceiling, tokens[first].start + hard_max)

    # Le modèle a explicitement signalé le contexte nécessaire : on l'inclut
    # s'il est adjacent et si la séquence complète reste dans le budget.
    before = _context_start(
        tokens, candidate.context_before, first, max_gap=context_gap_s
    )
    if before is not None and before < first:
        if tokens[last].end - tokens[before].start <= hard_max:
            first = before
        else:
            log.info("contexte avant ignoré : séquence complète trop longue")
    after = _context_end(
        tokens, candidate.context_after, last, ceiling, max_gap=context_gap_s
    )
    if after is not None and after > last:
        if tokens[after].end - tokens[first].start <= hard_max:
            last = after
        else:
            log.info("contexte après ignoré : séquence complète trop longue")

    # Durée minimale : on ajoute des phrases entières, jamais un segment coupé.
    for _ in range(8):
        if tokens[last].end - tokens[first].start >= min_s:
            break
        extended = False
        if last + 1 < len(tokens):
            following = last + 1
            if tokens[following].start - tokens[last].end <= 3.0:
                new_last = _walk_end(tokens, following, ceiling)
                if new_last is not None and new_last > last:
                    last = new_last
                    extended = True
        if not extended and first > 0:
            previous = first - 1
            if tokens[first].start - tokens[previous].end <= 3.0:
                new_first = _walk_start(tokens, previous)
                if new_first < first:
                    first = new_first
                    ceiling = min(ceiling, tokens[first].start + hard_max)
                    extended = True
        if not extended:
            break

    # Marges contextuelles, sans empiéter sur les mots voisins.
    start = tokens[first].start - settings.clip_margin_before_s
    if first > 0:
        # La marge ne doit jamais rogner le premier mot, même quand Whisper
        # colle le début du segment à la fin du précédent.
        start = min(
            tokens[first].start,
            max(start, tokens[first - 1].end + 0.05),
        )
    start = max(0.0, start)

    end = tokens[last].end + settings.clip_margin_after_s
    if last + 1 < len(tokens):
        end = min(end, tokens[last + 1].start - 0.05)
    end = max(end, tokens[last].end)

    # Si la séquence elle-même tient dans la durée cible, on sacrifie les
    # marges plutôt que la fin de la phrase.
    content_span = tokens[last].end - tokens[first].start
    if end - start > max_s and content_span <= max_s:
        start, end = tokens[first].start, tokens[last].end
    elif end - start > hard_max and content_span <= hard_max:
        start, end = tokens[first].start, tokens[last].end

    if end - start > hard_max:
        log.info(
            "passage ignoré : séquence complète de %.1f s (plafond %.1f s), "
            "plutôt que de couper la fin",
            end - start,
            hard_max,
        )
        return None
    if end - start < 3.0:
        return None

    score = candidate.criteria.weighted_score()
    if score < 15:
        return None

    text = _join_raw(tokens[first : last + 1])
    return ResolvedMoment(
        title=candidate.title.strip()[:90],
        description=candidate.description.strip(),
        category=candidate.category,
        quote=candidate.quote.strip(),
        text=text,
        criteria=candidate.criteria,
        score=score,
        justification=candidate.justification.strip(),
        standalone=candidate.standalone,
        context_before=candidate.context_before.strip(),
        context_after=candidate.context_after.strip(),
        start_time=round(start, 3),
        end_time=round(end, 3),
        first_segment=tokens[first].segment,
        last_segment=tokens[last].segment,
    )


def extend_moment(
    moment: ResolvedMoment,
    segments: list[Segment],
    settings: Settings,
    *,
    add_before: str = "",
    add_after: str = "",
) -> ResolvedMoment | None:
    """Étend un moment déjà ancré avec des phrases verbatim adjacentes.

    Le texte complet du clip sert de citation et les ajouts sont traités comme
    du contexte : s'ils ne sont pas retrouvés mot pour mot, ils sont ignorés.
    """
    source = (moment.text or moment.quote).strip()
    if not source:
        return None
    tokens = _tokens(segments)
    base = _locate_near(tokens, source, around=moment.start_time)
    hard_max = max(8.0, settings.clip_hard_max_s)
    if base is not None:
        first, last = base
        new_first, new_last = first, last
        if add_before.strip():
            before_span = _locate_near(tokens, add_before, around=tokens[first].start)
            if (
                before_span is not None
                and before_span[1] < first
                and tokens[first].start - tokens[before_span[1]].end
                <= COMPLETENESS_GAP_S
            ):
                new_first = _walk_start(tokens, before_span[0])
        if add_after.strip():
            after_span = _locate_near(tokens, add_after, around=tokens[last].end)
            if (
                after_span is not None
                and after_span[0] > last
                and tokens[after_span[0]].start - tokens[last].end
                <= COMPLETENESS_GAP_S
            ):
                new_last = _walk_end(
                    tokens, after_span[1], tokens[new_first].start + hard_max
                )
                if new_last is None:
                    log.warning(
                        "ajout après refusé : la séquence complète dépasse le plafond"
                    )
                    return None
        if tokens[new_last].end - tokens[new_first].start > hard_max:
            log.warning(
                "ajout refusé : la séquence complète dépasse le plafond"
            )
            return None
    candidate = MomentCandidate(
        title=moment.title or "Passage",
        description=moment.description,
        category=moment.category,
        quote=source,
        criteria=moment.criteria,
        justification=moment.justification,
        standalone=moment.standalone,
        context_before=add_before.strip(),
        context_after=add_after.strip(),
        start_hint=moment.start_time,
        end_hint=moment.end_time,
    )
    resolved = resolve_candidate(
        candidate, segments, settings, context_gap_s=COMPLETENESS_GAP_S
    )
    if resolved is None:
        return None
    resolved.title = moment.title
    resolved.description = moment.description
    resolved.quote = moment.quote
    resolved.justification = moment.justification
    resolved.context_before = moment.context_before
    resolved.context_after = moment.context_after
    resolved.window_index = moment.window_index
    return resolved


def _overlap_ratio(a: ResolvedMoment, b: ResolvedMoment) -> float:
    start = max(a.start_time, b.start_time)
    end = min(a.end_time, b.end_time)
    if end <= start:
        return 0.0
    shortest = min(a.end_time - a.start_time, b.end_time - b.start_time) or 1.0
    return (end - start) / shortest


def _similarity(left: str, right: str) -> float:
    return difflib.SequenceMatcher(
        None, normalize_text(left), normalize_text(right), autojunk=False
    ).ratio()


def dedupe(
    moments: list[ResolvedMoment],
    *,
    overlap: float = 0.55,
    hard_max_s: float | None = None,
) -> list[ResolvedMoment]:
    """Fusionne les propositions qui racontent le même passage.

    Quand deux candidats se chevauchent, on garde le mieux noté mais on étend
    ses bornes à l'union des deux : une version plus complète ne doit pas être
    éliminée par une version courte mieux notée.
    """
    ordered = sorted(moments, key=lambda item: item.score, reverse=True)
    kept: list[ResolvedMoment] = []
    for moment in ordered:
        duplicate = False
        for other in kept:
            if _overlap_ratio(moment, other) >= overlap:
                duplicate = True
            elif _similarity(moment.quote, other.quote) >= 0.82:
                duplicate = True
            elif math.isclose(moment.start_time, other.start_time, abs_tol=2.0) and math.isclose(
                moment.end_time, other.end_time, abs_tol=2.0
            ):
                duplicate = True
            if duplicate:
                # Complète le contexte manquant du passage conservé.
                if not other.context_before and moment.context_before:
                    other.context_before = moment.context_before
                if not other.context_after and moment.context_after:
                    other.context_after = moment.context_after
                union_start = min(other.start_time, moment.start_time)
                union_end = max(other.end_time, moment.end_time)
                if hard_max_s is None or union_end - union_start <= hard_max_s:
                    other.start_time = union_start
                    other.end_time = union_end
                    other.first_segment = min(other.first_segment, moment.first_segment)
                    other.last_segment = max(other.last_segment, moment.last_segment)
                    if len(moment.text) > len(other.text):
                        other.text = moment.text
                break
        if not duplicate:
            kept.append(moment)
    return kept


def format_quote(text: str, *, max_chars: int = 220) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip()
    if len(cleaned) <= max_chars:
        return cleaned
    cut = cleaned[:max_chars].rsplit(" ", 1)[0]
    return f"{cut}…"


def clamp_duration(start: float, end: float, settings: Settings, duration: float) -> tuple[float, float]:
    start = clamp(start, 0.0, max(0.0, duration - 0.5))
    end = clamp(end, start + 0.5, duration)
    if end - start > settings.clip_max_s:
        end = start + settings.clip_max_s
    return round(start, 3), round(end, 3)
