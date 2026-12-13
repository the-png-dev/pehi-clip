"""Fixtures partagées : settings isolés, base temporaire, transcription factice."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from pehi.config import Settings
from pehi.db import connect, init_db
from pehi.models import Segment, Word

TRANSCRIPT = [
    "Les gens pensent qu'il faut obligatoirement un diplôme pour réussir dans ce domaine.",
    "Pourtant, certains négociants font des millions sans jamais avoir fréquenté une école spécialisée.",
    "Tout ce qu'ils savent faire, c'est identifier les bonnes opportunités et mettre les bonnes personnes en relation.",
    "Moi je trouve ça ridicule de juger quelqu'un sur un bout de papier.",
    "Il y a vingt ans, j'ai monté ma première affaire avec trois cents euros en poche.",
    "Un jour, un client m'a dit que j'étais fou de quitter mon poste stable.",
    "Il avait raison sur un point : j'avais peur.",
    "Mais la peur, ce n'est pas une raison pour rester immobile toute sa vie.",
    "Voici concrètement comment je fais : je liste les risques, je chiffre le pire scénario, puis je décide.",
    "C'est une méthode simple et ça marche mieux que tous les diplômes du monde.",
    "Est-ce que tu as déjà vu quelqu'un réussir sans réseau ?",
    "Personne n'en parle, parce que ça arrange ceux qui vendent des formations.",
    "Donc si tu attends la permission de quelqu'un, tu vas attendre longtemps.",
    "Le vrai secret, c'est de commencer petit et d'apprendre vite.",
]


def _words(text: str, start: float, end: float) -> list[Word]:
    tokens = text.split()
    span = (end - start) / max(1, len(tokens))
    return [
        Word(w=token, start=round(start + index * span, 3), end=round(start + (index + 1) * span, 3))
        for index, token in enumerate(tokens)
    ]


@pytest.fixture
def segments() -> list[Segment]:
    built: list[Segment] = []
    for index, text in enumerate(TRANSCRIPT):
        start = index * 5.0
        end = start + 4.4
        built.append(
            Segment(
                idx=index,
                start=start,
                end=end,
                text=text,
                words=_words(text, start, end),
            )
        )
    return built


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path / "data",
        db_path=tmp_path / "data" / "pehi.sqlite",
        ai_provider="mock",
        ai_model="",
        whisper_model="tiny",
        language="fr",
        window_chars=900,
        window_overlap_s=5.0,
        max_moments=4,
        clip_min_s=8.0,
        clip_max_s=40.0,
        clip_margin_before_s=0.3,
        clip_margin_after_s=0.5,
        render_preset="ultrafast",
        render_crf=32,
        ai_concurrency=1,
    )


@pytest.fixture
def conn(settings: Settings):
    settings.ensure_dirs()
    init_db(settings.db_path)
    connection = connect(settings.db_path, check_same_thread=False)
    yield connection
    connection.close()


@pytest.fixture(scope="session")
def sample_video(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Petite vidéo de test (mire + tonalité), sans dépendre d'un média externe."""
    folder = tmp_path_factory.mktemp("media")
    path = folder / "sample.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=12",
            "-f", "lavfi", "-i", "sine=frequency=320:duration=12",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "96k", "-shortest", str(path),
        ],
        check=True,
    )
    return path


@pytest.fixture(scope="session")
def speech_video(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Vidéo avec une vraie voix française si `say` est disponible, sinon mire."""
    folder = tmp_path_factory.mktemp("speech")
    audio = folder / "voice.aiff"
    try:
        subprocess.run(
            [
                "say", "-v", "Thomas", "-r", "170",
                "Les gens pensent qu'il faut un diplôme pour réussir. Pourtant certains "
                "négociants font des millions sans école. Moi je trouve ça ridicule.",
                "-o", str(audio),
            ],
            check=True,
            capture_output=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return folder  # signal : pas de voix disponible
    path = folder / "speech.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "lavfi", "-i", "testsrc2=size=854x480:rate=30",
            "-i", str(audio),
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "96k", "-shortest", str(path),
        ],
        check=True,
    )
    return path
