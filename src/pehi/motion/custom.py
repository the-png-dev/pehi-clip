"""Helpers pour les scènes Cinetic custom (validation, aperçu, sous-processus)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from ..config import Settings
from ..i18n import tr
from .catalog import FORMATS
from .fonts import font_paths
from .models import MotionScript, Scene


def runner_env() -> dict[str, str]:
    """Environnement d'exécution du runner : PYTHONPATH inclut ``src``."""
    env = os.environ.copy()
    src_root = str(Path(__file__).resolve().parents[2])
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = src_root + (os.pathsep + existing if existing else "")
    env.setdefault("PYTHONUNBUFFERED", "1")
    env.setdefault("OPENBLAS_NUM_THREADS", "1")
    return env


def preview_dimensions(width: int, height: int, max_side: int = 960) -> tuple[int, int]:
    scale = min(1.0, max_side / max(width, height))
    out_w = max(16, int(round(width * scale / 2)) * 2)
    out_h = max(16, int(round(height * scale / 2)) * 2)
    return out_w, out_h


def format_dimensions(film: dict) -> tuple[int, int]:
    return FORMATS.get(str(film.get("format") or "16:9"), FORMATS["16:9"])


def split_assets(assets: list[dict] | None) -> tuple[dict[str, str], dict[str, dict], list[dict]]:
    by_name: dict[str, str] = {}
    by_id: dict[str, dict] = {}
    summary: list[dict] = []
    for asset in assets or []:
        asset_id = str(asset.get("id") or "")
        name = str(asset.get("name") or "")
        raw_path = str(asset.get("path") or "")
        if not asset_id or not name or not raw_path:
            continue
        # Les scènes custom tournent dans un dossier temporaire : les chemins
        # relatifs à la racine du projet doivent être résolus avant le passage
        # au sous-processus, sinon ctx.assets pointe vers un fichier inexistant.
        path = str(Path(raw_path).resolve())
        by_name[name] = path
        by_id[asset_id] = asset
        summary.append(
            {
                "id": asset_id,
                "name": name,
                "kind": asset.get("kind") or "file",
                "width": asset.get("width") or 0,
                "height": asset.get("height") or 0,
                "duration": asset.get("duration") or 0,
            }
        )
    return by_name, by_id, summary


def run_custom_test(
    settings: Settings,
    *,
    film: dict,
    script: MotionScript,
    scene: Scene,
    scene_index: int = 0,
    width: int,
    height: int,
    fps: int,
    assets: list[dict] | None = None,
    test_times: list[float] | None = None,
    timeout: float | None = None,
) -> tuple[bool, str, list[bytes]]:
    """Exécute une scène custom en mode test et retourne (ok, erreur, PNG)."""
    folder = settings.motion_dir / str(film.get("id") or "tmp")
    folder.mkdir(parents=True, exist_ok=True)
    display, label = font_paths(settings, script.font)
    by_name, _by_id, summary = split_assets(assets)
    times = list(test_times) if test_times else [scene.duration * 0.4]
    with tempfile.TemporaryDirectory(prefix=f".custom_{scene.id}_", dir=str(folder)) as raw:
        tmp = Path(raw)
        code_path = tmp / "scene.py"
        code_path.write_text(scene.code, encoding="utf-8")
        out_dir = tmp / "out"
        out_dir.mkdir()
        logo = str(film.get("logo_path") or "")
        config = {
            "width": int(width),
            "height": int(height),
            "fps": int(fps),
            "duration": float(scene.duration),
            "frames": max(1, round(scene.duration * fps)),
            "code_path": str(code_path),
            "assets": by_name,
            "asset_list": summary,
            "palette": script.palette.model_dump(),
            "fonts": {"sans": str(display), "label": str(label)},
            "logo": str(Path(logo).resolve()) if logo and Path(logo).is_file() else None,
            "language": script.language,
            "title": script.title,
            "scene_id": scene.id,
            "mode": "test",
            "test_times": times,
            "out_dir": str(out_dir),
        }
        config_path = tmp / "config.json"
        config_path.write_text(json.dumps(config), encoding="utf-8")
        timeout_s = (
            float(timeout)
            if timeout is not None
            else max(30.0, float(getattr(settings, "motion_scene_timeout_s", 300.0)))
        )
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "pehi.motion.custom_runner", str(config_path)],
                capture_output=True,
                text=True,
                timeout=timeout_s,
                env=runner_env(),
                cwd=str(tmp),
            )
        except subprocess.TimeoutExpired:
            return (
                False,
                tr("motion.custom_timeout", scene=scene.id, timeout=int(timeout_s)),
                [],
            )
        if proc.returncode != 0:
            lines = (proc.stderr or proc.stdout or "").strip().splitlines()
            detail = " / ".join(lines[-6:])[:600] if lines else f"code {proc.returncode}"
            return False, tr("motion.custom_failed", scene=scene.id, detail=detail), []
        frames: list[bytes] = []
        try:
            payload = json.loads((proc.stdout or "").strip().splitlines()[-1])
            for item in payload.get("frames", []):
                frames.append(Path(item).read_bytes())
        except Exception:
            frames = []
        if not frames:
            return (
                False,
                tr("motion.custom_failed", scene=scene.id, detail="no frame produced"),
                [],
            )
        return True, "", frames


def validate_custom_script(
    settings: Settings,
    *,
    film: dict,
    script: MotionScript,
    assets: list[dict] | None = None,
    max_side: int = 480,
) -> str:
    """Teste chaque scène custom à basse résolution ; retourne l'erreur ou vide."""
    width, height = preview_dimensions(*format_dimensions(film), max_side=max_side)
    fps = int(film.get("fps") or settings.motion_fps or 30)
    for index, scene in enumerate(script.scenes):
        if scene.template != "custom":
            continue
        times = [scene.duration * 0.2, scene.duration * 0.65]
        ok, error, _frames = run_custom_test(
            settings,
            film=film,
            script=script,
            scene=scene,
            scene_index=index,
            width=width,
            height=height,
            fps=fps,
            assets=assets,
            test_times=times,
        )
        if not ok:
            return error
    return ""
