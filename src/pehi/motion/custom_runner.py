"""Exécute une scène Cinetic custom (code Python) dans un sous-processus.

Contrat du module utilisateur :
    def setup(ctx): ...                      # optionnel, appelé une fois
    def render_frame(t, i, ctx): ...         # ou frame(t, i, ctx) / frame(t, i)
        return numpy uint8 (H, W, 3) RGB     # ou Surface/Image Skia

Sortie :
- mode ``stream`` : frames RGB24 écrites sur stdout ;
- mode ``test``   : PNG écrits dans ``out_dir`` (aperçu / validation).
"""

from __future__ import annotations

import importlib.util
import inspect
import json
import sys
import traceback
from pathlib import Path

import cv2
import numpy as np
import skia as sk


class SceneContext:
    """Contexte transmis au code de scène custom."""

    def __init__(self, cfg: dict):
        self.width = int(cfg["width"])
        self.height = int(cfg["height"])
        self.fps = int(cfg["fps"])
        self.duration = float(cfg["duration"])
        self.frames = int(cfg["frames"])
        self.unit = min(self.width, self.height) / 1080.0
        self.palette = dict(cfg.get("palette") or {})
        self.assets = {
            str(name): Path(path)
            for name, path in (cfg.get("assets") or {}).items()
        }
        self.asset_list = list(cfg.get("asset_list") or [])
        self.fonts = {
            str(name): Path(path)
            for name, path in (cfg.get("fonts") or {}).items()
        }
        self.font = self.fonts.get("sans")
        self.label_font = self.fonts.get("label") or self.font
        logo = cfg.get("logo")
        self.logo = Path(logo) if logo else None
        self.language = str(cfg.get("language") or "en")
        self.title = str(cfg.get("title") or "")
        self.scene_id = str(cfg.get("scene_id") or "")

    def px(self, value: float) -> float:
        return float(value) * self.unit


def _load_module(path: Path):
    spec = importlib.util.spec_from_file_location("pehi_custom_scene", str(path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Impossible de charger la scène : {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["pehi_custom_scene"] = module
    spec.loader.exec_module(module)
    return module


def _is_surface(value) -> bool:
    return isinstance(value, sk.Surface) or (
        hasattr(value, "makeImageSnapshot") and hasattr(value, "getCanvas")
    )


def _to_rgb(value, ctx: SceneContext) -> np.ndarray:
    if isinstance(value, sk.Image):
        array = value.toarray()
    elif _is_surface(value):
        array = value.makeImageSnapshot().toarray()
    elif isinstance(value, np.ndarray):
        array = value
    else:
        raise TypeError(
            "render_frame doit retourner un tableau numpy (H, W, 3) RGB uint8 "
            f"ou une Surface/Image Skia, reçu : {type(value).__name__}"
        )
    if array.ndim == 3 and array.shape[2] == 4:
        array = array[..., :3]
    if array.ndim != 3 or array.shape[2] != 3:
        raise ValueError(
            f"Image RGB attendue de forme (H, W, 3), reçu {tuple(array.shape)}"
        )
    if array.shape[0] != ctx.height or array.shape[1] != ctx.width:
        raise ValueError(
            f"Dimensions attendues {ctx.width}x{ctx.height}, "
            f"reçu {array.shape[1]}x{array.shape[0]}"
        )
    if array.dtype != np.uint8:
        if np.issubdtype(array.dtype, np.floating) and float(np.nanmax(array)) <= 1.0:
            array = np.rint(array * 255.0)
        array = np.clip(array, 0, 255).astype(np.uint8)
    return np.ascontiguousarray(array)


def _entry(module):
    for name in ("render_frame", "frame"):
        fn = getattr(module, name, None)
        if callable(fn):
            return fn
    raise RuntimeError(
        "La scène doit définir render_frame(t, i, ctx) ou frame(t, i, ctx)"
    )


def _arity(fn) -> int:
    try:
        signature = inspect.signature(fn)
    except (TypeError, ValueError):
        return 3
    positionals = [
        parameter
        for parameter in signature.parameters.values()
        if parameter.kind
        in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        )
    ]
    return len(positionals)


def _call(fn, arity: int, t: float, index: int, ctx: SceneContext):
    if arity >= 3:
        return fn(t, index, ctx)
    if arity == 2:
        return fn(t, index)
    if arity == 1:
        return fn(t)
    return fn()


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        print("usage: python -m pehi.motion.custom_runner <config.json>", file=sys.stderr)
        return 2
    try:
        cfg = json.loads(Path(args[0]).read_text(encoding="utf-8"))
        ctx = SceneContext(cfg)
        module = _load_module(Path(cfg["code_path"]))
        setup = getattr(module, "setup", None)
        if callable(setup):
            if _arity(setup) == 0:
                setup()
            else:
                setup(ctx)
        render = _entry(module)
        arity = _arity(render)
        mode = cfg.get("mode") or "stream"
        if mode == "test":
            out_dir = Path(cfg["out_dir"])
            out_dir.mkdir(parents=True, exist_ok=True)
            written: list[str] = []
            for position, raw_time in enumerate(cfg.get("test_times") or [0.4]):
                t = max(0.0, min(ctx.duration, float(raw_time)))
                index = min(ctx.frames - 1, max(0, round(t * ctx.fps)))
                frame = _to_rgb(_call(render, arity, t, index, ctx), ctx)
                name = (
                    "preview.png"
                    if len(cfg.get("test_times") or [0.4]) == 1
                    else f"frame_{position}.png"
                )
                target = out_dir / name
                ok, encoded = cv2.imencode(
                    ".png", cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
                )
                if not ok:
                    raise RuntimeError("Encodage PNG impossible")
                target.write_bytes(encoded.tobytes())
                written.append(str(target))
            print(json.dumps({"frames": written}))
            return 0
        output = sys.stdout.buffer
        for index in range(ctx.frames):
            t = index / ctx.fps
            frame = _to_rgb(_call(render, arity, t, index, ctx), ctx)
            try:
                output.write(frame.tobytes())
                output.flush()
            except (BrokenPipeError, OSError):
                return 0
        return 0
    except SystemExit:
        raise
    except BaseException:
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
