# SCHEMA.md — Contrato de datos MyCinema ⇄ CineReel

**Versiones actuales: scenes/movies/sets `schema_version 1`, tags.json `schema_version 2`.**
Cada archivo versiona por separado. Este documento es la fuente de verdad. Cualquier
cambio al esquema sube la versión del archivo afectado y se refleja en
`cinereel/models.py` (Python) y en los modelos C# de MyCinema (`Models/SceneBank.cs`).
Ninguna de las dos apps asume campos no documentados aquí.

## Ubicación
Carpeta compartida en el Drive clonado (configurable en `config.toml → paths.scene_bank`):

```
scene_bank/
├── movies.json           índice rápido (regenerado por quien escriba último)
├── tags.json             vocabulario canónico de tags
├── scenes/<tmdb_id>.json una película con sus escenas marcadas
└── sets/                 sets del Formato Ambiente (json + png)
```

## scenes/<tmdb_id>.json — escribe MyCinema, lee CineReel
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
      "in": "00:45:59.000",
      "out": "00:46:11.000",
      "tags": ["violenta", "iconica"],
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

Reglas:
- `in`/`out`: `HH:MM:SS.mmm` (milisegundos obligatorios al escribir; CineReel tolera su ausencia al leer). `out > in`.
- `rating`: 0.0–5.0 en pasos de 0.5. `intensity`: entero 1–5.
- `id`: `<tmdb_id>-<correlativo 2 dígitos>`, estable (no se renumera al borrar).
- `tags`: minúsculas, sin acentos, kebab-case (`plano-secuencia`). Autocompletar desde `tags.json`; se permiten tags nuevos (MyCinema los agrega a `tags.json`).
- `look_override`: `null` | `"none"` | `"filmic"` | `"cold"` | `"warm"`. `"none"` = la escena se publica sin filtros del tema.
- `file`: ruta absoluta con `/` (MyCinema convierte `\` al escribir).
- Escritura atómica: escribir a `*.json.tmp` y renombrar, para que CineReel nunca lea un archivo a medias.

## movies.json — índice (regenerable con `cinereel scene index`)
```json
{"schema_version": 1, "movies": [
  {"tmdb_id": 670, "title": "Oldboy", "year": 2003, "director": "Park Chan-wook",
   "rating": 5.0, "watched_at": "2026-05-14", "scene_count": 1,
   "file": "X:/Peliculas/Oldboy.mkv"}
]}
```

## tags.json — schema_version 2 (jul-2026)
El vocabulario pasó de lista plana a grupos. Los grupos son información real,
no cosmética: convierten "¿cómo etiqueto esto?" en tres preguntas chicas.

```json
{
  "schema_version": 2,
  "groups": {
    "funcion":   ["apertura", "final", "monologo", "plano-secuencia"],
    "contenido": ["violenta", "romance", "iconica"],
    "estetica":  ["estetica", "nostalgico", "inspirador", "halloween"]
  }
}
```

Reglas:
- Los tags dentro de las escenas (`scenes/<tmdb_id>.json`) NO cambian de forma:
  siguen siendo una lista plana de strings. Solo cambia el vocabulario.
- `terror` se eliminó del vocabulario: es género de película, no tag de escena
  (lo cubrirá `cinereel enrich`, Fase 2.5). `halloween` sigue siendo tag de
  escena: una escena puede ser halloween-worthy en una película que no es de terror.
- Tags nuevos creados por el usuario van al grupo `contenido` (grupo por defecto).
- **Migración v1 → v2** (la hace MyCinema al leer un tags.json v1): los tags
  conocidos van a su grupo, los desconocidos a `contenido`, `terror` se descarta.
  Se persiste una sola vez, con escritura atómica.
- Los lectores (cinereel/models.py) deben aceptar TAMBIÉN v1 plano por
  compatibilidad, aplanando los grupos cuando solo importa el conjunto de
  tags válidos (al selector no le importa el grupo).

## sets/<nombre>.json — Formato Ambiente
```json
{
  "schema_version": 1,
  "name": "living_retro_noche",
  "image": "living_retro_noche.png",
  "prompt": "cozy retro living room at night, CRT TV, film grain...",
  "seed": 1234567,
  "tv_corners": [[186, 661], [1446, 767], [1386, 1580], [218, 1355]],
  "screen_glow": 0.35,
  "ken_burns_zoom": 1.04,
  "compatible_moods": ["nostalgico", "terror"]
}
```
- `tv_corners`: 4 puntos en píxeles de la imagen, orden estricto TL → TR → BR → BL (los genera `cinereel set map <imagen>`).
- `prompt`/`seed`: se guardan para poder regenerar variaciones coherentes del set con la IA.

## Manifiesto de reel (interno de CineReel, útil para depurar)
`cinereel build` los genera en `builds/`; también acepta el formato legacy del
proyecto `ig` original (clave `mes`). Ver `builds/mayo_legacy.json` de ejemplo.
Campos opcionales: `cover_ts` (`HH:MM:SS[.mmm]`, timestamp dentro de la película
de la intro) elige el frame de la portada full-bleed; sin él se usa el punto
medio de la escena de intro. `cover_align` (0.0 izq – 1.0 der) fija la posición
horizontal del recorte 9:16; sin él, la portada se centra en el rostro detectado
(OpenCV) o en el centro del frame. Regla editorial: la película que abre define
`intro_inicio`/`intro_fin` DISTINTOS de su escena del cuerpo (el build lo avisa).
