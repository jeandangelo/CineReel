# CineReel — Blueprint de Arquitectura e Integración con MyCinema

**Versión:** 1.0 · Julio 2026
**Proyectos:** `C:\Proyectos\ig` (evoluciona a `C:\Proyectos\CineReel`) + `C:\Proyectos\MyCinema` (WPF)

---

## 1. Visión y requerimientos

### Funcionales
- Generar reels de cine por **categoría/tema** (mensual, monólogos, escenas violentas, Halloween, top del año, recomendación individual) a partir de un **banco de escenas** que crece con cada película vista.
- Dos formatos de salida:
  - **Formato Editorial** (el actual): clip letterboxed sobre fondo blur, overlay tipo Letterboxd con título, director, año y rating.
  - **Formato Ambiente** (evolución del chroma_injector): escena proyectada dentro de un televisor en un set generado con IA (living, sala de cine, habitación retro).
- Marcado de escenas **desde MyCinema** mientras ves la película (hotkey → in/out + tags).
- Feed de Instagram visualmente **uniforme**: misma geometría en todos los posts sin importar la resolución/aspecto de la película origen.
- Captions y hashtags generados por tema; publicación manual asistida al inicio, automatizable después.

### No funcionales
- **Calidad primero**: el reel debe sobrevivir la recompresión de Instagram viéndose nítido.
- Sin servidores: todo local en Windows, con el Drive clonado como almacenamiento del banco de escenas.
- Un solo lugar para cada decisión (cero código duplicado; el look se cambia en un archivo, no en tres).
- Datos legibles y portables (JSON/SQLite), nunca atrapados en el código.

### Restricciones y riesgos asumidos
- Un solo desarrollador; stack Python (pipeline) + C#/WPF (MyCinema).
- **Content ID**: Instagram puede silenciar o bajar reels con material de películas. Mitigación: clips cortos (10–20s), overlay editorial, grano/reencuadre, y aceptar que algún reel puede caerse. El sistema debe hacer trivial regenerar y resubir.

---

## 2. Arquitectura de alto nivel

```
┌─────────────────────────┐         ┌──────────────────────────────┐
│        MyCinema (WPF)   │         │       CineReel (Python)      │
│                         │         │                              │
│  Reproductor de video   │         │  CLI: cinereel build ...     │
│  Biblioteca + TMDB      │         │                              │
│  Login estilo Netflix   │         │  selector/  → consulta banco │
│                         │         │  render/    → FFmpeg engine  │
│  [NUEVO] Marcador de    │         │  themes/    → decisión       │
│  escenas (hotkey I/O +  │         │               estética       │
│  tags durante playback) │         │  publish/   → caption+export │
└───────────┬─────────────┘         └───────────┬──────────────────┘
            │ escribe                            │ lee
            ▼                                    ▼
┌────────────────────────────────────────────────────────────┐
│              CONTRATO DE DATOS COMPARTIDO                  │
│                                                            │
│  G:\MiDrive\CineReel\scene_bank\   (Drive clonado)         │
│    ├── movies.json        índice de películas (de TMDB)    │
│    ├── scenes\<tmdb_id>.json   escenas etiquetadas         │
│    └── sets\*.json + *.png     sets IA del Formato Ambiente│
│                                                            │
│  (opcional fase 2: SQLite compartido en vez de JSON)       │
└────────────────────────────────────────────────────────────┘
```

**Decisión clave — integración por datos, no por API.** MyCinema y CineReel no se hablan en vivo: comparten archivos en la carpeta del Drive clonado. MyCinema escribe escenas; CineReel las consulta. Ventajas: cero infraestructura, el Drive te da respaldo y sincronización gratis, y cada app evoluciona a su ritmo. Trade-off: no hay actualización en tiempo real (irrelevante aquí) y hay que versionar el esquema JSON (`schema_version` en cada archivo).

### Flujo completo de un reel

```
1. Ves "Oldboy" en MyCinema → presionas [I] al inicio de la escena,
   [O] al final → popup: tags [violenta, icónica], nota, intensidad
   → MyCinema escribe scenes/670.json (670 = TMDB id) y actualiza movies.json

2. Fin de mes:  > cinereel build --theme mensual --period 2026-07
   → selector consulta el banco: películas con watched_at en julio
   → arma el Manifiesto (elige intro por rating o flag), lo guarda en builds/

3. render/ compone cada clip con el tema:
   normaliza geometría → color multi-frame → overlay → filtros → loudnorm

4. publish/ genera caption + hashtags + portada, deja todo en
   output/2026-07_mensual/  listo para subir (Fase 1: manual asistido)
```

---

## 3. Contrato de datos (la pieza más importante)

### `scenes/<tmdb_id>.json`
```json
{
  "schema_version": 1,
  "tmdb_id": 670,
  "title": "Oldboy",
  "director": "Park Chan-wook",
  "year": 2003,
  "file": "X:/Peliculas/Oldboy.mkv",
  "rating": 5.0,
  "watched_at": "2026-05-14",
  "scenes": [
    {
      "id": "670-01",
      "in": "00:45:59.500",
      "out": "00:46:11.000",
      "tags": ["violenta", "iconica", "plano-secuencia"],
      "mood": "brutal",
      "intensity": 5,
      "note": "Pelea del pasillo",
      "intro_candidate": true,
      "look_override": null,
      "audio_peak": false
    }
  ]
}
```

Reglas del contrato:
- Timestamps con **milisegundos** (`HH:MM:SS.mmm`) — cortar en el frame correcto es dirección, no detalle.
- `tags` es vocabulario libre pero con un archivo `tags.json` de tags canónicos (monologo, violenta, inspirador, halloween, estetica, plano-secuencia, final, apertura...) para que MyCinema autocompletar y el selector no sufra sinónimos.
- `look_override` permite que una escena pida un tratamiento distinto al del tema (`"none"` = sin filtros, para escenas que ya son perfectas — tu requisito de "si no lo requiere, no").
- `mood` + `intensity` alimentan el **orden narrativo** del reel (curva de clímax).

### `movies.json` (índice)
Resumen plano de todas las películas con escenas: id, título, año, director, rating, watched_at, count de escenas, ruta del archivo. MyCinema lo regenera al guardar; CineReel solo lo lee para consultas rápidas sin abrir cada JSON.

### `sets/<nombre>.json` (Formato Ambiente)
```json
{
  "schema_version": 1,
  "name": "living_retro_noche",
  "image": "living_retro_noche.png",
  "prompt": "cozy retro living room at night, CRT TV...",
  "seed": 1234567,
  "tv_corners": [[186,661],[1446,767],[1386,1580],[218,1355]],
  "screen_glow": 0.35,
  "ken_burns": {"zoom": 1.04, "duration_hint": 15},
  "compatible_moods": ["nostalgico", "terror", "noir"]
}
```
`obtener_puntos.py` deja de ser un script suelto: se convierte en `cinereel set map <imagen>` y su salida se guarda aquí, junto al prompt y seed de la IA para poder regenerar variaciones coherentes del set.

---

## 4. Estructura del repositorio CineReel

```
CineReel/
├── pyproject.toml              # deps fijadas (uv), paquete instalable
├── config.toml                 # rutas (drive, ffmpeg), textos, defaults
├── cinereel/
│   ├── cli.py                  # Typer: build, scene ls, set map, preview
│   ├── models.py               # Pydantic: Movie, Scene, Manifest, Theme
│   ├── catalog.py              # lee scene_bank del Drive, valida schema
│   ├── selector.py             # queries: por tag/periodo/rating/mood
│   ├── narrative.py            # ordena escenas (curva de clímax, intro)
│   ├── render/
│   │   ├── graph.py            # ÚNICO constructor de filter_complex
│   │   ├── geometry.py         # normalización de aspecto + safe zones
│   │   ├── overlay.py          # motor Pillow (hoy duplicado en 2 módulos)
│   │   ├── color.py            # análisis cromático multi-frame
│   │   ├── audio.py            # loudnorm 2 pasadas, fades
│   │   ├── encode.py           # perfiles de exportación (IG master)
│   │   └── ambient.py          # Formato Ambiente (warp TV + glow + KB)
│   ├── themes/
│   │   ├── base.py             # clase Theme: paleta, LUT, tipografía, ritmo
│   │   ├── mensual.py
│   │   ├── monologos.py
│   │   ├── violentas.py
│   │   ├── halloween.py
│   │   └── ambiente_tv.py
│   └── publish/
│       ├── captions.py         # caption + hashtags por tema
│       └── exporter.py         # carpeta final: reel + cover + caption.txt
├── assets/
│   ├── fonts/                  # playfair, montserrat, seguisym
│   ├── luts/                   # .cube por tema (opcional, Resolve)
│   └── templates/
├── builds/                     # manifiestos generados (auditables)
├── output/                     # entregables por reel
└── tests/                      # pytest con clips CC (Big Buck Bunny)
```

Todo lo que hoy existe migra, nada se bota: `orquestador.py` → `cli.py` + `narrative.py`; `extractor.py` se reparte entre `render/*`; `intro_generator.py` muere como archivo (la intro es un caso del mismo motor); `chroma_injector.py` → `render/ambient.py`; `obtener_puntos.py` → comando `set map`.

---

## 5. Decisiones de render (calidad e identidad visual)

### 5.1 Geometría: el feed uniforme
El lienzo es 1080×1920, pero el reel vive en tres marcos a la vez:

```
1080 ─────────────────────────
│  ZONA MUERTA SUPERIOR       │  ← 0–250px: cámara/nombre en UI
│ ┌─────────────────────────┐ │
│ │   RECORTE GRID 3:4      │ │  ← 1080×1440 centrado: lo que se ve
│ │  ┌───────────────────┐  │ │     en tu perfil. TODO lo importante
│ │  │ PANTALLA DE CINE  │  │ │     vive aquí.
│ │  │ 1080×580 FIJA     │  │ │  ← el clip SIEMPRE ocupa este marco
│ │  └───────────────────┘  │ │     exacto (scale-to-fit + letterbox),
│ │   título / director     │ │     sin importar si la peli es 2.39:1,
│ │   año / ★★★★★           │ │     1.85:1 o 4:3. Esa constancia es
│ └─────────────────────────┘ │     lo que hace ver "profesional" el
│  ZONA MUERTA INFERIOR       │     feed que describiste.
└──── 320px: caption+botones ─┘   (franja derecha ~120px: también muerta)
```

- ~~**Pantalla de cine fija**~~ **REVISADO (jul-2026, ref. @cinephile.sphere)**: la pantalla fija 1080×580 con fondo blur hacía visibles las barras del pad (fondo de otro color = "video pegado en un marco"). Nueva decisión, validada contra el feed de la inspiración:
  - **Composición única — aspecto natural sobre negro puro**: todo clip (intro incluida) escala a la caja del recorte 3:4 (cualquier film landscape queda a ancho completo 1080) y se centra en el lienzo. Las zonas negras son lienzo real, no marco: no se leen como barras. Sigue sin recortarse jamás la composición original.
  - **Intro — misma geometría, tipografía sobre la imagen**: "películas que he visto — MAYO" cae centrada sobre el clip (sombra difuminada para legibilidad, sin plantilla de fondo). Iterable por tema más adelante.
- **Placa breve de título en escena**: título (Playfair) + estrellas del rating, ambos teñidos con el acento K-Means extraído del propio clip, centrados sobre la imagen. Visibles solo `render.title_seconds` (~2.8s) y luego fade-out alfa: se anuncia la película y después la fotografía respira sola. Director/año viven en `caption.txt`. (El layout Letterboxd completo se conserva en `overlay.clip_overlay` para temas editoriales futuros.)
- **Cover full-bleed**: la portada es un frame de la escena de intro en resolución origen, recortado en 3:4 **centrado en el sujeto** (`cover_align` manual > rostro YuNet > centro) y colocado en el área del grid sobre lienzo negro 9:16, con unsharp suave post-escalado. El 3:4 estira 33% menos que un 9:16 directo → mucho más nítido; el grid del perfil lo muestra a sangre completa. Al subir el reel se elige esta portada desde la galería.

### 5.2 Calidad de exportación (sobrevivir a Instagram)
Instagram recomprime todo; la meta es entregarle el master más fácil de recomprimir bien:
- `libx264 -preset slow -crf 18 -profile:v high -pix_fmt yuv420p`, BT.709 etiquetado (ya lo haces), 24fps constante. Se elimina `-b:v 18M` (peor calidad por bit que CRF y archivos gigantes).
- **Grano con criterio**: el `noise=alls=6` en todo es carísimo en bitrate — IG gasta bits en tu ruido y desenfoca lo demás. El grano pasa a ser decisión del tema (fino en `violentas`, nulo en `mensual`) y se aplica solo al foreground, nunca al fondo blur.
- Nitidez `unsharp` leve solo tras el escalado final (ya lo haces, se conserva).
- Subir siempre con "Cargar con la calidad más alta" activo en la app de IG.
- `look_override: "none"` por escena desactiva eq/grano/LUT cuando la fotografía original no necesita ayuda.

### 5.3 Color
- `color.py` muestrea **7 frames equidistantes** del clip (evitando el primero y el último, que caen en fades), corre K-Means sobre el conjunto y elige por saturación ponderada por área del cluster. Una sola implementación (hoy está duplicada literal en dos archivos).
- Cada `Theme` puede fijar paleta en vez de extraerla (Halloween = ámbar/negro siempre) o usar la extracción como acento.
- LUTs `.cube` opcionales por tema aplicadas con `lut3d` (se pueden diseñar en DaVinci Resolve gratis y versionar en `assets/luts/`).

### 5.4 Audio
- `loudnorm` en **dos pasadas** a I=-14 LUFS, TP=-1.0 dBTP, LRA=11 por clip, antes de los afades. Volumen idéntico entre The Whale susurrado e Ichi the Killer.
- Se mantiene tu cadena de resample/estéreo; el downmix `-ac 2` del ambient también.

### 5.5 Formato Ambiente (el ex-chroma_injector)
- El warp de perspectiva sigue en OpenCV (es lo correcto para quad mapping), pero los frames se **pipean crudos a FFmpeg** (`rawvideo → libx264 crf 18`) en vez de `VideoWriter mp4v`: misma lógica, calidad de otro planeta.
- Capas sobre el set: (1) película warpeada dentro de la TV, (2) **glow de pantalla** — la luminancia media de cada frame modula un halo suave alrededor de la TV, el detalle que hace creíble que "la tele está encendida", (3) **Ken Burns** sutil (zoom 1.0→1.04) sobre el set para que la foto respire, (4) grano unificador para casar imagen IA con video real.
- Los sets se generan con IA una vez, se mapean una vez (`cinereel set map`) y se reutilizan; `compatible_moods` deja que el selector elija set según la escena (terror de noche → living oscuro).

---

## 6. Cambios en MyCinema (lado C#)

1. **Marcador de escenas en el reproductor** — la joya de la integración:
   - `[I]` marca in, `[O]` marca out sobre el timestamp actual del player.
   - Popup ligero: tags (autocomplete desde `tags.json`), mood, intensidad 1–5, nota, checkbox "candidata a intro".
   - Al guardar: escribe/actualiza `scene_bank/scenes/<tmdb_id>.json` y regenera `movies.json`. Serialización con `System.Text.Json`; los metadatos (título, director, año) ya los tienes de TMDB.
2. **Panel "Escenas" en MovieDetail**: lista de escenas marcadas con play directo al timestamp (te sirve además como bookmarks del reproductor — feature valiosa para MyCinema por sí sola).
3. Botón "Marcar como vista" con fecha → alimenta `watched_at` (el reel mensual depende de esto).

Nada más. MyCinema no sabe que existe FFmpeg ni Instagram; solo escribe datos honestos.

---

## 7. Herramientas y espacio de trabajo

| Herramienta | Para qué | Nota |
|---|---|---|
| Python 3.12 + **uv** | pipeline CineReel | uv maneja venv y lockfile (adiós requirements de 0 KB) |
| **FFmpeg full** (gyan.dev) | render | build "full" trae lut3d, loudnorm, todos los filtros; fijar versión en config |
| Typer + Rich | CLI | comandos legibles, progreso de render decente |
| Pydantic v2 | contrato de datos | valida los JSON del banco; si MyCinema escribe algo mal, lo sabes al segundo |
| OpenCV + scikit-learn + Pillow | ya los usas | se conservan |
| pytest | tests de render | fixtures con clips Creative Commons (Big Buck Bunny) para no depender de tus pelis |
| **Git + GitHub privado** | ambos proyectos | imprescindible antes de refactorizar; un repo por proyecto |
| VS Code | CineReel | Pylance + Ruff (linter/formatter) |
| Visual Studio 2022 | MyCinema | ya lo tienes |
| Google Drive for Desktop | scene_bank sincronizado | la ruta del clon va en `config.toml`, jamás hardcodeada |
| DaVinci Resolve (gratis) | opcional: diseñar LUTs .cube por tema | el toque de colorista |
| Generador IA de imágenes | sets del Formato Ambiente | guardar prompt+seed en el JSON del set |

Espacio de trabajo: `C:\Proyectos\CineReel` y `C:\Proyectos\MyCinema` como repos independientes; el contrato vive en el Drive, documentado en un `SCHEMA.md` que ambos repos referencian.

---

## 8. Roadmap

**Fase 0 — Red de seguridad (1 tarde).** Git init en ambos proyectos, primer commit del código actual tal cual funciona.

**Fase 1 — Refactor a paquete (el salto de calidad técnico).** Estructura de la sección 4, CLI, config.toml, deduplicación de color/overlay/filtros, geometría nueva (pantalla fija 1080×580 + safe zones), color multi-frame, loudnorm, encode CRF. Criterio de éxito: `cinereel build --manifest builds/mayo.json` reproduce tu reel de mayo con mejor calidad y feed-safe.

**Fase 2 — Banco de escenas.** Esquemas JSON congelados en `SCHEMA.md`, `catalog.py` + `selector.py` en Python, marcador de escenas en MyCinema. Criterio: generar el reel mensual sin escribir un manifiesto a mano.

**Fase 2.5 — Etiquetado híbrido (inspirado en la tesis C.I.N.E., jul-2026).** Dos niveles de clasificación que el selector combina:
- **Nivel escena (manual, MyCinema)**: los tags de siempre (`monologo`, `violenta`, `plano-secuencia`...). Nadie más sabe qué pasa entre tu `in` y tu `out`; esto no se automatiza con metadatos externos.
- **Nivel película (automático, CineReel)**: comando `cinereel enrich` que recorre `movies.json` y completa un bloque de metadatos por película — género, país, década, keywords, ids de director/actores — vía TMDB (ya integrado en MyCinema; sus *keywords* son casi-tags) y opcionalmente Wikidata/SPARQL para relaciones finas (premios, época de ambientación, conexiones actor↔director como el grafo de la tesis).
- **El selector cruza ambos niveles**: `--tag violenta --pais KR`, "reel de los 2000s", "tres del mismo director", "actor en común". Es lo que arma reels *relacionados* sin etiquetar a mano.
- Contrato: campo opcional nuevo en `movies.json` → `schema_version 2`, documentado en SCHEMA.md y reflejado en los modelos C# (MyCinema puede ignorarlo al leer). MyCinema no cambia su flujo: el enriquecimiento es responsabilidad de CineReel.

**Fase 3 — Temas.** `Theme` como clase (paleta, LUT, grano, tipografía, ritmo, orden narrativo, plantilla de caption). Implementar `mensual`, `monologos`, `violentas`, `halloween`.

**Fase 4 — Formato Ambiente.** `ambient.py` con pipe a x264, glow, Ken Burns; comando `set map`; 2–3 sets IA.

**Fase 5 — Publicación.** Captions/hashtags por tema, carpeta de entrega con cover. Evaluar recién aquí la IG Graph API (requiere cuenta creator/business): la publicación asistida manual suele ser suficiente y evita riesgos de API con contenido de películas.

**Qué revisitaría al crecer:** migrar el banco de JSON a SQLite compartido si las consultas se vuelven complejas (>200 películas); cola de renders si generas varios temas por semana.
