# CineReel 🎬

Pipeline de reels de cine automatizados, integrado con **MyCinema**.
Evolución profesional del proyecto `ig`: banco de escenas etiquetadas,
temas estéticos completos, feed de Instagram geométricamente uniforme
y calidad de exportación pensada para sobrevivir la recompresión.

## Requisitos (Windows)

1. **Python 3.11+** — `winget install Python.Python.3.12`
2. **uv** (gestor de entornos) — `winget install astral-sh.uv`
3. **FFmpeg full build** — `winget install Gyan.FFmpeg` (trae lut3d, loudnorm y todos los filtros). Verifica con `ffmpeg -version`.
4. **Fuentes**: copia a `assets/fonts/` tus `playfair.ttf`, `montserrat.ttf` y `seguisym.ttf` (no van al repo por licencia; en Windows `seguisym.ttf` está en `C:\Windows\Fonts`).

## Instalación

```powershell
cd C:\Proyectos\CineReel
uv venv
uv pip install -e ".[dev]"
uv run cinereel doctor        # diagnóstico: ffmpeg, fuentes, layout, scene_bank
```

## Configuración

Todo vive en `config.toml`. Lo primero que debes ajustar:

```toml
[paths]
scene_bank = "G:/Mi unidad/CineReel/scene_bank"   # tu Drive clonado
```

## Uso

```powershell
# Reproducir el reel de mayo desde el manifiesto legacy migrado
uv run cinereel build --manifest builds/mayo_legacy.json

# Cuando MyCinema alimente el banco de escenas:
uv run cinereel build --period 2026-07 --title "Julio"        # mensual
uv run cinereel build --tag monologos --title "Monólogos Vol. 1" --theme monologos

# Edit trance (montaje métrico + música slowed; nacido con Sombre):
# las escenas se marcan en MyCinema con notas de grupo (jeansolo3,
# clairesola...), selector.by_notes_blocks baraja los bloques (solos →
# juntos, seed reproducible) y el manifiesto lleva bloque "music"
# (slowed 50%, loudnorm post-ralentizado) y cut_seconds uniforme.
uv run cinereel build --manifest builds/sombre_trance.json

# Inspeccionar el banco
uv run cinereel scene ls
uv run cinereel scene ls --tag violenta

# Formato Ambiente (película dentro de la TV de un set IA)
uv run cinereel set map assets/sets_src/living_retro.png      # mapear esquinas
uv run cinereel ambient living_retro "X:/Peliculas/Oldboy.mkv" 00:45:59 00:46:11
```

Cada build deja en `output/<slug>/` el reel final, `cover.jpg` (portada
para el grid) y `caption.txt` con hashtags del tema, listos para subir.
En Instagram, activa **Configuración → Calidad de medios → Cargar con la
calidad más alta** antes de subir.

## Arquitectura

Ver `BLUEPRINT_CineReel.md` (diseño completo) y `SCHEMA.md` (contrato de
datos compartido con MyCinema). Resumen del flujo:

```
MyCinema (marca escenas viendo la peli) → scene_bank/ en Drive
    → selector (consulta por tag/período) → manifiesto
    → render (geometría fija + tema + loudnorm + CRF) → output/
```

## Tests

```powershell
uv run pytest
```

## Principios del proyecto

- **Una sola autoridad por decisión**: la geometría vive en `render/geometry.py`,
  el grafo FFmpeg en `render/graph.py`, el look en `themes/`. Nada duplicado.
- **Los datos mandan**: escenas, sets y manifiestos son JSON versionados con
  `schema_version`; el código los valida con Pydantic al leer.
- **Feed-safe por construcción**: `cinereel doctor` falla si el layout viola
  las safe zones de Instagram o el recorte 3:4 del grid.
