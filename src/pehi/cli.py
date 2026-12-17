"""CLI Pehi-Clip : importer, analyser, monter, servir.

La langue suit ``PEHI_LANG`` (en/fr) ou ``--lang`` ; sans indication, la CLI
reprend la langue enregistrée dans l'interface (table ``app_settings``).
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from types import SimpleNamespace

import typer
from rich.console import Console
from rich.table import Table

from . import __version__, i18n, jobs, repo
from .config import Settings
from .db import connect, init_db
from .errors import PehiError
from .i18n import tr
from .util import fmt_timecode_ms, free_disk_gb, friendly_duration

# Les aides Typer sont figées à l'import : PEHI_LANG (ou .env) les localise.
_boot_lang = os.environ.get("PEHI_LANG") or ""
if not _boot_lang:
    try:
        _boot_lang = Settings().pehi_lang
    except Exception:
        _boot_lang = ""
i18n.set_locale(_boot_lang)

app = typer.Typer(add_completion=False, no_args_is_help=True)
console = Console()


@app.callback(help=tr("cli.root_help"))
def root(
    ctx: typer.Context,
    db: Path | None = typer.Option(None, "--db", help=tr("cli.db_option")),
    lang: str = typer.Option("", "--lang", help=tr("cli.lang_option")),
) -> None:
    """Pehi-Clip — long videos into short clips."""
    settings = Settings()
    if db is not None:
        settings.db_path = db
    settings.ensure_dirs()
    if lang:
        i18n.set_locale(lang)
    elif not (os.environ.get("PEHI_LANG") or settings.pehi_lang) and settings.db_path.is_file():
        try:
            conn = connect(settings.db_path, check_same_thread=False)
            try:
                i18n.set_locale(i18n.get_ui_language(conn))
            finally:
                conn.close()
        except Exception:  # base absente ou schéma ancien : on garde le défaut
            pass
    ctx.obj = SimpleNamespace(settings=settings)


def _settings(ctx: typer.Context) -> Settings:
    return ctx.obj.settings


def _status(value: str) -> str:
    key = f"status.{value}"
    label = tr(key)
    return value if label == key else label


@app.command("init-db", help=tr("cli.init_db_help"))
def init_db_command(ctx: typer.Context) -> None:
    """Create the database and its schema."""
    settings = _settings(ctx)
    init_db(settings.db_path)
    console.print(tr("cli.db_ready", path=settings.db_path))


@app.command(help=tr("cli.serve_help"))
def serve(
    ctx: typer.Context,
    host: str = typer.Option("127.0.0.1", help=tr("cli.host_option")),
    port: int = typer.Option(8720, help=tr("cli.port_option")),
    worker: bool = typer.Option(True, "--worker/--no-worker", help=tr("cli.worker_option")),
) -> None:
    """Start the API, the worker, and serve the React build if present."""
    import uvicorn

    from .api import create_app

    settings = _settings(ctx)
    application = create_app(settings, start_worker=worker)
    console.print(
        f"[bold]Pehi-Clip[/bold] {__version__} — "
        f"{settings.ai_provider}/{settings.ai_model or tr('cli.default_value')}"
    )
    console.print(f"Interface: [link]http://{host}:{port}[/link]")
    uvicorn.run(application, host=host, port=port, log_level="info")


@app.command(help=tr("cli.work_help"))
def work(ctx: typer.Context) -> None:
    """Process pending jobs (separate worker)."""
    from .worker import Worker

    settings = _settings(ctx)
    Worker(settings).run_forever()


@app.command(help=tr("cli.analyze_help"))
def analyze(
    ctx: typer.Context,
    source: str = typer.Argument(..., help=tr("cli.source_option")),
    title: str = typer.Option("", help=tr("cli.title_option")),
    mock: bool = typer.Option(False, "--mock", help=tr("cli.mock_option")),
    moments: int = typer.Option(0, "--moments", help=tr("cli.moments_option")),
) -> None:
    """Import, transcribe, and analyze a video, then list the moments."""
    from .worker import process_until_done

    settings = _settings(ctx)
    if mock:
        settings.ai_provider = "mock"
    if moments:
        settings.max_moments = moments

    candidate = Path(source).expanduser()
    if candidate.is_file():
        source_kind, source_path, source_url = "file", str(candidate.resolve()), ""
        default_title = candidate.stem
    elif source.startswith(("http://", "https://")):
        source_kind, source_path, source_url = "url", "", source
        default_title = tr("cli.default_title")
    else:
        raise typer.BadParameter(tr("cli.bad_source"))

    conn = connect(settings.db_path, check_same_thread=False)
    try:
        project = repo.create_project(
            conn,
            title=title.strip() or default_title,
            source_kind=source_kind,
            source_url=source_url,
            source_path=source_path,
            language=settings.language,
        )
        assert project is not None
        job = jobs.enqueue(conn, kind="analyze", project_id=project["id"])
    finally:
        conn.close()

    console.print(
        tr(
            "cli.project_started",
            id=project["id"],
            provider=settings.ai_provider,
            model=settings.whisper_model,
        )
    )
    result = process_until_done(settings, job_id=job["id"])
    if result["status"] != "done":
        console.print(
            f"[red]{tr('cli.failed', error=result.get('error') or tr('cli.unknown'))}[/red]"
        )
        raise typer.Exit(code=1)

    conn = connect(settings.db_path, check_same_thread=False)
    try:
        _print_project(conn, project["id"])
    finally:
        conn.close()


@app.command("list", help=tr("cli.list_help"))
def list_projects(ctx: typer.Context) -> None:
    """List the projects."""
    conn = connect(_settings(ctx).db_path, check_same_thread=False)
    try:
        projects = repo.list_projects(conn)
    finally:
        conn.close()
    if not projects:
        console.print(f"[dim]{tr('cli.no_projects')}[/dim]")
        return
    table = Table(title=tr("cli.projects_title"))
    table.add_column(tr("cli.col.id"))
    table.add_column(tr("cli.col.title"))
    table.add_column(tr("cli.col.duration"), justify="right")
    table.add_column(tr("cli.col.moments"), justify="right")
    table.add_column(tr("cli.col.clips"), justify="right")
    table.add_column(tr("cli.col.status"))
    for project in projects:
        table.add_row(
            project["id"],
            project["title"][:48],
            friendly_duration(project.get("duration") or 0),
            str(project.get("moments_count") or 0),
            f"{project.get('clips_ready') or 0}/{project.get('clips_count') or 0}",
            _status(project["status"]),
        )
    console.print(table)


@app.command(help=tr("cli.show_help"))
def show(ctx: typer.Context, project_id: str) -> None:
    """Project detail: moments and clips."""
    conn = connect(_settings(ctx).db_path, check_same_thread=False)
    try:
        _print_project(conn, project_id)
    finally:
        conn.close()


@app.command(help=tr("cli.render_help"))
def render(
    ctx: typer.Context,
    project_id: str,
    moment: list[str] = typer.Option(None, "--moment", "-m", help=tr("cli.moment_option")),
    all_moments: bool = typer.Option(False, "--all", help=tr("cli.all_option")),
    aspect: str = typer.Option("9:16", help=tr("cli.aspect_option")),
    reframe: str = typer.Option("auto", help=tr("cli.reframe_option")),
    preset: str = typer.Option("", help=tr("cli.preset_option")),
    animation: str = typer.Option("", help=tr("cli.animation_option")),
    highlight: str = typer.Option("", help=tr("cli.highlight_option")),
    position: str = typer.Option("", help=tr("cli.position_option")),
    accent: str = typer.Option("", help=tr("cli.accent_option")),
) -> None:
    """Render one or more clips for a project."""
    from .worker import process_until_done

    settings = _settings(ctx)
    conn = connect(settings.db_path, check_same_thread=False)
    try:
        project = repo.get_project(conn, project_id)
        if project is None:
            console.print(f"[red]{tr('cli.project_not_found')}[/red]")
            raise typer.Exit(code=1)
        all_moments_list = repo.list_moments(conn, project_id)
        if moment:
            wanted = set(moment)
            selection = [item for item in all_moments_list if item["id"] in wanted]
        elif all_moments:
            selection = all_moments_list
        else:
            selection = [item for item in all_moments_list if item["selected"]]
        if not selection:
            console.print(f"[yellow]{tr('cli.no_moment')}[/yellow]")
            raise typer.Exit(code=1)

        overrides = {
            key: value
            for key, value in (
                ("animation", animation),
                ("highlight", highlight),
                ("position", position),
                ("active", accent),
            )
            if value
        }
        pending: list[tuple[str, str]] = []
        for item in selection:
            style: dict[str, object] = {
                "subtitle_preset": preset or settings.subtitle_preset,
                "hook": item["title"],
                "progress_bar": True,
                "watermark": "",
            }
            if overrides:
                style["subtitle_style"] = overrides
            clip = repo.create_clip(
                conn,
                project_id=project_id,
                moment_id=item["id"],
                title=item["title"],
                start_time=float(item["start_time"]),
                end_time=float(item["end_time"]),
                aspect=aspect,
                reframe=reframe,
                style=style,
            )
            repo.update_clip(conn, clip["id"], status="queued")
            job = jobs.enqueue(
                conn, kind="render", project_id=project_id, clip_id=clip["id"]
            )
            pending.append((clip["id"], job["id"]))
    finally:
        conn.close()

    for clip_id, job_id in pending:
        console.print(tr("cli.rendering", id=clip_id))
        result = process_until_done(settings, job_id=job_id)
        conn = connect(settings.db_path, check_same_thread=False)
        try:
            clip = repo.get_clip(conn, clip_id)
        finally:
            conn.close()
        if result["status"] == "done" and clip and clip.get("output_path"):
            console.print(f"  [green]✓[/green] {clip['output_path']}")
        else:
            console.print(
                f"  [red]✗[/red] {result.get('error') or tr('cli.render_failed')}"
            )


@app.command("clips", help=tr("cli.clips_help"))
def clips(ctx: typer.Context) -> None:
    """List the clips of every project."""
    conn = connect(_settings(ctx).db_path, check_same_thread=False)
    try:
        items = repo.list_all_clips(conn)
    finally:
        conn.close()
    if not items:
        console.print(f"[dim]{tr('cli.no_clips')}[/dim]")
        return
    table = Table(title=tr("cli.clips_page"))
    table.add_column(tr("cli.col.id"))
    table.add_column(tr("cli.col.title"))
    table.add_column(tr("cli.col.duration"), justify="right")
    table.add_column(tr("cli.col.format"))
    table.add_column(tr("cli.col.status"))
    table.add_column(tr("cli.col.file"))
    for clip in items:
        table.add_row(
            clip["id"],
            clip["title"][:42],
            friendly_duration(clip["end_time"] - clip["start_time"]),
            clip["aspect"],
            clip["status"],
            clip.get("output_path") or "—",
        )
    console.print(table)


@app.command(help=tr("cli.doctor_help"))
def doctor(ctx: typer.Context) -> None:
    """Check ffmpeg, the Whisper model, the AI, and the disk."""
    from .ai import AiClient
    from .pipeline.transcribe import probe_model

    settings = _settings(ctx)
    table = Table(title=tr("cli.doctor_title"))
    table.add_column(tr("cli.col.check"))
    table.add_column(tr("cli.col.state"))
    table.add_column(tr("cli.col.detail"))

    def add(label: str, ok: bool, detail: str) -> None:
        state = tr("cli.ok") if ok else tr("cli.failed_state")
        color = "green" if ok else "red"
        table.add_row(label, f"[{color}]{state}[/{color}]", detail)

    add("ffmpeg", bool(shutil.which("ffmpeg")), shutil.which("ffmpeg") or tr("cli.absent"))
    add("ffprobe", bool(shutil.which("ffprobe")), shutil.which("ffprobe") or tr("cli.absent"))

    whisper = probe_model(settings)
    add(
        tr("cli.whisper_label", model=whisper["model"]),
        True,
        tr(
            "cli.downloaded_size",
            size=whisper["size_mb"],
            state=tr("cli.downloaded") if whisper["downloaded"] else tr("cli.to_download"),
        ),
    )

    try:
        from . import ai_config

        conn = connect(settings.db_path, check_same_thread=False)
        try:
            config = ai_config.resolve(settings, conn)
            describe = ai_config.describe(settings, conn)
        finally:
            conn.close()
        probe = AiClient(settings, config).probe()
        add(
            tr(
                "cli.ai_label",
                provider=probe.get("provider"),
                model=probe.get("model"),
            ),
            bool(probe.get("ok")),
            str(probe.get("detail") or tr("cli.key_accepted", source=describe["source"])),
        )
    except PehiError as exc:
        add(tr("cli.ai_label", provider=settings.ai_provider, model=""), False, str(exc))

    free = free_disk_gb(settings.data_dir)
    add(tr("cli.database_label"), settings.db_path.is_file(), str(settings.db_path.resolve()))
    add(tr("doctor.disk"), free > 0.6, tr("cli.free", gb=free))
    console.print(table)


@app.command(help=tr("cli.clean_help"))
def clean(
    ctx: typer.Context,
    everything: bool = typer.Option(False, "--all", help=tr("cli.all_media_option")),
) -> None:
    """Clear the caches (and optionally the media)."""
    settings = _settings(ctx)
    settings.ensure_dirs()
    if everything:
        for folder in (settings.media_dir, settings.clips_dir, settings.motion_dir):
            for child in folder.iterdir():
                if child.is_dir():
                    shutil.rmtree(child, ignore_errors=True)
                else:
                    child.unlink(missing_ok=True)
        console.print(f"[green]{tr('cli.media_removed')}[/green]")
    for folder in (settings.transcripts_cache_dir, settings.posters_cache_dir):
        for child in folder.iterdir():
            if child.is_file():
                child.unlink(missing_ok=True)
    console.print(
        f"[green]{tr('cli.caches_cleared', path=settings.cache_dir.resolve())}[/green]"
    )


def _print_project(conn, project_id: str) -> None:
    project = repo.get_project(conn, project_id)
    if project is None:
        console.print(f"[red]{tr('cli.project_not_found')}[/red]")
        raise typer.Exit(code=1)
    console.print(
        f"\n[bold]{project['title']}[/bold]  ({project['id']}) — "
        f"{friendly_duration(project.get('duration') or 0)}, {_status(project['status'])}"
    )
    if project.get("error"):
        console.print(f"[red]{project['error']}[/red]")

    moments = repo.list_moments(conn, project_id)
    if moments:
        table = Table(title=tr("cli.moments_title", n=len(moments)))
        table.add_column(tr("cli.col.id"))
        table.add_column(tr("cli.col.score"), justify="right")
        table.add_column(tr("cli.col.title"))
        table.add_column(tr("cli.col.start"), justify="right")
        table.add_column(tr("cli.col.end"), justify="right")
        table.add_column(tr("cli.col.category"))
        table.add_column(tr("cli.col.kept"), justify="center")
        for moment in moments:
            category_key = f"category.{moment['category']}"
            category = tr(category_key)
            table.add_row(
                moment["id"],
                f"{moment['score']:.0f}",
                moment["title"][:52],
                fmt_timecode_ms(moment["start_time"]),
                fmt_timecode_ms(moment["end_time"]),
                moment["category"] if category == category_key else category,
                "✓" if moment["selected"] else "—",
            )
        console.print(table)

    clips = repo.list_clips(conn, project_id)
    if clips:
        table = Table(title=tr("cli.clips_title", n=len(clips)))
        table.add_column(tr("cli.col.id"))
        table.add_column(tr("cli.col.title"))
        table.add_column(tr("cli.col.status"))
        table.add_column(tr("cli.col.file"))
        for clip in clips:
            table.add_row(
                clip["id"],
                clip["title"][:40],
                _status(clip["status"]),
                clip.get("output_path") or "—",
            )
        console.print(table)


motion_app = typer.Typer(
    add_completion=False, no_args_is_help=True, help=tr("cli.motion_help")
)
app.add_typer(motion_app, name="motion")


@motion_app.command("create", help=tr("cli.motion_create_help"))
def motion_create(
    ctx: typer.Context,
    brief: str = typer.Argument(..., help=tr("cli.motion_brief_argument")),
    title: str = typer.Option("", help=tr("cli.motion_title_option")),
    format: str = typer.Option("16:9", help=tr("cli.motion_format_option")),
    duration: float = typer.Option(0.0, help=tr("cli.motion_duration_option")),
    fps: int = typer.Option(0, help=tr("cli.motion_fps_option")),
    lang: str = typer.Option("", help=tr("cli.motion_lang_option")),
    palette: str = typer.Option("", help=tr("cli.motion_palette_option")),
    context: str = typer.Option("", help=tr("cli.motion_context_option")),
    mode: str = typer.Option("cinetic", help=tr("cli.motion_mode_option")),
    plan: bool = typer.Option(True, "--plan/--no-plan", help=tr("cli.motion_no_plan_option")),
    render_film: bool = typer.Option(
        False, "--render/--no-render", help=tr("cli.motion_render_option")
    ),
) -> None:
    """Create a motion film and generate its script."""
    from .motion.catalog import FORMATS, FPS_OPTIONS
    from .motion.models import MotionScript
    from .motion.palettes import PALETTES
    from .worker import process_until_done

    settings = _settings(ctx)
    clean_brief = " ".join(brief.split())
    if len(clean_brief) < 20:
        raise typer.BadParameter(tr("schema.motion_brief_short", min=20))
    if format not in FORMATS:
        raise typer.BadParameter(tr("schema.unknown_format", value=format))
    if palette and palette not in PALETTES:
        raise typer.BadParameter(tr("schema.motion_unknown_palette", value=palette))
    if mode not in ("cinetic", "templates"):
        raise typer.BadParameter(tr("cli.motion_mode_error"))
    target = duration or settings.motion_default_duration_s
    if not settings.motion_min_duration_s <= target <= settings.motion_max_duration_s:
        raise typer.BadParameter(
            tr(
                "schema.motion_bad_duration_range",
                min=f"{settings.motion_min_duration_s:.0f}",
                max=f"{settings.motion_max_duration_s:.0f}",
            )
        )
    rate = fps or settings.motion_fps
    if rate not in FPS_OPTIONS:
        raise typer.BadParameter(tr("schema.motion_bad_fps"))
    clean_title = " ".join(title.split()) or (
        clean_brief[:64] if len(clean_brief) <= 64 else clean_brief[:64].rsplit(" ", 1)[0] + "…"
    )
    conn = connect(settings.db_path, check_same_thread=False)
    try:
        language = (lang.strip() or i18n.get_ui_language(conn) or "en").lower()
        film = repo.create_motion_film(
            conn,
            title=clean_title,
            brief=clean_brief,
            context=context.strip(),
            language=language,
            format=format,
            duration_s=target,
            fps=rate,
            palette_id=palette,
            mode=mode,
        )
        assert film is not None
        job = None
        if plan:
            repo.update_motion_film(
                conn, film["id"], status="planning", stage=tr("worker.motion_planning"), progress=0.02
            )
            job = jobs.enqueue(conn, kind="motion_plan", motion_id=film["id"], payload={})
    finally:
        conn.close()

    console.print(tr("cli.motion_created", id=film["id"], title=film["title"]))
    if not plan:
        return
    assert job is not None
    console.print(tr("cli.motion_planning"))
    result = process_until_done(settings, job_id=job["id"])
    if result["status"] != "done":
        console.print(
            f"[red]{tr('cli.failed', error=result.get('error') or tr('cli.unknown'))}[/red]"
        )
        raise typer.Exit(code=1)
    conn = connect(settings.db_path, check_same_thread=False)
    try:
        film = repo.get_motion_film(conn, film["id"]) or film
    finally:
        conn.close()
    try:
        script = MotionScript.model_validate_json(film.get("script") or "{}")
        console.print(
            tr("cli.motion_planned", scenes=len(script.scenes), duration=script.total_duration)
        )
    except Exception:
        pass
    if not render_film:
        return
    conn = connect(settings.db_path, check_same_thread=False)
    try:
        repo.update_motion_film(
            conn, film["id"], status="rendering", stage=tr("worker.motion_queued"), progress=0.0
        )
        render_job = jobs.enqueue(conn, kind="motion_render", motion_id=film["id"], payload={})
    finally:
        conn.close()
    result = process_until_done(settings, job_id=render_job["id"])
    conn = connect(settings.db_path, check_same_thread=False)
    try:
        film = repo.get_motion_film(conn, film["id"]) or film
    finally:
        conn.close()
    if result["status"] != "done":
        console.print(
            f"[red]{tr('cli.failed', error=result.get('error') or tr('cli.unknown'))}[/red]"
        )
        raise typer.Exit(code=1)
    console.print(
        tr(
            "cli.motion_rendered",
            path=film.get("output_path") or "",
            duration=float(film.get("duration") or 0),
        )
    )


@motion_app.command("list", help=tr("cli.motion_list_help"))
def motion_list(ctx: typer.Context) -> None:
    """List motion films."""
    conn = connect(_settings(ctx).db_path, check_same_thread=False)
    try:
        films = repo.list_motion_films(conn)
    finally:
        conn.close()
    if not films:
        console.print(f"[dim]{tr('cli.motion_none')}[/dim]")
        return
    table = Table(title=tr("cli.motion_help"))
    table.add_column(tr("cli.col.id"))
    table.add_column(tr("cli.col.title"))
    table.add_column(tr("cli.col.format"))
    table.add_column(tr("cli.col.duration"), justify="right")
    table.add_column(tr("cli.col.status"))
    for film in films:
        table.add_row(
            film["id"],
            film["title"][:42],
            film["format"],
            friendly_duration(float(film.get("duration") or film.get("duration_s") or 0)),
            _status(film["status"]),
        )
    console.print(table)


@motion_app.command("show", help=tr("cli.motion_show_help"))
def motion_show(ctx: typer.Context, film_id: str) -> None:
    """Show a motion film and its scenes."""
    from .motion.models import MotionScript

    conn = connect(_settings(ctx).db_path, check_same_thread=False)
    try:
        film = repo.get_motion_film(conn, film_id)
    finally:
        conn.close()
    if film is None:
        console.print(f"[red]{tr('api.motion_not_found')}[/red]")
        raise typer.Exit(code=1)
    console.print(
        f"\n[bold]{film['title']}[/bold]  ({film['id']}) — {film['format']}, "
        f"{float(film.get('duration_s') or 0):.1f} s, {_status(film['status'])}"
    )
    if film.get("error"):
        console.print(f"[red]{film['error']}[/red]")
    if film.get("output_path"):
        console.print(f"{film['output_path']}")
    raw = str(film.get("script") or "").strip()
    if not raw:
        return
    try:
        script = MotionScript.model_validate_json(raw)
    except Exception as exc:
        console.print(f"[red]{exc}[/red]")
        return
    console.print(
        f"{script.palette.id} · {script.palette.ground} / {script.palette.ink} / "
        f"{script.palette.accent} · {script.total_duration:.1f} s"
    )
    console.print(tr("cli.motion_scenes"))
    table = Table()
    table.add_column(tr("cli.col.id"))
    table.add_column("template")
    table.add_column(tr("cli.col.title"))
    table.add_column(tr("cli.col.duration"), justify="right")
    table.add_column("transition")
    for scene in script.scenes:
        text = scene.text or " · ".join(scene.lines) or scene.subtext
        table.add_row(
            scene.id,
            scene.template,
            text[:44],
            f"{scene.duration:.1f} s",
            scene.transition.type,
        )
    console.print(table)


@motion_app.command("render", help=tr("cli.motion_render_help"))
def motion_render(ctx: typer.Context, film_id: str) -> None:
    """Render a motion film to MP4."""
    from .worker import process_until_done

    settings = _settings(ctx)
    conn = connect(settings.db_path, check_same_thread=False)
    try:
        film = repo.get_motion_film(conn, film_id)
        if film is None:
            console.print(f"[red]{tr('api.motion_not_found')}[/red]")
            raise typer.Exit(code=1)
        if not str(film.get("script") or "").strip():
            console.print(f"[red]{tr('motion.script_missing')}[/red]")
            raise typer.Exit(code=1)
        repo.update_motion_film(
            conn, film_id, status="rendering", stage=tr("worker.motion_queued"), progress=0.0
        )
        job = jobs.enqueue(conn, kind="motion_render", motion_id=film_id, payload={})
    finally:
        conn.close()
    result = process_until_done(settings, job_id=job["id"])
    conn = connect(settings.db_path, check_same_thread=False)
    try:
        film = repo.get_motion_film(conn, film_id) or film
    finally:
        conn.close()
    if result["status"] != "done":
        console.print(
            f"[red]{tr('cli.failed', error=result.get('error') or tr('cli.unknown'))}[/red]"
        )
        raise typer.Exit(code=1)
    console.print(
        tr(
            "cli.motion_rendered",
            path=film.get("output_path") or "",
            duration=float(film.get("duration") or 0),
        )
    )


@motion_app.command("delete", help=tr("cli.motion_delete_help"))
def motion_delete(ctx: typer.Context, film_id: str) -> None:
    """Delete a motion film and its files."""
    settings = _settings(ctx)
    conn = connect(settings.db_path, check_same_thread=False)
    try:
        film = repo.get_motion_film(conn, film_id)
        if film is None:
            console.print(f"[red]{tr('api.motion_not_found')}[/red]")
            raise typer.Exit(code=1)
        for key in ("output_path", "poster_path", "audio_path"):
            value = film.get(key)
            if value:
                Path(value).unlink(missing_ok=True)
        jobs.cancel_for_motion(conn, film_id)
        repo.delete_motion_film(conn, film_id)
    finally:
        conn.close()
    shutil.rmtree(settings.motion_dir / film_id, ignore_errors=True)
    console.print(f"[green]{tr('cli.motion_deleted', id=film_id)}[/green]")


lyrics_app = typer.Typer(
    add_completion=False, no_args_is_help=True, help=tr("cli.lyrics_help")
)
app.add_typer(lyrics_app, name="lyrics")


@lyrics_app.command("create", help=tr("cli.lyrics_create_help"))
def lyrics_create(
    ctx: typer.Context,
    source: str = typer.Argument(..., help=tr("cli.lyrics_source_argument")),
    title: str = typer.Option("", help=tr("cli.lyrics_title_option")),
    style: str = typer.Option("viral", help=tr("cli.lyrics_style_option")),
    format: str = typer.Option("9:16", help=tr("cli.lyrics_format_option")),
    fps: int = typer.Option(0, help=tr("cli.lyrics_fps_option")),
    lang: str = typer.Option("", help=tr("cli.lyrics_lang_option")),
    start: float = typer.Option(0.0, help=tr("cli.lyrics_start_option")),
    end: float = typer.Option(0.0, help=tr("cli.lyrics_end_option")),
    render_video: bool = typer.Option(
        True, "--render/--no-render", help=tr("cli.lyrics_no_render_option")
    ),
) -> None:
    """Create a lyric video from an audio/video file and render it."""
    from .errors import PehiError
    from .lyrics import audio as lyric_audio
    from .lyrics.presets import LYRIC_FORMATS, LYRIC_FPS, STYLE_PRESETS
    from .worker import process_until_done

    settings = _settings(ctx)
    candidate = Path(source).expanduser()
    if not candidate.is_file():
        raise typer.BadParameter(tr("cli.bad_source"))
    clean_style = style.strip().lower()
    if clean_style not in STYLE_PRESETS:
        raise typer.BadParameter(tr("cli.lyrics_style_option"))
    if format not in LYRIC_FORMATS:
        raise typer.BadParameter(tr("cli.lyrics_format_option"))
    rate = int(fps or settings.lyrics_fps or 30)
    if rate not in LYRIC_FPS:
        raise typer.BadParameter(tr("cli.lyrics_fps_option"))
    raw_lang = lang.strip().lower().replace("_", "-")
    language = "" if raw_lang in ("", "auto") else raw_lang.split("-")[0][:8]
    clean_title = " ".join(title.split())[:120] or (
        candidate.stem.replace("_", " ").replace("-", " ").strip()[:120]
        or tr("api.lyric_default_title")
    )
    conn = connect(settings.db_path, check_same_thread=False)
    lyric_id = ""
    try:
        row = repo.create_lyric_video(
            conn,
            title=clean_title,
            language=language,
            format=format,
            fps=rate,
            style=clean_style,
        )
        lyric_id = row["id"]
        folder = settings.lyrics_dir / lyric_id
        folder.mkdir(parents=True, exist_ok=True)
        suffix = candidate.suffix.lower() or ".mp3"
        source_dest = folder / f"source{suffix}"
        shutil.copy2(candidate, source_dest)
        try:
            from .lyrics import timeline as lyric_timeline

            total = lyric_audio.source_duration(source_dest)
            limit_s = float(settings.lyrics_max_duration_s or 0.0)
            if limit_s > 0 and total > limit_s + 0.05:
                raise PehiError(tr("lyric.duration_too_long", max=f"{limit_s:.0f}"))
            working = folder / "audio.m4a"
            duration = lyric_audio.prepare_audio(source_dest, working)
            initial_sequences: list[dict[str, float]] = []
            if start > 0 or end > 0:
                seq_start = max(0.0, float(start))
                seq_end = float(end) if end > 0 else duration
                initial_sequences = [
                    {"start": min(seq_start, duration), "end": min(seq_end, duration)}
                ]
            sequences = lyric_timeline.normalize_sequences(initial_sequences, duration)
        except PehiError as exc:
            console.print(f"[red]{exc}[/red]")
            repo.delete_lyric_video(conn, lyric_id)
            shutil.rmtree(folder, ignore_errors=True)
            raise typer.Exit(code=1) from exc
        repo.update_lyric_video(
            conn,
            lyric_id,
            source_path=str(source_dest),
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
            payload={"render": bool(render_video)},
        )
    finally:
        conn.close()
    console.print(tr("cli.lyrics_created", id=lyric_id, title=clean_title))
    console.print(tr("cli.lyrics_transcribing"))
    result = process_until_done(settings, job_id=job["id"])
    if result["status"] != "done":
        console.print(
            f"[red]{tr('cli.failed', error=result.get('error') or tr('cli.unknown'))}[/red]"
        )
        raise typer.Exit(code=1)
    if not render_video:
        conn = connect(settings.db_path, check_same_thread=False)
        try:
            row = repo.get_lyric_video(conn, lyric_id) or row
            _print_lyric(conn, row)
        finally:
            conn.close()
        return
    conn = connect(settings.db_path, check_same_thread=False)
    try:
        render_row = conn.execute(
            """SELECT id FROM jobs
               WHERE lyric_id = ? AND kind = 'lyrics_render'
               ORDER BY rowid DESC LIMIT 1""",
            (lyric_id,),
        ).fetchone()
        render_job_id = render_row["id"] if render_row else ""
    finally:
        conn.close()
    if not render_job_id:
        console.print(
            f"[red]{tr('cli.failed', error=tr('lyric.script_missing'))}[/red]"
        )
        raise typer.Exit(code=1)
    result = process_until_done(settings, job_id=render_job_id)
    conn = connect(settings.db_path, check_same_thread=False)
    try:
        row = repo.get_lyric_video(conn, lyric_id) or row
    finally:
        conn.close()
    if result["status"] != "done":
        console.print(
            f"[red]{tr('cli.failed', error=result.get('error') or tr('cli.unknown'))}[/red]"
        )
        raise typer.Exit(code=1)
    console.print(
        tr(
            "cli.lyrics_rendered",
            path=row.get("output_path") or "",
            duration=float(row.get("duration") or 0.0),
        )
    )


@lyrics_app.command("list", help=tr("cli.lyrics_list_help"))
def lyrics_list(ctx: typer.Context) -> None:
    """List lyric videos."""
    conn = connect(_settings(ctx).db_path, check_same_thread=False)
    try:
        rows = repo.list_lyric_videos(conn)
    finally:
        conn.close()
    if not rows:
        console.print(f"[dim]{tr('cli.lyrics_none')}[/dim]")
        return
    table = Table(title=tr("cli.lyrics_help"))
    table.add_column(tr("cli.col.id"))
    table.add_column(tr("cli.col.title"))
    table.add_column(tr("cli.col.format"))
    table.add_column(tr("cli.col.duration"), justify="right")
    table.add_column(tr("cli.col.status"))
    for row in rows:
        table.add_row(
            row["id"],
            row["title"][:42],
            row["format"],
            friendly_duration(float(row.get("duration") or row.get("duration_s") or 0)),
            _status(row["status"]),
        )
    console.print(table)


def _print_lyric(conn, row: dict) -> None:
    from .lyrics.models import LyricsScript

    console.print(
        f"\n[bold]{row['title']}[/bold]  ({row['id']}) — {row['style']}, "
        f"{row['format']}, {float(row.get('duration_s') or 0):.1f} s, "
        f"{_status(row['status'])}"
    )
    if row.get("error"):
        console.print(f"[red]{row['error']}[/red]")
    if row.get("output_path"):
        console.print(f"{row['output_path']}")
    raw = str(row.get("script") or "").strip()
    if not raw:
        return
    try:
        script = LyricsScript.model_validate_json(raw)
    except Exception as exc:
        console.print(f"[red]{exc}[/red]")
        return
    if script.bpm:
        console.print(f"BPM: {script.bpm:.1f}")
    console.print(tr("cli.lyrics_lines", n=len(script.lines)))
    table = Table()
    table.add_column(tr("cli.col.start"), justify="right")
    table.add_column(tr("cli.col.end"), justify="right")
    table.add_column(tr("cli.col.title"))
    for line in script.lines:
        table.add_row(
            fmt_timecode_ms(line.start),
            fmt_timecode_ms(line.end),
            line.text[:80],
        )
    console.print(table)


@lyrics_app.command("show", help=tr("cli.lyrics_show_help"))
def lyrics_show(ctx: typer.Context, lyric_id: str) -> None:
    """Show a lyric video and its timed lines."""
    conn = connect(_settings(ctx).db_path, check_same_thread=False)
    try:
        row = repo.get_lyric_video(conn, lyric_id)
        if row is None:
            console.print(f"[red]{tr('api.lyric_not_found')}[/red]")
            raise typer.Exit(code=1)
        _print_lyric(conn, row)
    finally:
        conn.close()


@lyrics_app.command("render", help=tr("cli.lyrics_render_help"))
def lyrics_render(ctx: typer.Context, lyric_id: str) -> None:
    """Render a lyric video to MP4."""
    from .worker import process_until_done

    settings = _settings(ctx)
    conn = connect(settings.db_path, check_same_thread=False)
    try:
        row = repo.get_lyric_video(conn, lyric_id)
        if row is None:
            console.print(f"[red]{tr('api.lyric_not_found')}[/red]")
            raise typer.Exit(code=1)
        if not str(row.get("script") or "").strip():
            console.print(f"[red]{tr('lyric.script_missing')}[/red]")
            raise typer.Exit(code=1)
        repo.update_lyric_video(
            conn,
            lyric_id,
            status="rendering",
            stage=tr("worker.lyric_queued"),
            progress=0.0,
            error="",
        )
        job = jobs.enqueue(conn, kind="lyrics_render", lyric_id=lyric_id, payload={})
    finally:
        conn.close()
    result = process_until_done(settings, job_id=job["id"])
    conn = connect(settings.db_path, check_same_thread=False)
    try:
        row = repo.get_lyric_video(conn, lyric_id) or row
    finally:
        conn.close()
    if result["status"] != "done":
        console.print(
            f"[red]{tr('cli.failed', error=result.get('error') or tr('cli.unknown'))}[/red]"
        )
        raise typer.Exit(code=1)
    console.print(
        tr(
            "cli.lyrics_rendered",
            path=row.get("output_path") or "",
            duration=float(row.get("duration") or 0.0),
        )
    )


@lyrics_app.command("delete", help=tr("cli.lyrics_delete_help"))
def lyrics_delete(ctx: typer.Context, lyric_id: str) -> None:
    """Delete a lyric video and its files."""
    settings = _settings(ctx)
    conn = connect(settings.db_path, check_same_thread=False)
    try:
        row = repo.get_lyric_video(conn, lyric_id)
        if row is None:
            console.print(f"[red]{tr('api.lyric_not_found')}[/red]")
            raise typer.Exit(code=1)
        for key in ("output_path", "poster_path"):
            value = row.get(key)
            if value:
                Path(value).unlink(missing_ok=True)
        jobs.cancel_for_lyric(conn, lyric_id)
        repo.delete_lyric_video(conn, lyric_id)
    finally:
        conn.close()
    shutil.rmtree(settings.lyrics_dir / lyric_id, ignore_errors=True)
    console.print(f"[green]{tr('cli.lyrics_deleted', id=lyric_id)}[/green]")


def _exec_cinetic_tool(settings, module: str, args: list[str]) -> None:
    """Exécute un script Cinetic vendu dans le paquet et propage le code de sortie."""
    import subprocess
    import sys

    from .motion.custom import runner_env

    module_name = {"fx-preview": "fx_preview"}.get(module, module)
    result = subprocess.run(
        [sys.executable, "-m", f"pehi.motion.cinetic.{module_name}", *args],
        env=runner_env(),
    )
    if result.returncode != 0:
        raise typer.Exit(code=result.returncode)


def _film_output(settings, film_id: str, conn) -> tuple[Path, Path]:
    film = repo.get_motion_film(conn, film_id)
    if film is None:
        console.print(f"[red]{tr('api.motion_not_found')}[/red]")
        raise typer.Exit(code=1)
    output = Path(film.get("output_path") or "")
    if not output.is_absolute():
        output = output.resolve()
    if not output.is_file():
        console.print(f"[red]{tr('cli.motion_render_missing')}[/red]")
        raise typer.Exit(code=1)
    review_dir = (settings.motion_dir / film_id / "review").resolve()
    review_dir.mkdir(parents=True, exist_ok=True)
    return output, review_dir


@motion_app.command(
    "tempo",
    help=tr("cli.motion_tempo_help"),
    context_settings={"allow_extra_args": True, "ignore_unknown_options": True},
)
def motion_tempo(ctx: typer.Context, film_id: str) -> None:
    """Pace review of the rendered film (tempo.py → pace.json)."""
    settings = _settings(ctx)
    conn = connect(settings.db_path, check_same_thread=False)
    try:
        output, review_dir = _film_output(settings, film_id, conn)
    finally:
        conn.close()
    extra = list(ctx.args)
    args = [str(output)]
    if "--out" not in extra:
        args += ["--out", str(review_dir / "pace.json")]
    _exec_cinetic_tool(settings, "tempo", args + extra)


@motion_app.command(
    "study",
    help=tr("cli.motion_study_help"),
    context_settings={"allow_extra_args": True, "ignore_unknown_options": True},
)
def motion_study(ctx: typer.Context, film_id: str) -> None:
    """Study the rendered film (study.py contact sheets / motion report)."""
    settings = _settings(ctx)
    conn = connect(settings.db_path, check_same_thread=False)
    try:
        output, review_dir = _film_output(settings, film_id, conn)
    finally:
        conn.close()
    extra = list(ctx.args)
    args = [str(output)]
    if "--out" not in extra:
        args += ["--out", str(review_dir / "study")]
    _exec_cinetic_tool(settings, "study", args + extra)


@motion_app.command(
    "review",
    help=tr("cli.motion_review_help"),
    context_settings={"allow_extra_args": True, "ignore_unknown_options": True},
)
def motion_review(ctx: typer.Context, film_id: str) -> None:
    """Inspect the rendered film (review.py export checks and sheets)."""
    settings = _settings(ctx)
    conn = connect(settings.db_path, check_same_thread=False)
    try:
        output, review_dir = _film_output(settings, film_id, conn)
    finally:
        conn.close()
    extra = list(ctx.args)
    args = [str(output)]
    if "--out" not in extra:
        args += ["--out", str(review_dir / "review")]
    _exec_cinetic_tool(settings, "review", args + extra)


def _passthrough(name: str, help_key: str):
    def command(ctx: typer.Context) -> None:
        _exec_cinetic_tool(_settings(ctx), name, list(ctx.args))

    command.__name__ = f"motion_{name.replace('-', '_')}"
    command.__doc__ = tr(help_key)
    return motion_app.command(
        name,
        help=tr(help_key),
        context_settings={"allow_extra_args": True, "ignore_unknown_options": True},
    )(command)


motion_sound = _passthrough("sound", "cli.motion_sound_help")
motion_rhythm = _passthrough("rhythm", "cli.motion_rhythm_help")
motion_listen = _passthrough("listen", "cli.motion_listen_help")
motion_fx_preview = _passthrough("fx-preview", "cli.motion_fx_help")


def main() -> None:
    app()


if __name__ == "__main__":  # pragma: no cover
    main()
