"""CLI Pehi-Clip : importer, analyser, monter, servir."""

from __future__ import annotations

import shutil
from pathlib import Path
from types import SimpleNamespace

import typer
from rich.console import Console
from rich.table import Table

from . import __version__, jobs, repo
from .config import Settings
from .db import connect, init_db
from .errors import PehiError
from .util import fmt_timecode_ms, free_disk_gb, friendly_duration

app = typer.Typer(add_completion=False, no_args_is_help=True)
console = Console()


@app.callback()
def root(
    ctx: typer.Context,
    db: Path | None = typer.Option(None, "--db", help="Chemin de la base SQLite"),
) -> None:
    """Pehi-Clip — des vidéos longues aux clips courts."""
    settings = Settings()
    if db is not None:
        settings.db_path = db
    settings.ensure_dirs()
    ctx.obj = SimpleNamespace(settings=settings)


def _settings(ctx: typer.Context) -> Settings:
    return ctx.obj.settings


@app.command("init-db")
def init_db_command(ctx: typer.Context) -> None:
    """Crée la base et son schéma."""
    settings = _settings(ctx)
    init_db(settings.db_path)
    console.print(f"Base prête : [bold]{settings.db_path}[/bold]")


@app.command()
def serve(
    ctx: typer.Context,
    host: str = typer.Option("127.0.0.1", help="Interface d'écoute"),
    port: int = typer.Option(8720, help="Port HTTP"),
    worker: bool = typer.Option(True, "--worker/--no-worker", help="Traiter les travaux"),
) -> None:
    """Lance l'API, le worker et sert le build React s'il existe."""
    import uvicorn

    from .api import create_app

    settings = _settings(ctx)
    application = create_app(settings, start_worker=worker)
    console.print(
        f"[bold]Pehi-Clip[/bold] {__version__} — {settings.ai_provider}/{settings.ai_model or 'défaut'}"
    )
    console.print(f"Interface : [link]http://{host}:{port}[/link]")
    uvicorn.run(application, host=host, port=port, log_level="info")


@app.command()
def work(ctx: typer.Context) -> None:
    """Traite les travaux en attente (worker séparé)."""
    from .worker import Worker

    settings = _settings(ctx)
    Worker(settings).run_forever()


@app.command()
def analyze(
    ctx: typer.Context,
    source: str = typer.Argument(..., help="Fichier vidéo ou lien http(s)"),
    title: str = typer.Option("", help="Titre du projet"),
    mock: bool = typer.Option(False, "--mock", help="Analyse hors-ligne (sans IA)"),
    moments: int = typer.Option(0, "--moments", help="Nombre de passages à retenir"),
) -> None:
    """Importe, transcrit et analyse une vidéo, puis affiche les passages."""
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
        default_title = "Vidéo importée"
    else:
        raise typer.BadParameter("fichier introuvable ou lien invalide")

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
        f"Projet [bold]{project['id']}[/bold] — {settings.ai_provider}, "
        f"Whisper « {settings.whisper_model} »"
    )
    result = process_until_done(settings, job_id=job["id"])
    if result["status"] != "done":
        console.print(f"[red]Échec :[/red] {result.get('error') or 'inconnu'}")
        raise typer.Exit(code=1)

    conn = connect(settings.db_path, check_same_thread=False)
    try:
        _print_project(conn, project["id"])
    finally:
        conn.close()


@app.command("list")
def list_projects(ctx: typer.Context) -> None:
    """Liste les projets."""
    conn = connect(_settings(ctx).db_path, check_same_thread=False)
    try:
        projects = repo.list_projects(conn)
    finally:
        conn.close()
    if not projects:
        console.print("[dim]Aucun projet. Lance `pehi analyze <video>`.[/dim]")
        return
    table = Table(title="Projets")
    table.add_column("Id")
    table.add_column("Titre")
    table.add_column("Durée", justify="right")
    table.add_column("Passages", justify="right")
    table.add_column("Clips", justify="right")
    table.add_column("Statut")
    for project in projects:
        table.add_row(
            project["id"],
            project["title"][:48],
            friendly_duration(project.get("duration") or 0),
            str(project.get("moments_count") or 0),
            f"{project.get('clips_ready') or 0}/{project.get('clips_count') or 0}",
            project["status"],
        )
    console.print(table)


@app.command()
def show(ctx: typer.Context, project_id: str) -> None:
    """Détail d'un projet : passages et clips."""
    conn = connect(_settings(ctx).db_path, check_same_thread=False)
    try:
        _print_project(conn, project_id)
    finally:
        conn.close()


@app.command()
def render(
    ctx: typer.Context,
    project_id: str,
    moment: list[str] = typer.Option(None, "--moment", "-m", help="Id de passage (répétable)"),
    all_moments: bool = typer.Option(False, "--all", help="Tous les passages, même non retenus"),
    aspect: str = typer.Option("9:16", help="9:16 | 1:1 | 16:9 | 4:5"),
    reframe: str = typer.Option("auto", help="auto | center | blur"),
    preset: str = typer.Option(
        "",
        help="impact | clean | punch | hormozi | karaoke | neon | bounce | cinema | vivid",
    ),
    animation: str = typer.Option(
        "", help="none | pop | bounce | zoom | shake | karaoke (défaut du preset)"
    ),
    highlight: str = typer.Option(
        "", help="color | halo | underline | none (défaut du preset)"
    ),
    position: str = typer.Option("", help="bottom | middle | top (défaut du preset)"),
    accent: str = typer.Option("", help="teinte d'accent #RRGGBB (défaut du preset)"),
) -> None:
    """Monte un ou plusieurs clips pour un projet."""
    from .worker import process_until_done

    settings = _settings(ctx)
    conn = connect(settings.db_path, check_same_thread=False)
    try:
        project = repo.get_project(conn, project_id)
        if project is None:
            console.print("[red]Projet introuvable.[/red]")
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
            console.print("[yellow]Aucun passage à monter.[/yellow]")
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
        console.print(f"Rendu [bold]{clip_id}[/bold]…")
        result = process_until_done(settings, job_id=job_id)
        conn = connect(settings.db_path, check_same_thread=False)
        try:
            clip = repo.get_clip(conn, clip_id)
        finally:
            conn.close()
        if result["status"] == "done" and clip and clip.get("output_path"):
            console.print(f"  [green]✓[/green] {clip['output_path']}")
        else:
            console.print(f"  [red]✗[/red] {result.get('error') or 'rendu impossible'}")


@app.command("clips")
def clips(ctx: typer.Context) -> None:
    """Liste les clips de tous les projets."""
    conn = connect(_settings(ctx).db_path, check_same_thread=False)
    try:
        items = repo.list_all_clips(conn)
    finally:
        conn.close()
    if not items:
        console.print("[dim]Aucun clip monté.[/dim]")
        return
    table = Table(title="Clips")
    table.add_column("Id")
    table.add_column("Titre")
    table.add_column("Durée", justify="right")
    table.add_column("Format")
    table.add_column("Statut")
    table.add_column("Fichier")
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


@app.command()
def doctor(ctx: typer.Context) -> None:
    """Vérifie ffmpeg, le modèle Whisper, l'IA et le disque."""
    from .ai import AiClient
    from .pipeline.transcribe import probe_model

    settings = _settings(ctx)
    table = Table(title="Diagnostic")
    table.add_column("Contrôle")
    table.add_column("État")
    table.add_column("Détail")

    def add(label: str, ok: bool, detail: str) -> None:
        table.add_row(label, "[green]ok[/green]" if ok else "[red]échec[/red]", detail)

    add("ffmpeg", bool(shutil.which("ffmpeg")), shutil.which("ffmpeg") or "absent")
    add("ffprobe", bool(shutil.which("ffprobe")), shutil.which("ffprobe") or "absent")

    whisper = probe_model(settings)
    add(
        f"Whisper « {whisper['model']} »",
        True,
        f"{whisper['size_mb']} Mo, {'téléchargé' if whisper['downloaded'] else 'à télécharger'}",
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
            f"IA — {probe.get('provider')}/{probe.get('model')}",
            bool(probe.get("ok")),
            str(probe.get("detail") or f"clé acceptée ({describe['source']})"),
        )
    except PehiError as exc:
        add(f"IA — {settings.ai_provider}", False, str(exc))

    free = free_disk_gb(settings.data_dir)
    add("Disque", free > 0.6, f"{free:.1f} Go libres")
    add("Base", settings.db_path.is_file(), str(settings.db_path.resolve()))
    console.print(table)


@app.command()
def clean(
    ctx: typer.Context,
    everything: bool = typer.Option(False, "--all", help="Supprime aussi vidéos, clips et données"),
) -> None:
    """Vide les caches (et éventuellement les médias)."""
    settings = _settings(ctx)
    settings.ensure_dirs()
    if everything:
        for folder in (settings.media_dir, settings.clips_dir):
            for child in folder.iterdir():
                if child.is_dir():
                    shutil.rmtree(child, ignore_errors=True)
                else:
                    child.unlink(missing_ok=True)
        console.print("[green]Médias et clips supprimés (la base est conservée).[/green]")
    for folder in (settings.transcripts_cache_dir, settings.posters_cache_dir):
        for child in folder.iterdir():
            if child.is_file():
                child.unlink(missing_ok=True)
    console.print(f"[green]Caches vidés[/green] — {settings.cache_dir.resolve()}")


def _print_project(conn, project_id: str) -> None:
    project = repo.get_project(conn, project_id)
    if project is None:
        console.print("[red]Projet introuvable.[/red]")
        raise typer.Exit(code=1)
    console.print(
        f"\n[bold]{project['title']}[/bold]  ({project['id']}) — "
        f"{friendly_duration(project.get('duration') or 0)}, {project['status']}"
    )
    if project.get("error"):
        console.print(f"[red]{project['error']}[/red]")

    moments = repo.list_moments(conn, project_id)
    if moments:
        table = Table(title=f"Passages ({len(moments)})")
        table.add_column("Id")
        table.add_column("Score", justify="right")
        table.add_column("Titre")
        table.add_column("Début", justify="right")
        table.add_column("Fin", justify="right")
        table.add_column("Catégorie")
        table.add_column("Retenu", justify="center")
        for moment in moments:
            table.add_row(
                moment["id"],
                f"{moment['score']:.0f}",
                moment["title"][:52],
                fmt_timecode_ms(moment["start_time"]),
                fmt_timecode_ms(moment["end_time"]),
                moment["category"],
                "✓" if moment["selected"] else "—",
            )
        console.print(table)

    clips = repo.list_clips(conn, project_id)
    if clips:
        table = Table(title=f"Clips ({len(clips)})")
        table.add_column("Id")
        table.add_column("Titre")
        table.add_column("Statut")
        table.add_column("Fichier")
        for clip in clips:
            table.add_row(clip["id"], clip["title"][:40], clip["status"], clip.get("output_path") or "—")
        console.print(table)


def main() -> None:
    app()


if __name__ == "__main__":  # pragma: no cover
    main()
