# SCHEMA.md — Contrato de datos MyCinema ⇄ CineReel

**Versiones actuales: scenes/movies `schema_version 2`, manifiesto `schema_version 2`,
published `schema_version 1`, tags.json `schema_version 2`, sets `schema_version 1`.**
Cada archivo versiona por separado. Este documento es la fuente de verdad. Cualquier
cambio al esquema sube la versión del archivo afectado y se refleja en
`cinereel/models.py` (Python) y en los modelos C# de MyCinema (`Models/SceneBank.cs`).
Ninguna de las dos apps asume campos no documentados aquí.

**Retrocompatibilidad de lectura (v1 → v2):** los lectores aceptan archivos v1 y los
mapean en memoria. En concreto: `watched_at` (string) → `watchings: [<fecha>]`; una
escena sin `source` → `source: "manual"`. Al reescribir, se emite siempre v2.

## Ubicación
Carpeta compartida en el Drive clonado (configurable en `config.toml → paths.scene_bank`):

```
scene_bank/
├── movies.json           índice rápido (regenerado por quien escriba último)
├── tags.json             vocabulario canónico de tags (CERRADO)
├── published.json        escenas ya publicadas (llave = scene_id)
├── scenes/<tmdb_id>.json una película con sus escenas marcadas
├── manifests/<slug>.json manifiesto de reel (lo escribe MyCinema; lo lee CineReel)
└── sets/                 sets del Formato Ambiente (json + png)
```

## scenes/<tmdb_id>.json — escribe MyCinema, lee CineReel
```json
{
  "schema_version": 2,
  "tmdb_id": 670,
  "title": "Oldboy",
  "director": "Park Chan-wook",
  "year": 2003,
  "file": "X:/Peliculas/Oldboy.mkv",
  "rating": 5.0,
  "genres": ["Thriller", "Drama", "Acción"],
  "keywords": ["venganza", "cautiverio", "identidad"],
  "original_language": "ko",
  "watchings": ["2026-05-14", "2026-07-02"],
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
      "source": "manual",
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
- `tags`: minúsculas, sin acentos, kebab-case (`plano-secuencia`). **Vocabulario CERRADO**: se autocompletan desde `tags.json` y ninguna herramienta inventa tags (ver `tags.json`). CineReel valida al leer: avisa de un tag desconocido, no falla.
- **`watchings`** (A1, v2): lista de fechas `YYYY-MM-DD`, ascendente, sin duplicar el mismo día. Reemplaza a `watched_at`. El dato sale de la tabla `WatchEntry` de MyCinema. Lectura v1: `watched_at` → `["<fecha>"]`.
- **`source`** (A2, v2, por escena): `"manual"` (la marcó Jean) | `"auto"` (la propuso un detector, Bloque E). Escena v1 sin el campo → `"manual"`. Permite medir concordancia: si las `auto` se descartan sistemáticamente, el detector está mal calibrado.
- **`genres` / `keywords` / `original_language`** (A5, v2, nivel película): metadatos de TMDB de la OBRA COMPLETA, nunca de la escena. `keywords` viene de `/movie/{id}/keywords`. Habilitan criterios derivados (idioma, keyword, género) como filtro de películas — no se traducen a tags de escena. **Fuente de verdad: este archivo**; `movies.json` los copia (es índice derivado, un `cinereel scene index` los regenera desde acá).
- `look_override`: `null` | `"none"` | `"filmic"` | `"cold"` | `"warm"`. `"none"` = la escena se publica sin filtros del tema.
- `file`: ruta absoluta con `/` (MyCinema convierte `\` al escribir).
- Escritura atómica: escribir a `*.json.tmp` y renombrar, para que CineReel nunca lea un archivo a medias.

## movies.json — índice (regenerable con `cinereel scene index`)
```json
{"schema_version": 2, "movies": [
  {"tmdb_id": 670, "title": "Oldboy", "year": 2003, "director": "Park Chan-wook",
   "rating": 5.0, "genres": ["Thriller", "Drama", "Acción"],
   "keywords": ["venganza", "cautiverio", "identidad"], "original_language": "ko",
   "watchings": ["2026-05-14", "2026-07-02"], "scene_count": 1,
   "file": "X:/Peliculas/Oldboy.mkv"}
]}
```
Índice derivado de `scenes/<tmdb_id>.json`: los metadatos de película (`genres`,
`keywords`, `original_language`, `watchings`) se copian desde ahí y se regeneran
en cada escritura. Lectura v1: `watched_at` → `watchings` de un elemento.

## published.json — escribe CineReel (A3, nuevo)
Registro de escenas ya publicadas. **La unidad de "no repetir" es la ESCENA**, no la
película: la misma película puede reaparecer en otro reel con escenas distintas.
```json
{
  "schema_version": 1,
  "published": [
    {"scene_id": "670-01", "tmdb_id": 670, "reel": "2026-05_mensual",
     "published_at": "2026-06-02"}
  ]
}
```
- **Llave = `scene_id`.** `tmdb_id` es derivado (solo para mostrar).
- Lo escribe CineReel con `cinereel published add --reel <slug>` **después** de subir a
  Instagram: publicar es un acto humano, el sistema no lo adivina.
- Descartar una escena al armar un reel NO la marca; solo publicar marca.

## manifests/<slug>.json — manifiesto de reel (A4; ahora lo escribe MyCinema)
El manifiesto entra al contrato. Lo genera el asistente "Crear reel" de MyCinema (C6)
y lo consume `cinereel build --manifest`.
```json
{
  "schema_version": 2,
  "titulo": "Julio",
  "criterio": {"tipo": "mes", "valor": "2026-07"},
  "theme": "mensual",
  "portada": {"tmdb_id": 670, "timestamp": "00:46:03.500"},
  "orden": null,
  "peliculas": [ ... ]
}
```
- `criterio`: qué filtro generó las candidatas (`mes` | `inicial` | `decada` | `director`
  | `genero` | `keyword` | `idioma` | `tag`), con su `valor`. Es trazabilidad; el
  criterio de selección y el `theme` visual son independientes.
- `theme`: estética (look + textos + hashtags). Independiente del `criterio`.
- `portada`: `{tmdb_id, timestamp}` del frame del grid. Decisión editorial (antes el
  exporter tomaba el segundo 2 a ciegas).
- `orden`: `null` = regla del tema (mensual = rating ascendente). Si trae lista de
  `scene_id`, ese orden manda.
- CineReel mantiene lectura de los manifiestos previos (formato interno con
  `cover_ts`/`cover_align`, y el legacy del proyecto `ig` con clave `mes`).

## tags.json — schema_version 2, vocabulario CERRADO (A6)
El vocabulario está agrupado. Los grupos son información real, no cosmética:
convierten "¿cómo etiqueto esto?" en preguntas chicas.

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
- **Vocabulario CERRADO (A6): ninguna herramienta inventa tags.** Ampliar el
  vocabulario es una decisión humana y deliberada (editar `tags.json` a mano o por
  una acción explícita de mantenimiento). Esto revierte la regla v1 de "MyCinema
  agrega tags nuevos al vocabulario": una etiqueta sirve solo si es compartida; si
  `confesion` aparece una vez porque en las otras se escribió `revelacion-intima`,
  no hay nada que agrupar. El etiquetador (MyCinema C4) y las sugerencias IA (C5)
  ofrecen SOLO tags de este archivo; la nota libre por escena es el campo de prosa.
- CineReel valida al leer: un tag de escena que no esté en `tags.json` genera un
  aviso, no un error.
- Los tags dentro de las escenas siguen siendo una lista plana de strings; solo el
  vocabulario está agrupado. Los lectores aplanan los grupos cuando solo importa el
  conjunto de tags válidos (al selector no le importa el grupo).
- `terror` no es tag: es género de película (va en `genres`, A5). `halloween` sí es
  tag: una escena puede ser halloween-worthy en una película que no es de terror.
- *(Pendiente, prioridad baja)* limpiar y, si hace falta, regrupar los ~15 tags
  existentes. No es el cuello de botella: el volumen de reels sale de los criterios
  derivados, no de un vocabulario rico.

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
