"""API HTTP de Pehi-Clip.

FastAPI expose les projets, les transcriptions, les passages et les clips ;
en production locale, la même application sert le build React. Les traitements
lourds ne tournent jamais dans une requête : ils passent par la table `jobs`.
"""

from __future__ import annotations

import json
import logging
import mimetypes
import re
import shutil
import subprocess
import time
import uuid
from collections.abc import Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import (
    FileResponse,
    JSONResponse,
    RedirectResponse,
    Response,
    StreamingResponse,
)

from . import __version__, ai_config, i18n, jobs, publications, repo, subtitle_editing
from .ai import AiClient
from .config import Settings
from .db import connect, init_db
from .errors import AiError, MediaError, PehiError, RenderError
from .lyrics import audio as lyric_audio_mod
from .lyrics import timeline as lyric_timeline_mod
from .lyrics.models import LyricsScript as LyricScriptModel
from .lyrics.presets import DEFAULT_STYLE as LYRIC_DEFAULT_STYLE
from .lyrics.presets import (
    LYRIC_FORMATS,
    LYRIC_FPS,
)
from .lyrics.presets import STYLE_PRESETS as LYRIC_STYLES
from .lyrics.presets import format_catalog as lyric_format_catalog
from .lyrics.presets import style_catalog as lyric_style_catalog
from .models import Segment
from .motion import assets as motion_assets
from .motion import autoresources as motion_autoresources
from .motion import context as motion_context_mod
from .motion import models as motion_models
from .motion import resources as motion_resources
from .motion.catalog import (
    FPS_OPTIONS,
    format_catalog,
    ground_catalog,
    template_catalog,
    transition_catalog,
)
from .motion.fonts import family_catalog as motion_font_catalog
from .motion.palettes import PALETTES as MOTION_PALETTES
from .motion.palettes import palette_catalog
from .pipeline.ingest import ffprobe, grab_poster
from .pipeline.reframe import TARGETS
from .pipeline.subtitles import (
    ANIMATIONS,
    HIGHLIGHTS,
    POSITIONS,
    PRESETS,
    preset_catalog,
)
from .pipeline.transcribe import probe_model
from .schemas import (
    REFRAMES,
    AiSettingsPatch,
    AutoResourcesRequest,
    BrandKitApply,
    BrandKitCreate,
    BrandKitPatch,
    ClipCreate,
    ClipPatch,
    LanguagePatch,
    LyricPatch,
    MomentPatch,
    MotionCreate,
    MotionPatch,
    MotionPlanRequest,
    MotionProviderSettingsPatch,
    PublicationCreate,
    ResourceImport,
    SubtitlesPatch,
    TiktokSettingsPatch,
    UrlAssetImport,
    YoutubeSettingsPatch,
)
from .util import fmt_timecode, free_disk_gb, to_utc_iso
from .worker import start_worker_thread

log = logging.getLogger("pehi.api")

VIDEO_SUFFIXES = {
    ".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi", ".flv",
    ".ts", ".mts", ".m2ts", ".mpg", ".mpeg", ".wmv",
}
AUDIO_SUFFIXES = {".mp3", ".m4a", ".wav", ".aac", ".ogg", ".flac", ".opus"}
LOGO_SUFFIXES = {".svg": "image/svg+xml", ".png": "image/png"}
ASSET_SUFFIXES = motion_assets.ASSET_SUFFIXES
CHUNK = 1024 * 1024


def _root() -> Path:
    return Path(__file__).resolve().parents[2]


def _dist_dir() -> Path:
    """Build React : embarqué dans le wheel (pehi/web) ou dans le dépôt."""
    packaged = Path(__file__).resolve().parent / "web"
    if (packaged / "index.html").is_file():
        return packaged
    return _root() / "web" / "dist"


def _unlink(value: str | Path | None) -> None:
    if not value:
        return
    Path(value).unlink(missing_ok=True)


def _safe_url_name(url: str) -> str:
    parsed = urlparse(url)
    name = Path(parsed.path).stem.replace("-", " ").replace("_", " ").strip()
    return name[:80] or parsed.netloc or i18n.tr("api.default_project_title")


def _range_response(path: Path, request: Request) -> Any:
    if not path.is_file():
        raise HTTPException(404, i18n.tr("api.file_not_found"))
    size = path.stat().st_size
    media_type = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "no-store"}
    raw_range = (request.headers.get("range") or "").strip()
    match = re.fullmatch(r"bytes=(\d*)-(\d*)", raw_range)
    if not raw_range or match is None:
        return FileResponse(path, media_type=media_type, headers=headers)

    start_raw, end_raw = match.groups()
    if start_raw == "" and end_raw == "":
        return JSONResponse(
            {"detail": i18n.tr("api.invalid_range")}, status_code=416, headers={"Content-Range": f"bytes */{size}"}
        )
    if start_raw == "":
        length = int(end_raw)
        start = max(0, size - length)
        end = size - 1
    else:
        start = int(start_raw)
        end = int(end_raw) if end_raw else size - 1
    end = min(end, size - 1)
    if start >= size or start > end:
        return JSONResponse(
            {"detail": i18n.tr("api.range_outside")},
            status_code=416,
            headers={"Content-Range": f"bytes */{size}"},
        )
    length = end - start + 1
    headers.update(
        {
            "Content-Range": f"bytes {start}-{end}/{size}",
            "Content-Length": str(length),
        }
    )

    def iterator() -> Iterator[bytes]:
        with path.open("rb") as handle:
            handle.seek(start)
            remaining = length
            while remaining > 0:
                chunk = handle.read(min(CHUNK, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
                yield chunk

    return StreamingResponse(iterator(), status_code=206, media_type=media_type, headers=headers)


def create_app(
    settings: Settings | None = None, *, start_worker: bool = False
) -> FastAPI:
    settings = settings or Settings()
    settings.ensure_dirs()
    init_db(settings.db_path)
    if settings.pehi_lang:
        i18n.set_locale(settings.pehi_lang)
    else:
        i18n.set_locale(i18n.DEFAULT_LOCALE)
    log.info("base %s — IA %s", settings.db_path, settings.ai_provider)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        stop = None
        if start_worker:
            _, stop = start_worker_thread(settings)
        yield
        if stop is not None:
            stop.set()

    app = FastAPI(
        title="Pehi-Clip",
        version=__version__,
        description=i18n.tr("api.description"),
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.probe = {"at": 0.0, "value": None}
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:8720",
            "http://127.0.0.1:8720",
        ],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def _locale_middleware(request: Request, call_next):
        """Chaque requête parle la langue annoncée par le client."""
        locale = i18n.locale_from_header(request.headers.get("accept-language"))
        token = i18n.set_locale(locale) if locale else None
        try:
            return await call_next(request)
        finally:
            if token is not None:
                i18n.reset_locale(token)

    def get_conn():
        conn = connect(settings.db_path, check_same_thread=False)
        try:
            yield conn
        finally:
            conn.close()

    @app.exception_handler(PehiError)
    async def _pehi_error(_: Request, exc: PehiError) -> JSONResponse:
        log.warning("erreur métier : %s", exc)
        return JSONResponse({"detail": str(exc)}, status_code=400)

    # ------------------------------------------------------------- sérialiseurs
    def project_out(project: dict) -> dict:
        data = dict(project)
        project_id = data["id"]
        data["video_url"] = (
            f"/api/projects/{project_id}/video" if data.get("source_path") else ""
        )
        data["poster_url"] = (
            f"/api/projects/{project_id}/poster" if data.get("poster_path") else ""
        )
        data["duration_clock"] = fmt_timecode(data.get("duration") or 0)
        return data

    def moment_out(moment: dict) -> dict:
        data = dict(moment)
        data["poster_url"] = f"/api/moments/{data['id']}/poster"
        data["start_clock"] = fmt_timecode(data["start_time"])
        data["end_clock"] = fmt_timecode(data["end_time"])
        data["duration"] = round(data["end_time"] - data["start_time"], 2)
        return data

    def clip_out(clip: dict) -> dict:
        data = dict(clip)
        ready = data.get("status") == "ready" and data.get("output_path")
        data["output_url"] = f"/api/clips/{data['id']}/file" if ready else ""
        data["poster_url"] = (
            f"/api/clips/{data['id']}/poster" if data.get("poster_path") else ""
        )
        data["duration"] = round(data["end_time"] - data["start_time"], 2)
        data["start_clock"] = fmt_timecode(data["start_time"])
        data["end_clock"] = fmt_timecode(data["end_time"])
        return data

    def motion_out(film: dict) -> dict:
        data = dict(film)
        raw_script = data.get("script") or ""
        script_data = None
        total = 0.0
        if raw_script:
            try:
                script = (
                    motion_models.MotionScript.model_validate_json(raw_script)
                    if isinstance(raw_script, str)
                    else motion_models.MotionScript.model_validate(raw_script)
                )
                script_data = script.model_dump()
                total = script.total_duration
            except Exception:
                script_data = None
        data["script"] = script_data
        data["total_duration"] = round(total, 2)
        raw_brand = film.get("brand") or "{}"
        try:
            brand_data = (
                json.loads(raw_brand) if isinstance(raw_brand, str) else dict(raw_brand)
            )
        except Exception:
            brand_data = {}
        data["brand"] = brand_data if isinstance(brand_data, dict) else {}
        data["has_audio"] = bool(film.get("audio_path"))
        data["audio_url"] = f"/api/motion/{data['id']}/audio" if data["has_audio"] else ""
        data.pop("audio_path", None)
        data["has_logo"] = bool(film.get("logo_path"))
        data["logo_url"] = f"/api/motion/{data['id']}/logo" if data["has_logo"] else ""
        data.pop("logo_path", None)
        ready = data.get("status") == "ready" and data.get("output_path")
        data["output_url"] = f"/api/motion/{data['id']}/file" if ready else ""
        data["poster_url"] = (
            f"/api/motion/{data['id']}/poster" if data.get("poster_path") else ""
        )
        data.pop("output_path", None)
        data.pop("poster_path", None)
        return data

    def lyric_out(row: dict) -> dict:
        data = dict(row)
        raw_script = data.get("script") or ""
        script_data = None
        line_count = 0
        word_count = 0
        if raw_script:
            try:
                script = (
                    LyricScriptModel.model_validate_json(raw_script)
                    if isinstance(raw_script, str)
                    else LyricScriptModel.model_validate(raw_script)
                )
                script_data = script.model_dump()
                line_count = len(script.lines)
                word_count = script.total_words
            except Exception:
                script_data = None
        data["script"] = script_data
        data["line_count"] = line_count
        data["word_count"] = word_count
        total_duration = float(row.get("duration_s") or 0.0)
        raw_sequences = row.get("sequences") or "[]"
        try:
            parsed_sequences = (
                json.loads(raw_sequences) if isinstance(raw_sequences, str) else raw_sequences
            )
        except Exception:
            parsed_sequences = []
        sequences = lyric_timeline_mod.normalize_sequences(parsed_sequences, total_duration)
        data["sequences"] = sequences
        data["has_sequences"] = bool(sequences)
        data["render_duration"] = lyric_timeline_mod.sequences_duration(
            sequences, total_duration
        )
        has_audio = bool(row.get("audio_path"))
        data["has_audio"] = has_audio
        data["audio_url"] = f"/api/lyrics/{data['id']}/audio" if has_audio else ""
        ready = data.get("status") == "ready" and row.get("output_path")
        data["output_url"] = f"/api/lyrics/{data['id']}/file" if ready else ""
        data["poster_url"] = (
            f"/api/lyrics/{data['id']}/poster" if row.get("poster_path") else ""
        )
        for key in ("source_path", "audio_path", "output_path", "poster_path"):
            data.pop(key, None)
        return data

    def motion_asset_out(asset: dict) -> dict:
        data = dict(asset)
        data["url"] = f"/api/motion/{data['motion_id']}/assets/{data['id']}"
        data.pop("path", None)
        data.pop("filename", None)
        return data

    def brand_kit_out(kit: dict) -> dict:
        data = dict(kit)
        for key in ("brand", "palette"):
            raw = data.get(key)
            try:
                data[key] = json.loads(raw) if isinstance(raw, str) else (raw or {})
            except Exception:
                data[key] = {}
        data["logo_url"] = (
            f"/api/brand-kits/{data['id']}/logo" if data.get("logo_path") else ""
        )
        data.pop("logo_path", None)
        return data

    def _copy_kit_logo(settings_arg: Settings, kit: dict, motion_id: str) -> str:
        source = Path(str(kit.get("logo_path") or ""))
        if not source.is_file():
            return ""
        suffix = source.suffix.lower() or ".png"
        folder = settings_arg.motion_dir / motion_id
        folder.mkdir(parents=True, exist_ok=True)
        destination = folder / f"logo{suffix}"
        shutil.copy2(source, destination)
        return str(destination)

    def _apply_kit_to_film(conn, film: dict, kit: dict) -> dict:
        updates: dict[str, Any] = {
            "brand": kit.get("brand") or "{}",
            "brand_kit_id": kit.get("id") or "",
            "error": "",
        }
        new_logo = _copy_kit_logo(settings, kit, film["id"])
        if new_logo:
            old = film.get("logo_path") or ""
            if old and Path(old) != Path(new_logo):
                _unlink(old)
            updates["logo_path"] = new_logo
        raw_script = str(film.get("script") or "").strip()
        if raw_script:
            try:
                script = motion_models.MotionScript.model_validate_json(raw_script)
                data = script.model_dump()
                raw_palette = kit.get("palette")
                try:
                    palette_dict = (
                        json.loads(raw_palette)
                        if isinstance(raw_palette, str)
                        else raw_palette
                    )
                except Exception:
                    palette_dict = None
                if palette_dict:
                    data["palette"] = motion_models.MotionPalette.model_validate(
                        palette_dict
                    ).model_dump()
                if kit.get("font") in ("inter", "geist"):
                    data["font"] = kit["font"]
                updates["script"] = motion_models.MotionScript.model_validate(data).model_dump()
            except Exception:
                pass
        if film["status"] == "ready":
            updates.update(status="planned", stage="", progress=0.0)
        repo.update_motion_film(conn, film["id"], **updates)
        return repo.get_motion_film(conn, film["id"]) or film

    def publication_out(publication: dict) -> dict:
        data = dict(publication)
        data["tags"] = list(data.get("tags") or [])
        data["platform"] = data.get("platform") or "youtube"
        return data

    def require_project(conn, project_id: str) -> dict:
        project = repo.get_project(conn, project_id)
        if project is None:
            raise HTTPException(404, i18n.tr("api.project_not_found"))
        return project

    def require_clip(conn, clip_id: str) -> dict:
        clip = repo.get_clip(conn, clip_id)
        if clip is None:
            raise HTTPException(404, i18n.tr("api.clip_not_found"))
        return clip

    def require_motion(conn, motion_id: str) -> dict:
        film = repo.get_motion_film(conn, motion_id)
        if film is None:
            raise HTTPException(404, i18n.tr("api.motion_not_found"))
        return film

    def require_lyric(conn, lyric_id: str) -> dict:
        row = repo.get_lyric_video(conn, lyric_id)
        if row is None:
            raise HTTPException(404, i18n.tr("api.lyric_not_found"))
        return row

    def clip_segments(conn, project_id: str) -> list[Segment]:
        return [
            Segment(
                idx=row["idx"],
                start=row["start_time"],
                end=row["end_time"],
                text=row["text"],
                words=row["words"],
                speaker_id=row.get("speaker_id") or "",
            )
            for row in repo.get_segments(conn, project_id)
        ]

    def clip_subtitle_state(conn, clip: dict) -> dict:
        project = require_project(conn, clip["project_id"])
        style = clip.get("style") or {}
        return subtitle_editing.clip_subtitles(
            clip_segments(conn, project["id"]),
            start=float(clip["start_time"]),
            end=float(clip["end_time"]),
            preset=str(style.get("subtitle_preset") or settings.subtitle_preset),
            style_overrides=style.get("subtitle_style") or {},
            edits=repo.list_subtitle_edits(conn, clip["id"]),
        )

    # ------------------------------------------------------------------ santé
    @app.get("/api/health")
    def health(conn=Depends(get_conn)) -> dict:
        ai = ai_config.describe(settings, conn)
        return {
            "ok": True,
            "version": __version__,
            "ffmpeg": bool(shutil.which("ffmpeg")),
            "ai": {
                "provider": ai["provider"],
                "model": ai["model"],
                "configured": ai["configured"],
            },
            "whisper": probe_model(settings),
            "disk_free_gb": round(free_disk_gb(settings.data_dir), 1),
            "web_built": (_dist_dir() / "index.html").is_file(),
        }

    @app.get("/api/settings")
    def read_settings(conn=Depends(get_conn)) -> dict:
        ai = ai_config.describe(settings, conn)
        ai["allow_url_import"] = settings.allow_url_import
        return {
            "ai": ai,
            "language": i18n.get_ui_language(conn),
            "publications": {
                "youtube": publications.describe(settings, conn),
                "tiktok": publications.describe_tiktok(settings, conn),
            },
            "whisper": probe_model(settings),
            "aspects": list(TARGETS),
            "reframes": list(REFRAMES),
            "subtitle_presets": sorted(PRESETS),
            "subtitle_presets_detail": preset_catalog(),
            "subtitle_animations": list(ANIMATIONS),
            "subtitle_highlights": list(HIGHLIGHTS),
            "subtitle_positions": list(POSITIONS),
            "clip_min_s": settings.clip_min_s,
            "clip_max_s": settings.clip_max_s,
            "max_moments": settings.max_moments,
            "data_dir": str(settings.data_dir.resolve()),
            "defaults": {
                "aspect": "9:16",
                "reframe": "auto",
                "subtitle_preset": settings.subtitle_preset,
                "font": settings.font_family,
            },
            "motion": {
                "formats": format_catalog(),
                "fps": list(FPS_OPTIONS),
                "palettes": [
                    {**item, "label": i18n.tr(f"motion.palette.{item['id']}.label")}
                    for item in palette_catalog()
                ],
                "templates": template_catalog(),
                "transitions": transition_catalog(),
                "grounds": ground_catalog(),
                "fonts": motion_font_catalog(),
                "defaults": {
                    "format": "16:9",
                    "fps": settings.motion_fps if settings.motion_fps in FPS_OPTIONS else 30,
                    "duration_s": settings.motion_default_duration_s,
                    "min_duration_s": settings.motion_min_duration_s,
                    "max_duration_s": settings.motion_max_duration_s,
                    "min_scene_s": 0.5,
                    "max_scene_s": 12.0,
                    "max_scenes": 12,
                },
                "max_audio_mb": settings.motion_audio_max_mb,
                "asset_max_mb": settings.motion_asset_max_mb,
                "providers": motion_resources.provider_catalog(settings, conn),
                "resources_enabled": True,
            },
            "lyrics": {
                "styles": lyric_style_catalog(),
                "formats": lyric_format_catalog(),
                "fps": list(LYRIC_FPS),
                "defaults": {
                    "style": LYRIC_DEFAULT_STYLE,
                    "format": "9:16",
                    "fps": settings.lyrics_fps if settings.lyrics_fps in LYRIC_FPS else 30,
                },
                "max_audio_mb": settings.lyrics_max_audio_mb,
                "max_duration_s": settings.lyrics_max_duration_s,
            },
        }

    @app.put("/api/settings/language")
    def update_language(body: LanguagePatch, conn=Depends(get_conn)) -> dict:
        """Enregistre la langue de l'interface pour le worker et la CLI."""
        return {"language": i18n.set_ui_language(conn, body.language)}

    @app.put("/api/settings/ai")
    def update_ai(body: AiSettingsPatch, conn=Depends(get_conn)) -> dict:
        """Enregistre fournisseur / modèle / URL / clé. La clé n'est jamais renvoyée."""
        if not body.provider:
            raise HTTPException(400, i18n.tr("api.provider_required"))
        config = ai_config.save(
            settings,
            conn,
            provider=body.provider,
            model=body.model,
            base_url=body.base_url,
            api_key=body.api_key,
            clear_api_key=body.clear_api_key,
        )
        app.state.probe = {"at": 0.0, "value": None}
        return {
            "ai": ai_config.describe(settings, conn),
            "effective": {
                "provider": config.provider,
                "model": config.model,
                "base_url": config.base_url,
            },
        }

    @app.delete("/api/settings/ai")
    def reset_ai(conn=Depends(get_conn)) -> dict:
        """Revient à la configuration du `.env`."""
        ai_config.reset(conn)
        app.state.probe = {"at": 0.0, "value": None}
        return {"ai": ai_config.describe(settings, conn)}

    @app.put("/api/settings/youtube")
    def update_youtube(body: YoutubeSettingsPatch, conn=Depends(get_conn)) -> dict:
        """Enregistre le client OAuth Google. Le secret n'est jamais renvoyé."""
        publications.save_config(
            settings,
            conn,
            client_id=body.client_id,
            client_secret=body.client_secret,
            clear_secret=body.clear_client_secret,
        )
        return {"youtube": publications.describe(settings, conn)}

    @app.delete("/api/settings/youtube")
    def reset_youtube(forget: bool = False, conn=Depends(get_conn)) -> dict:
        """Déconnecte le compte ; `forget=true` oublie aussi le client OAuth."""
        publications.disconnect(conn, forget_config=forget)
        return {"youtube": publications.describe(settings, conn)}

    @app.get("/api/oauth/youtube/start")
    def youtube_start(conn=Depends(get_conn)) -> dict:
        """Renvoie l'URL de consentement Google (l'interface y redirige)."""
        return {"url": publications.start_auth(settings, conn)}

    @app.get("/api/oauth/youtube/callback")
    def youtube_callback(
        state: str = "",
        code: str = "",
        error: str = "",
        conn=Depends(get_conn),
    ) -> Any:
        """Retour de Google : échange le code, stocke les jetons, revient à l'UI."""
        if error:
            return RedirectResponse(
                f"/settings?youtube=error&message={quote(i18n.tr('api.youtube_auth_failed', error=error))}", status_code=302
            )
        try:
            info = publications.handle_callback(settings, conn, state=state, code=code)
        except PehiError as exc:
            log.warning("connexion YouTube refusée : %s", exc)
            return RedirectResponse(
                f"/settings?youtube=error&message={quote(str(exc))}", status_code=302
            )
        channel = str(info.get("channel_title") or "")
        suffix = f"&channel={quote(channel)}" if channel else ""
        return RedirectResponse(
            f"/settings?youtube=connected{suffix}", status_code=302
        )

    @app.put("/api/settings/tiktok")
    def update_tiktok(body: TiktokSettingsPatch, conn=Depends(get_conn)) -> dict:
        """Enregistre le client TikTok. Le secret n'est jamais renvoyé."""
        publications.save_tiktok_config(
            settings,
            conn,
            client_key=body.client_key,
            client_secret=body.client_secret,
            clear_secret=body.clear_client_secret,
        )
        return {"tiktok": publications.describe_tiktok(settings, conn)}

    @app.delete("/api/settings/tiktok")
    def reset_tiktok(forget: bool = False, conn=Depends(get_conn)) -> dict:
        """Déconnecte le compte ; `forget=true` oublie aussi le client TikTok."""
        publications.disconnect_tiktok(conn, forget_config=forget)
        return {"tiktok": publications.describe_tiktok(settings, conn)}

    @app.get("/api/oauth/tiktok/start")
    def tiktok_start(conn=Depends(get_conn)) -> dict:
        """Renvoie l'URL de consentement TikTok (PKCE), l'interface y redirige."""
        return {"url": publications.start_tiktok_auth(settings, conn)}

    @app.get("/api/oauth/tiktok/callback")
    def tiktok_callback(
        state: str = "",
        code: str = "",
        error: str = "",
        error_description: str = "",
        conn=Depends(get_conn),
    ) -> Any:
        """Retour de TikTok : échange le code + PKCE, stocke les jetons."""
        failure = error_description or error
        if failure:
            return RedirectResponse(
                f"/settings?tiktok=error&message={quote(i18n.tr('api.tiktok_auth_failed', error=failure))}", status_code=302
            )
        try:
            info = publications.handle_tiktok_callback(
                settings, conn, state=state, code=code
            )
        except PehiError as exc:
            log.warning("connexion TikTok refusée : %s", exc)
            return RedirectResponse(
                f"/settings?tiktok=error&message={quote(str(exc))}", status_code=302
            )
        account = str(info.get("display_name") or info.get("username") or "")
        suffix = f"&channel={quote(account)}" if account else ""
        return RedirectResponse(f"/settings?tiktok=connected{suffix}", status_code=302)

    @app.post("/api/settings/ai/test")
    def test_ai(
        body: AiSettingsPatch | None = None, conn=Depends(get_conn)
    ) -> dict:
        """Teste les valeurs du formulaire sans les enregistrer."""
        overrides = body.model_dump(exclude_none=True) if body else {}
        config = ai_config.candidate(settings, conn, overrides)
        probe = AiClient(settings, config).probe()
        return {
            "ok": bool(probe.get("ok")),
            "detail": str(probe.get("detail") or ""),
            "provider": config.provider,
            "model": config.model,
        }

    @app.post("/api/settings/ai/models")
    def ai_models(
        body: AiSettingsPatch | None = None, conn=Depends(get_conn)
    ) -> dict:
        """Liste les modèles exposés par l'endpoint (bouton « Charger »)."""
        overrides = body.model_dump(exclude_none=True) if body else {}
        config = ai_config.candidate(settings, conn, overrides)
        models = AiClient(settings, config).list_models()
        return {"models": models, "provider": config.provider}

    @app.get("/api/doctor")
    def doctor(force: bool = False, conn=Depends(get_conn)) -> dict:
        stamp = time.time()
        cached = app.state.probe
        if not force and cached["value"] and stamp - cached["at"] < 60:
            return cached["value"]
        ai = ai_config.describe(settings, conn)
        try:
            probe = AiClient(settings, ai_config.resolve(settings, conn)).probe()
        except PehiError as exc:
            probe = {
                "ok": False,
                "provider": ai["provider"],
                "model": ai["model"],
                "detail": str(exc),
            }
        ai_view = {
            **ai,
            "ok": bool(probe.get("ok")),
            "detail": str(probe.get("detail") or ai.get("error") or ""),
        }
        checks = [
            {
                "label": "ffmpeg",
                "ok": bool(shutil.which("ffmpeg")),
                "detail": _version("ffmpeg"),
            },
            {
                "label": "ffprobe",
                "ok": bool(shutil.which("ffprobe")),
                "detail": _version("ffprobe"),
            },
            {
                "label": i18n.tr("doctor.ai", provider=ai_view["provider"]),
                "ok": bool(ai_view["ok"]),
                "detail": str(ai_view["detail"] or ai_view.get("model") or ""),
            },
            {
                "label": i18n.tr("doctor.whisper", model=settings.whisper_model),
                "ok": True,
                "detail": (
                    i18n.tr("doctor.downloaded", size=probe_model(settings)["size_mb"])
                    if probe_model(settings)["downloaded"]
                    else i18n.tr("doctor.first_use")
                ),
            },
            {
                "label": i18n.tr("doctor.disk"),
                "ok": free_disk_gb(settings.data_dir) > 0.6,
                "detail": i18n.tr("doctor.free", gb=free_disk_gb(settings.data_dir)),
            },
        ]
        value = {"ok": all(item["ok"] for item in checks), "checks": checks, "ai": ai_view}
        app.state.probe = {"at": stamp, "value": value}
        return value

    # ----------------------------------------------------------------- projets
    @app.get("/api/projects")
    def list_projects(conn=Depends(get_conn)) -> dict:
        projects = [project_out(item) for item in repo.list_projects(conn)]
        return {"projects": projects, "stats": repo.stats(conn)}

    @app.post("/api/projects", status_code=201)
    async def create_project(
        title: str = Form(""),
        source_url: str = Form(""),
        language: str = Form("fr"),
        file: UploadFile | None = File(default=None),
        conn=Depends(get_conn),
    ) -> dict:
        has_file = file is not None and bool(file.filename)
        if has_file == bool(source_url.strip()):
            raise HTTPException(400, i18n.tr("api.import_single"))
        if source_url and not settings.allow_url_import:
            raise HTTPException(400, i18n.tr("api.url_import_disabled"))
        if free_disk_gb(settings.data_dir) < 1.2:
            raise HTTPException(400, i18n.tr("api.disk_low"))

        clean_language = (language or settings.language or "").strip()[:8] or "fr"
        if has_file:
            assert file is not None
            suffix = Path(file.filename or "").suffix.lower()
            if suffix not in VIDEO_SUFFIXES:
                raise HTTPException(
                    400,
                    i18n.tr("api.unsupported_format", suffix=suffix or "?"),
                )
            fallback_title = Path(file.filename or i18n.tr("api.default_video_title")).stem.replace(
                "_", " "
            ).strip()
        else:
            parsed = urlparse(source_url.strip())
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                raise HTTPException(400, i18n.tr("api.invalid_url"))
            fallback_title = _safe_url_name(source_url)

        project = repo.create_project(
            conn,
            title=(title.strip() or fallback_title or i18n.tr("api.default_project_title"))[:120],
            source_kind="file" if has_file else "url",
            source_url=source_url.strip(),
            language=clean_language,
        )
        if project is None:  # pragma: no cover - sqlite improbable
            raise HTTPException(500, i18n.tr("api.project_create_failed"))

        if has_file:
            assert file is not None
            suffix = Path(file.filename or "").suffix.lower()
            destination = settings.media_dir / project["id"] / f"source{suffix}"
            destination.parent.mkdir(parents=True, exist_ok=True)
            try:
                written = 0
                with destination.open("wb") as handle:
                    while chunk := await file.read(4 * CHUNK):
                        handle.write(chunk)
                        written += len(chunk)
                await file.close()
                if written == 0:
                    raise HTTPException(400, i18n.tr("api.empty_file"))
                repo.update_project(conn, project["id"], source_path=str(destination))
            except Exception:
                repo.delete_project(conn, project["id"])
                shutil.rmtree(destination.parent, ignore_errors=True)
                raise

        job = jobs.enqueue(conn, kind="analyze", project_id=project["id"])
        project = repo.get_project(conn, project["id"])
        return {"project": project_out(project), "job": job}

    @app.get("/api/projects/{project_id}")
    def get_project(project_id: str, conn=Depends(get_conn)) -> dict:
        project = require_project(conn, project_id)
        job = jobs.active_job(conn, project_id) or jobs.latest_job(conn, project_id)
        return {
            "project": project_out(project),
            "moments": [moment_out(item) for item in repo.list_moments(conn, project_id)],
            "clips": [clip_out(item) for item in repo.list_clips(conn, project_id)],
            "job": job,
        }

    @app.delete("/api/projects/{project_id}")
    def delete_project(project_id: str, conn=Depends(get_conn)) -> dict:
        require_project(conn, project_id)
        clips = repo.list_clips(conn, project_id)
        for clip in clips:
            _unlink(clip.get("output_path"))
            _unlink(clip.get("poster_path"))
            _unlink(settings.clips_dir / f"{clip['id']}.ass")
        repo.delete_project(conn, project_id)
        shutil.rmtree(settings.media_dir / project_id, ignore_errors=True)
        return {"ok": True}

    @app.post("/api/projects/{project_id}/analyze")
    def relaunch_analysis(project_id: str, conn=Depends(get_conn)) -> dict:
        project = require_project(conn, project_id)
        if jobs.active_job(conn, project_id):
            raise HTTPException(409, i18n.tr("api.analysis_in_progress"))
        repo.set_progress(
            conn, project_id, status="queued",
            stage=i18n.tr("api.pending_analysis"),
            progress=0.0,
            error="",
        )
        job = jobs.enqueue(conn, kind="analyze", project_id=project_id)
        return {"project": project_out(repo.get_project(conn, project_id) or project), "job": job}

    @app.get("/api/projects/{project_id}/transcript")
    def transcript(
        project_id: str,
        offset: int = 0,
        limit: int = 400,
        conn=Depends(get_conn),
    ) -> dict:
        require_project(conn, project_id)
        rows = conn.execute(
            """SELECT COUNT(*) AS total FROM transcript_segments WHERE project_id = ?""",
            (project_id,),
        ).fetchone()
        segments = conn.execute(
            """SELECT idx, start_time, end_time, text, speaker_id
               FROM transcript_segments WHERE project_id = ?
               ORDER BY idx LIMIT ? OFFSET ?""",
            (project_id, max(1, min(2000, limit)), max(0, offset)),
        ).fetchall()
        return {
            "total": int(rows["total"] if rows else 0),
            "segments": [
                {
                    **dict(row),
                    "start_clock": fmt_timecode(row["start_time"]),
                    "end_clock": fmt_timecode(row["end_time"]),
                }
                for row in segments
            ],
        }

    @app.get("/api/projects/{project_id}/video")
    def project_video(project_id: str, request: Request, conn=Depends(get_conn)) -> Any:
        project = require_project(conn, project_id)
        path = Path(project.get("source_path") or "")
        if not path.is_file():
            raise HTTPException(404, i18n.tr("api.source_missing"))
        return _range_response(path, request)

    @app.get("/api/projects/{project_id}/poster")
    def project_poster(project_id: str, conn=Depends(get_conn)) -> Any:
        project = require_project(conn, project_id)
        path = Path(project.get("poster_path") or "")
        if not path.is_file():
            video = Path(project.get("source_path") or "")
            if not video.is_file():
                raise HTTPException(404, i18n.tr("api.no_image"))
            path = grab_poster(video, settings.cache_dir / f"project-{project_id}.jpg", at=1.0)
        return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=3600"})

    # ------------------------------------------------------------------ moments
    @app.patch("/api/moments/{moment_id}")
    def patch_moment(moment_id: str, body: MomentPatch, conn=Depends(get_conn)) -> dict:
        moment = repo.get_moment(conn, moment_id)
        if moment is None:
            raise HTTPException(404, i18n.tr("api.moment_not_found"))
        fields = body.model_dump(exclude_unset=True, exclude_none=True)
        if "start_time" in fields or "end_time" in fields:
            project = require_project(conn, moment["project_id"])
            duration = float(project.get("duration") or 0)
            start = float(fields.get("start_time", moment["start_time"]))
            end = float(fields.get("end_time", moment["end_time"]))
            if duration and (start < 0 or end > duration + 0.5):
                raise HTTPException(400, i18n.tr("api.timecodes_out_of_range"))
            if end - start < 1.0:
                raise HTTPException(400, i18n.tr("api.moment_too_short"))
            if end - start > settings.clip_hard_max_s:
                raise HTTPException(
                    400,
                    i18n.tr("api.moment_too_long", max=f"{settings.clip_max_s:.0f}"),
                )
        repo.update_moment(conn, moment_id, **fields)
        return moment_out(repo.get_moment(conn, moment_id) or moment)

    @app.get("/api/moments/{moment_id}/poster")
    def moment_poster(moment_id: str, conn=Depends(get_conn)) -> Any:
        moment = repo.get_moment(conn, moment_id)
        if moment is None:
            raise HTTPException(404, i18n.tr("api.moment_not_found"))
        project = require_project(conn, moment["project_id"])
        path = settings.posters_cache_dir / f"{moment_id}.jpg"
        if not path.is_file():
            video = Path(project.get("source_path") or "")
            if not video.is_file():
                raise HTTPException(404, i18n.tr("api.source_missing"))
            grab_poster(video, path, at=float(moment["start_time"]) + 0.2)
        return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=86400"})

    # -------------------------------------------------------------------- clips
    @app.post("/api/projects/{project_id}/clips", status_code=201)
    def create_clip(
        project_id: str, body: ClipCreate, conn=Depends(get_conn)
    ) -> dict:
        project = require_project(conn, project_id)
        moment = repo.get_moment(conn, body.moment_id)
        if moment is None or moment["project_id"] != project_id:
            raise HTTPException(404, i18n.tr("api.moment_not_in_project"))
        style: dict[str, Any] = {
            "subtitle_preset": settings.subtitle_preset,
            "progress_bar": True,
            "hook": moment["title"],
            "watermark": "",
        }
        style.update(body.style or {})
        clip = repo.create_clip(
            conn,
            project_id=project_id,
            moment_id=moment["id"],
            title=moment["title"],
            start_time=float(moment["start_time"]),
            end_time=float(moment["end_time"]),
            aspect=body.aspect,
            reframe=body.reframe,
            style=style,
        )
        job = None
        if body.auto_render:
            jobs.cancel_for_clip(conn, clip["id"], kind="render")
            repo.update_clip(conn, clip["id"], status="queued")
            job = jobs.enqueue(
                conn,
                kind="render",
                project_id=project_id,
                clip_id=clip["id"],
                payload={"aspect": body.aspect, "reframe": body.reframe},
            )
        _ = project
        return {"clip": clip_out(repo.get_clip(conn, clip["id"]) or clip), "job": job}

    @app.get("/api/clips")
    def all_clips(limit: int = 100, conn=Depends(get_conn)) -> dict:
        return {"clips": [clip_out(item) for item in repo.list_all_clips(conn, limit)]}

    @app.get("/api/clips/{clip_id}")
    def get_clip(clip_id: str, conn=Depends(get_conn)) -> dict:
        clip = require_clip(conn, clip_id)
        project = require_project(conn, clip["project_id"])
        job = jobs.active_job(conn, clip["project_id"])
        return {
            "clip": clip_out(clip),
            "project": project_out(project),
            "moments": [moment_out(item) for item in repo.list_moments(conn, clip["project_id"])],
            "subtitles": repo.get_subtitles(conn, clip_id),
            "job": job,
        }

    @app.get("/api/clips/{clip_id}/subtitles")
    def get_clip_subtitles(clip_id: str, conn=Depends(get_conn)) -> dict:
        clip = require_clip(conn, clip_id)
        return clip_subtitle_state(conn, clip)

    @app.put("/api/clips/{clip_id}/subtitles")
    def save_clip_subtitles(
        clip_id: str, body: SubtitlesPatch, conn=Depends(get_conn)
    ) -> dict:
        clip = require_clip(conn, clip_id)
        if clip["status"] == "rendering":
            raise HTTPException(409, i18n.tr("api.subtitles_rendering"))

        start = float(clip["start_time"])
        duration = float(clip["end_time"]) - start
        edits: list[dict] = []
        for edit in sorted(body.edits, key=lambda item: item.start):
            if edit.end > duration + 0.01:
                raise HTTPException(400, i18n.tr("api.subtitle_outside_clip"))
            edits.append(
                {
                    "start_time": start + edit.start,
                    "end_time": start + edit.end,
                    "text": edit.text,
                }
            )

        existing = [
            (float(item["start_time"]), float(item["end_time"]), item["text"])
            for item in repo.list_subtitle_edits(conn, clip_id)
        ]
        updated = [(item["start_time"], item["end_time"], item["text"]) for item in edits]
        if existing != updated:
            jobs.cancel_for_clip(conn, clip_id, kind="render")
            repo.replace_subtitle_edits(conn, clip_id, edits)
            repo.update_clip(conn, clip_id, status="draft", error="")

        return clip_subtitle_state(conn, repo.get_clip(conn, clip_id) or clip)

    @app.delete("/api/clips/{clip_id}/subtitles")
    def reset_clip_subtitles(clip_id: str, conn=Depends(get_conn)) -> dict:
        clip = require_clip(conn, clip_id)
        if clip["status"] == "rendering":
            raise HTTPException(409, i18n.tr("api.subtitles_rendering"))
        if repo.list_subtitle_edits(conn, clip_id):
            jobs.cancel_for_clip(conn, clip_id, kind="render")
            repo.delete_subtitle_edits(conn, clip_id)
            repo.update_clip(conn, clip_id, status="draft", error="")
        return clip_subtitle_state(conn, repo.get_clip(conn, clip_id) or clip)

    @app.patch("/api/clips/{clip_id}")
    def patch_clip(clip_id: str, body: ClipPatch, conn=Depends(get_conn)) -> dict:
        clip = require_clip(conn, clip_id)
        fields = body.model_dump(exclude_unset=True, exclude_none=True)
        if not fields:
            return clip_out(clip)
        start = float(fields.get("start_time", clip["start_time"]))
        end = float(fields.get("end_time", clip["end_time"]))
        if end <= start:
            raise HTTPException(400, i18n.tr("api.end_before_start"))
        if end - start < 1.0:
            raise HTTPException(400, i18n.tr("api.clip_too_short"))
        if end - start > settings.clip_hard_max_s:
            raise HTTPException(
                400, i18n.tr("api.clip_too_long", max=f"{settings.clip_max_s:.0f}")
            )
        project = require_project(conn, clip["project_id"])
        duration = float(project.get("duration") or 0)
        if duration and end > duration + 0.5:
            raise HTTPException(400, i18n.tr("api.end_after_video"))
        repo.update_clip(conn, clip_id, **fields)
        if clip["status"] != "rendering":
            repo.update_clip(conn, clip_id, status="draft", error="")
        return clip_out(repo.get_clip(conn, clip_id) or clip)

    @app.post("/api/clips/{clip_id}/render")
    def render_clip(clip_id: str, conn=Depends(get_conn)) -> dict:
        clip = require_clip(conn, clip_id)
        if clip["status"] == "rendering":
            raise HTTPException(409, i18n.tr("api.render_running"))
        jobs.cancel_for_clip(conn, clip_id, kind="render")
        repo.update_clip(conn, clip_id, status="queued", error="")
        job = jobs.enqueue(
            conn,
            kind="render",
            project_id=clip["project_id"],
            clip_id=clip_id,
        )
        return {"clip": clip_out(repo.get_clip(conn, clip_id) or clip), "job": job}

    @app.delete("/api/clips/{clip_id}")
    def delete_clip(clip_id: str, conn=Depends(get_conn)) -> dict:
        clip = require_clip(conn, clip_id)
        _unlink(clip.get("output_path"))
        _unlink(clip.get("poster_path"))
        _unlink(settings.clips_dir / f"{clip_id}.ass")
        jobs.cancel_for_clip(conn, clip_id)
        repo.delete_clip(conn, clip_id)
        return {"ok": True}

    @app.get("/api/clips/{clip_id}/file")
    def clip_file(clip_id: str, request: Request, conn=Depends(get_conn)) -> Any:
        clip = require_clip(conn, clip_id)
        path = Path(clip.get("output_path") or "")
        if clip["status"] != "ready" or not path.is_file():
            raise HTTPException(404, i18n.tr("api.clip_not_rendered"))
        return _range_response(path, request)

    @app.get("/api/clips/{clip_id}/poster")
    def clip_poster(clip_id: str, conn=Depends(get_conn)) -> Any:
        clip = require_clip(conn, clip_id)
        path = Path(clip.get("poster_path") or "")
        if not path.is_file():
            raise HTTPException(404, i18n.tr("api.no_thumbnail"))
        return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=86400"})

    # -------------------------------------------------------------- studio motion
    def _motion_title_from_brief(brief: str) -> str:
        clean = " ".join(brief.split()).strip()
        if len(clean) <= 64:
            return clean or i18n.tr("api.motion_default_title")
        cut = clean[:64].rsplit(" ", 1)[0]
        return (cut or clean[:64]).rstrip(" ,.;:") + "…"

    def _motion_duration_ok(value: float) -> bool:
        return settings.motion_min_duration_s <= float(value) <= settings.motion_max_duration_s

    @app.get("/api/motion")
    def list_motion(limit: int = 100, conn=Depends(get_conn)) -> dict:
        return {
            "films": [motion_out(item) for item in repo.list_motion_films(conn, limit)]
        }

    @app.post("/api/motion", status_code=201)
    def create_motion(body: MotionCreate, conn=Depends(get_conn)) -> dict:
        if not _motion_duration_ok(body.duration_s):
            raise HTTPException(
                400,
                i18n.tr(
                    "schema.motion_bad_duration_range",
                    min=f"{settings.motion_min_duration_s:.0f}",
                    max=f"{settings.motion_max_duration_s:.0f}",
                ),
            )
        if body.palette_id and body.palette_id not in MOTION_PALETTES:
            raise HTTPException(
                400, i18n.tr("schema.motion_unknown_palette", value=body.palette_id)
            )
        if body.source_project_id:
            require_project(conn, body.source_project_id)
        language = (
            (body.language or "").strip().lower()[:8]
            or i18n.get_ui_language(conn)
            or "en"
        )
        kit = None
        if body.brand_kit_id:
            kit = repo.get_brand_kit(conn, body.brand_kit_id)
            if kit is None:
                raise HTTPException(404, i18n.tr("api.brand_kit_not_found"))
        brand_value = (
            body.brand.model_dump()
            if body.brand is not None
            else (kit.get("brand") if kit else "{}")
        )
        film = repo.create_motion_film(
            conn,
            title=(body.title or "").strip()[:120] or _motion_title_from_brief(body.brief),
            brief=body.brief,
            context=body.context,
            language=language,
            format=body.format,
            duration_s=body.duration_s,
            fps=body.fps,
            palette_id=body.palette_id,
            source_project_id=body.source_project_id,
            mode=body.mode,
            brand=brand_value,
            brand_kit_id=body.brand_kit_id,
        )
        if kit is not None:
            logo_path = _copy_kit_logo(settings, kit, film["id"])
            if logo_path:
                repo.update_motion_film(conn, film["id"], logo_path=logo_path)
                film = repo.get_motion_film(conn, film["id"]) or film
        job = None
        if body.auto_plan:
            repo.update_motion_film(
                conn,
                film["id"],
                status="planning",
                stage=i18n.tr("worker.motion_planning"),
                progress=0.02,
                error="",
            )
            job = jobs.enqueue(conn, kind="motion_plan", motion_id=film["id"], payload={})
        film = repo.get_motion_film(conn, film["id"]) or film
        return {"film": motion_out(film), "job": job}

    @app.get("/api/motion/{motion_id}")
    def get_motion(motion_id: str, conn=Depends(get_conn)) -> dict:
        film = require_motion(conn, motion_id)
        job = jobs.active_motion_job(conn, motion_id) or jobs.latest_motion_job(
            conn, motion_id
        )
        return {
            "film": motion_out(film),
            "job": job,
            "assets": [
                motion_asset_out(asset)
                for asset in repo.list_motion_assets(conn, motion_id)
            ],
        }

    @app.patch("/api/motion/{motion_id}")
    def patch_motion(
        motion_id: str, body: MotionPatch, conn=Depends(get_conn)
    ) -> dict:
        film = require_motion(conn, motion_id)
        if film["status"] in ("planning", "rendering"):
            raise HTTPException(409, i18n.tr("api.motion_busy"))
        fields = body.model_dump(exclude_unset=True, exclude_none=True)
        if not fields:
            return motion_out(film)
        if "duration_s" in fields and not _motion_duration_ok(fields["duration_s"]):
            raise HTTPException(
                400,
                i18n.tr(
                    "schema.motion_bad_duration_range",
                    min=f"{settings.motion_min_duration_s:.0f}",
                    max=f"{settings.motion_max_duration_s:.0f}",
                ),
            )
        if "palette_id" in fields and fields["palette_id"] not in ("", *MOTION_PALETTES):
            raise HTTPException(
                400,
                i18n.tr("schema.motion_unknown_palette", value=fields["palette_id"]),
            )
        if "script" in fields:
            try:
                script = motion_models.MotionScript.model_validate(fields["script"])
            except Exception as exc:
                raise HTTPException(
                    422, i18n.tr("motion.script_invalid", detail=str(exc)[:240])
                ) from exc
            if script.total_duration > settings.motion_max_duration_s + 0.01:
                raise HTTPException(
                    400,
                    i18n.tr(
                        "schema.motion_total_too_long",
                        max=f"{settings.motion_max_duration_s:.0f}",
                    ),
                )
            if script.total_duration < settings.motion_min_duration_s - 0.01:
                raise HTTPException(
                    400,
                    i18n.tr(
                        "schema.motion_total_too_short",
                        min=f"{settings.motion_min_duration_s:.0f}",
                    ),
                )
            existing_assets = repo.list_motion_assets(conn, motion_id)
            by_asset_id = {asset["id"]: asset for asset in existing_assets}
            by_asset_name = {asset["name"]: asset for asset in existing_assets}
            for cue in script.audio:
                asset = by_asset_id.get(cue.asset) or by_asset_name.get(cue.asset)
                if asset is None or asset.get("kind") != "audio":
                    raise HTTPException(
                        422,
                        i18n.tr(
                            "schema.motion_audio_asset_unknown", asset=cue.asset
                        ),
                    )
            fields["script"] = script.model_dump()
            if "palette_id" not in fields and script.palette.id in MOTION_PALETTES:
                fields["palette_id"] = script.palette.id
        changed_visual = any(
            key in fields
            for key in ("script", "format", "duration_s", "fps", "brief", "palette_id")
        )
        if changed_visual:
            jobs.cancel_for_motion(conn, motion_id)
            has_script = bool(fields.get("script") or film.get("script"))
            fields.update(
                status="planned" if has_script else "draft",
                error="",
                stage="",
                progress=0.0,
            )
        repo.update_motion_film(conn, motion_id, **fields)
        return motion_out(repo.get_motion_film(conn, motion_id) or film)

    @app.post("/api/motion/{motion_id}/plan")
    def plan_motion(
        motion_id: str,
        body: MotionPlanRequest | None = None,
        conn=Depends(get_conn),
    ) -> dict:
        film = require_motion(conn, motion_id)
        if film["status"] in ("planning", "rendering"):
            raise HTTPException(409, i18n.tr("api.motion_busy"))
        instruction = body.instruction if body is not None else ""
        jobs.cancel_for_motion(conn, motion_id)
        repo.update_motion_film(
            conn,
            motion_id,
            status="planning",
            stage=i18n.tr("worker.motion_planning"),
            progress=0.02,
            error="",
        )
        job = jobs.enqueue(
            conn,
            kind="motion_plan",
            motion_id=motion_id,
            payload={"instruction": instruction},
        )
        return {
            "film": motion_out(repo.get_motion_film(conn, motion_id) or film),
            "job": job,
        }

    @app.post("/api/motion/{motion_id}/render")
    def render_motion(motion_id: str, conn=Depends(get_conn)) -> dict:
        film = require_motion(conn, motion_id)
        if film["status"] in ("planning", "rendering"):
            raise HTTPException(409, i18n.tr("api.motion_busy"))
        raw_script = str(film.get("script") or "").strip()
        if not raw_script:
            raise HTTPException(400, i18n.tr("motion.script_missing"))
        try:
            motion_models.MotionScript.model_validate_json(raw_script)
        except Exception as exc:
            raise HTTPException(
                400, i18n.tr("motion.script_invalid", detail=str(exc)[:240])
            ) from exc
        jobs.cancel_for_motion(conn, motion_id, kind="motion_render")
        repo.update_motion_film(
            conn,
            motion_id,
            status="rendering",
            stage=i18n.tr("worker.motion_queued"),
            progress=0.0,
            error="",
        )
        job = jobs.enqueue(conn, kind="motion_render", motion_id=motion_id, payload={})
        return {
            "film": motion_out(repo.get_motion_film(conn, motion_id) or film),
            "job": job,
        }

    def _unique_asset_name(conn, motion_id: str, filename: str, suffix: str) -> str:
        stem = re.sub(r"[^a-zA-Z0-9._-]+", "-", Path(filename).stem.strip()).strip("-_.").lower()
        clean = (stem or "asset")[:44]
        name = f"{clean}{suffix}"
        counter = 2
        while repo.find_motion_asset_by_name(conn, motion_id, name):
            name = f"{clean}-{counter}{suffix}"
            counter += 1
        return name

    @app.get("/api/motion/{motion_id}/assets")
    def list_motion_asset_route(motion_id: str, conn=Depends(get_conn)) -> dict:
        require_motion(conn, motion_id)
        return {
            "assets": [
                motion_asset_out(asset)
                for asset in repo.list_motion_assets(conn, motion_id)
            ]
        }

    @app.post("/api/motion/{motion_id}/assets", status_code=201)
    async def upload_motion_asset(
        motion_id: str,
        file: UploadFile = File(...),
        conn=Depends(get_conn),
    ) -> dict:
        film = require_motion(conn, motion_id)
        if film["status"] == "rendering":
            raise HTTPException(409, i18n.tr("api.motion_busy"))
        original = file.filename or "asset"
        suffix = Path(original).suffix.lower()
        if suffix not in ASSET_SUFFIXES:
            raise HTTPException(
                400, i18n.tr("api.unsupported_asset_format", suffix=suffix or "?")
            )
        kind, mime = ASSET_SUFFIXES[suffix]
        limit = max(1, int(settings.motion_asset_max_mb)) * 1024 * 1024
        folder = settings.motion_dir / motion_id / "assets"
        folder.mkdir(parents=True, exist_ok=True)
        destination = folder / f"{uuid.uuid4().hex[:12]}{suffix}"
        try:
            written = 0
            with destination.open("wb") as handle:
                while chunk := await file.read(4 * CHUNK):
                    written += len(chunk)
                    if written > limit:
                        raise HTTPException(
                            413,
                            i18n.tr(
                                "api.asset_too_large",
                                max=f"{int(settings.motion_asset_max_mb)}",
                            ),
                        )
                    handle.write(chunk)
            await file.close()
            if written == 0:
                raise HTTPException(400, i18n.tr("api.empty_file"))
            width = height = 0
            duration = 0.0
            if kind == "image":
                try:
                    width, height = motion_assets.validate_image_bytes(
                        destination.read_bytes(), suffix=suffix
                    )
                except Exception as exc:
                    raise HTTPException(400, i18n.tr("api.asset_invalid")) from exc
            else:
                try:
                    probed = ffprobe(destination)
                except Exception as exc:
                    raise HTTPException(400, i18n.tr("api.asset_invalid")) from exc
                streams = probed.get("streams") or []
                stream = next(
                    (
                        item
                        for item in streams
                        if item.get("codec_type") == kind
                    ),
                    None,
                )
                if stream is None:
                    raise HTTPException(400, i18n.tr("api.asset_invalid"))
                width = int(stream.get("width") or 0)
                height = int(stream.get("height") or 0)
                duration = float(
                    (probed.get("format") or {}).get("duration")
                    or stream.get("duration")
                    or 0
                )
            name = _unique_asset_name(conn, motion_id, original, suffix)
            asset = repo.create_motion_asset(
                conn,
                motion_id=motion_id,
                name=name,
                kind=kind,
                filename=original[:160],
                path=str(destination),
                mime=mime,
                width=width,
                height=height,
                duration=round(duration, 3),
                size=written,
                source="upload",
            )
            if film["status"] == "ready":
                repo.update_motion_film(
                    conn,
                    motion_id,
                    status="planned",
                    stage="",
                    progress=0.0,
                    error="",
                )
            film = repo.get_motion_film(conn, motion_id) or film
            return {
                "film": motion_out(film),
                "asset": motion_asset_out(asset),
                "assets": [
                    motion_asset_out(item)
                    for item in repo.list_motion_assets(conn, motion_id)
                ],
            }
        except HTTPException:
            destination.unlink(missing_ok=True)
            raise
        except Exception:
            destination.unlink(missing_ok=True)
            raise

    @app.get("/api/motion/{motion_id}/assets/{asset_id}")
    def motion_asset_file(
        motion_id: str,
        asset_id: str,
        request: Request,
        conn=Depends(get_conn),
    ) -> Any:
        require_motion(conn, motion_id)
        asset = repo.get_motion_asset(conn, asset_id)
        if asset is None or asset.get("motion_id") != motion_id:
            raise HTTPException(404, i18n.tr("api.asset_not_found"))
        path = Path(asset.get("path") or "")
        if not path.is_file():
            raise HTTPException(404, i18n.tr("api.file_not_found"))
        if asset["kind"] == "image":
            return FileResponse(
                path,
                media_type=asset.get("mime") or "application/octet-stream",
                headers={"Cache-Control": "no-store"},
            )
        return _range_response(path, request)

    @app.delete("/api/motion/{motion_id}/assets/{asset_id}")
    def delete_motion_asset_route(
        motion_id: str, asset_id: str, conn=Depends(get_conn)
    ) -> dict:
        film = require_motion(conn, motion_id)
        if film["status"] == "rendering":
            raise HTTPException(409, i18n.tr("api.motion_busy"))
        asset = repo.get_motion_asset(conn, asset_id)
        if asset is None or asset.get("motion_id") != motion_id:
            raise HTTPException(404, i18n.tr("api.asset_not_found"))
        _unlink(asset.get("path"))
        repo.delete_motion_asset(conn, asset_id)
        updates: dict[str, Any] = {"error": ""}
        raw_script = str(film.get("script") or "").strip()
        if raw_script:
            try:
                payload = json.loads(raw_script)
                cues = payload.get("audio") or []
                kept = [
                    cue
                    for cue in cues
                    if isinstance(cue, dict)
                    and cue.get("asset") not in (asset_id, asset.get("name"))
                ]
                if len(kept) != len(cues):
                    payload["audio"] = kept
                    updates["script"] = payload
            except Exception:
                pass
        if film["status"] == "ready":
            updates.update(status="planned", stage="", progress=0.0)
        repo.update_motion_film(conn, motion_id, **updates)
        film = repo.get_motion_film(conn, motion_id) or film
        return {
            "film": motion_out(film),
            "assets": [
                motion_asset_out(item)
                for item in repo.list_motion_assets(conn, motion_id)
            ],
        }

    @app.get("/api/motion/{motion_id}/preview")
    def motion_preview(
        motion_id: str,
        scene: int = 0,
        t: float | None = None,
        conn=Depends(get_conn),
    ) -> Any:
        from .motion import render as motion_render
        from .motion.models import MotionScript

        film = require_motion(conn, motion_id)
        raw_script = str(film.get("script") or "").strip()
        if not raw_script:
            raise HTTPException(400, i18n.tr("motion.script_missing"))
        try:
            script = MotionScript.model_validate_json(raw_script)
        except Exception as exc:
            raise HTTPException(
                400, i18n.tr("motion.script_invalid", detail=str(exc)[:200])
            ) from exc
        assets = repo.list_motion_assets(conn, motion_id)
        try:
            png = motion_render.render_preview(
                settings,
                film=film,
                script=script,
                scene_index=scene,
                t=t,
                assets=assets,
            )
        except RenderError as exc:
            raise HTTPException(400, str(exc)) from exc
        except Exception as exc:
            raise HTTPException(400, i18n.tr("motion.preview_failed")) from exc
        return Response(
            content=png, media_type="image/png", headers={"Cache-Control": "no-store"}
        )

    # ------------------------------------------------------ ressources web & crédits
    @app.get("/api/motion/resources/search")
    def search_motion_resources(
        provider: str = "iconify",
        q: str = "",
        limit: int = 12,
        conn=Depends(get_conn),
    ) -> dict:
        try:
            return motion_resources.search_resources(
                settings, conn, provider=provider, query=q, limit=limit
            )
        except motion_resources.ResourceError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/motion/{motion_id}/resources/import", status_code=201)
    def import_motion_resource(
        motion_id: str, body: ResourceImport, conn=Depends(get_conn)
    ) -> dict:
        film = require_motion(conn, motion_id)
        if film["status"] == "rendering":
            raise HTTPException(409, i18n.tr("api.motion_busy"))
        max_bytes = max(1, int(settings.motion_asset_max_mb)) * 1024 * 1024
        try:
            payload = motion_resources.fetch_resource(
                settings,
                conn,
                provider=body.provider,
                resource_id=body.id,
                color=body.color,
                max_bytes=max_bytes,
            )
        except motion_resources.ResourceError as exc:
            raise HTTPException(400, str(exc)) from exc
        filename = body.name or payload["filename"]
        if body.name and not Path(filename).suffix:
            filename += Path(payload["filename"]).suffix
        try:
            asset = motion_assets.store_asset_bytes(
                conn,
                settings,
                film,
                data=payload["data"],
                filename=filename,
                meta={**payload["meta"], "mime": payload["mime"]},
            )
        except motion_assets.AssetError as exc:
            raise HTTPException(400, i18n.tr("api.asset_invalid_detail", detail=str(exc)[:120])) from exc
        film = repo.get_motion_film(conn, motion_id) or film
        return {
            "film": motion_out(film),
            "asset": motion_asset_out(asset),
            "assets": [
                motion_asset_out(item)
                for item in repo.list_motion_assets(conn, motion_id)
            ],
        }

    @app.post("/api/motion/{motion_id}/assets/from-url", status_code=201)
    def import_motion_asset_url(
        motion_id: str, body: UrlAssetImport, conn=Depends(get_conn)
    ) -> dict:
        film = require_motion(conn, motion_id)
        if film["status"] == "rendering":
            raise HTTPException(409, i18n.tr("api.motion_busy"))
        max_bytes = max(1, int(settings.motion_asset_max_mb)) * 1024 * 1024
        try:
            data, filename, mime = motion_resources.download_url_asset(
                body.url, max_bytes=max_bytes
            )
        except motion_resources.ResourceError as exc:
            raise HTTPException(400, str(exc)) from exc
        if body.name:
            filename = body.name if Path(body.name).suffix else f"{body.name}{Path(filename).suffix}"
        try:
            asset = motion_assets.store_asset_bytes(
                conn,
                settings,
                film,
                data=data,
                filename=filename,
                meta={"source": "url", "source_url": body.url, "mime": mime},
            )
        except motion_assets.AssetError as exc:
            raise HTTPException(400, i18n.tr("api.asset_invalid_detail", detail=str(exc)[:120])) from exc
        film = repo.get_motion_film(conn, motion_id) or film
        return {
            "film": motion_out(film),
            "asset": motion_asset_out(asset),
            "assets": [
                motion_asset_out(item)
                for item in repo.list_motion_assets(conn, motion_id)
            ],
        }

    @app.get("/api/motion/{motion_id}/credits")
    def motion_credits(motion_id: str, conn=Depends(get_conn)) -> Any:
        require_motion(conn, motion_id)
        text = motion_resources.credits_text(
            repo.list_motion_assets(conn, motion_id)
        )
        return Response(
            content=text,
            media_type="text/markdown; charset=utf-8",
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/motion/{motion_id}/resources/auto")
    def auto_motion_resources(
        motion_id: str, body: AutoResourcesRequest, conn=Depends(get_conn)
    ) -> dict:
        """L'IA choisit et importe elle-même les ressources web utiles au film."""
        film = require_motion(conn, motion_id)
        if film["status"] in ("planning", "rendering"):
            raise HTTPException(409, i18n.tr("api.motion_busy"))
        context_text = str(film.get("context") or "").strip()
        source_project_id = str(film.get("source_project_id") or "").strip()
        if source_project_id:
            extra = motion_context_mod.context_for_project(conn, source_project_id)
            if extra:
                context_text = (context_text + "\n\n" + extra).strip()
        try:
            result = motion_autoresources.auto_source_resources(
                settings,
                conn,
                film,
                context_text=context_text,
                instruction=body.instruction,
                assets=repo.list_motion_assets(conn, motion_id),
            )
        except motion_resources.ResourceError as exc:
            raise HTTPException(400, str(exc)) from exc
        except AiError as exc:
            raise HTTPException(502, str(exc)) from exc
        except PehiError as exc:
            raise HTTPException(400, str(exc)) from exc
        film = repo.get_motion_film(conn, motion_id) or film
        assets = repo.list_motion_assets(conn, motion_id)
        return {
            "film": motion_out(film),
            "requests": result.get("requests") or [],
            "assets": [motion_asset_out(item) for item in result.get("assets") or []],
            "assets_all": [motion_asset_out(item) for item in assets],
            "errors": result.get("errors") or [],
        }

    @app.put("/api/settings/motion-providers")
    def update_motion_providers(
        body: MotionProviderSettingsPatch, conn=Depends(get_conn)
    ) -> dict:
        if body.clear_flaticon_api_key:
            motion_resources.clear_flaticon_key(conn)
        elif body.flaticon_api_key is not None:
            if body.flaticon_api_key.strip():
                motion_resources.save_flaticon_key(conn, body.flaticon_api_key)
            else:
                motion_resources.clear_flaticon_key(conn)
        return {"motion": {"providers": motion_resources.provider_catalog(settings, conn)}}

    @app.delete("/api/settings/motion-providers")
    def clear_motion_providers(conn=Depends(get_conn)) -> dict:
        motion_resources.clear_flaticon_key(conn)
        return {"motion": {"providers": motion_resources.provider_catalog(settings, conn)}}

    # ------------------------------------------------------------ kits de marque
    def require_kit(conn, kit_id: str) -> dict:
        kit = repo.get_brand_kit(conn, kit_id)
        if kit is None:
            raise HTTPException(404, i18n.tr("api.brand_kit_not_found"))
        return kit

    @app.get("/api/brand-kits")
    def list_brand_kits_route(limit: int = 100, conn=Depends(get_conn)) -> dict:
        return {
            "kits": [brand_kit_out(kit) for kit in repo.list_brand_kits(conn, limit)]
        }

    @app.post("/api/brand-kits", status_code=201)
    def create_brand_kit_route(
        body: BrandKitCreate, conn=Depends(get_conn)
    ) -> dict:
        kit = repo.create_brand_kit(
            conn,
            name=body.name,
            brand=body.brand.model_dump(),
            palette=body.palette.model_dump() if body.palette else {},
            font=body.font,
        )
        if body.logo_from_motion_id:
            film = require_motion(conn, body.logo_from_motion_id)
            source = Path(str(film.get("logo_path") or ""))
            if source.is_file():
                folder = settings.brand_kits_dir / kit["id"]
                folder.mkdir(parents=True, exist_ok=True)
                dest = folder / f"logo{source.suffix.lower() or '.png'}"
                shutil.copy2(source, dest)
                repo.update_brand_kit(conn, kit["id"], logo_path=str(dest))
                kit = repo.get_brand_kit(conn, kit["id"]) or kit
        return {"kit": brand_kit_out(kit)}

    @app.patch("/api/brand-kits/{kit_id}")
    def patch_brand_kit_route(
        kit_id: str, body: BrandKitPatch, conn=Depends(get_conn)
    ) -> dict:
        require_kit(conn, kit_id)
        fields = body.model_dump(exclude_unset=True, exclude_none=True)
        repo.update_brand_kit(conn, kit_id, **fields)
        return {"kit": brand_kit_out(require_kit(conn, kit_id))}

    @app.delete("/api/brand-kits/{kit_id}")
    def delete_brand_kit_route(kit_id: str, conn=Depends(get_conn)) -> dict:
        require_kit(conn, kit_id)
        repo.delete_brand_kit(conn, kit_id)
        shutil.rmtree(settings.brand_kits_dir / kit_id, ignore_errors=True)
        return {"ok": True}

    @app.post("/api/brand-kits/{kit_id}/logo")
    async def upload_brand_kit_logo(
        kit_id: str, file: UploadFile = File(...), conn=Depends(get_conn)
    ) -> dict:
        kit = require_kit(conn, kit_id)
        suffix = Path(file.filename or "").suffix.lower()
        if suffix not in LOGO_SUFFIXES:
            raise HTTPException(
                400, i18n.tr("api.unsupported_logo_format", suffix=suffix or "?")
            )
        limit = 2 * 1024 * 1024
        chunks: list[bytes] = []
        written = 0
        while chunk := await file.read(64 * 1024):
            written += len(chunk)
            if written > limit:
                raise HTTPException(413, i18n.tr("api.logo_too_large"))
            chunks.append(chunk)
        await file.close()
        payload = b"".join(chunks)
        if not payload:
            raise HTTPException(400, i18n.tr("api.empty_file"))
        if suffix == ".svg":
            if "<svg" not in payload.decode("utf-8", errors="replace").lower():
                raise HTTPException(400, i18n.tr("api.logo_invalid"))
        elif not payload.startswith(b"\x89PNG\r\n\x1a\n"):
            raise HTTPException(400, i18n.tr("api.logo_invalid"))
        folder = settings.brand_kits_dir / kit_id
        folder.mkdir(parents=True, exist_ok=True)
        destination = folder / f"logo{suffix}"
        previous = kit.get("logo_path") or ""
        if previous and Path(previous) != destination:
            _unlink(previous)
        destination.write_bytes(payload)
        repo.update_brand_kit(conn, kit_id, logo_path=str(destination))
        return {"kit": brand_kit_out(require_kit(conn, kit_id))}

    @app.delete("/api/brand-kits/{kit_id}/logo")
    def delete_brand_kit_logo(kit_id: str, conn=Depends(get_conn)) -> dict:
        kit = require_kit(conn, kit_id)
        _unlink(kit.get("logo_path"))
        repo.update_brand_kit(conn, kit_id, logo_path="")
        return {"kit": brand_kit_out(require_kit(conn, kit_id))}

    @app.get("/api/brand-kits/{kit_id}/logo")
    def brand_kit_logo(kit_id: str, conn=Depends(get_conn)) -> Any:
        kit = require_kit(conn, kit_id)
        path = Path(str(kit.get("logo_path") or ""))
        if not path.is_file():
            raise HTTPException(404, i18n.tr("api.no_logo"))
        media_type = LOGO_SUFFIXES.get(path.suffix.lower(), "application/octet-stream")
        return FileResponse(
            path, media_type=media_type, headers={"Cache-Control": "no-store"}
        )

    @app.post("/api/motion/{motion_id}/brand-kit")
    def apply_brand_kit_route(
        motion_id: str, body: BrandKitApply, conn=Depends(get_conn)
    ) -> dict:
        film = require_motion(conn, motion_id)
        if film["status"] in ("planning", "rendering"):
            raise HTTPException(409, i18n.tr("api.motion_busy"))
        kit = require_kit(conn, body.kit_id)
        film = _apply_kit_to_film(conn, film, kit)
        return {"film": motion_out(film), "kit": brand_kit_out(kit)}

    @app.post("/api/motion/{motion_id}/logo")
    async def upload_motion_logo(
        motion_id: str,
        file: UploadFile = File(...),
        conn=Depends(get_conn),
    ) -> dict:
        film = require_motion(conn, motion_id)
        if film["status"] == "rendering":
            raise HTTPException(409, i18n.tr("api.motion_busy"))
        suffix = Path(file.filename or "").suffix.lower()
        if suffix not in LOGO_SUFFIXES:
            raise HTTPException(
                400, i18n.tr("api.unsupported_logo_format", suffix=suffix or "?")
            )
        limit = 2 * 1024 * 1024
        folder = settings.motion_dir / motion_id
        folder.mkdir(parents=True, exist_ok=True)
        destination = folder / f"logo{suffix}"
        try:
            written = 0
            chunks: list[bytes] = []
            while chunk := await file.read(64 * 1024):
                written += len(chunk)
                if written > limit:
                    raise HTTPException(413, i18n.tr("api.logo_too_large"))
                chunks.append(chunk)
            await file.close()
            if written == 0:
                raise HTTPException(400, i18n.tr("api.empty_file"))
            payload = b"".join(chunks)
            if suffix == ".svg":
                try:
                    text = payload.decode("utf-8", errors="replace").lower()
                except Exception as exc:
                    raise HTTPException(400, i18n.tr("api.logo_invalid")) from exc
                if "<svg" not in text:
                    raise HTTPException(400, i18n.tr("api.logo_invalid"))
            elif not payload.startswith(b"\x89PNG\r\n\x1a\n"):
                raise HTTPException(400, i18n.tr("api.logo_invalid"))
            destination.write_bytes(payload)
        except HTTPException:
            destination.unlink(missing_ok=True)
            raise
        except Exception:
            destination.unlink(missing_ok=True)
            raise
        previous = film.get("logo_path") or ""
        if previous and Path(previous) != destination:
            _unlink(previous)
        updates: dict[str, Any] = {"logo_path": str(destination), "error": ""}
        if film["status"] == "ready":
            updates.update(status="planned", stage="", progress=0.0)
        repo.update_motion_film(conn, motion_id, **updates)
        return {"film": motion_out(repo.get_motion_film(conn, motion_id) or film)}

    @app.delete("/api/motion/{motion_id}/logo")
    def delete_motion_logo(motion_id: str, conn=Depends(get_conn)) -> dict:
        film = require_motion(conn, motion_id)
        if film["status"] == "rendering":
            raise HTTPException(409, i18n.tr("api.motion_busy"))
        _unlink(film.get("logo_path"))
        updates: dict[str, Any] = {"logo_path": "", "error": ""}
        if film["status"] == "ready":
            updates.update(status="planned", stage="", progress=0.0)
        repo.update_motion_film(conn, motion_id, **updates)
        return {"film": motion_out(repo.get_motion_film(conn, motion_id) or film)}

    @app.get("/api/motion/{motion_id}/logo")
    def motion_logo(motion_id: str, conn=Depends(get_conn)) -> Any:
        film = require_motion(conn, motion_id)
        path = Path(film.get("logo_path") or "")
        if not path.is_file():
            raise HTTPException(404, i18n.tr("api.no_logo"))
        media_type = LOGO_SUFFIXES.get(path.suffix.lower(), "application/octet-stream")
        return FileResponse(
            path, media_type=media_type, headers={"Cache-Control": "no-store"}
        )

    @app.post("/api/motion/{motion_id}/audio")
    async def upload_motion_audio(
        motion_id: str,
        file: UploadFile = File(...),
        conn=Depends(get_conn),
    ) -> dict:
        film = require_motion(conn, motion_id)
        if film["status"] == "rendering":
            raise HTTPException(409, i18n.tr("api.motion_busy"))
        suffix = Path(file.filename or "").suffix.lower()
        if suffix not in AUDIO_SUFFIXES:
            raise HTTPException(
                400, i18n.tr("api.unsupported_audio_format", suffix=suffix or "?")
            )
        limit = max(1, int(settings.motion_audio_max_mb)) * 1024 * 1024
        folder = settings.motion_dir / motion_id
        folder.mkdir(parents=True, exist_ok=True)
        destination = folder / f"music{suffix}"
        previous = film.get("audio_path") or ""
        try:
            written = 0
            with destination.open("wb") as handle:
                while chunk := await file.read(4 * CHUNK):
                    written += len(chunk)
                    if written > limit:
                        raise HTTPException(
                            413,
                            i18n.tr(
                                "api.audio_too_large",
                                max=f"{int(settings.motion_audio_max_mb)}",
                            ),
                        )
                    handle.write(chunk)
            await file.close()
            if written == 0:
                raise HTTPException(400, i18n.tr("api.empty_file"))
            try:
                probed = ffprobe(destination)
            except Exception as exc:
                raise HTTPException(400, i18n.tr("api.audio_invalid")) from exc
            if not any(
                stream.get("codec_type") == "audio"
                for stream in (probed.get("streams") or [])
            ):
                raise HTTPException(400, i18n.tr("api.audio_invalid"))
        except HTTPException:
            destination.unlink(missing_ok=True)
            raise
        except Exception:
            destination.unlink(missing_ok=True)
            raise
        if previous and Path(previous) != destination:
            _unlink(previous)
        updates: dict[str, Any] = {"audio_path": str(destination), "error": ""}
        if film["status"] == "ready":
            updates.update(status="planned", stage="", progress=0.0)
        repo.update_motion_film(conn, motion_id, **updates)
        return {"film": motion_out(repo.get_motion_film(conn, motion_id) or film)}

    @app.delete("/api/motion/{motion_id}/audio")
    def delete_motion_audio(motion_id: str, conn=Depends(get_conn)) -> dict:
        film = require_motion(conn, motion_id)
        if film["status"] == "rendering":
            raise HTTPException(409, i18n.tr("api.motion_busy"))
        _unlink(film.get("audio_path"))
        updates: dict[str, Any] = {"audio_path": "", "error": ""}
        if film["status"] == "ready":
            updates.update(status="planned", stage="", progress=0.0)
        repo.update_motion_film(conn, motion_id, **updates)
        return {"film": motion_out(repo.get_motion_film(conn, motion_id) or film)}

    @app.get("/api/motion/{motion_id}/audio")
    def motion_audio(motion_id: str, request: Request, conn=Depends(get_conn)) -> Any:
        film = require_motion(conn, motion_id)
        path = Path(film.get("audio_path") or "")
        if not path.is_file():
            raise HTTPException(404, i18n.tr("api.no_audio"))
        return _range_response(path, request)

    @app.delete("/api/motion/{motion_id}")
    def delete_motion(motion_id: str, conn=Depends(get_conn)) -> dict:
        film = require_motion(conn, motion_id)
        if film["status"] == "rendering":
            raise HTTPException(409, i18n.tr("api.motion_busy"))
        _unlink(film.get("output_path"))
        _unlink(film.get("poster_path"))
        jobs.cancel_for_motion(conn, motion_id)
        repo.delete_motion_film(conn, motion_id)
        shutil.rmtree(settings.motion_dir / motion_id, ignore_errors=True)
        return {"ok": True}

    @app.get("/api/motion/{motion_id}/file")
    def motion_file(motion_id: str, request: Request, conn=Depends(get_conn)) -> Any:
        film = require_motion(conn, motion_id)
        path = Path(film.get("output_path") or "")
        if film["status"] != "ready" or not path.is_file():
            raise HTTPException(404, i18n.tr("api.clip_not_rendered"))
        return _range_response(path, request)

    @app.get("/api/motion/{motion_id}/poster")
    def motion_poster(motion_id: str, conn=Depends(get_conn)) -> Any:
        film = require_motion(conn, motion_id)
        path = Path(film.get("poster_path") or "")
        if not path.is_file():
            raise HTTPException(404, i18n.tr("api.no_thumbnail"))
        return FileResponse(
            path, media_type="image/jpeg", headers={"Cache-Control": "no-store"}
        )

    # -------------------------------------------------------------- studio lyrics
    def _lyric_language(value: object) -> str:
        raw = str(value or "").strip().lower().replace("_", "-")
        if raw in ("", "auto", "detect"):
            return ""
        tag = re.split(r"[^a-z]", raw, maxsplit=1)[0] if raw else ""
        return tag[:8] if re.fullmatch(r"[a-z]{2,8}", tag or "") else ""

    def _lyric_active_job(conn, lyric_id: str) -> dict | None:
        return jobs.active_lyric_job(conn, lyric_id)

    @app.get("/api/lyrics")
    def list_lyrics(limit: int = 100, conn=Depends(get_conn)) -> dict:
        return {
            "lyrics": [
                lyric_out(item) for item in repo.list_lyric_videos(conn, limit)
            ]
        }

    @app.post("/api/lyrics", status_code=201)
    async def create_lyric(
        title: str = Form(""),
        style: str = Form(""),
        format: str = Form(""),
        fps: int = Form(0),
        language: str = Form(""),
        start_s: float = Form(0.0),
        end_s: float = Form(0.0),
        auto_render: bool = Form(True),
        file: UploadFile = File(...),
        conn=Depends(get_conn),
    ) -> dict:
        if not file.filename:
            raise HTTPException(400, i18n.tr("api.lyric_upload_single"))
        clean_style = str(style or LYRIC_DEFAULT_STYLE).strip().lower() or LYRIC_DEFAULT_STYLE
        if clean_style not in LYRIC_STYLES:
            raise HTTPException(
                400, i18n.tr("schema.lyric_unknown_style", value=clean_style[:24])
            )
        clean_format = str(format or "9:16").strip()
        if clean_format not in LYRIC_FORMATS:
            raise HTTPException(400, i18n.tr("schema.lyric_bad_format", value=clean_format))
        rate = int(fps or settings.lyrics_fps or 30)
        if rate not in LYRIC_FPS:
            raise HTTPException(400, i18n.tr("schema.lyric_bad_fps"))
        suffix = Path(file.filename or "").suffix.lower()
        if suffix not in AUDIO_SUFFIXES and suffix not in VIDEO_SUFFIXES:
            raise HTTPException(
                400, i18n.tr("api.unsupported_audio_format", suffix=suffix or "?")
            )
        clean_language = _lyric_language(language)
        fallback_title = (
            Path(file.filename or "").stem.replace("_", " ").replace("-", " ").strip()
        )
        clean_title = (
            " ".join(title.split())[:120]
            or fallback_title[:120]
            or i18n.tr("api.lyric_default_title")
        )
        row = repo.create_lyric_video(
            conn,
            title=clean_title,
            language=clean_language,
            format=clean_format,
            fps=rate,
            style=clean_style,
        )
        lyric_id = row["id"]
        folder = settings.lyrics_dir / lyric_id
        source = folder / f"source{suffix}"
        limit = max(1, int(settings.lyrics_max_audio_mb)) * 1024 * 1024
        try:
            folder.mkdir(parents=True, exist_ok=True)
            written = 0
            with source.open("wb") as handle:
                while chunk := await file.read(4 * CHUNK):
                    written += len(chunk)
                    if written > limit:
                        raise HTTPException(
                            413,
                            i18n.tr(
                                "api.lyric_source_too_large",
                                max=f"{int(settings.lyrics_max_audio_mb)}",
                            ),
                        )
                    handle.write(chunk)
            await file.close()
            if written == 0:
                raise HTTPException(400, i18n.tr("api.empty_file"))
            total = lyric_audio_mod.source_duration(source)
            limit_s = float(settings.lyrics_max_duration_s or 0.0)
            if limit_s > 0 and total > limit_s + 0.05:
                raise MediaError(
                    i18n.tr("lyric.duration_too_long", max=f"{limit_s:.0f}")
                )
            working = folder / "audio.m4a"
            duration = lyric_audio_mod.prepare_audio(source, working)
            initial_sequences: list[dict[str, float]] = []
            if start_s > 0 or end_s > 0:
                seq_start = max(0.0, float(start_s))
                seq_end = float(end_s) if end_s > 0 else duration
                initial_sequences = [
                    {"start": min(seq_start, duration), "end": min(seq_end, duration)}
                ]
            sequences = lyric_timeline_mod.normalize_sequences(initial_sequences, duration)
            repo.update_lyric_video(
                conn,
                lyric_id,
                source_path=str(source),
                audio_path=str(working),
                start_s=0.0,
                end_s=round(duration, 3),
                duration_s=round(duration, 3),
                sequences=sequences,
                status="queued",
                stage="",
                progress=0.0,
                error="",
            )
            job = jobs.enqueue(
                conn,
                kind="lyrics_transcribe",
                lyric_id=lyric_id,
                payload={"render": bool(auto_render)},
            )
        except Exception:
            jobs.cancel_for_lyric(conn, lyric_id)
            repo.delete_lyric_video(conn, lyric_id)
            shutil.rmtree(folder, ignore_errors=True)
            raise
        updated = repo.get_lyric_video(conn, lyric_id) or row
        return {"lyric": lyric_out(updated), "job": job}

    @app.get("/api/lyrics/{lyric_id}")
    def get_lyric(lyric_id: str, conn=Depends(get_conn)) -> dict:
        row = require_lyric(conn, lyric_id)
        job = _lyric_active_job(conn, lyric_id) or jobs.latest_lyric_job(conn, lyric_id)
        return {"lyric": lyric_out(row), "job": job}

    @app.patch("/api/lyrics/{lyric_id}")
    def patch_lyric(lyric_id: str, body: LyricPatch, conn=Depends(get_conn)) -> dict:
        row = require_lyric(conn, lyric_id)
        if row["status"] in ("processing", "rendering") or _lyric_active_job(conn, lyric_id):
            raise HTTPException(409, i18n.tr("api.lyric_busy"))
        fields = body.model_dump(exclude_unset=True, exclude_none=True)
        if not fields:
            return {
                "lyric": lyric_out(row),
                "job": _lyric_active_job(conn, lyric_id)
                or jobs.latest_lyric_job(conn, lyric_id),
            }
        updates: dict[str, Any] = {}
        if "title" in fields:
            updates["title"] = fields["title"]
        if "language" in fields:
            updates["language"] = _lyric_language(fields["language"])
        if "style" in fields:
            updates["style"] = fields["style"]
        if "format" in fields:
            updates["format"] = fields["format"]
        if "fps" in fields:
            updates["fps"] = fields["fps"]
        if "sequences" in fields and fields["sequences"] is not None:
            total_duration = float(row.get("duration_s") or 0.0)
            updates["sequences"] = lyric_timeline_mod.normalize_sequences(
                fields["sequences"], total_duration
            )

        script_json = str(row.get("script") or "").strip()
        existing: LyricScriptModel | None = None
        if script_json:
            try:
                existing = LyricScriptModel.model_validate_json(script_json)
            except Exception:
                existing = None
        if fields.get("lines") is not None:
            style_new = updates.get("style") or row["style"]
            title_new = updates.get("title") or row["title"]
            language_new = updates.get("language", row["language"]) or ""
            script = lyric_timeline_mod.retime_script(
                existing,
                fields["lines"],
                title=title_new,
                style=style_new,
                language=language_new,
                duration=float(row.get("duration_s") or 0.0),
            )
            updates["script"] = script.model_dump()
            updates["style"] = script.style
        elif existing is not None and any(k in updates for k in ("style", "title", "language")):
            data = existing.model_dump()
            data["title"] = updates.get("title", existing.title)
            data["style"] = updates.get("style", existing.style)
            data["language"] = updates.get("language", existing.language)
            data["duration"] = round(float(row.get("duration_s") or existing.duration), 3)
            try:
                updates["script"] = LyricScriptModel.model_validate(data).model_dump()
            except ValueError:
                pass
        visual_changed = any(
            k in updates for k in ("script", "style", "format", "fps", "sequences")
        )
        if visual_changed and (updates.get("script") or row.get("script")):
            updates.update(status="planned", error="", stage="", progress=0.0)
            jobs.cancel_for_lyric(conn, lyric_id)
        repo.update_lyric_video(conn, lyric_id, **updates)
        updated = repo.get_lyric_video(conn, lyric_id) or row
        return {
            "lyric": lyric_out(updated),
            "job": _lyric_active_job(conn, lyric_id)
            or jobs.latest_lyric_job(conn, lyric_id),
        }

    @app.post("/api/lyrics/{lyric_id}/transcribe")
    def transcribe_lyric(lyric_id: str, conn=Depends(get_conn)) -> dict:
        row = require_lyric(conn, lyric_id)
        if row["status"] in ("processing", "rendering") or _lyric_active_job(conn, lyric_id):
            raise HTTPException(409, i18n.tr("api.lyric_busy"))
        jobs.cancel_for_lyric(conn, lyric_id)
        repo.update_lyric_video(
            conn,
            lyric_id,
            status="processing",
            stage=i18n.tr("worker.lyric_transcribing"),
            progress=0.02,
            error="",
        )
        job = jobs.enqueue(
            conn,
            kind="lyrics_transcribe",
            lyric_id=lyric_id,
            payload={"render": False},
        )
        updated = repo.get_lyric_video(conn, lyric_id) or row
        return {"lyric": lyric_out(updated), "job": job}

    @app.post("/api/lyrics/{lyric_id}/render")
    def render_lyric(lyric_id: str, conn=Depends(get_conn)) -> dict:
        row = require_lyric(conn, lyric_id)
        if row["status"] in ("processing", "rendering") or _lyric_active_job(conn, lyric_id):
            raise HTTPException(409, i18n.tr("api.lyric_busy"))
        raw_script = str(row.get("script") or "").strip()
        if not raw_script:
            raise HTTPException(400, i18n.tr("lyric.script_missing"))
        try:
            LyricScriptModel.model_validate_json(raw_script)
        except Exception as exc:
            raise HTTPException(
                400, i18n.tr("lyric.script_invalid", detail=str(exc)[:240])
            ) from exc
        jobs.cancel_for_lyric(conn, lyric_id)
        repo.update_lyric_video(
            conn,
            lyric_id,
            status="rendering",
            stage=i18n.tr("worker.lyric_queued"),
            progress=0.0,
            error="",
        )
        job = jobs.enqueue(conn, kind="lyrics_render", lyric_id=lyric_id, payload={})
        updated = repo.get_lyric_video(conn, lyric_id) or row
        return {"lyric": lyric_out(updated), "job": job}

    @app.delete("/api/lyrics/{lyric_id}")
    def delete_lyric(lyric_id: str, conn=Depends(get_conn)) -> dict:
        row = require_lyric(conn, lyric_id)
        if row["status"] in ("processing", "rendering") or _lyric_active_job(conn, lyric_id):
            raise HTTPException(409, i18n.tr("api.lyric_busy"))
        _unlink(row.get("output_path"))
        _unlink(row.get("poster_path"))
        jobs.cancel_for_lyric(conn, lyric_id)
        repo.delete_lyric_video(conn, lyric_id)
        shutil.rmtree(settings.lyrics_dir / lyric_id, ignore_errors=True)
        return {"ok": True}

    @app.get("/api/lyrics/{lyric_id}/file")
    def lyric_file(lyric_id: str, request: Request, conn=Depends(get_conn)) -> Any:
        row = require_lyric(conn, lyric_id)
        path = Path(row.get("output_path") or "")
        if row["status"] != "ready" or not path.is_file():
            raise HTTPException(404, i18n.tr("api.clip_not_rendered"))
        return _range_response(path, request)

    @app.get("/api/lyrics/{lyric_id}/poster")
    def lyric_poster(lyric_id: str, conn=Depends(get_conn)) -> Any:
        row = require_lyric(conn, lyric_id)
        path = Path(row.get("poster_path") or "")
        if not path.is_file():
            raise HTTPException(404, i18n.tr("api.no_thumbnail"))
        return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.get("/api/lyrics/{lyric_id}/audio")
    def lyric_audio(lyric_id: str, request: Request, conn=Depends(get_conn)) -> Any:
        row = require_lyric(conn, lyric_id)
        path = Path(row.get("audio_path") or "")
        if not path.is_file():
            raise HTTPException(404, i18n.tr("api.no_audio"))
        return _range_response(path, request)

    @app.get("/api/lyrics/{lyric_id}/waveform")
    def lyric_waveform(lyric_id: str, points: int = 320, conn=Depends(get_conn)) -> dict:
        row = require_lyric(conn, lyric_id)
        audio_path = Path(row.get("audio_path") or "")
        if not audio_path.is_file():
            raise HTTPException(404, i18n.tr("api.no_audio"))
        count = max(40, min(1200, int(points)))
        cache = settings.lyrics_dir / lyric_id / f"waveform-{count}.json"
        if cache.is_file():
            try:
                cached = json.loads(cache.read_text("utf-8"))
                if isinstance(cached.get("peaks"), list) and len(cached["peaks"]) == count:
                    return cached
            except Exception:
                pass
        peaks = lyric_audio_mod.waveform_peaks(audio_path, points=count)
        payload = {
            "peaks": peaks,
            "duration": float(row.get("duration_s") or 0.0),
        }
        try:
            cache.write_text(json.dumps(payload), encoding="utf-8")
        except OSError:
            pass
        return payload

    # ------------------------------------------------------------- publications
    @app.get("/api/publications")
    def list_publications(
        clip_id: str = "",
        project_id: str = "",
        platform: str = "",
        limit: int = 200,
        conn=Depends(get_conn),
    ) -> dict:
        publications.mark_published(conn)
        publications.mark_orphaned(conn)
        # Rattrapage de l'ordonnanceur TikTok ; le worker fait de même.
        publications.enqueue_due_tiktok(conn)
        items = repo.list_publications(
            conn, clip_id=clip_id, project_id=project_id, limit=limit
        )
        if platform:
            items = [item for item in items if item.get("platform") == platform]
        return {
            "publications": [publication_out(item) for item in items],
            "youtube": publications.describe(settings, conn),
            "tiktok": publications.describe_tiktok(settings, conn),
        }

    @app.post("/api/publications", status_code=201)
    def create_publication(
        body: PublicationCreate, conn=Depends(get_conn)
    ) -> dict:
        """Crée la publication et met l'envoi en file (travail `publish`).

        YouTube : envoi immédiat avec `publishAt`, la plateforme publie à l'heure.
        TikTok : publication immédiate, ou ligne `scheduled` que le worker
        déclenchera à l'échéance.
        """
        clip = require_clip(conn, body.clip_id)
        if clip["status"] != "ready" or not Path(clip.get("output_path") or "").is_file():
            raise HTTPException(409, i18n.tr("api.render_first"))
        if body.platform == "tiktok":
            account = publications.describe_tiktok(settings, conn)
            label = "TikTok"
        else:
            account = publications.describe(settings, conn)
            label = "YouTube"
        if not account["configured"]:
            raise HTTPException(400, i18n.tr("api.oauth_missing", platform=label))
        if not account["connected"]:
            raise HTTPException(400, i18n.tr("api.account_not_connected", platform=label))
        if repo.has_active_publication(conn, clip["id"], body.platform):
            raise HTTPException(409, i18n.tr("api.publication_pending", platform=label))

        publish_at = to_utc_iso(body.publish_at) if body.publish_at else ""
        if body.platform == "tiktok":
            # L'ordonnanceur local déclenche l'envoi à l'échéance : la ligne
            # reste `scheduled` sans travail tant que l'heure n'est pas venue.
            scheduled = body.mode == "schedule" and bool(publish_at)
            publication = repo.create_publication(
                conn,
                clip_id=clip["id"],
                platform="tiktok",
                title=body.title,
                description=body.description,
                tags=body.tags,
                privacy=body.privacy,
                mode=body.mode,
                delivery=body.delivery,
                publish_at=publish_at,
                status="scheduled" if scheduled else "queued",
            )
            job = None
            if not scheduled:
                job = publications.enqueue(
                    conn,
                    publication,
                    project_id=clip["project_id"],
                    clip_id=clip["id"],
                )
        else:
            # YouTube n'accepte `publishAt` qu'en privé : la visibilité publique
            # est appliquée automatiquement par la plateforme à l'heure prévue.
            privacy = "public" if body.mode == "schedule" else body.privacy
            publication = repo.create_publication(
                conn,
                clip_id=clip["id"],
                platform="youtube",
                title=body.title,
                description=body.description,
                tags=body.tags,
                privacy=privacy,
                mode=body.mode,
                delivery="direct",
                publish_at=publish_at,
            )
            job = publications.enqueue(
                conn,
                publication,
                project_id=clip["project_id"],
                clip_id=clip["id"],
            )
        return {
            "publication": publication_out(
                repo.get_publication(conn, publication["id"]) or publication
            ),
            "job": job,
        }

    @app.post("/api/publications/{publication_id}/retry")
    def retry_publication(publication_id: str, conn=Depends(get_conn)) -> dict:
        publication = repo.get_publication(conn, publication_id)
        if publication is None:
            raise HTTPException(404, i18n.tr("api.publication_not_found"))
        if publication["status"] != "failed":
            raise HTTPException(409, i18n.tr("api.retry_failed_only"))
        clip = require_clip(conn, publication["clip_id"])
        if clip["status"] != "ready":
            raise HTTPException(409, i18n.tr("api.clip_not_rendered_retry"))
        repo.update_publication(
            conn,
            publication_id,
            status="queued",
            error="",
            video_id="",
            video_url="",
            uploaded_at="",
        )
        job = publications.enqueue(
            conn,
            publication,
            project_id=clip["project_id"],
            clip_id=clip["id"],
        )
        return {
            "publication": publication_out(
                repo.get_publication(conn, publication_id) or publication
            ),
            "job": job,
        }

    @app.delete("/api/publications/{publication_id}")
    def cancel_publication(publication_id: str, conn=Depends(get_conn)) -> dict:
        publication = repo.get_publication(conn, publication_id)
        if publication is None:
            raise HTTPException(404, i18n.tr("api.publication_not_found"))
        status = publication["status"]
        platform = publication.get("platform") or "youtube"
        if status in ("uploading", "processing"):
            raise HTTPException(409, i18n.tr("api.upload_in_progress"))
        if status == "published":
            where = "TikTok" if platform == "tiktok" else "YouTube Studio"
            raise HTTPException(409, i18n.tr("api.already_on_platform", where=where))
        if status == "uploaded":
            raise HTTPException(409, i18n.tr("api.draft_in_inbox"))
        if status == "scheduled" and platform == "youtube":
            raise HTTPException(409, i18n.tr("api.youtube_already_published"))
        # Une publication TikTok `scheduled` n'est pas encore partie : annulable.
        if status != "cancelled":
            jobs.cancel_publication_jobs(conn, publication_id)
            repo.update_publication(conn, publication_id, status="cancelled")
        return {
            "ok": True,
            "publication": publication_out(
                repo.get_publication(conn, publication_id) or publication
            ),
        }

    # ------------------------------------------------------------ build React
    dist = _dist_dir()

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str) -> Any:
        if full_path.startswith("api/"):
            raise HTTPException(404, i18n.tr("api.unknown_endpoint"))
        candidate = dist / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        index = dist / "index.html"
        if index.is_file():
            return FileResponse(index)
        return JSONResponse(
            {
                "detail": i18n.tr("api.ui_not_built"),
                "hint": "cd web && npm install && npm run build — ou `npm run dev` sur :5173",
            }
        )

    return app


def _version(tool: str) -> str:
    try:
        result = subprocess.run(
            [tool, "-version"], capture_output=True, text=True, timeout=10
        )
    except (OSError, subprocess.SubprocessError):
        return "absent"
    first = (result.stdout or "").splitlines()
    return first[0][:90] if first else (result.stderr or "inconnu")[:90]


app = create_app()
