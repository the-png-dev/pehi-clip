"""Internationalisation du serveur et de la CLI.

La langue vient de l'en-tête ``Accept-Language`` pour les requêtes HTTP, et du
réglage ``ui_language`` (table ``app_settings``) pour le worker et la CLI. Le
défaut est l'anglais : le projet est publié d'abord en anglais.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar, Token
from typing import Any, Literal

Locale = Literal["en", "fr"]

SUPPORTED: tuple[Locale, ...] = ("en", "fr")
DEFAULT_LOCALE: Locale = "en"
UI_LANGUAGE_KEY = "ui_language"

_TAG = re.compile(r"^[a-z]{2}")


MESSAGES: dict[str, dict[str, str]] = {
    "en": {
        # ------------------------------------------------------------- API
        "api.description": "Turn long videos into short clips",
        "api.file_not_found": "file not found",
        "api.invalid_range": "invalid range",
        "api.range_outside": "range outside the file",
        "api.project_not_found": "project not found",
        "api.clip_not_found": "clip not found",
        "api.unknown_endpoint": "unknown endpoint",
        "api.ui_not_built": "web interface not built — run `make build`",
        "api.provider_required": "provider required",
        "api.import_single": "provide either a file or a video link (not both)",
        "api.url_import_disabled": "link import is disabled",
        "api.disk_low": "less than 1.2 GB free: free up space before importing a video",
        "api.unsupported_format": "unsupported video format: {suffix}",
        "api.invalid_url": "invalid video link (http/https expected)",
        "api.project_create_failed": "could not create the project",
        "api.empty_file": "empty file",
        "api.analysis_in_progress": "an analysis is already running",
        "api.source_missing": "source video missing",
        "api.no_image": "no image available",
        "api.moment_not_found": "moment not found",
        "api.moment_not_in_project": "moment not found in this project",
        "api.timecodes_out_of_range": "timecodes outside the video",
        "api.moment_too_short": "the moment must last at least 1 second",
        "api.moment_too_long": "moment too long (maximum {max} s)",
        "api.end_before_start": "the end must come after the start",
        "api.clip_too_short": "the clip must last at least 1 second",
        "api.clip_too_long": "clip too long (maximum {max} s)",
        "api.end_after_video": "the end exceeds the video",
        "api.render_running": "this clip is already rendering",
        "api.subtitles_rendering": "the clip is rendering — wait for it to finish",
        "api.subtitle_outside_clip": "a subtitle edit falls outside the clip",
        "api.clip_not_rendered": "clip not rendered yet",
        "api.no_thumbnail": "no thumbnail",
        "api.render_first": "render the clip before publishing",
        "api.oauth_missing": "{platform} OAuth credentials missing — Settings → Publishing",
        "api.account_not_connected": "{platform} account not connected — Settings → Publishing",
        "api.publication_pending": "a {platform} publication is already pending for this clip",
        "api.publication_not_found": "publication not found",
        "api.retry_failed_only": "only a failed publication can be retried",
        "api.clip_not_rendered_retry": "the clip is no longer rendered — rerun its render",
        "api.upload_in_progress": "upload in progress — let it finish",
        "api.already_on_platform": "the video is already on {where} — delete it on the platform",
        "api.draft_in_inbox": "the draft is already in the TikTok inbox",
        "api.youtube_already_published":
            "the video is already on YouTube — delete it in YouTube Studio",
        "api.youtube_auth_failed": "YouTube connection refused: {error}",
        "api.tiktok_auth_failed": "TikTok connection refused: {error}",
        "api.default_project_title": "Imported video",
        "api.default_video_title": "Video",
        "api.pending_analysis": "Waiting",
        "api.oauth_callback_error": "OAuth callback failed",

        # ---------------------------------------------------------- doctor
        "doctor.ai": "AI — {provider}",
        "doctor.whisper": "Whisper — {model}",
        "doctor.downloaded": "{size} MB already downloaded",
        "doctor.first_use": "downloaded on first use",
        "doctor.disk": "Disk",
        "doctor.free": "{gb:.1f} GB free",

        # ---------------------------------------------------------- worker
        "worker.project_deleted": "project deleted",
        "worker.clip_deleted": "clip deleted",
        "worker.moments_found_one": "{n} moment found",
        "worker.moments_found_many": "{n} moments found",
        "worker.failed": "Failed",
        "worker.done": "Done",
        "worker.timeout": "the pipeline did not finish within the time limit",
        "worker.job_not_found": "job not found or already claimed",
        "worker.unknown_type": "unknown job type",
        "worker.internal": "internal error: {error}",
        "worker.preparing": "Preparing",
        "worker.import": "Import",
        "worker.render": "Render",

        # -------------------------------------------------------- progress
        "progress.downloading": "Downloading the video",
        "progress.inspecting": "Analyzing the file",
        "progress.video_ready": "Video ready ({duration})",
        "progress.reframe": "Analyzing the framing",
        "progress.subtitles": "Preparing subtitles",
        "progress.rendering": "Rendering the clip",
        "progress.clip_ready": "Clip ready",
        "progress.transcript_cache": "Transcript loaded from cache",
        "progress.model_loading": "Loading the Whisper model “{model}”",
        "progress.transcribing": "Transcribing",
        "progress.transcribing_percent": "Transcribing — {percent}%",
        "progress.transcript_done": "Transcription done ({n} segments)",
        "progress.offline_analysis": "Offline analysis",
        "progress.analysis_windows_one": "Analyzing {n} block",
        "progress.analysis_windows_many": "Analyzing {n} blocks",
        "progress.analysis_block": "Analyzing — block {done}/{total}",
        "progress.global_done": "Global ranking complete",
        "progress.global_ranking": "Global ranking",
        "progress.completeness": "Checking starts and ends",
        "progress.completeness_done": "Start/end check complete",
        "progress.published": "Published",
        "progress.scheduled_youtube": "Scheduled on YouTube",
        "progress.tiktok_draft": "Dropped into TikTok",
        "progress.tiktok_processing": "Processing by TikTok",
        "progress.tiktok_upload": "Preparing the TikTok upload",
        "progress.tiktok_done": "Upload complete",
        "progress.youtube_upload": "Preparing the upload",
        "progress.youtube_processing": "Processing by YouTube",
        "progress.youtube_uploading": "Uploading to YouTube",
        "progress.tiktok_uploading": "Uploading to TikTok",

        # ----------------------------------------------------------- ingest
        "ingest.binary_missing": "{what}: binary missing ({cmd})",
        "ingest.timeout": "{what}: timed out",
        "ingest.failed": "{what}: {detail}",
        "ingest.ffmpeg_failed": "ffmpeg failed",
        "ingest.ffprobe_unreadable": "ffprobe: unreadable response",
        "ingest.no_video": "no video stream detected",
        "ingest.no_audio": "no audio stream: cannot transcribe",
        "ingest.download_failed": "download failed: {error}",
        "ingest.download_no_file": "download finished but no video file found",
        "ingest.disk_low":
            "not enough disk space (less than 0.6 GB free): free up space before importing a video",
        "ingest.empty_url": "empty video link",
        "ingest.file_missing": "video file not found",
        "ingest.zero_duration": "video duration is zero or unreadable",

        # ------------------------------------------------------- transcribe
        "transcribe.no_speech": "no speech detected in the video",
        "transcribe.model_unavailable": "Whisper model unavailable: {error}",
        "transcribe.failed": "transcription failed: {error}",

        # ---------------------------------------------------------- process
        "reframe.unknown_aspect": "unknown output format: {aspect}",
        "reframe.opencv_missing": "OpenCV missing: cannot detect faces",
        "reframe.opencv_open": "OpenCV cannot open the video",
        "reframe.unknown_dimensions": "unknown video dimensions",
        "render.source_missing": "source video not found",
        "render.clip_too_short": "clip too short (less than one second)",
        "render.clip_too_long": "clip too long: {duration} (maximum {max} s)",
        "render.no_output": "ffmpeg produced no usable file",
        "render.ffmpeg_failed": "ffmpeg failed: {detail}",
        "render.poster_failed": "clip poster not generated: {error}",

        # --------------------------------------------------------------- AI
        "ai.empty_response": "empty response from the model",
        "ai.no_json_object": "the model did not return a JSON object",
        "ai.invalid_json": "invalid JSON ({error}): {sample}",
        "ai.provider_unavailable": "provider unavailable — {detail}",
        "ai.reasoning_suffix": " (reasoning: {reasoning})",
        "ai.offline_probe": "offline mode",
        "ai.no_json_in_response": "no JSON object in the response: {tail}",
        "ai.call_failed": "model call failed",
        "ai.key_rejected": "key rejected by the provider (401/403)",
        "ai.key_rejected_opencode":
            "key rejected by the provider (401/403) — check OPENCODE_API_KEY and your "
            "OpenCode Go plan",
        "ai.models_endpoint_missing": "endpoint /models missing — key not verified",
        "ai.model_missing": "model missing from the catalog",
        "ai.no_choice": "response without choices",
        "ai.no_json": "the provider did not return JSON",
        "ai.network": "network: {error}",
        "ai.rejected_400": "request rejected (400): {detail}",
        "ai.non_json": "non-JSON provider response",
        "ai.no_final_content": "the model produced no final content",

        # ------------------------------------------------------ ai config
        "config.unknown_provider": "unknown AI provider: {provider} (expected: {expected})",
        "config.base_url_required": "base URL required (e.g. https://api.openai.com/v1)",
        "config.base_url_invalid": "invalid base URL: http(s) expected",
        "config.model_required": "model required",
        "config.api_key_required": "API key required for {provider}",
        "config.model_missing": "model missing for {provider} (AI_MODEL)",
        "config.base_url_missing": "base URL missing for {provider} (AI_BASE_URL)",
        "config.key_missing": "key missing: {fields} is required for {provider}",
        "config.offline": "offline mode: local heuristic analysis, no network call",

        # ----------------------------------------------------- publishing
        "publish.oauth_client_required": "OAuth client ID required",
        "publish.youtube_oauth_absent":
            "YouTube OAuth credentials missing — set the client ID and secret in "
            "Settings → Publishing",
        "publish.tiktok_oauth_absent":
            "TikTok OAuth credentials missing — set the client key and secret in "
            "Settings → Publishing",
        "publish.oauth_invalid": "invalid or already used OAuth return — restart the connection",
        "publish.google_no_code": "Google did not return an authorization code",
        "publish.tiktok_no_code": "TikTok did not return an authorization code",
        "publish.pkce_missing": "PKCE verifier missing — restart the connection",
        "publish.youtube_not_connected":
            "YouTube is not connected — Settings → Publishing → Connect YouTube",
        "publish.tiktok_not_connected":
            "TikTok is not connected — Settings → Publishing → Connect TikTok",
        "publish.youtube_token_expired":
            "YouTube token expired and no refresh token — reconnect the account",
        "publish.tiktok_token_expired":
            "TikTok token expired and no refresh token — reconnect the account",
        "publish.reconnect_youtube": "{error} — reconnect YouTube from Settings",
        "publish.reconnect_tiktok": "{error} — reconnect TikTok from Settings",
        "publish.not_found": "publication not found",
        "publish.clip_not_found": "clip not found",
        "publish.clip_unavailable": "the clip is no longer available — rerun its render",
        "publish.tiktok_rejected": "TikTok rejected the video",
        "publish.tiktok_upload_rejected": "TikTok rejected the upload",
        "publish.tiktok_no_token": "TikTok did not return an access token",
        "publish.tiktok_no_upload_url": "TikTok did not return an upload URL",
        "publish.tiktok_interrupted": "upload interrupted by TikTok",
        "publish.tiktok_unreadable": "unreadable response",
        "publish.tiktok_unexpected": "unexpected response",
        "publish.youtube_no_token": "YouTube did not return an access token",
        "publish.youtube_no_upload_url": "YouTube did not return an upload URL",
        "publish.youtube_no_id": "YouTube accepted the upload without returning an ID",
        "publish.youtube_incomplete": "incomplete upload to YouTube",
        "publish.youtube_rejected": "YouTube rejected the upload",
        "publish.upload_file_missing": "clip file not found",
        "publish.upload_file_empty": "clip file is empty",
        "publish.oauth_exchange_rejected": "OAuth code exchange rejected",
        "publish.token_refresh_rejected": "token refresh rejected",
        "publish.quota_exceeded":
            " — YouTube quota reached (≈ 6 uploads/day with the default quota)",
        "publish.youtube_denied": "YouTube denied the upload",
        "publish.youtube_interrupted": "upload interrupted by YouTube",
        "publish.platform_error": "{fallback}: {detail}",
        "publish.tiktok_profile_unavailable": "TikTok profile unavailable",
        "publish.tiktok_status_unavailable": "TikTok status unavailable",

        # ------------------------------------------------------------ schema
        "schema.unknown_format": "unknown format: {value}",
        "schema.unknown_reframe": "unknown framing: {value}",
        "schema.negative_timecode": "negative timecode",
        "schema.unknown_category": "unknown category: {value}",
        "schema.title_required": "title required",
        "schema.subtitle_span": "invalid subtitle interval",
        "schema.subtitle_overlap": "subtitle corrections overlap",
        "schema.subtitle_text_too_long": "a subtitle line exceeds 500 characters",
        "schema.subtitle_text_required": "subtitle text is required",
        "schema.title_too_long": "title limited to 2,200 characters",
        "schema.description_too_long": "description limited to 4,900 characters",
        "schema.tag_too_long": "a tag exceeds 40 characters",
        "schema.too_many_tags": "15 tags maximum",
        "schema.tags_total_too_long": "tags too long in total",
        "schema.youtube_title_100": "YouTube title limited to 100 characters",
        "schema.youtube_brackets": "angle brackets are not allowed in a YouTube title",
        "schema.friends_tiktok_only": "“friends” visibility is reserved for TikTok",
        "schema.tiktok_no_unlisted": "TikTok does not offer “unlisted” visibility",
        "schema.publish_date_required": "publication date required",
        "schema.publish_date_future":
            "the publication date must be at least one minute in the future",

        "mock.passage": "Moment {n}",
        "mock.description": "Moment found offline (demo heuristic).",
        "mock.reason.controversy": "strong claim (“{terms}”)",
        "mock.reason.emotion": "clear emotional charge (“{term}”)",
        "mock.reason.pedagogy": "concrete, reusable explanation",
        "mock.reason.story": "personal story or touch of humor, shareable",
        "mock.reason.coherent": "coherent passage, easy to follow out of context",
        "mock.reason.standalone": "understandable without the rest of the video",
        "category.controverse": "Controversy",
        "category.emotion": "Emotion",
        "category.pedagogie": "Teaching",
        "category.anecdote": "Anecdote",
        "category.humour": "Humor",
        "category.reaction": "Reaction",
        "category.autre": "Other",
        "status.queued": "Queued",
        "status.processing": "Processing",
        "status.running": "Running",
        "status.rendering": "Rendering",
        "status.ready": "Ready",
        "status.done": "Done",
        "status.draft": "Draft",
        "status.failed": "Failed",
        "status.cancelled": "Cancelled",
        "status.uploading": "Uploading",
        "status.uploaded": "Draft ready",
        "status.scheduled": "Scheduled",
        "status.published": "Published",
        # ----------------------------------------------------------- presets
        "preset.impact.label": "Impact",
        "preset.impact.description": "Uppercase, amber active word",
        "preset.clean.label": "Clean",
        "preset.clean.description": "Lowercase, seafoam green",
        "preset.punch.label": "Punch",
        "preset.punch.description": "2 words, coral red",
        "preset.hormozi.label": "Hormozi",
        "preset.hormozi.description": "Yellow halo, thick outlines",
        "preset.karaoke.label": "Karaoke",
        "preset.karaoke.description": "Word-by-word fill",
        "preset.neon.label": "Neon",
        "preset.neon.description": "Cyan halo, glowing zoom",
        "preset.bounce.label": "Bounce",
        "preset.bounce.description": "Squash and release",
        "preset.cinema.label": "Cinema",
        "preset.cinema.description": "Sober, underlined, lowercase",
        "preset.vivid.label": "Vivid",
        "preset.vivid.description": "Alternating colors",

        # -------------------------------------------------------- providers
        "provider.opencode-go": "OpenCode Go",
        "provider.deepseek": "DeepSeek",
        "provider.custom": "OpenAI-compatible (custom URL)",
        "provider.mock": "Offline (demo)",

        # -------------------------------------------------------------- CLI
        "cli.root_help": "Pehi-Clip — long videos into short clips.",
        "cli.db_option": "Path to the SQLite database",
        "cli.init_db_help": "Create the database and its schema.",
        "cli.db_ready": "Database ready: {path}",
        "cli.serve_help": "Start the API, the worker, and serve the React build if present.",
        "cli.host_option": "Listening interface",
        "cli.port_option": "HTTP port",
        "cli.worker_option": "Process jobs",
        "cli.work_help": "Process pending jobs (separate worker).",
        "cli.analyze_help": "Import, transcribe, and analyze a video, then list the moments.",
        "cli.source_option": "Video file or http(s) link",
        "cli.title_option": "Project title",
        "cli.mock_option": "Offline analysis (no AI)",
        "cli.moments_option": "Number of moments to keep",
        "cli.bad_source": "file not found or invalid link",
        "cli.default_title": "Imported video",
        "cli.project_started": "Project {id} — {provider}, Whisper “{model}”",
        "cli.failed": "Failed: {error}",
        "cli.unknown": "unknown",
        "cli.no_projects": "No projects. Run `pehi analyze <video>`.",
        "cli.projects_title": "Projects",
        "cli.col.id": "Id",
        "cli.col.title": "Title",
        "cli.col.duration": "Duration",
        "cli.col.moments": "Moments",
        "cli.col.clips": "Clips",
        "cli.col.status": "Status",
        "cli.col.format": "Format",
        "cli.col.file": "File",
        "cli.col.score": "Score",
        "cli.col.start": "Start",
        "cli.col.end": "End",
        "cli.col.category": "Category",
        "cli.col.kept": "Kept",
        "cli.col.check": "Check",
        "cli.col.state": "State",
        "cli.col.detail": "Detail",
        "cli.show_help": "Project detail: moments and clips.",
        "cli.project_not_found": "Project not found.",
        "cli.render_help": "Render one or more clips for a project.",
        "cli.moment_option": "Moment id (repeatable)",
        "cli.all_option": "All moments, including unselected ones",
        "cli.aspect_option": "Aspect ratio: 9:16 | 1:1 | 16:9 | 4:5",
        "cli.reframe_option": "Framing: auto | center | blur",
        "cli.preset_option": "Subtitle preset",
        "cli.animation_option": "Animation (preset default)",
        "cli.highlight_option": "Highlight (preset default)",
        "cli.position_option": "Position (preset default)",
        "cli.accent_option": "Accent color #RRGGBB (preset default)",
        "cli.no_moment": "No moment to render.",
        "cli.rendering": "Rendering {id}…",
        "cli.render_failed": "render failed",
        "cli.no_clips": "No clips rendered.",
        "cli.clips_page": "Clips",
        "cli.moments_title": "Moments ({n})",
        "cli.clips_title": "Clips ({n})",
        "cli.doctor_help": "Check ffmpeg, the Whisper model, the AI, and the disk.",
        "cli.doctor_title": "Diagnostics",
        "cli.ok": "ok",
        "cli.failed_state": "failed",
        "cli.absent": "absent",
        "cli.downloaded": "downloaded",
        "cli.to_download": "to download",
        "cli.downloaded_size": "{size} MB, {state}",
        "cli.free": "{gb:.1f} GB free",
        "cli.key_accepted": "key accepted ({source})",
        "cli.clean_help": "Clear the caches (and optionally the media).",
        "cli.list_help": "List the projects.",
        "cli.clips_help": "List the clips of every project.",
        "cli.all_media_option": "Also delete videos, clips, and data",
        "cli.media_removed": "Media and clips deleted (the database is kept).",
        "cli.caches_cleared": "Caches cleared — {path}",
        "cli.lang_option": "Language: en | fr (or PEHI_LANG)",
        "cli.whisper_label": "Whisper “{model}”",
        "cli.ai_label": "AI — {provider}/{model}",
        "cli.database_label": "Database",
        "cli.default_value": "default",
    },
    "fr": {
        # ------------------------------------------------------------- API
        "api.description": "Transformer des vidéos longues en clips courts",
        "api.file_not_found": "fichier introuvable",
        "api.invalid_range": "plage invalide",
        "api.range_outside": "plage hors fichier",
        "api.project_not_found": "projet introuvable",
        "api.clip_not_found": "clip introuvable",
        "api.unknown_endpoint": "endpoint inconnu",
        "api.ui_not_built": "interface non compilée — lance `make build`",
        "api.provider_required": "fournisseur requis",
        "api.import_single": "fournis soit un fichier, soit un lien vidéo (pas les deux)",
        "api.url_import_disabled": "l'import par lien est désactivé",
        "api.disk_low":
            "moins de 1,2 Go libres : libère de l'espace avant d'importer une vidéo",
        "api.unsupported_format": "format vidéo non pris en charge : {suffix}",
        "api.invalid_url": "lien vidéo invalide (http/https attendu)",
        "api.project_create_failed": "création du projet impossible",
        "api.empty_file": "fichier vide",
        "api.analysis_in_progress": "une analyse est déjà en cours",
        "api.source_missing": "vidéo source absente",
        "api.no_image": "aucune image disponible",
        "api.moment_not_found": "passage introuvable",
        "api.moment_not_in_project": "passage introuvable dans ce projet",
        "api.timecodes_out_of_range": "timecodes hors de la vidéo",
        "api.moment_too_short": "le passage doit durer au moins 1 seconde",
        "api.moment_too_long": "passage trop long (maximum {max} s)",
        "api.end_before_start": "la fin doit suivre le début",
        "api.clip_too_short": "le clip doit durer au moins 1 seconde",
        "api.clip_too_long": "clip trop long (maximum {max} s)",
        "api.end_after_video": "la fin dépasse la vidéo",
        "api.render_running": "ce clip est déjà en cours de rendu",
        "api.subtitles_rendering": "le clip est en cours de rendu — attendez la fin",
        "api.subtitle_outside_clip": "une correction de sous-titre dépasse le clip",
        "api.clip_not_rendered": "clip pas encore rendu",
        "api.no_thumbnail": "aucune vignette",
        "api.render_first": "rendez le clip avant de le publier",
        "api.oauth_missing":
            "identifiants OAuth {platform} absents — Réglages → Publication",
        "api.account_not_connected":
            "compte {platform} non connecté — Réglages → Publication",
        "api.publication_pending":
            "une publication {platform} est déjà en attente pour ce clip",
        "api.publication_not_found": "publication introuvable",
        "api.retry_failed_only": "seule une publication en échec peut être relancée",
        "api.clip_not_rendered_retry":
            "le clip n'est plus rendu — relancez son rendu",
        "api.upload_in_progress": "envoi en cours — laissez-le terminer",
        "api.already_on_platform":
            "la vidéo est déjà sur {where} — supprimez-la sur la plateforme",
        "api.draft_in_inbox":
            "le brouillon est déjà dans la boîte de réception TikTok",
        "api.youtube_already_published":
            "la vidéo est déjà sur YouTube — supprimez-la dans YouTube Studio",
        "api.youtube_auth_failed": "connexion YouTube refusée : {error}",
        "api.tiktok_auth_failed": "connexion TikTok refusée : {error}",
        "api.default_project_title": "Vidéo importée",
        "api.default_video_title": "Vidéo",
        "api.pending_analysis": "En attente",
        "api.oauth_callback_error": "retour OAuth en échec",

        # ---------------------------------------------------------- doctor
        "doctor.ai": "IA — {provider}",
        "doctor.whisper": "Whisper — {model}",
        "doctor.downloaded": "{size} Mo déjà téléchargés",
        "doctor.first_use": "téléchargé au premier usage",
        "doctor.disk": "Disque",
        "doctor.free": "{gb:.1f} Go libres",

        # ---------------------------------------------------------- worker
        "worker.project_deleted": "projet supprimé",
        "worker.clip_deleted": "clip supprimé",
        "worker.moments_found_one": "{n} passage détecté",
        "worker.moments_found_many": "{n} passages détectés",
        "worker.failed": "Échec",
        "worker.done": "Terminé",
        "worker.timeout": "le pipeline n'a pas terminé dans le délai imparti",
        "worker.job_not_found": "travail introuvable ou déjà pris",
        "worker.unknown_type": "type inconnu",
        "worker.internal": "erreur interne : {error}",
        "worker.preparing": "Préparation",
        "worker.import": "Import",
        "worker.render": "Rendu",

        # -------------------------------------------------------- progress
        "progress.downloading": "Téléchargement de la vidéo",
        "progress.inspecting": "Analyse du fichier",
        "progress.video_ready": "Vidéo de {duration} prête",
        "progress.reframe": "Analyse du cadrage",
        "progress.subtitles": "Préparation des sous-titres",
        "progress.rendering": "Rendu du clip",
        "progress.clip_ready": "Clip prêt",
        "progress.transcript_cache": "Transcription récupérée du cache",
        "progress.model_loading": "Chargement du modèle Whisper « {model} »",
        "progress.transcribing": "Transcription en cours",
        "progress.transcribing_percent": "Transcription — {percent}%",
        "progress.transcript_done": "Transcription terminée ({n} segments)",
        "progress.offline_analysis": "Analyse hors-ligne",
        "progress.analysis_windows_one": "Analyse en {n} bloc",
        "progress.analysis_windows_many": "Analyse en {n} blocs",
        "progress.analysis_block": "Analyse — bloc {done}/{total}",
        "progress.global_done": "Classement global terminé",
        "progress.global_ranking": "Classement global",
        "progress.completeness": "Vérification des débuts et fins",
        "progress.completeness_done": "Vérification des débuts et fins terminée",
        "progress.published": "Publié",
        "progress.scheduled_youtube": "Programmé sur YouTube",
        "progress.tiktok_draft": "Déposé dans TikTok",
        "progress.tiktok_processing": "Traitement par TikTok",
        "progress.tiktok_upload": "Préparation de l'envoi TikTok",
        "progress.tiktok_done": "Dépôt terminé",
        "progress.youtube_upload": "Préparation de l'envoi",
        "progress.youtube_processing": "Traitement par YouTube",
        "progress.youtube_uploading": "Envoi vers YouTube",
        "progress.tiktok_uploading": "Envoi vers TikTok",

        # ----------------------------------------------------------- ingest
        "ingest.binary_missing": "{what} : binaire absent ({cmd})",
        "ingest.timeout": "{what} : délai dépassé",
        "ingest.failed": "{what} : {detail}",
        "ingest.ffmpeg_failed": "échec ffmpeg",
        "ingest.ffprobe_unreadable": "ffprobe : réponse illisible",
        "ingest.no_video": "aucune piste vidéo détectée",
        "ingest.no_audio": "aucune piste audio : impossible de transcrire",
        "ingest.download_failed": "téléchargement impossible : {error}",
        "ingest.download_no_file":
            "téléchargement terminé mais aucun fichier vidéo trouvé",
        "ingest.disk_low":
            "espace disque insuffisant (moins de 0,6 Go libre) : libère de la place "
            "avant d'importer une vidéo",
        "ingest.empty_url": "lien vidéo vide",
        "ingest.file_missing": "fichier vidéo introuvable",
        "ingest.zero_duration": "durée vidéo nulle ou illisible",

        # ------------------------------------------------------- transcribe
        "transcribe.no_speech": "aucune parole détectée dans la vidéo",
        "transcribe.model_unavailable": "modèle Whisper indisponible : {error}",
        "transcribe.failed": "transcription échouée : {error}",

        # ---------------------------------------------------------- process
        "reframe.unknown_aspect": "format de sortie inconnu : {aspect}",
        "reframe.opencv_missing": "OpenCV absent : impossible de détecter les visages",
        "reframe.opencv_open": "OpenCV n'arrive pas à ouvrir la vidéo",
        "reframe.unknown_dimensions": "dimensions vidéo inconnues",
        "render.source_missing": "vidéo source introuvable",
        "render.clip_too_short": "clip trop court (moins d'une seconde)",
        "render.clip_too_long": "clip trop long : {duration} (maximum {max} s)",
        "render.no_output": "ffmpeg n'a produit aucun fichier exploitable",
        "render.ffmpeg_failed": "ffmpeg a échoué : {detail}",
        "render.poster_failed": "poster du clip non généré : {error}",

        # --------------------------------------------------------------- AI
        "ai.empty_response": "réponse vide du modèle",
        "ai.no_json_object": "le modèle n'a pas renvoyé un objet JSON",
        "ai.invalid_json": "JSON invalide ({error}) : {sample}",
        "ai.provider_unavailable": "fournisseur indisponible — {detail}",
        "ai.reasoning_suffix": " (raisonnement : {reasoning})",
        "ai.offline_probe": "mode hors-ligne",
        "ai.no_json_in_response": "aucun objet JSON dans la réponse : {tail}",
        "ai.call_failed": "appel modèle impossible",
        "ai.key_rejected": "clé refusée par le fournisseur (401/403)",
        "ai.key_rejected_opencode":
            "clé refusée par le fournisseur (401/403) — vérifie OPENCODE_API_KEY et le "
            "forfait OpenCode Go",
        "ai.models_endpoint_missing": "endpoint /models absent — clé non vérifiée",
        "ai.model_missing": "modèle absent du catalogue",
        "ai.no_choice": "réponse sans choix",
        "ai.no_json": "le fournisseur n'a pas renvoyé de JSON",
        "ai.network": "réseau : {error}",
        "ai.rejected_400": "requête refusée (400) : {detail}",
        "ai.non_json": "réponse du fournisseur non-JSON",
        "ai.no_final_content": "le modèle n'a produit aucun contenu final",

        # ------------------------------------------------------ ai config
        "config.unknown_provider":
            "fournisseur IA inconnu : {provider} (attendu : {expected})",
        "config.base_url_required": "URL de base requise (ex. https://api.openai.com/v1)",
        "config.base_url_invalid": "URL de base invalide : http(s) attendu",
        "config.model_required": "modèle requis",
        "config.api_key_required": "clé API requise pour {provider}",
        "config.model_missing": "modèle absent pour {provider} (AI_MODEL)",
        "config.base_url_missing": "URL de base absente pour {provider} (AI_BASE_URL)",
        "config.key_missing": "clé absente : {fields} est requis pour {provider}",
        "config.offline": "mode hors-ligne : analyse heuristique locale, aucun appel réseau",

        # ----------------------------------------------------- publishing
        "publish.oauth_client_required": "identifiant client OAuth requis",
        "publish.youtube_oauth_absent":
            "identifiants OAuth YouTube absents — renseignez l'identifiant et le secret "
            "client dans Réglages → Publication",
        "publish.tiktok_oauth_absent":
            "identifiants OAuth TikTok absents — renseignez le client key et le secret "
            "dans Réglages → Publication",
        "publish.oauth_invalid":
            "retour OAuth invalide ou déjà utilisé — relancez la connexion",
        "publish.google_no_code": "Google n'a pas renvoyé de code d'autorisation",
        "publish.tiktok_no_code": "TikTok n'a pas renvoyé de code d'autorisation",
        "publish.pkce_missing": "vérificateur PKCE absent — relancez la connexion",
        "publish.youtube_not_connected":
            "YouTube n'est pas connecté — Réglages → Publication → Connecter YouTube",
        "publish.tiktok_not_connected":
            "TikTok n'est pas connecté — Réglages → Publication → Connecter TikTok",
        "publish.youtube_token_expired":
            "jeton YouTube expiré et aucun refresh token — reconnectez le compte",
        "publish.tiktok_token_expired":
            "jeton TikTok expiré et aucun refresh token — reconnectez le compte",
        "publish.reconnect_youtube": "{error} — reconnectez YouTube depuis les Réglages",
        "publish.reconnect_tiktok": "{error} — reconnectez TikTok depuis les Réglages",
        "publish.not_found": "publication introuvable",
        "publish.clip_not_found": "clip introuvable",
        "publish.clip_unavailable":
            "le clip n'est plus disponible — relancez son rendu",
        "publish.tiktok_rejected": "TikTok a refusé la vidéo",
        "publish.tiktok_upload_rejected": "TikTok a refusé l'envoi",
        "publish.tiktok_no_token": "TikTok n'a pas renvoyé de jeton d'accès",
        "publish.tiktok_no_upload_url": "TikTok n'a pas renvoyé d'URL d'envoi",
        "publish.tiktok_interrupted": "envoi de la vidéo interrompu par TikTok",
        "publish.tiktok_unreadable": "réponse illisible",
        "publish.tiktok_unexpected": "réponse inattendue",
        "publish.youtube_no_token": "YouTube n'a pas renvoyé de jeton d'accès",
        "publish.youtube_no_upload_url": "YouTube n'a pas renvoyé d'URL d'envoi",
        "publish.youtube_no_id":
            "YouTube a accepté l'envoi sans renvoyer d'identifiant",
        "publish.youtube_incomplete": "envoi incomplet vers YouTube",
        "publish.youtube_rejected": "YouTube a refusé l'envoi",
        "publish.upload_file_missing": "fichier du clip introuvable",
        "publish.upload_file_empty": "fichier du clip vide",
        "publish.oauth_exchange_rejected": "échange du code OAuth refusé",
        "publish.token_refresh_rejected": "rafraîchissement du jeton refusé",
        "publish.quota_exceeded":
            " — quota YouTube atteint (≈ 6 envois/jour avec le quota par défaut)",
        "publish.youtube_denied": "YouTube a refusé la vidéo",
        "publish.youtube_interrupted": "envoi de la vidéo interrompu par YouTube",
        "publish.platform_error": "{fallback} : {detail}",
        "publish.tiktok_profile_unavailable": "Profil TikTok indisponible",
        "publish.tiktok_status_unavailable": "Statut TikTok indisponible",

        # ------------------------------------------------------------ schema
        "schema.unknown_format": "format inconnu : {value}",
        "schema.unknown_reframe": "cadrage inconnu : {value}",
        "schema.negative_timecode": "timecode négatif",
        "schema.unknown_category": "catégorie inconnue : {value}",
        "schema.title_required": "titre requis",
        "schema.subtitle_span": "intervalle de sous-titre invalide",
        "schema.subtitle_overlap": "les corrections de sous-titres se chevauchent",
        "schema.subtitle_text_too_long": "une ligne de sous-titre dépasse 500 caractères",
        "schema.subtitle_text_required": "le texte du sous-titre est requis",
        "schema.title_too_long": "titre limité à 2 200 caractères",
        "schema.description_too_long": "description limitée à 4 900 caractères",
        "schema.tag_too_long": "un mot-clé dépasse 40 caractères",
        "schema.too_many_tags": "15 mots-clés maximum",
        "schema.tags_total_too_long": "mots-clés trop longs au total",
        "schema.youtube_title_100": "titre YouTube limité à 100 caractères",
        "schema.youtube_brackets":
            "les chevrons sont interdits dans un titre YouTube",
        "schema.friends_tiktok_only": "la visibilité « amis » est réservée à TikTok",
        "schema.tiktok_no_unlisted":
            "TikTok ne propose pas de visibilité « non répertoriée »",
        "schema.publish_date_required": "date de publication requise",
        "schema.publish_date_future":
            "la date de publication doit être au moins une minute dans le futur",

        "mock.passage": "Passage {n}",
        "mock.description": "Passage repéré hors-ligne (heuristique de démonstration).",
        "mock.reason.controversy": "affirmation tranchée (« {terms} »)",
        "mock.reason.emotion": "charge émotionnelle nette (« {term} »)",
        "mock.reason.pedagogy": "explication concrète et réutilisable",
        "mock.reason.story": "récit personnel ou touche d'humour, propice au partage",
        "mock.reason.coherent": "passage cohérent, facile à suivre hors contexte",
        "mock.reason.standalone": "compréhensible sans le reste de la vidéo",
        "category.controverse": "Controverse",
        "category.emotion": "Émotion",
        "category.pedagogie": "Pédagogie",
        "category.anecdote": "Anecdote",
        "category.humour": "Humour",
        "category.reaction": "Réaction",
        "category.autre": "Autre",
        "status.queued": "En file",
        "status.processing": "Traitement",
        "status.running": "En cours",
        "status.rendering": "Rendu",
        "status.ready": "Prêt",
        "status.done": "Terminé",
        "status.draft": "Brouillon",
        "status.failed": "Échec",
        "status.cancelled": "Annulé",
        "status.uploading": "Envoi",
        "status.uploaded": "Brouillon prêt",
        "status.scheduled": "Programmée",
        "status.published": "Publiée",
        # ----------------------------------------------------------- presets
        "preset.impact.label": "Impact",
        "preset.impact.description": "Capitales, mot actif ambre",
        "preset.clean.label": "Net",
        "preset.clean.description": "Bas de casse, vert d'eau",
        "preset.punch.label": "Punch",
        "preset.punch.description": "2 mots, rouge corail",
        "preset.hormozi.label": "Hormozi",
        "preset.hormozi.description": "Halo jaune, contours épais",
        "preset.karaoke.label": "Karaoké",
        "preset.karaoke.description": "Remplissage mot par mot",
        "preset.neon.label": "Néon",
        "preset.neon.description": "Halo cyan, zoom lumineux",
        "preset.bounce.label": "Rebond",
        "preset.bounce.description": "Écrasement et détente",
        "preset.cinema.label": "Cinéma",
        "preset.cinema.description": "Sobre, souligné, bas de casse",
        "preset.vivid.label": "Vivid",
        "preset.vivid.description": "Couleurs alternées",

        # -------------------------------------------------------- providers
        "provider.opencode-go": "OpenCode Go",
        "provider.deepseek": "DeepSeek",
        "provider.custom": "Compatible OpenAI (URL libre)",
        "provider.mock": "Hors-ligne (démo)",

        # -------------------------------------------------------------- CLI
        "cli.root_help": "Pehi-Clip — des vidéos longues aux clips courts.",
        "cli.db_option": "Chemin de la base SQLite",
        "cli.init_db_help": "Crée la base et son schéma.",
        "cli.db_ready": "Base prête : {path}",
        "cli.serve_help":
            "Lance l'API, le worker et sert le build React s'il existe.",
        "cli.host_option": "Interface d'écoute",
        "cli.port_option": "Port HTTP",
        "cli.worker_option": "Traiter les travaux",
        "cli.work_help": "Traite les travaux en attente (worker séparé).",
        "cli.analyze_help":
            "Importe, transcrit et analyse une vidéo, puis affiche les passages.",
        "cli.source_option": "Fichier vidéo ou lien http(s)",
        "cli.title_option": "Titre du projet",
        "cli.mock_option": "Analyse hors-ligne (sans IA)",
        "cli.moments_option": "Nombre de passages à retenir",
        "cli.bad_source": "fichier introuvable ou lien invalide",
        "cli.default_title": "Vidéo importée",
        "cli.project_started": "Projet {id} — {provider}, Whisper « {model} »",
        "cli.failed": "Échec : {error}",
        "cli.unknown": "inconnu",
        "cli.no_projects": "Aucun projet. Lance `pehi analyze <video>`.",
        "cli.projects_title": "Projets",
        "cli.col.id": "Id",
        "cli.col.title": "Titre",
        "cli.col.duration": "Durée",
        "cli.col.moments": "Passages",
        "cli.col.clips": "Clips",
        "cli.col.status": "Statut",
        "cli.col.format": "Format",
        "cli.col.file": "Fichier",
        "cli.col.score": "Score",
        "cli.col.start": "Début",
        "cli.col.end": "Fin",
        "cli.col.category": "Catégorie",
        "cli.col.kept": "Retenu",
        "cli.col.check": "Contrôle",
        "cli.col.state": "État",
        "cli.col.detail": "Détail",
        "cli.show_help": "Détail d'un projet : passages et clips.",
        "cli.project_not_found": "Projet introuvable.",
        "cli.render_help": "Monte un ou plusieurs clips pour un projet.",
        "cli.moment_option": "Id de passage (répétable)",
        "cli.all_option": "Tous les passages, même non retenus",
        "cli.aspect_option": "Format : 9:16 | 1:1 | 16:9 | 4:5",
        "cli.reframe_option": "Cadrage : auto | center | blur",
        "cli.preset_option": "Preset de sous-titres",
        "cli.animation_option": "Animation (défaut du preset)",
        "cli.highlight_option": "Surlignage (défaut du preset)",
        "cli.position_option": "Position (défaut du preset)",
        "cli.accent_option": "Teinte d'accent #RRGGBB (défaut du preset)",
        "cli.no_moment": "Aucun passage à monter.",
        "cli.rendering": "Rendu {id}…",
        "cli.render_failed": "rendu impossible",
        "cli.no_clips": "Aucun clip monté.",
        "cli.clips_page": "Clips",
        "cli.moments_title": "Passages ({n})",
        "cli.clips_title": "Clips ({n})",
        "cli.doctor_help": "Vérifie ffmpeg, le modèle Whisper, l'IA et le disque.",
        "cli.doctor_title": "Diagnostic",
        "cli.ok": "ok",
        "cli.failed_state": "échec",
        "cli.absent": "absent",
        "cli.downloaded": "téléchargé",
        "cli.to_download": "à télécharger",
        "cli.downloaded_size": "{size} Mo, {state}",
        "cli.free": "{gb:.1f} Go libres",
        "cli.key_accepted": "clé acceptée ({source})",
        "cli.clean_help": "Vide les caches (et éventuellement les médias).",
        "cli.list_help": "Liste les projets.",
        "cli.clips_help": "Liste les clips de tous les projets.",
        "cli.all_media_option": "Supprime aussi vidéos, clips et données",
        "cli.media_removed": "Médias et clips supprimés (la base est conservée).",
        "cli.caches_cleared": "Caches vidés — {path}",
        "cli.lang_option": "Langue : en | fr (ou PEHI_LANG)",
        "cli.whisper_label": "Whisper « {model} »",
        "cli.ai_label": "IA — {provider}/{model}",
        "cli.database_label": "Base",
        "cli.default_value": "défaut",
    },
}

_current: ContextVar[str] = ContextVar("pehi_locale", default=DEFAULT_LOCALE)


def normalize_locale(value: str | None) -> Locale | None:
    """Renvoie ``en``/``fr`` pour une étiquette de langue, sinon ``None``."""
    if not value:
        return None
    match = _TAG.match(value.strip().lower())
    if not match:
        return None
    tag = match.group(0)
    return tag if tag in SUPPORTED else None  # type: ignore[return-value]


def locale_from_header(header: str | None) -> Locale | None:
    """Choisit la première langue supportée d'un en-tête ``Accept-Language``."""
    if not header:
        return None
    for part in header.split(","):
        language = normalize_locale(part.split(";")[0])
        if language:
            return language
    return None


def get_locale() -> Locale:
    return normalize_locale(_current.get()) or DEFAULT_LOCALE  # type: ignore[return-value]


def set_locale(locale: str | None) -> Token[str]:
    return _current.set(normalize_locale(locale) or DEFAULT_LOCALE)


def reset_locale(token: Token[str]) -> None:
    _current.reset(token)


@contextmanager
def locale_scope(locale: str | None) -> Iterator[None]:
    token = set_locale(locale)
    try:
        yield
    finally:
        reset_locale(token)


def tr(key: str, **params: Any) -> str:
    """Traduit une clé selon la langue courante (anglais par défaut)."""
    locale = get_locale()
    template = MESSAGES[locale].get(key) or MESSAGES[DEFAULT_LOCALE].get(key) or key
    if not params:
        return template
    try:
        return template.format(**params)
    except (KeyError, IndexError, ValueError):
        return template


def get_ui_language(conn: Any) -> Locale:
    row = conn.execute(
        "SELECT value FROM app_settings WHERE key = ?", (UI_LANGUAGE_KEY,)
    ).fetchone()
    if row is None:
        return DEFAULT_LOCALE
    return normalize_locale(row[0] if not isinstance(row, dict) else row["value"]) or DEFAULT_LOCALE


def set_ui_language(conn: Any, locale: str | None) -> Locale:
    language = normalize_locale(locale) or DEFAULT_LOCALE
    conn.execute(
        """INSERT INTO app_settings (key, value, updated_at)
           VALUES (?, ?, datetime('now'))
           ON CONFLICT(key) DO UPDATE SET value = excluded.value,
             updated_at = excluded.updated_at""",
        (UI_LANGUAGE_KEY, language),
    )
    conn.commit()
    return language
