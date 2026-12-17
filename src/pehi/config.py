"""Configuration de Pehi-Clip.

Les valeurs de base viennent de `.env` (ou de l'environnement), mais la
configuration IA peut être remplacée à chaud depuis l'interface et stockée en
base (`app_settings`). `ai_config.resolve()` fait la fusion.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

from .errors import ConfigError
from .i18n import tr

# Contrats des fournisseurs d'IA. Tous parlent le protocole OpenAI
# (`/chat/completions`) ; seuls l'URL, la clé et l'en-tête de session changent.
AI_PROVIDERS: dict[str, dict[str, object]] = {
    "opencode-go": {
        "label": "OpenCode Go",
        "base_url": "https://opencode.ai/inference/go/openai/v1",
        "default_model": "deepseek-v4.1-flash",
        "key_field": "opencode_api_key",
        "key_required": True,
        "session_header": True,
        # OpenCode Go facture les tokens de raisonnement : `none` les annule.
        "effort": "none",
    },
    "deepseek": {
        "label": "DeepSeek",
        "base_url": "https://api.deepseek.com",
        "default_model": "deepseek-chat",
        "key_field": "deepseek_api_key",
        "key_required": True,
        "session_header": False,
        "effort": None,
    },
    "custom": {
        # N'importe quel endpoint qui parle `/chat/completions` : OpenRouter,
        # Groq, Ollama, LM Studio, vLLM, etc.
        "label": "Compatible OpenAI (URL libre)",
        "base_url": "",
        "default_model": "",
        "key_field": "",
        "key_required": False,
        "session_header": False,
        "effort": None,
    },
    "mock": {
        "label": "Hors-ligne (démo)",
        "base_url": "",
        "default_model": "mock",
        "key_field": "",
        "key_required": False,
        "session_header": False,
        "effort": None,
    },
}

# Grille de scoring du cahier des charges : le modèle note chaque critère,
# c'est nous qui calculons le total pondéré.
SCORE_WEIGHTS: dict[str, float] = {
    "controverse": 20.0,
    "emotion": 20.0,
    "reaction": 20.0,
    "originality": 15.0,
    "autonomy": 15.0,
    "informative": 10.0,
}

CATEGORIES = (
    "controverse",
    "emotion",
    "pedagogie",
    "anecdote",
    "humour",
    "reaction",
    "autre",
)


@dataclass(frozen=True)
class AiConfig:
    """Paramètres résolus pour un appel modèle."""

    provider: str
    base_url: str
    model: str
    api_key: str
    session_header: bool
    effort: str | None


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    data_dir: Path = Path("data")
    db_path: Path = Path("data/pehi.sqlite")
    # Langue de la CLI et langue de repli de l'API (en/fr).
    pehi_lang: str = ""

    # Analyse
    ai_provider: str = "opencode-go"
    ai_model: str = ""
    ai_base_url: str = ""
    ai_api_key: str = ""
    opencode_api_key: str = ""
    deepseek_api_key: str = ""
    opencode_session: str = ""
    ai_timeout_s: float = 120.0
    ai_retries: int = 2
    ai_concurrency: int = 2
    # Une requête batchée supplémentaire vérifie que chaque passage commence et
    # finit au bon endroit ; désactivable pour économiser du temps et des tokens.
    ai_completeness_pass: bool = True
    window_chars: int = 6000
    window_overlap_s: float = 90.0
    max_moments: int = 12

    # Transcription
    whisper_model: str = "small"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    language: str = "fr"

    # Sélection et montage
    clip_min_s: float = 12.0
    clip_max_s: float = 90.0
    clip_margin_before_s: float = 0.35
    clip_margin_after_s: float = 0.6
    subtitle_preset: str = "impact"
    font_family: str = "Helvetica Neue"
    render_crf: int = 20
    render_preset: str = "veryfast"
    allow_url_import: bool = True

    # Studio Motion : films motion design autonomes (Skia + ffmpeg)
    motion_fps: int = 30
    motion_default_duration_s: float = 18.0
    motion_min_duration_s: float = 4.0
    motion_max_duration_s: float = 60.0
    # Police TTF/OTF explicite ; vide = police Inter embarquée.
    motion_font: str = ""
    motion_audio_max_mb: int = 25
    # Médias du film (images, vidéos, pistes audio)
    motion_asset_max_mb: int = 100
    # Durée max d'une scène custom (sous-processus)
    motion_scene_timeout_s: int = 300
    # Budget de sortie du directeur IA en mode Cinetic (code inclus)
    motion_ai_max_tokens: int = 7000
    # Clé API Flaticon (facultative) pour la recherche de ressources web
    motion_flaticon_api_key: str = ""
    # L'IA choisit et télécharge elle-même les ressources web utiles au film
    motion_auto_resources: bool = True

    # Studio Lyrics : vidéos lyrics virales (Whisper mot à mot + Cinetic)
    lyrics_fps: int = 30
    # Taille max du fichier audio/vidéo importé (Mo)
    lyrics_max_audio_mb: int = 80
    # Durée max acceptée pour un morceau (secondes) : tout le son est traité
    lyrics_max_duration_s: float = 600.0

    # ------------------------------------------------------------ publication
    # Client OAuth Google (scope youtube.upload). Une configuration enregistrée
    # depuis l'interface est prioritaire sur ces valeurs.
    youtube_client_id: str = ""
    youtube_client_secret: str = ""
    # URL publique de Pehi-Clip : elle doit correspondre exactement à l'URI de
    # redirection déclarée dans Google Cloud Console.
    public_base_url: str = "http://127.0.0.1:8720"
    # Catégorie YouTube par défaut (22 = People & Blogs).
    youtube_category_id: str = "22"

    # Client TikTok (Login Kit + Content Posting API). La redirection doit être
    # enregistrée dans le portail développeur ; TikTok exige en général HTTPS,
    # d'où la possibilité de pointer vers un tunnel via TIKTOK_REDIRECT_URI.
    tiktok_client_key: str = ""
    tiktok_client_secret: str = ""
    tiktok_redirect_uri: str = ""

    # ------------------------------------------------------------------ chemins
    @property
    def media_dir(self) -> Path:
        return self.data_dir / "media"

    @property
    def clips_dir(self) -> Path:
        return self.data_dir / "clips"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    @property
    def motion_dir(self) -> Path:
        return self.data_dir / "motion"

    @property
    def lyrics_dir(self) -> Path:
        return self.data_dir / "lyrics"

    @property
    def brand_kits_dir(self) -> Path:
        return self.data_dir / "brand_kits"

    @property
    def models_dir(self) -> Path:
        return self.data_dir / "models"

    @property
    def transcripts_cache_dir(self) -> Path:
        return self.cache_dir / "transcripts"

    @property
    def posters_cache_dir(self) -> Path:
        return self.cache_dir / "posters"

    @property
    def clip_hard_max_s(self) -> float:
        """Tolérance de l'API et du rendu pour finir proprement une phrase."""
        return self.clip_max_s + 5.0

    def ensure_dirs(self) -> None:
        for path in (
            self.data_dir,
            self.media_dir,
            self.clips_dir,
            self.motion_dir,
            self.lyrics_dir,
            self.brand_kits_dir,
            self.cache_dir,
            self.models_dir,
            self.transcripts_cache_dir,
            self.posters_cache_dir,
            self.db_path.parent,
        ):
            path.mkdir(parents=True, exist_ok=True)

    # ---------------------------------------------------------------------- IA
    def ai_configured(self) -> bool:
        try:
            self.ai()
        except ConfigError:
            return False
        return True

    def ai(self) -> AiConfig:
        meta = AI_PROVIDERS.get(self.ai_provider)
        if meta is None:
            raise ConfigError(
                tr(
                    "config.unknown_provider",
                    provider=repr(self.ai_provider),
                    expected=", ".join(AI_PROVIDERS),
                )
            )
        if self.ai_provider == "mock":
            return AiConfig("mock", "", "mock", "", False, None)
        base_url = self.ai_base_url.strip() or str(meta["base_url"])
        model = self.ai_model.strip() or str(meta["default_model"])
        key_field = str(meta.get("key_field") or "")
        key = self.ai_api_key.strip() or str(getattr(self, key_field, "") or "")
        if not base_url:
            raise ConfigError(
                tr("config.base_url_missing", provider=self.ai_provider)
            )
        if not model:
            raise ConfigError(tr("config.model_missing", provider=self.ai_provider))
        if bool(meta.get("key_required")) and not key:
            raise ConfigError(
                tr(
                    "config.key_missing",
                    fields=key_field.upper(),
                    provider=self.ai_provider,
                )
            )
        return AiConfig(
            provider=self.ai_provider,
            base_url=base_url,
            model=model,
            api_key=key,
            session_header=bool(meta.get("session_header")),
            effort=meta.get("effort"),  # type: ignore[arg-type]
        )

    def language_or_none(self) -> str | None:
        return self.language.strip() or None
