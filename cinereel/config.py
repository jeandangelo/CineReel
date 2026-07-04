"""Carga y acceso a config.toml. Única fuente de verdad de rutas y constantes."""
from __future__ import annotations

import os
import sys
from functools import lru_cache
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib

# Raíz del proyecto = carpeta que contiene config.toml.
# Se puede forzar con la variable de entorno CINEREEL_ROOT.
def project_root() -> Path:
    env = os.environ.get("CINEREEL_ROOT")
    if env:
        return Path(env)
    here = Path(__file__).resolve()
    for parent in [here.parent.parent, *here.parents]:
        if (parent / "config.toml").exists():
            return parent
    return Path.cwd()


@lru_cache(maxsize=1)
def load() -> dict:
    root = project_root()
    cfg_path = root / "config.toml"
    if not cfg_path.exists():
        raise FileNotFoundError(f"No se encontró config.toml en {root}")
    with open(cfg_path, "rb") as f:
        cfg = tomllib.load(f)
    cfg["_root"] = str(root)
    return cfg


def resolve(path_str: str) -> Path:
    """Resuelve una ruta del config relativa a la raíz del proyecto."""
    p = Path(path_str)
    return p if p.is_absolute() else project_root() / p
