"""API HTTP de Pehi-Clip.

FastAPI expose les projets, les transcriptions, les passages et les clips ;
en production locale, la même application sert le build React. Les traitements
lourds ne tournent jamais dans une requête : ils passent par la table `jobs`.
"""

from __future__ import annotations

import logging
import mimetypes
import re
import shutil
import subprocess
import time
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
    StreamingResponse,
)

from . import __version__, ai_config, i18n, jobs, publications, repo, subtitle_editing
from .ai import AiClient
from .config import Settings
from .db import connect, init_db
from .errors import PehiError
from .models import Segment
from .pipeline.ingest import grab_poster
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
    ClipCreate,
    ClipPatch,
    LanguagePatch,
    MomentPatch,
    PublicationCreate,
    SubtitlesPatch,
    TiktokSettingsPatch,
    YoutubeSettingsPatch,
)
from .util import fmt_timecode, free_disk_gb, to_utc_iso
from .worker import start_worker_thread

log = logging.getLogger("pehi.api")

VIDEO_SUFFIXES = {
    ".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi", ".flv",
    ".ts", ".mts", ".m2ts", ".mpg", ".mpeg", ".wmv",
}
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
