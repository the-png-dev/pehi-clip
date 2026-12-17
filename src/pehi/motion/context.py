"""Contexte d'un projet Pehi-Clip réutilisé comme matière pour un film motion."""

from __future__ import annotations

from .. import repo


def context_for_project(conn, project_id: str, max_chars: int = 4000) -> str:
    """Titre, meilleurs moments et extrait de transcription d'un projet source."""
    project = repo.get_project(conn, project_id)
    if project is None:
        return ""
    parts = [f"Project: {project.get('title', '')}"]
    moments = repo.list_moments(conn, project_id)
    selected = [m for m in moments if m.get("selected", 1)]
    ranked = sorted(
        selected or moments,
        key=lambda item: float(item.get("score") or 0),
        reverse=True,
    )[:5]
    if ranked:
        lines = []
        for moment in ranked:
            quote = moment.get("quote") or moment.get("description") or ""
            lines.append(f"- {moment.get('title', '')}: {quote}")
        parts.append("Key moments:\n" + "\n".join(lines))
    rows = repo.get_segments(conn, project_id)
    transcript = " ".join(str(row.get("text") or "").strip() for row in rows).strip()
    if transcript:
        parts.append("Transcript excerpt:\n" + transcript[:max_chars])
    text = "\n\n".join(parts)
    return text[: max_chars + 800]
