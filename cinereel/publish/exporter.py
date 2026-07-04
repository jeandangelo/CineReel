"""Carpeta de entrega: reel final + portada + caption listos para subir."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from .. import config
from ..models import Manifest
from .captions import build_caption


def export(manifest: Manifest, reel_path: Path, slug: str) -> Path:
    out_dir = config.resolve(config.load()["paths"]["output_dir"]) / slug
    out_dir.mkdir(parents=True, exist_ok=True)

    final = out_dir / f"Reel_{slug}.mp4"
    shutil.copy2(reel_path, final)

    # Portada: frame a los 2s de la intro (dentro del fade-in ya resuelto).
    cover = out_dir / "cover.jpg"
    subprocess.run(
        [config.load()["paths"]["ffmpeg"], "-y", "-ss", "2", "-i", str(final),
         "-frames:v", "1", "-q:v", "2", str(cover)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    (out_dir / "caption.txt").write_text(build_caption(manifest), encoding="utf-8")
    return out_dir
