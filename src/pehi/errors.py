"""Erreurs métier — chaque moteur lève sa propre famille."""

from __future__ import annotations


class PehiError(RuntimeError):
    """Erreur de base, message destiné à l'utilisateur."""


class ConfigError(PehiError):
    """Configuration incomplète ou incohérente."""


class MediaError(PehiError):
    """Fichier absent, illisible, format non pris en charge."""


class TranscribeError(PehiError):
    """Échec de la reconnaissance vocale."""


class AiError(PehiError):
    """Appel modèle impossible ou réponse inexploitable."""


class RenderError(PehiError):
    """Échec du montage ffmpeg."""


class PublishError(PehiError):
    """Plateforme de publication injoignable, jeton expiré ou envoi refusé."""
