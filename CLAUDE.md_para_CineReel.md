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
- **Fase 1 completada**: paquete instalable, CLI (`cinereel`), geometría
  feed-safe, 4 temas, loudnorm 2 pasadas, export CRF, Formato Ambiente,
  tests pasando. Probado end-to-end con videos sintéticos.
- **Pendiente inmediato**: validar `cinereel build --manifest builds/mayo_legacy.json`
  con las películas reales del usuario (rutas `X:\Peliculas\...`).
- **Fase 2 en curso**: banco de escenas real alimentado por MyCinema.

## Arquitectura (regla de oro: una sola autoridad por decisión)
- `cinereel/render/geometry.py` — ÚNICA fuente del layout (lienzo 1080x1920,
  pantalla fija 1080x580 en y=560, safe zones de la UI de IG, recorte 3:4 del grid).
- `cinereel/render/graph.py` — ÚNICO constructor del filter_complex de FFmpeg.
- `cinereel/themes/` — cada tema es una decisión estética completa (LookSpec:
  eq/grano/LUT + textos de intro + hashtags). El grano va SOLO en el foreground.
- `cinereel/models.py` — Pydantic; espejo de SCHEMA.md.
- `config.toml` — rutas y constantes. NUNCA hardcodear rutas en el código.

## Invariantes que no se negocian
1. La pantalla del clip es FIJA (scale-to-fit + pad), jamás crop de la
   composición original. Es lo que uniforma el feed.
2. Todo texto vive dentro del recorte 3:4 y fuera de las safe zones
   (validado por `layout().validate()`; `cinereel doctor` debe salir en verde).
3. Export: libx264 CRF (no bitrate fijo), preset slow, BT.709, yuv420p, 24fps.
4. Audio: loudnorm 2 pasadas a -14 LUFS antes de los fades.
5. En Formato Ambiente, el Ken Burns se aplica al frame COMPUESTO
   (bug ya corregido una vez; no reintroducir).

## Comandos
```powershell
uv run cinereel doctor                                  # diagnóstico
uv run cinereel build --manifest builds/mayo_legacy.json
uv run cinereel build --period 2026-07 --title "Julio"
uv run cinereel build --tag monologos --title "Vol. 1" --theme monologos
uv run cinereel scene ls
uv run pytest                                           # correr SIEMPRE antes de commit
```

## Entorno
Windows 11, Python 3.12 + uv, FFmpeg full (gyan). Las películas están en
`X:\Peliculas` (unidad rclone/Drive). El `scene_bank` real vive en el Drive
clonado; su ruta se configura en `config.toml → paths.scene_bank`.

## Estilo
Comentarios y mensajes en español. Commits chicos con mensajes descriptivos.
No agregar dependencias sin justificarlas. Ante cualquier cambio de render,
verificar con un build de prueba y revisar frames extraídos, no solo que "corra".
