# CineReel 🎬

Pipeline en Python que arma reels de cine para Instagram a partir de escenas
que marco mientras veo películas en
[MyCinema](https://github.com/jeandangelo/MyCinema). Elige las escenas,
las monta con un estilo visual definido, normaliza el audio y entrega el
video, la portada y el texto listos para publicar.

> Proyecto personal en desarrollo, hecho mientras estudio Ingeniería Civil
> Informática. Nació de un hobby: publicar recopilaciones de las películas
> que veo cada mes.

<!-- Capturas: descomentar cuando estén en docs/capturas/
## Ejemplos

| Reel (frame) | Portada del grid |
|--------------|------------------|
| ![Frame de un reel](docs/capturas/reel.jpg) | ![Portada](docs/capturas/portada.jpg) |
-->

## Por qué lo hice

Armar cada reel a mano en un editor me tomaba horas: buscar las escenas,
recortarlas, poner títulos, igualar el volumen y cuidar que nada quedara
tapado por la interfaz de Instagram. Quería dedicar ese tiempo a elegir las
escenas, que es la parte que disfruto, y que el resto fuera automático y
siempre con la misma calidad.

## Qué hace

- **Banco de escenas**: lee las escenas marcadas y etiquetadas en MyCinema
  (JSON con un contrato versionado, [SCHEMA.md](SCHEMA.md)).
- **Criterios de selección**: por mes, década, director, género, idioma,
  etiqueta… y recuerda qué escenas ya se publicaron para no repetirlas.
- **Temas visuales** intercambiables (mensual, monólogos, trance…): color,
  grano, tipografía y hashtags.
- **Render con FFmpeg**: composición fija sobre negro, placa de título
  teñida con el color dominante del clip (K-Means), audio normalizado a
  -14 LUFS y exportación pensada para sobrevivir la recompresión de Instagram.
- **Portada** recortada al formato del grid y centrada en el rostro.
- **Diagnóstico** (`cinereel doctor`) que falla si algún texto invade las
  zonas que tapa la interfaz de Instagram.

## Con qué está hecho

- **Python 3.12** con **uv** como gestor de entornos.
- **FFmpeg**: todo el montaje se arma como un único `filter_complex`.
- **Pydantic** para validar los datos (espejo del contrato con MyCinema).
- **OpenCV** y **scikit-learn** para detectar rostros y sacar el color
  dominante de cada clip; **Typer** + **Rich** para la línea de comandos.
- **pytest** para las pruebas.

## Lo que aprendí

- Diseñar con **una sola autoridad por decisión**: la geometría, el grafo de
  FFmpeg y el estilo viven cada uno en un solo módulo, así un cambio no
  rompe tres lugares.
- Procesamiento de video y audio: escalado sin recortar la composición,
  espacio de color BT.709, CRF y normalización de sonoridad en dos pasadas.
- **Contratos de datos versionados** entre dos programas en lenguajes
  distintos (Python y C#), con lectura compatible hacia atrás.
- Verificar un render mirando frames reales, no solo que el programa "corra".

---

## Detalle técnico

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
scene_bank = "C:/CineReel/scene_bank"   # carpeta LOCAL (no sobre la unidad de Drive)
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
MyCinema (marca escenas viendo la peli) → scene_bank/ (carpeta local)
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
