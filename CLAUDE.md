# CLAUDE.md — CineReel

## Qué es este proyecto
Pipeline en Python que genera reels de cine para Instagram a partir de un
**banco de escenas etiquetadas** que alimenta MyCinema (app WPF hermana en
`C:\Proyectos\MyCinema`). Evolución profesional del prototipo `C:\Proyectos\ig`
(conservado como backup; no tocar).

Documentos clave (leerlos antes de cambios grandes):
- `BLUEPRINT_CineReel.md` — diseño completo, decisiones y roadmap por fases.
- `SCHEMA.md` — contrato de datos compartido con MyCinema. **Cualquier cambio
  de esquema sube `schema_version` y se refleja en ambos repos.**

## Estado actual
- **Fase 1 validada** con películas reales: reel mensual de Mayo aprobado
  (composición única sobre negro, placa K-Means, portada 3:4 con rostro).
- **Fase 2 operativa**: banco de escenas real alimentado por MyCinema
  (marcador [I]/[O], tags v2 agrupados). Banco LOCAL en `C:\CineReel`.
- **Formato edit (tema `trance`)**: montaje métrico + música slowed +
  fundidos globales, nacido con el edit de Sombre. Los temas declaran
  `has_intro`/`title_card`; los edits respetan el orden del manifiesto
  (bloques barajados por `selector.by_notes_blocks`, seed reproducible).
- **Contrato v2 (sep-2026, REQUERIMIENTOS_v2 Bloques A+B)**: `watched_at` →
  `watchings` (lista; elegibilidad por mes incluye revisionados), `source`
  por escena, `published.json` (no-repetir por ESCENA), metadatos de película
  (`genres`/`keywords`/`original_language`), manifiesto en el contrato
  (`criterio`/`portada`/`orden`) y **vocabulario de tags CERRADO**. Criterio de
  selección y tema visual desacoplados. Lectura v1 retrocompatible.
- **Criterios derivados** (`selector.candidates`): mes/inicial/decada/director/
  genero/keyword/idioma/tag — fuente principal de formatos, sin etiquetar.
- **Cierre con voz sola (dic-2026, reel de Vagabond)**: `music.voz_final`
  hace que, desde un punto de la canción, los instrumentos se vayan y quede
  la voz aislada frenada (slowed clásico). Con `instrumental` (no_vocals.wav)
  el cierre es difuminado: los instrumentos se apagan en `fundido` s y todo
  se frena de a poco en `rampa` s (varispeed con numpy). Jean pidió que el
  cambio sea lento, no drástico. La voz se separa UNA vez fuera del
  paquete con Demucs (ver Comandos). Cada clip puede traer su propio `speed`
  para que los últimos planos vayan más lentos ("de más a menos").
- **Pendiente**: MyCinema Bloque C (C1 biblioteca=archivo, C2 exportador v2,
  C3 captura sin interrupción I/O, C4 etiquetador por lotes, C6 asistente
  "Crear reel"), Bloque D (server), Bloque E (detectores). Montar X: como tarea
  programada, client_id propio de rclone.

## Arquitectura (regla de oro: una sola autoridad por decisión)
- `cinereel/render/geometry.py` — ÚNICA fuente del layout (lienzo 1080x1920,
  modos intro/escena, safe zones de la UI de IG, recorte 3:4 del grid).
- `cinereel/render/graph.py` — ÚNICO constructor del filter_complex de FFmpeg.
- `cinereel/themes/` — cada tema es una decisión estética completa (LookSpec:
  eq/grano/LUT + textos de intro + hashtags). El grano va SOLO en el foreground.
- `cinereel/models.py` — Pydantic; espejo de SCHEMA.md.
- `config.toml` — rutas y constantes. NUNCA hardcodear rutas en el código.

## Invariantes que no se negocian
1. Composición única (decisión jul-2026, ref. @cinephile.sphere): todo
   clip — intro incluida — va a aspecto natural, escalado a la caja 3:4
   del grid y centrado sobre negro puro. Sin plantillas ni fondos blur.
   Jamás se recorta la composición original del video. La intro se
   distingue solo por su tipografía sobre la imagen.
2. Texto de escena: placa breve de título + estrellas del rating, teñidos
   con el acento K-Means del propio clip, centrados sobre la imagen SOLO
   los primeros segundos (`render.title_seconds`, fade-out alfa); después
   la escena queda limpia. Director/año/info viven en el caption. Todo
   elemento visible queda dentro del recorte 3:4 y fuera de las safe
   zones (`cinereel doctor` debe salir en verde). La portada (cover.jpg)
   es un frame recortado 3:4 centrado en el sujeto sobre lienzo negro
   9:16, sin overlay — el grid la muestra a sangre completa y nítida.
3. Export: libx264 CRF (no bitrate fijo), preset slow, BT.709, yuv420p, 24fps.
4. Audio: loudnorm 2 pasadas a -14 LUFS antes de los fades.
5. En Formato Ambiente, el Ken Burns se aplica al frame COMPUESTO
   (bug ya corregido una vez; no reintroducir).

## Comandos
```powershell
uv run cinereel doctor                                  # diagnóstico
uv run cinereel candidates mes:2026-08                  # candidatas (marca ya publicadas)
uv run cinereel published add --manifest builds/x.json  # registra publicadas (tras subir a IG)
uv run cinereel build --manifest builds/mayo_legacy.json
uv run cinereel build --period 2026-07 --title "Julio"
uv run cinereel build --tag monologos --title "Vol. 1" --theme monologos
uv run cinereel build --manifest builds/sombre_trance.json   # edit trance
uv run cinereel paleta "X:\Peliculas\Oldboy.mkv" --titulo "Oldboy" --saltar-fin 5   # formato color
uv run cinereel scene ls
uv run pytest                                           # correr SIEMPRE antes de commit
# Voz aislada para music.voz_final (una vez por canción; deja htdemucs/<cancion>/vocals.wav)
uvx --python 3.11 demucs --two-stems=vocals -o C:\CineReel\audio\stems "C:\CineReel\audio\cancion.mp3"
```

## Entorno
Windows 11, Python 3.12 + uv, FFmpeg full (gyan). Las películas están en
`X:\Peliculas` (unidad rclone/Drive). El `scene_bank` vive LOCAL en
`C:\CineReel\scene_bank` (config.toml → paths.scene_bank; misma ruta en
MyCinema `%LOCALAPPDATA%\MyCinema\settings.json`): escribir JSONs sobre la
unidad rclone mientras VLC streamea de ella da IOException — el respaldo a
Drive es un `rclone copy` aparte, nunca acceso directo.

## Estilo
Comentarios y mensajes en español. Commits chicos con mensajes descriptivos.
No agregar dependencias sin justificarlas. Ante cualquier cambio de render,
verificar con un build de prueba y revisar frames extraídos, no solo que "corra".
