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
        for folder in (settings.media_dir, settings.clips_dir):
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


def main() -> None:
    app()


if __name__ == "__main__":  # pragma: no cover
    main()
