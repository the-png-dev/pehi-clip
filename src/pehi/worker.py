"""Worker : un travail à la fois, reprise après arrêt brutal.

L'API et le worker partagent la même base SQLite. Le worker peut tourner dans
le processus de l'API (fil de fond, pratique en local) ou séparément
(`pehi work`), sans changer une ligne du pipeline.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path

from . import ai_config as ai_config_mod
from . import i18n, jobs, publications, repo
from .config import Settings
from .db import connect
from .errors import MediaError, PehiError, TranscribeError
from .lyrics import render as lyric_render_mod
from .lyrics import timeline as lyric_timeline_mod
from .lyrics.models import LyricsScript
from .models import Segment
from .motion import autoresources as motion_autoresources_mod
from .motion import context as motion_context_mod
from .motion import plan as motion_plan_mod
from .motion import render as motion_render_mod
from .motion.models import MotionScript
from .pipeline import analyze as analyze_mod
from .pipeline import ingest as ingest_mod
from .pipeline import render as render_mod
from .pipeline import transcribe as transcribe_mod
from .util import now_iso

log = logging.getLogger("pehi.worker")

INGEST_SHARE = 0.06
TRANSCRIBE_SHARE = 0.64
ANALYZE_SHARE = 0.30


class Worker:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._connect()

    def _connect(self) -> None:
        self.conn = connect(self.settings.db_path, check_same_thread=False)

    def close(self) -> None:
        self.conn.close()

    # ------------------------------------------------------------------ outils
    def _project_progress(self, project_id: str, ratio: float, stage: str) -> None:
        repo.set_progress(self.conn, project_id, stage=stage, progress=ratio)

    def _job_progress(self, job_id: str, ratio: float, stage: str, message: str = "") -> None:
        jobs.update(
            self.conn,
            job_id,
            stage=stage,
            progress=ratio,
            message=message or stage,
        )

    # ------------------------------------------------------------------ analyse
    def run_analyze(self, job: dict) -> None:
        project_id = job["project_id"]
        project = repo.get_project(self.conn, project_id)
        if project is None:
            jobs.finish(
                self.conn,
                job["id"],
                status="failed",
                error=i18n.tr("worker.project_deleted"),
            )
            return

        def ingest_progress(ratio: float, message: str) -> None:
            mapped = ratio * INGEST_SHARE
            repo.set_progress(
                self.conn, project_id, status="processing", stage=message, progress=mapped
            )
            self._job_progress(job["id"], mapped, message)

        def transcribe_progress(ratio: float, message: str) -> None:
            mapped = INGEST_SHARE + ratio * TRANSCRIBE_SHARE
            repo.set_progress(
                self.conn, project_id, status="processing", stage=message, progress=mapped
            )
            self._job_progress(job["id"], mapped, message)

        def analyze_progress(ratio: float, message: str) -> None:
            mapped = INGEST_SHARE + TRANSCRIBE_SHARE + ratio * ANALYZE_SHARE
            repo.set_progress(
                self.conn, project_id, status="processing", stage=message, progress=mapped
            )
            self._job_progress(job["id"], mapped, message)

        repo.set_progress(
            self.conn, project_id, status="processing",
            stage=i18n.tr("worker.import"),
            progress=0.0,
            error="",
        )
        started = time.monotonic()
        meta = ingest_mod.ingest(self.settings, project, on_progress=ingest_progress)
        elapsed_ingest = time.monotonic() - started
        repo.update_project(
            self.conn,
            project_id,
            source_path=meta["video_path"],
            audio_path=meta["audio_path"],
            poster_path=meta["poster_path"],
            duration=meta["duration"],
            width=meta["width"],
            height=meta["height"],
            fps=meta["fps"],
        )
        project = repo.get_project(self.conn, project_id) or project

        segments, detected = transcribe_mod.transcribe(
            self.settings,
            Path(meta["audio_path"]),
            duration=float(meta["duration"]),
            language=project.get("language") or None,
            on_progress=transcribe_progress,
        )
        elapsed_transcribe = time.monotonic() - started - elapsed_ingest
        repo.insert_segments(self.conn, project_id, segments)
        repo.update_project(self.conn, project_id, transcript_lang=detected)

        moments = analyze_mod.analyze(
            self.settings,
            project_title=project["title"],
            segments=segments,
            ai_config=ai_config_mod.resolve(self.settings, self.conn),
            on_stage=lambda message: analyze_progress(0.0, message),
            on_progress=analyze_progress,
        )
        repo.replace_moments(self.conn, project_id, moments)
        repo.set_progress(
            self.conn,
            project_id,
            status="ready",
            stage=i18n.tr(
                "worker.moments_found_one"
                if len(moments) == 1
                else "worker.moments_found_many",
                n=len(moments),
            ),
            progress=1.0,
            error="",
        )
        jobs.finish(self.conn, job["id"], status="done")
        log.info(
            "projet %s : %d passages · import %.1fs · transcription %.1fs · analyse %.1fs",
            project_id,
            len(moments),
            elapsed_ingest,
            elapsed_transcribe,
            time.monotonic() - started - elapsed_ingest - elapsed_transcribe,
        )

    # ------------------------------------------------------------------- rendu
    def run_render(self, job: dict) -> None:
        clip = repo.get_clip(self.conn, job["clip_id"])
        if clip is None:
            jobs.finish(
                self.conn,
                job["id"],
                status="failed",
                error=i18n.tr("worker.clip_deleted"),
            )
            return
        project = repo.get_project(self.conn, clip["project_id"])
        if project is None:
            jobs.finish(
                self.conn,
                job["id"],
                status="failed",
                error=i18n.tr("worker.project_deleted"),
            )
            return

        rows = repo.get_segments(self.conn, project["id"])
        segments = [
            Segment(
                idx=row["idx"],
                start=row["start_time"],
                end=row["end_time"],
                text=row["text"],
                words=row["words"],
                speaker_id=row.get("speaker_id") or "",
            )
            for row in rows
        ]

        repo.update_clip(self.conn, clip["id"], status="rendering", error="")
        self._job_progress(
            job["id"], 0.0, i18n.tr("worker.render"), i18n.tr("worker.preparing")
        )

        def progress(ratio: float, message: str) -> None:
            self._job_progress(job["id"], ratio, message)

        try:
            result = render_mod.render_clip(
                self.settings,
                project=project,
                clip=clip,
                segments=segments,
                subtitle_edits=repo.list_subtitle_edits(self.conn, clip["id"]),
                on_progress=progress,
            )
        except Exception:
            repo.update_clip(self.conn, clip["id"], status="failed")
            raise

        repo.update_clip(
            self.conn,
            clip["id"],
            status="ready",
            output_path=result["output_path"],
            poster_path=result["poster_path"],
            duration=result["duration"],
            rendered_at=now_iso(),
            error="",
        )
        repo.insert_subtitles(self.conn, clip["id"], result["subtitles"])
        jobs.finish(self.conn, job["id"], status="done")
        log.info("clip %s rendu en %.0f s", clip["id"], result["duration"])

    # -------------------------------------------------------------- publication
    def run_publish(self, job: dict) -> None:
        def progress(ratio: float, message: str) -> None:
            self._job_progress(job["id"], ratio, message)

        publications.run_publish(
            self.settings,
            self.conn,
            job,
            on_progress=progress,
        )
        jobs.finish(self.conn, job["id"], status="done")
        log.info("publication %s traitée", (job.get("payload") or {}).get("publication_id"))

    # -------------------------------------------------------------- studio motion
    def run_motion_plan(self, job: dict) -> None:
        motion_id = job.get("motion_id") or ""
        film = repo.get_motion_film(self.conn, motion_id)
        if film is None:
            jobs.finish(
                self.conn,
                job["id"],
                status="failed",
                error=i18n.tr("worker.motion_deleted"),
            )
            return
        payload = job.get("payload") or {}
        instruction = str(payload.get("instruction") or "").strip()
        repo.update_motion_film(
            self.conn,
            motion_id,
            status="planning",
            stage=i18n.tr("worker.motion_planning"),
            progress=0.08,
            error="",
        )
        self._job_progress(
            job["id"], 0.08, i18n.tr("worker.motion_planning"), i18n.tr("worker.motion_planning")
        )
        context_text = str(film.get("context") or "").strip()
        source_project_id = str(film.get("source_project_id") or "").strip()
        if source_project_id:
            extra = motion_context_mod.context_for_project(self.conn, source_project_id)
            if extra:
                context_text = (context_text + "\n\n" + extra).strip()
        previous_script = str(film.get("script") or "")
        ai_config = ai_config_mod.resolve(self.settings, self.conn)
        assets = repo.list_motion_assets(self.conn, motion_id)
        if self.settings.motion_auto_resources and ai_config.provider != "mock":
            self._job_progress(
                job["id"],
                0.12,
                i18n.tr("worker.motion_sourcing"),
                i18n.tr("worker.motion_sourcing"),
            )
            try:
                sourced = motion_autoresources_mod.auto_source_resources(
                    self.settings,
                    self.conn,
                    film,
                    context_text=context_text,
                    instruction=instruction,
                    assets=assets,
                    ai_config=ai_config,
                )
                if sourced.get("assets"):
                    assets = repo.list_motion_assets(self.conn, motion_id)
                    film = repo.get_motion_film(self.conn, motion_id) or film
                    log.info(
                        "film motion %s : %d ressource(s) web ajoutée(s) par l'IA",
                        motion_id,
                        len(sourced["assets"]),
                    )
            except Exception as exc:  # la recherche web ne bloque jamais le plan
                log.warning(
                    "ressources web auto ignorées pour le film %s : %s", motion_id, exc
                )
        self._job_progress(
            job["id"], 0.25, i18n.tr("worker.motion_planning"), i18n.tr("worker.motion_writing")
        )
        script = motion_plan_mod.plan_motion(
            self.settings,
            film=film,
            context_text=context_text,
            instruction=instruction,
            ai_config=ai_config,
            previous_script=previous_script,
            assets=assets,
        )
        kit_id = str(film.get("brand_kit_id") or "").strip()
        if kit_id:
            kit = repo.get_brand_kit(self.conn, kit_id)
            if kit:
                try:
                    data = script.model_dump()
                    pal = kit.get("palette")
                    parsed = json.loads(pal) if isinstance(pal, str) else pal
                    if parsed:
                        data["palette"] = parsed
                    if kit.get("font") in ("inter", "geist"):
                        data["font"] = kit["font"]
                    script = MotionScript.model_validate(data)
                except Exception as exc:
                    log.warning("kit de marque %s non appliqué au script : %s", kit_id, exc)
        repo.update_motion_film(
            self.conn,
            motion_id,
            script=motion_plan_mod.script_to_json(script),
            status="planned",
            stage=i18n.tr("worker.motion_planned"),
            progress=1.0,
            error="",
        )
        jobs.finish(self.conn, job["id"], status="done")
        log.info("film motion %s planifié (%d scènes, %.1fs)", motion_id, len(script.scenes), script.total_duration)

    def run_motion_render(self, job: dict) -> None:
        motion_id = job.get("motion_id") or ""
        film = repo.get_motion_film(self.conn, motion_id)
        if film is None:
            jobs.finish(
                self.conn,
                job["id"],
                status="failed",
                error=i18n.tr("worker.motion_deleted"),
            )
            return
        raw_script = str(film.get("script") or "").strip()
        if not raw_script:
            jobs.finish(
                self.conn,
                job["id"],
                status="failed",
                error=i18n.tr("motion.script_missing"),
            )
            repo.update_motion_film(
                self.conn,
                motion_id,
                status="failed",
                stage=i18n.tr("worker.failed"),
                error=i18n.tr("motion.script_missing"),
            )
            return
        try:
            script = MotionScript.model_validate_json(raw_script)
        except Exception as exc:
            message = i18n.tr("motion.script_invalid", detail=str(exc)[:200])
            jobs.finish(self.conn, job["id"], status="failed", error=message)
            repo.update_motion_film(
                self.conn,
                motion_id,
                status="failed",
                stage=i18n.tr("worker.failed"),
                error=message,
            )
            return

        repo.update_motion_film(
            self.conn,
            motion_id,
            status="rendering",
            stage=i18n.tr("worker.motion_rendering"),
            progress=0.01,
            error="",
        )
        self._job_progress(
            job["id"], 0.01, i18n.tr("worker.motion_rendering"), i18n.tr("worker.preparing")
        )

        def progress(ratio: float, message: str) -> None:
            repo.update_motion_film(self.conn, motion_id, progress=ratio, stage=message)
            self._job_progress(job["id"], ratio, message)

        try:
            result = motion_render_mod.render_motion(
                self.settings,
                film=film,
                script=script,
                audio_path=film.get("audio_path") or None,
                assets=repo.list_motion_assets(self.conn, motion_id),
                on_progress=progress,
            )
        except Exception:
            repo.update_motion_film(self.conn, motion_id, status="failed")
            raise

        repo.update_motion_film(
            self.conn,
            motion_id,
            status="ready",
            stage=i18n.tr("worker.motion_ready"),
            progress=1.0,
            output_path=result["output_path"],
            poster_path=result["poster_path"],
            duration=result["duration"],
            rendered_at=now_iso(),
            error="",
        )
        jobs.finish(self.conn, job["id"], status="done")
        log.info("film motion %s rendu en %.1f s", motion_id, result["duration"])

    # -------------------------------------------------------------- studio lyrics
    def run_lyrics_transcribe(self, job: dict) -> None:
        lyric_id = job.get("lyric_id") or ""
        row = repo.get_lyric_video(self.conn, lyric_id)
        if row is None:
            jobs.finish(
                self.conn,
                job["id"],
                status="failed",
                error=i18n.tr("worker.lyric_deleted"),
            )
            return
        payload = job.get("payload") or {}
        auto_render = bool(payload.get("render"))
        repo.update_lyric_video(
            self.conn,
            lyric_id,
            status="processing",
            stage=i18n.tr("worker.lyric_transcribing"),
            progress=0.02,
            error="",
        )
        self._job_progress(
            job["id"],
            0.02,
            i18n.tr("worker.lyric_transcribing"),
            i18n.tr("worker.lyric_transcribing"),
        )

        def progress(ratio: float, message: str) -> None:
            mapped = 0.04 + max(0.0, min(1.0, ratio)) * 0.9
            repo.update_lyric_video(
                self.conn, lyric_id, status="processing", stage=message, progress=mapped
            )
            self._job_progress(job["id"], mapped, message)

        audio_path = Path(str(row.get("audio_path") or ""))
        if not audio_path.is_file():
            raise MediaError(i18n.tr("lyric.audio_invalid"))
        language_raw = str(row.get("language") or "").strip().lower()
        language = None if language_raw in ("", "auto") else language_raw
        try:
            segments, detected = transcribe_mod.transcribe(
                self.settings,
                audio_path,
                duration=float(row.get("duration_s") or 0.0),
                language=language,
                on_progress=progress,
            )
        except TranscribeError as exc:
            if str(exc).strip() == i18n.tr("transcribe.no_speech"):
                raise TranscribeError(i18n.tr("lyric.no_speech")) from exc
            raise
        script = lyric_timeline_mod.build_script(
            segments,
            title=str(row.get("title") or "Lyrics"),
            style=str(row.get("style") or "viral"),
            language=detected or (language or ""),
            duration=float(row.get("duration_s") or 0.0),
        )
        if not script.lines:
            raise TranscribeError(i18n.tr("lyric.no_speech"))
        repo.update_lyric_video(
            self.conn,
            lyric_id,
            script=script.model_dump(),
            detected_language=detected or "",
            status="planned",
            stage=i18n.tr("worker.lyric_transcribed", n=len(script.lines)),
            progress=1.0,
            error="",
        )
        jobs.finish(self.conn, job["id"], status="done")
        log.info(
            "vidéo lyrics %s transcrite (%d lignes, %.1f s)",
            lyric_id,
            len(script.lines),
            float(row.get("duration_s") or 0.0),
        )
        if auto_render:
            repo.update_lyric_video(
                self.conn,
                lyric_id,
                status="rendering",
                stage=i18n.tr("worker.lyric_queued"),
                progress=0.0,
                error="",
            )
            jobs.enqueue(self.conn, kind="lyrics_render", lyric_id=lyric_id, payload={})

    def run_lyrics_render(self, job: dict) -> None:
        lyric_id = job.get("lyric_id") or ""
        row = repo.get_lyric_video(self.conn, lyric_id)
        if row is None:
            jobs.finish(
                self.conn,
                job["id"],
                status="failed",
                error=i18n.tr("worker.lyric_deleted"),
            )
            return
        raw_script = str(row.get("script") or "").strip()
        if not raw_script:
            message = i18n.tr("lyric.script_missing")
            jobs.finish(self.conn, job["id"], status="failed", error=message)
            repo.update_lyric_video(
                self.conn,
                lyric_id,
                status="failed",
                stage=i18n.tr("worker.failed"),
                error=message,
            )
            return
        try:
            script = LyricsScript.model_validate_json(raw_script)
        except Exception as exc:
            message = i18n.tr("lyric.script_invalid", detail=str(exc)[:200])
            jobs.finish(self.conn, job["id"], status="failed", error=message)
            repo.update_lyric_video(
                self.conn,
                lyric_id,
                status="failed",
                stage=i18n.tr("worker.failed"),
                error=message,
            )
            return
        repo.update_lyric_video(
            self.conn,
            lyric_id,
            status="rendering",
            stage=i18n.tr("worker.lyric_rendering"),
            progress=0.01,
            error="",
        )
        self._job_progress(
            job["id"], 0.01, i18n.tr("worker.lyric_rendering"), i18n.tr("worker.preparing")
        )

        def progress(ratio: float, message: str) -> None:
            repo.update_lyric_video(self.conn, lyric_id, progress=ratio, stage=message)
            self._job_progress(job["id"], ratio, message)

        raw_sequences = row.get("sequences") or "[]"
        try:
            sequences = (
                json.loads(raw_sequences) if isinstance(raw_sequences, str) else raw_sequences
            )
        except Exception:
            sequences = []
        if not isinstance(sequences, list):
            sequences = []
        try:
            result = lyric_render_mod.render_lyrics(
                self.settings,
                lyric=row,
                script=script,
                audio_path=row.get("audio_path") or None,
                sequences=sequences,
                on_progress=progress,
            )
        except Exception:
            repo.update_lyric_video(self.conn, lyric_id, status="failed")
            raise
        repo.update_lyric_video(
            self.conn,
            lyric_id,
            status="ready",
            stage=i18n.tr("worker.lyric_ready"),
            progress=1.0,
            output_path=result["output_path"],
            poster_path=result["poster_path"],
            duration=result["duration"],
            rendered_at=now_iso(),
            error="",
        )
        jobs.finish(self.conn, job["id"], status="done")
        log.info("vidéo lyrics %s rendue en %.1f s", lyric_id, result["duration"])

    # ------------------------------------------------------------------ boucle
    def process(self, job: dict) -> None:
        log.info("travail %s (%s) pour %s", job["id"], job["kind"], job["project_id"])
        # La langue choisie dans l'interface pilote les messages persistés.
        with i18n.locale_scope(i18n.get_ui_language(self.conn)):
            try:
                if job["kind"] == "analyze":
                    self.run_analyze(job)
                elif job["kind"] == "render":
                    self.run_render(job)
                elif job["kind"] == "publish":
                    self.run_publish(job)
                elif job["kind"] == "motion_plan":
                    self.run_motion_plan(job)
                elif job["kind"] == "motion_render":
                    self.run_motion_render(job)
                elif job["kind"] == "lyrics_transcribe":
                    self.run_lyrics_transcribe(job)
                elif job["kind"] == "lyrics_render":
                    self.run_lyrics_render(job)
                else:
                    jobs.finish(
                        self.conn,
                        job["id"],
                        status="failed",
                        error=i18n.tr("worker.unknown_type"),
                    )
            except PehiError as exc:
                self._fail(job, str(exc))
            except Exception as exc:  # ne jamais tuer le worker pour un clip
                log.exception("travail %s : erreur inattendue", job["id"])
                self._fail(job, i18n.tr("worker.internal", error=exc))

    def _fail(self, job: dict, message: str) -> None:
        log.error("travail %s échoué : %s", job["id"], message)
        jobs.finish(self.conn, job["id"], status="failed", error=message[:800])
        # Un rendu qui échoue ne condamne pas l'analyse : le projet reste
        # exploitable, seul le clip est marqué en échec. Un échec de publication
        # ne doit surtout pas invalider un clip déjà rendu.
        if job["kind"] == "analyze":
            repo.set_progress(
                self.conn,
                job["project_id"],
                status="failed",
                stage=i18n.tr("worker.failed"),
                error=message[:800],
            )
        if job["kind"] == "render" and job.get("clip_id"):
            repo.update_clip(self.conn, job["clip_id"], status="failed", error=message[:800])
        if job["kind"] in ("motion_plan", "motion_render") and job.get("motion_id"):
            repo.update_motion_film(
                self.conn,
                job["motion_id"],
                status="failed",
                stage=i18n.tr("worker.failed"),
                error=message[:800],
            )
        if job["kind"] in ("lyrics_transcribe", "lyrics_render") and job.get("lyric_id"):
            repo.update_lyric_video(
                self.conn,
                job["lyric_id"],
                status="failed",
                stage=i18n.tr("worker.failed"),
                error=message[:800],
            )

    def run_once(self) -> bool:
        with i18n.locale_scope(i18n.get_ui_language(self.conn)):
            publications.mark_published(self.conn)
            publications.enqueue_due_tiktok(self.conn)
            publications.poll_tiktok(self.settings, self.conn)
        job = jobs.claim(self.conn)
        if job is None:
            return False
        self.process(job)
        return True

    def run_forever(self, *, stop: threading.Event | None = None, poll: float = 1.2) -> None:
        jobs.fail_stale(self.conn)
        publications.mark_orphaned(self.conn)
        log.info("worker prêt (base %s)", self.settings.db_path)
        while stop is None or not stop.is_set():
            if not self.run_once():
                time.sleep(poll)


def start_worker_thread(settings: Settings) -> tuple[threading.Thread, threading.Event]:
    stop = threading.Event()

    def target() -> None:
        worker = Worker(settings)
        try:
            worker.run_forever(stop=stop)
        finally:
            worker.close()

    thread = threading.Thread(target=target, name="pehi-worker", daemon=True)
    thread.start()
    return thread, stop


def process_until_done(
    settings: Settings, *, job_id: str, timeout: float = 4 * 3600
) -> dict:
    """Exécute les travaux d'un projet dans le processus courant (CLI, tests)."""
    worker = Worker(settings)
    started = time.monotonic()
    try:
        while time.monotonic() - started < timeout:
            job = jobs.get_job(worker.conn, job_id)
            if job and job["status"] in ("done", "failed", "cancelled"):
                return job
            if not worker.run_once():
                time.sleep(0.2)
        raise TimeoutError(i18n.tr("worker.timeout"))
    finally:
        worker.close()


def run_job_now(settings: Settings, job_id: str) -> dict:
    """Utile aux tests : exécute un travail précis sans passer par la boucle."""
    worker = Worker(settings)
    try:
        job = jobs.claim_by_id(worker.conn, job_id)
        if job is None:
            raise PehiError(i18n.tr("worker.job_not_found"))
        worker.process(job)
        return jobs.get_job(worker.conn, job_id) or job
    finally:
        worker.close()
