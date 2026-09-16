# Requerimientos v2 — Curaduría, contrato, captura y etiquetado

**Fecha:** septiembre 2026 · **Revisión 2**
**Repos afectados:** CineReel (Python), MyCinema (WPF), MyCinemaServer (ASP.NET)
**Documento para:** Claude Code.

> **Reemplaza dos especificaciones previas:**
> 1. `published.json` ya **no** se lleva por `tmdb_id`, sino por `scene_id`.
> 2. El plan de "hotkeys `I`/`O` + diálogo de etiquetado al completar el par"
>    queda **descartado**: capturar y etiquetar son actos separados.

---

## Contexto y escala

Ritmo real: **7 películas al mes** (~84/año). A esa escala SQLite + JSON en
Drive sobran: **no migrar de base de datos ni optimizar por volumen.**

Aritmética del inventario publicable (define las prioridades de todo el doc):

```
7 películas/mes × ~3 escenas marcadas  ≈ 21 escenas/mes
un reel consume                        ≈ 5 escenas
techo real de publicación              ≈ 4 reels/mes
```

**Consecuencia:** el recurso escaso son las **escenas marcadas**, no las ideas
de formato. Con criterios derivados (inicial, década, director, género,
keywords) se pueden inventar veinte formatos sin etiquetar nada. Por eso:
- Prioridad alta: que capturar escenas sea **barato** (B: criterios derivados,
  C3: captura sin interrupción).
- Prioridad baja: vocabulario emocional rico y sugerencias con IA. No son el
  cuello de botella.

---

## Decisiones tomadas (para no re-discutirlas)

1. **El reel es una selección editorial**, no una consulta automática. El
   `selector` propone candidatas e informa; nunca decide un reel.
2. **La unidad de "no repetir" es la ESCENA, no la película.** Una escena
   publicada no se republica; la misma película puede salir en el reel mensual y
   en otro con escenas distintas. La regla se calcula del dato, sin decisión
   editorial por formato.
3. **Descartar ≠ vetar.** Solo lo publicado marca.
4. **Elegibilidad por fecha de visualización.** Un revisionado de julio entra al
   reel de julio aunque la película se viera primero en mayo.
5. **Capturar y etiquetar son actos separados.** Ver la película no se
   interrumpe nunca.
6. **Criterio de selección y tema visual son independientes.** Qué entra y cómo
   se ve son dos decisiones distintas.
7. **Los metadatos de película (género, keywords) NO son tags de escena.**
   Describen la obra completa; sirven como *filtro de películas*, no como
   etiqueta de escena. Derivar tags de escena desde el género produciría reels
   temáticos sin precisión (toda escena de un thriller sería "violenta").
8. **El volumen de reels sale de los criterios derivados**, no de tags ricos.

---

## REQUERIMIENTOS

### Bloque A — Contrato (`SCHEMA.md`: v1 → v2)

**A1. `watched_at` → `watchings`**
Lista de fechas `YYYY-MM-DD`, ascendente, sin duplicados el mismo día.
```diff
- "watched_at": "2026-05-14",
+ "watchings": ["2026-05-14", "2026-07-02"],
```
El dato ya existe en MyCinema: tabla `WatchEntry`; hoy no se exporta.
Lectura retrocompatible: `watched_at` (v1) → lista de un elemento.

**A2. Nuevo campo por escena: `source`**
`"manual"` (la marcó Jean) | `"auto"` (la propuso un detector). Al leer v1 sin
el campo, asumir `"manual"`. Se agrega ahora aunque los detectores lleguen
después, para no necesitar un v3 en dos meses.
Uso adicional: permite **medir concordancia** — si las sugerencias automáticas
se descartan sistemáticamente, el detector está mal calibrado y se sabrá.

**A3. Nuevo archivo `published.json`** (raíz del `scene_bank`)
```json
{
  "schema_version": 1,
  "published": [
    {"scene_id": "670-01", "tmdb_id": 670, "reel": "2026-05_mensual",
     "published_at": "2026-06-02"}
  ]
}
```
**La llave es `scene_id`.** `tmdb_id` es derivado, solo para mostrar.
Lo escribe CineReel con un comando explícito **después** de subir a Instagram:
publicar es un acto humano, el sistema no puede adivinarlo.

**A4. El manifiesto entra al contrato** (ahora lo escribe MyCinema)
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
- `criterio`: qué filtro generó las candidatas (trazabilidad).
- `portada`: frame del grid. Hoy el exporter toma el segundo 2 a ciegas; pasa a
  ser decisión editorial.
- `orden`: `null` = regla del tema (mensual = rating ascendente). Si trae lista
  de `scene_id`, ese orden manda.

**A5. 🆕 Metadatos de película en `movies.json`**
Capturar de TMDB, **a nivel película** (nunca en las escenas):
```json
{
  "tmdb_id": 670, "title": "Oldboy", ...,
  "genres": ["Thriller", "Drama", "Acción"],
  "keywords": ["venganza", "cautiverio", "identidad"],
  "original_language": "ko"
}
```
`keywords` viene del endpoint `/movie/{id}/keywords` de TMDB y es bastante más
específico que el género — es el equivalente cercano al *theme* de Letterboxd.
Habilita reels derivados ("cine coreano", "venganza", "de Lynch") y, más
adelante, recomendaciones tipo "si te gustó esta, mira esta".
Es barato: una llamada extra por película, con la key que ya existe.

**A6. `tags.json`: vocabulario cerrado** *(prioridad baja — ver más abajo)*
Agregar `schema_version` y agrupar por categorías (contenido / técnica /
narrativa / uso). **Regla dura: ninguna herramienta inventa tags.** Ampliar el
vocabulario es una decisión humana y deliberada.
Motivo de la regla: una etiqueta sirve solo si es compartida. Si `confesion`
aparece en doce escenas hay un reel; si aparece una vez porque en las otras se
escribió `revelacion-intima`, no hay nada que agrupar.
> **Alcance reducido:** basta con limpiar y categorizar los ~15 tags existentes.
> No hace falta diseñar un vocabulario emocional de 50 palabras: el volumen de
> reels sale de los criterios derivados (ver Contexto y escala). La nota libre
> por escena sigue siendo el campo de prosa; los tags son solo para consultar.

---

### Bloque B — CineReel (Python)

| # | Archivo | Cambio |
|---|---|---|
| B1 | `models.py` | `watched_at` → `watchings: list[date]` con lectura v1. `Scene.source: Literal["manual","auto"]`. `Manifest` gana `criterio`, `portada`, `orden`. Nuevo `PublishedEntry` (llave `scene_id`). Modelo de película gana `genres`, `keywords`, `original_language`. |
| B2 | `catalog.py` | Leer/escribir `published.json`. Helper `escena_publicada(scene_id) -> list[str]`. Validar tags contra `tags.json` al leer: avisar, no fallar. |
| B3 | `selector.py` | `by_period`: incluir si **alguna** fecha de `watchings` cae en el período. Toda consulta devuelve el estado de publicación por escena. **No filtra sola: informa.** |
| B4 | `cli.py` | **Desacoplar `--criterio` de `--theme`.** Hoy hay `theme=theme or tag`, que acopla filtro y estética. El reel de la letra M podría usar el look mensual o uno propio. |
| B5 | `selector.py` | 🆕 **Criterios derivados** (la fuente principal de formatos): `inicial` (primera letra del título), `decada`, `director`, `genero`, `keyword`, `idioma`. Salen de datos que ya existen, no requieren etiquetas y funcionan **retroactivamente** sobre todo el catálogo. Implementar antes que cualquier criterio por tag. |
| B6 | `cli.py` | `cinereel candidates --criterio mes:2026-07` → candidatas marcando escenas ya publicadas (fallback por consola del asistente WPF). |
| B7 | `cli.py` | `cinereel published add --reel <slug>` → registra en `published.json` las escenas de ese build. |
| B8 | `narrative.py` | Si `manifest.orden` viene, respetarlo; si no, regla del tema. |
| B9 | `publish/exporter.py` | Usar `manifest.portada`; caer al comportamiento actual solo si no viene. |
| B10 | `publish/exporter.py` | **Copia local permanente de cada reel publicado.** Si Instagram baja una publicación por Content ID, el portafolio no puede desaparecer con ella. |
| B11 | `tests/` | Lectura v1→v2; `by_period` con revisionado (vista en mayo + revisada en julio debe salir en **ambos** períodos); orden explícito respetado; orden default = rating ascendente; escena publicada aparece marcada; al menos un criterio derivado. |
| B12 | Migración | `scene_bank/scenes/670.json` de ejemplo → `watchings` + `source`. |

---

### Bloque C — MyCinema (WPF)

**C1. Deuda previa: qué es "biblioteca"** *(bloqueante, primero)*
`GetLibraryAsync()` filtra por `IsWatched`; debe filtrar por `FilePath != null`.
`LocalMovie` responde tres preguntas independientes y hoy se confunden dos:
- ¿La tengo? → `FilePath` → **Biblioteca** (lo reproducible)
- ¿La vi? → `IsWatched` / `WatchEntry` → **Vistas / Diario** (con o sin archivo)
- ¿La quiero ver? → `IsWatchlist` → **Mi Lista**

Tres pantallas, tres criterios. Ajustar las vistas que consumen esas listas.
No cambia el esquema: es semántica de consulta.

**C2. Exportador del `scene_bank`**
Emitir `watchings` (desde `WatchEntry`), `source: "manual"`, y los metadatos de
A5 (`genres`, `keywords`, `original_language`) en `movies.json`. Escritura
atómica (`.tmp` + rename), como ya define el contrato.

**C3. Captura sin interrupción** *(reemplaza el plan anterior)*
Durante la reproducción: `I` marca in, `O` marca out, **y nada más**. Sin
diálogo, sin pausa, sin pedir tags. La escena se guarda con `source: "manual"`
y sin etiquetar.
> Motivo: dos teclas son gratis; el diálogo (pausar, pensar tags, elegir mood,
> escribir nota) es lo que saca de la película y lo que hace que el ritual se
> abandone a los tres meses.

**C4. Etiquetador por lotes** (pantalla nueva)
Grilla con thumbnails de las escenas sin etiquetar (las 15-20 de la semana).
Etiquetar con teclado y clicks, viéndolas todas juntas. Preview con el player
existente. Doble ventaja: mucho más rápido que 20 diálogos, y se etiqueta mejor
porque se comparan entre sí.
- Tags desde `tags.json` con autocomplete, **nunca texto libre**.
- Campos: tags, mood, intensidad 1-5, nota, `intro_candidate`.

**C5. Sugerencia de tags con IA** *(opcional, prioridad baja)*
Para cuando Jean sabe qué sintió pero no tiene la palabra. Entrada: título,
sinopsis, y si existen, subtítulos de esa escena.
**Si se implementa, reglas duras:**
- Sugiere **solo tags del `tags.json` canónico**. Nunca inventa.
- Las muestra **sin marcar**. Nunca pre-selecciona: un campo pre-llenado se
  acepta por comodidad a las once de la noche, y el anclaje es real.
- En batch: una llamada para las N escenas visibles, no una por escena.
> No es prioritario: con los criterios derivados hay formatos de sobra. Dejar
> la interfaz preparada y no implementar la llamada todavía.

**C6. Asistente "Crear reel"** (pestaña nueva, junto a Biblioteca / Mi Lista / Vistas)
```
Paso 1  Criterio    → [Mes ▾]  (combo que ya prevé Tag / Inicial / Década /
                       Director / Género / Keyword)
Paso 2  Candidatas  → películas que cumplen el criterio Y tienen al menos una
                       escena SIN publicar
Paso 3  Escenas     → escenas de cada película elegida. Badge "ya publicada en
                       2026-05" por ESCENA, no por película. Informa, no bloquea.
Paso 4  Intro       → qué escena abre el reel
Paso 5  Portada     → película + timestamp del frame del grid
Paso 6  Confirmar   → escribe el manifiesto en scene_bank/manifests/ y muestra
                       el comando: uv run cinereel build --manifest <ruta>
```
**Regla de diseño crítica:** el paso 1 debe estar **desacoplado**. Los pasos 2-6
son idénticos para cualquier criterio. Si el mes queda incrustado, hay que
reescribir el asistente completo para el próximo formato.

**El asistente NO renderiza.** Escribe el manifiesto y termina. El orden por
rating ascendente lo aplica CineReel: es decisión del tema, no de la curaduría.

---

### Bloque D — MyCinemaServer (ASP.NET)

**D1. Subir el filtro de biblioteca a la consulta**
`GetPeliculasAsync()` filtra por `Title != ''` (18 resultados) mientras `app.js`
filtra por `tieneArchivo` (14): la API miente sobre su propio contenido y es una
trampa para el próximo cliente. Mover el criterio al `WHERE` y quitarlo del
cliente. Costo: casi nulo.

**D2. Regla explícita de `ALTER TABLE`**
El servidor altera una base que no le pertenece (justificado, idempotente,
aditivo y documentado). Convertirlo en regla escrita en `SCHEMA_DB.md`: quién
puede alterar el esquema y bajo qué condición, para que no se vuelva precedente.

> El Bloque D **no depende** de A-C y se puede hacer en cualquier momento.
> `SCHEMA_DB.md` no cambia de versión por nada de este documento.

---

### Bloque E — Detectores automáticos (fase posterior, CineReel)

Van en CineReel, no en MyCinema: ya tiene ffmpeg, OpenCV y el pipeline. Un
comando `cinereel detect <pelicula>` escribe candidatas al banco con
`source: "auto"`, y MyCinema las muestra en el etiquetador (C4).

Criterio de selección: **los detectores válidos operan por escena** (tienen
timestamps). Los metadatos de película no califican — de ahí A5 como filtro,
no como tag.

1. **Subtítulos** (el más rentable). Los `.mkv` suelen traer pista de
   subtítulos: texto con timestamps. Un monólogo tiene firma reconocible —racha
   densa de líneas sin alternancia de interlocutor— y se detecta con un script
   simple, sin IA. Da además búsqueda por diálogo ("la escena donde dicen X").
2. **Detección de cortes (PySceneDetect).** Ajusta `I`/`O` al corte real más
   cercano (calidad de montaje: los clips no empiezan a media toma) y detecta
   tomas anormalmente largas → `plano-secuencia` sale gratis.
3. **Curva de volumen (ffmpeg).** Picos = acción, valles = tensión. Calcula sola
   la `intensidad` 1-5.
4. **LLM sobre subtítulos** (después). Propone tags **del vocabulario canónico**
   para una escena candidata. Barato: los subtítulos de una película pesan ~50 KB.

**Fuera de alcance: modelos de visión.** Reconocer objetos no dice si una escena
es hermosa ni si un discurso inspira. Semanas de trabajo para una decepción.

---

## ORDEN DE EJECUCIÓN

```
Sesión 1  → Bloque A + B         (CineReel)   testeable con pytest
Sesión 2  → C1 + C2              (MyCinema)   bloqueante, chico
Sesión 3  → C3 + C4              (MyCinema)   el más grande
Sesión 4  → C6                   (MyCinema)   asistente
Sesión 5  → Bloque D             (Server)     independiente, cuando sea
Fase 2    → Bloque E             (CineReel)   proyectos chicos y autónomos
            C5                   (MyCinema)   opcional, solo si hace falta
```

**Por qué este orden:** el contrato primero porque define el resto. Si el
asistente se construye antes, escribirá un manifiesto que CineReel no entiende
y se depuran dos cosas a la vez.

---

## PROMPTS PARA CLAUDE CODE

### Sesión 1 — Contrato v2 + CineReel
Abrir en `C:\Proyectos\CineReel`:

```
Lee CLAUDE.md, SCHEMA.md y REQUERIMIENTOS_v2.md.

Tarea: Bloque A (contrato v2) y Bloque B (CineReel).

Empieza actualizando SCHEMA.md a la versión 2 con A1-A6, documentando la
retrocompatibilidad de lectura de v1. Ese archivo define el resto: muéstrame
el diff de SCHEMA.md y espera mi OK antes de tocar código.

Después implementa B1 a B12 en ese orden. Presta atención especial a:
- B4: hoy en cli.py hay `theme=theme or tag`, que acopla el criterio de
  selección con el tema visual. Deben quedar independientes.
- B5: los criterios derivados son la fuente principal de formatos de reel.
  Salen de datos que ya existen y funcionan retroactivamente.

Tests obligatorios de B11; el más importante es el del revisionado: una
película vista en mayo y revisada en julio debe aparecer en AMBOS períodos.

Corre pytest y `cinereel doctor` al final. Commits chicos por requerimiento.
Actualiza CLAUDE.md con el nuevo estado al terminar.
```

### Sesión 2 — MyCinema: biblioteca + exportación
Abrir en `C:\Proyectos\MyCinema`:

```
Lee CLAUDE.md, C:\Proyectos\CineReel\SCHEMA.md (ya en v2) y
REQUERIMIENTOS_v2.md.

Tarea: C1 y C2.

C1 es el más delicado: GetLibraryAsync() filtra hoy por IsWatched y debe
filtrar por FilePath != null. Hay que separar tres conceptos que están
mezclados (Biblioteca / Vistas / Mi Lista) y ajustar todas las vistas que
consumen esas listas. Muéstrame qué vistas se ven afectadas antes de cambiarlas.

C2: el exportador del scene_bank debe emitir "watchings" desde WatchEntry,
source:"manual", y los metadatos de A5 (genres, keywords, original_language)
desde TMDB en movies.json. Escritura atómica.

Compila y guíame en una prueba manual: que la biblioteca ya no muestre
películas sin archivo, y que un JSON exportado traiga watchings, source y
los metadatos nuevos.

Respeta el MVVM existente y el español. Commits chicos por paso.
```

### Sesión 3 — MyCinema: captura y etiquetador por lotes
Abrir en `C:\Proyectos\MyCinema`, después de la sesión 2:

```
Lee CLAUDE.md y los requerimientos C3, C4 y C5 de REQUERIMIENTOS_v2.md.

IMPORTANTE: esto reemplaza el plan anterior de "hotkeys I/O + diálogo al
completar el par". Ese diálogo queda descartado.

C3: durante la reproducción, I/O solo marcan in/out y guardan la escena sin
etiquetar. Cero interrupción: no se pausa ni se abre ningún diálogo.

C4: pantalla nueva de etiquetado por lotes, con grilla de thumbnails de las
escenas sin etiquetar. Tags desde tags.json con autocomplete, nunca texto libre.

C5 (sugerencias IA) NO se implementa: es opcional y de prioridad baja. Deja la
interfaz preparada para agregarlo después, sin la llamada.

Propón primero la estructura de ViewModels y cómo generas los thumbnails, y
espera mi aprobación antes de implementar.
```

### Sesión 4 — MyCinema: asistente "Crear reel"

```
Lee CLAUDE.md, C:\Proyectos\CineReel\SCHEMA.md y el requerimiento C6 de
REQUERIMIENTOS_v2.md.

Tarea: el asistente "Crear reel" (6 pasos).

CRÍTICO 1: el paso 1 (criterio) debe estar desacoplado. Hoy solo se implementa
"por mes", pero los pasos 2-6 tienen que servir igual para "por inicial",
"por década" o "por género" sin reescribirse.

CRÍTICO 2: el badge de "ya publicada" va por ESCENA (paso 3), no por película.
Una película puede aparecer con dos escenas libres y una ya publicada. El paso
2 filtra películas con al menos una escena sin publicar.

El asistente NO renderiza: termina escribiendo el manifiesto en
scene_bank/manifests/ y mostrando el comando de CineReel a ejecutar.

Propón la estructura de ViewModels y la navegación entre pasos, y espera mi
aprobación antes de implementar.
```

### Sesión 5 — MyCinemaServer

```
Lee CLAUDE.md, SCHEMA_DB.md y el Bloque D de REQUERIMIENTOS_v2.md.

D1: GetPeliculasAsync() filtra por Title != '' (18 resultados) mientras app.js
filtra por tieneArchivo (14). Mueve el criterio correcto a la consulta SQL y
quítalo del cliente, para que la API y la grilla digan lo mismo.

D2: documenta en SCHEMA_DB.md la regla de quién puede hacer ALTER TABLE sobre
la base de MyCinema y bajo qué condición (idempotente y aditivo).

SCHEMA_DB.md no cambia de versión. Commits chicos.
```
