"""CLI de CineReel.

  cinereel doctor                                  # diagnóstico del entorno
  cinereel build --manifest builds/mayo.json       # renderiza un manifiesto
  cinereel build --tag monologos --title "Vol. 1"  # genera y renderiza por tag
  cinereel build --period 2026-07 --title "Julio"  # reel mensual desde el banco
  cinereel scene ls                                # inspecciona el banco
  cinereel set map <imagen>                        # mapea esquinas de TV (Formato Ambiente)
  cinereel ambient <set> <video> <in> <out>        # renderiza Formato Ambiente
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import date
from pathlib import Path
from typing import Optional

import typer

# Las consolas Windows heredan cp1252 y revientan con los emojis del
# reporte; forzamos UTF-8 en la salida (no requiere chcp 65001).
if sys.platform == "win32":
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
from rich.console import Console
from rich.table import Table

from . import catalog, config, narrative, selector
from .models import Criterio, Manifest, MusicSpec, PublishedEntry
from .publish.exporter import export
from .render import audio as audio_mod
from .render.encode import concat, master_music, render_clip, render_end_card
from .render.geometry import layout
from .themes import get as get_theme

app = typer.Typer(help="Pipeline de reels de cine automatizados.")
scene_app = typer.Typer(help="Banco de escenas.")
set_app = typer.Typer(help="Sets del Formato Ambiente.")
published_app = typer.Typer(help="Registro de escenas publicadas (published.json).")
app.add_typer(scene_app, name="scene")
app.add_typer(set_app, name="set")
app.add_typer(published_app, name="published")
console = Console()


# ------------------------------------------------------------------
@app.command()
def doctor():
    """Verifica FFmpeg, fuentes, rutas y sanidad del layout."""
    cfg = config.load()
    ok = True

    for tool in ("ffmpeg", "ffprobe"):
        path = shutil.which(cfg["paths"][tool]) or (
            cfg["paths"][tool] if Path(cfg["paths"][tool]).exists() else None)
        console.print(f"{'✅' if path else '❌'} {tool}: {path or 'NO ENCONTRADO'}")
        ok &= bool(path)

    for key, font in cfg["fonts"].items():
        exists = config.resolve(font).exists()
        console.print(f"{'✅' if exists else '⚠️ '} fuente {key}: {font}"
                      f"{'' if exists else '  (se usará fallback)'}")

    bank = config.resolve(cfg["paths"]["scene_bank"])
    console.print(f"{'✅' if bank.exists() else '⚠️ '} scene_bank: {bank}")

    problems = layout().validate()
    if problems:
        ok = False
        for p in problems:
            console.print(f"❌ layout: {p}")
    else:
        lay = layout()
        console.print(f"✅ layout: clips (intro incluida) caja {lay.scene_box[0]}x{lay.scene_box[1]} "
                      f"sobre negro, grid 3:4 = y=[{lay.grid_crop_top}, {lay.grid_crop_bottom}]")

    raise typer.Exit(0 if ok else 1)


# ------------------------------------------------------------------
@app.command()
def build(
    manifest: Optional[Path] = typer.Option(None, help="Manifiesto JSON (nuevo o legacy)."),
    tag: Optional[str] = typer.Option(None, help="Generar manifiesto por tag del banco."),
    period: Optional[str] = typer.Option(None, help="Generar mensual: YYYY-MM."),
    title: Optional[str] = typer.Option(None, help="Título del reel (intro y caption)."),
    theme: Optional[str] = typer.Option(None, help="Tema estético (default: el del manifiesto)."),
    keep_build: bool = typer.Option(True, help="Guardar el manifiesto generado en builds/."),
):
    """Renderiza un reel completo: intro + cuerpo + concat + entrega."""
    if manifest:
        data = json.loads(Path(manifest).read_text(encoding="utf-8"))
        m = Manifest.from_legacy(data) if "mes" in data else Manifest.model_validate(data)
    elif tag:
        # B4: el criterio de selección (tag) y la estética (theme) son
        # independientes. Antes `theme or tag` acoplaba ambos: el reel de un
        # tag quedaba atado a un tema con ese nombre. Ahora el theme default
        # es "mensual" salvo que se pida otro.
        m = selector.by_tag(tag, titulo=title or tag.title(), theme=theme or "mensual")
        m.criterio = Criterio(tipo="tag", valor=tag)
    elif period:
        year, month = map(int, period.split("-"))
        m = selector.by_period(year, month, titulo=title or period, theme=theme or "mensual")
        m.criterio = Criterio(tipo="mes", valor=period)
    else:
        console.print("[red]Indica --manifest, --tag o --period.[/red]")
        raise typer.Exit(1)

    if theme:
        m.theme = theme
    if not m.peliculas:
        console.print("[red]El manifiesto no tiene películas/escenas.[/red]")
        raise typer.Exit(1)

    # Validar existencia de archivos origen ANTES de renderizar.
    missing = [c.archivo_origen for c in m.peliculas
               if not Path(c.archivo_origen.replace("\\", "/")).exists()]
    if missing:
        for f in missing:
            console.print(f"[red]❌ No existe:[/red] {f}")
        raise typer.Exit(1)

    slug = f"{m.titulo.replace(' ', '_')}_{m.theme}"
    if keep_build and not manifest:
        build_path = config.project_root() / "builds" / f"{slug}_{int(time.time())}.json"
        build_path.parent.mkdir(exist_ok=True)
        build_path.write_text(m.model_dump_json(indent=2), encoding="utf-8")
        console.print(f"📄 Manifiesto guardado: {build_path}")

    th = get_theme(m.theme)
    console.rule(f"🎬 REEL: {m.titulo} · tema: {th.name}")

    if th.has_intro:
        intro_clip = narrative.pick_intro(m)
        body = narrative.body_order(m)
        console.print(f"👑 Intro: {intro_clip.titulo}")
        # Regla editorial: la intro nunca reutiliza la escena del cuerpo.
        if narrative.intro_window(intro_clip) == (intro_clip.inicio, intro_clip.fin):
            console.print("[yellow]⚠️  La intro reutiliza la escena del cuerpo; "
                          "define intro_inicio/intro_fin distintos en el manifiesto.[/yellow]")
    else:
        # Formato edit (trance): sin intro narrativa; el orden del manifiesto manda.
        intro_clip = None
        body = list(m.peliculas)
        detalles = [f"{len(body)} cortes"]
        if m.cut_seconds:
            detalles.append(f"{m.cut_seconds}s en pantalla c/u")
        if m.speed != 1.0:
            detalles.append(f"velocidad {m.speed}")
        if m.orden_seed is not None:
            detalles.append(f"seed {m.orden_seed}")
        console.print("🎞  " + " · ".join(detalles))

    # Con música externa: escenas mudas (salvo keep_diegetic) y corte seco;
    # los fundidos son globales, en el máster.
    mute = bool(m.music and not m.music.keep_diegetic)
    fade_clip = 0.0 if m.music else None

    with tempfile.TemporaryDirectory(prefix="cinereel_") as tmp:
        workdir = Path(tmp)
        rendered: list[Path] = []

        if intro_clip is not None:
            with console.status("Renderizando intro..."):
                rendered.append(render_clip(intro_clip, th.look, workdir, as_intro=True,
                                            intro_lines=(th.intro_line1, m.titulo),
                                            intro_accent_line1=th.intro_accent_line1))
            console.print("✅ Intro lista")

        for i, clip in enumerate(body):
            with console.status(f"Renderizando {clip.titulo} ({i + 1}/{len(body)})..."):
                rendered.append(render_clip(clip, th.look, workdir,
                                            show_title=th.title_card, speed=m.speed,
                                            fade=fade_clip, mute=mute, idx=i + 1,
                                            title_letters=m.title_letters if i == 0 else None))
            console.print(f"✅ [{i + 1:02d}/{len(body)}] {clip.titulo} · {clip.inicio}")

        if m.end_card_text:
            rendered.append(render_end_card(m.end_card_text, m.end_card_seconds, workdir))
            console.print(f"✅ Placa final: {m.end_card_text}")

        with console.status("Concatenando secuencia maestra..."):
            if m.music:
                total = sum(c.duration for c in body) / m.speed
                if m.end_card_text:
                    total += m.end_card_seconds
                reel_v = concat(rendered, workdir / "reel_video.mp4", with_audio=not mute)

                # Primera escena con audio original: la música entra al terminar.
                prefijo = None
                if body and body[0].audio_original:
                    prefijo = (body[0].archivo_origen.replace("\\", "/"),
                               body[0].inicio, body[0].fin, m.speed)
                    console.print("🎧 Escena 1 con audio original; música desde la escena 2")

                with console.status("Preparando música (slowed + loudnorm)..."):
                    pista = audio_mod.music_track(m.music, total, workdir, prefijo=prefijo)
                reel = master_music(reel_v, pista, total, m.music.fade_in,
                                    m.music.fade_out, workdir / "reel.mp4",
                                    diegetic=not mute)
            else:
                reel = concat(rendered, workdir / "reel.mp4")

        out_dir = export(m, reel, slug)

    console.rule("🏆 ENTREGA")
    for f in sorted(out_dir.iterdir()):
        console.print(f"   {f}")


# ------------------------------------------------------------------
@app.command()
def edit(
    pelicula: str = typer.Argument(..., help="Película del banco (búsqueda por título)."),
    titulo: Optional[str] = typer.Option(None, help="Título del reel (default: la película en MAYÚSCULAS)."),
    cut: float = typer.Option(4.0, help="Segundos EN PANTALLA de cada corte (montaje métrico)."),
    speed: float = typer.Option(0.5, help="Velocidad del video (0.5 = mitad)."),
    seed: Optional[int] = typer.Option(None, help="Semilla del barajado; sin ella se sortea y se registra."),
    theme: str = typer.Option("trance", help="Tema estético del edit."),
    music: Optional[Path] = typer.Option(None, help="Pista musical (mp3/wav). Sin ella se conserva la del manifiesto anterior."),
    music_start: str = typer.Option("00:00:00", help="Desde dónde arranca la pista."),
):
    """Genera/regenera el manifiesto de un edit por bloques (solos → juntos).

    El orden se baraja con la semilla (mismo seed = mismo orden) y cada
    escena queda con fin = inicio + cut*speed. Después puedes afinar
    escenas puntuales editando el JSON a mano: el render obedece el array."""
    import random as _random

    seed_usado = seed if seed is not None else _random.randrange(1_000_000)
    try:
        m = selector.by_notes_blocks(pelicula, titulo=titulo or pelicula.upper(),
                                     cut_seconds=cut, speed=speed, seed=seed_usado,
                                     theme=theme)
    except ValueError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(1)

    dest = config.project_root() / "builds" / f"{pelicula.lower().replace(' ', '_')}_{theme}.json"
    # La música sobrevive a las regeneraciones: si no se pasa --music,
    # se conserva el bloque del manifiesto anterior.
    if music is not None:
        m.music = MusicSpec(file=str(music).replace("\\", "/"), start=music_start,
                            speed=speed)
    elif dest.exists():
        previo = json.loads(dest.read_text(encoding="utf-8"))
        if previo.get("music"):
            m.music = MusicSpec(**previo["music"])

    dest.parent.mkdir(exist_ok=True)
    dest.write_text(m.model_dump_json(indent=2), encoding="utf-8")

    total = sum(c.duration for c in m.peliculas) / m.speed
    console.print(f"📄 {dest}")
    console.print(f"🎲 {len(m.peliculas)} cortes de {cut}s · total {total:.1f}s "
                  f"· seed {seed_usado} · música: {'✅' if m.music else '— (usa --music)'}")
    console.print(f"   Siguiente paso: uv run cinereel build --manifest {dest.relative_to(config.project_root())}")


# ------------------------------------------------------------------
@app.command()
def cover(
    manifest: Path = typer.Argument(..., help="Manifiesto del reel."),
    ts: Optional[str] = typer.Option(None, help="Timestamp del frame EN LA PELÍCULA (HH:MM:SS.mmm)."),
    align: Optional[float] = typer.Option(None, min=0.0, max=1.0,
                                          help="Encuadre horizontal: 0.0 izq · 0.5 centro · 1.0 der. Sin él: rostro detectado."),
    guardar: bool = typer.Option(False, "--guardar", help="Persistir ts/align en el manifiesto."),
):
    """Regenera SOLO la portada (segundos, sin re-renderizar el reel).
    Ideal para iterar el frame y el encuadre hasta dar con el cover."""
    from .publish.exporter import _fullbleed_cover

    data = json.loads(Path(manifest).read_text(encoding="utf-8"))
    m = Manifest.from_legacy(data) if "mes" in data else Manifest.model_validate(data)
    if ts:
        m.cover_ts = ts
    if align is not None:
        m.cover_align = align

    slug = f"{m.titulo.replace(' ', '_')}_{m.theme}"
    out_dir = config.resolve(config.load()["paths"]["output_dir"]) / slug
    out_dir.mkdir(parents=True, exist_ok=True)
    destino = _fullbleed_cover(m, out_dir)
    console.print(f"🖼  {destino}")

    if guardar and (ts or align is not None):
        data["cover_ts"] = m.cover_ts
        data["cover_align"] = m.cover_align
        Path(manifest).write_text(json.dumps(data, indent=2, ensure_ascii=False),
                                  encoding="utf-8")
        console.print(f"📄 cover_ts/cover_align guardados en {manifest}")


@app.command()
def paleta(
    video: Path = typer.Argument(..., help="Ruta a la película (archivo de video)."),
    titulo: str = typer.Option("Pelicula", help="Título para las tarjetas y el JSON."),
    saltar_inicio: float = typer.Option(0.0, help="% inicial a excluir (logos de estudio)."),
    saltar_fin: float = typer.Option(0.0, help="% final a excluir (créditos)."),
    salida: Optional[Path] = typer.Option(None, help="Carpeta de salida (default: output/color/<titulo>)."),
):
    """Análisis cromático de película completa (formato color).

    Genera barcode.png, paleta_global.png, paleta_actos.png y analisis.json,
    con recorte automático de letterbox/pillarbox."""
    from rich.progress import Progress

    from .paleta import analisis as pal
    from .paleta import tarjetas

    destino = salida or (
        config.resolve(config.load()["paths"]["output_dir"]) / "color" / titulo.replace(" ", "_")
    )
    destino.mkdir(parents=True, exist_ok=True)

    try:
        with Progress(console=console) as progreso:
            m = pal.muestrear_frames(video, saltar_inicio, saltar_fin, progreso)
    except (FileNotFoundError, RuntimeError, ValueError) as e:
        console.print(f"[red]✖ {e}[/red]")
        raise typer.Exit(1)

    if m.recorte["aplicado"]:
        r = m.recorte
        console.print(
            f"✂  Barras negras recortadas (escala {pal.ESCALA_FRAME}px): "
            f"filas {r['y0']}–{r['y1']} · columnas {r['x0']}–{r['x1']}"
        )
    datos = pal.analizar(m, titulo)
    tarjetas.generar_barcode(datos["_promedios"], destino / "barcode.png")
    colores, pesos = datos["_paleta_global"]
    tarjetas.tarjeta_paleta(colores, pesos, titulo, destino / "paleta_global.png")
    tarjetas.tarjeta_actos(datos["_paletas_actos"], titulo, destino / "paleta_actos.png")
    pal.guardar_json(datos, destino / "analisis.json")

    console.print(f"🎨 {destino}")
    for c in datos["paleta_global"]:
        console.print(f"   {c['hex']}  peso {c['peso']:.0%}  {c['temperatura']}/{c['energia']}")


# ------------------------------------------------------------------
@app.command()
def analizar(
    video: Path = typer.Argument(..., help="Edit de referencia (reel de IG, edit de YouTube...)."),
    salida: Optional[Path] = typer.Option(
        None, help="Carpeta de salida (default: output/referencias/<nombre>)."),
):
    """Ingeniería inversa de un edit: cortes, ritmo, beats, luz y paleta → receta.json.

    Mide la estructura (no el contenido) y propone cómo llevarla a CineReel."""
    from .referencia import linea, receta as rec

    destino = salida or (
        config.resolve(config.load()["paths"]["output_dir"]) / "referencias" / video.stem
    )
    destino.mkdir(parents=True, exist_ok=True)
    try:
        with console.status(f"Analizando {video.name}..."):
            r = rec.analizar(video, config.load()["paths"]["ffmpeg"])
    except (FileNotFoundError, RuntimeError) as e:
        console.print(f"[red]✖ {e}[/red]")
        raise typer.Exit(1)
    rec.guardar_json(r, destino / "receta.json")
    linea.dibujar(r, destino / "linea_tiempo.png")

    m, p = r["montaje"], r["montaje"]["planos"]
    t = Table(title=f"Receta · {video.name}", show_header=False)
    t.add_row("Duración", f"{r['video']['duracion']:.1f}s @ {r['video']['fps']:.2f} fps")
    t.add_row("Montaje", f"{m['tipo']} — {m['lectura']}")
    t.add_row("Planos", f"{p['n']} · mediana {p['mediana']:.2f}s · "
                        f"rango {p['minima']:.2f}–{p['maxima']:.2f}s · cv {p['cv']:.2f}")
    t.add_row("Cortes/min", f"{m['cortes_por_minuto']}")
    t.add_row("Fundidos", f"entrada {r['fundidos']['entrada']}s · salida {r['fundidos']['salida']}s")
    if r["audio"]:
        a = r["audio"]
        al = a["alineacion_cortes"] or {}
        if a["pulso_marcado"]:
            t.add_row("Música", f"{a['tempo_bpm']} BPM · brillo {a['brillo_hz']:.0f} Hz · "
                                f"{a['beats_por_plano']} beats por plano")
            t.add_row("Cortes en beat", f"{al.get('fraccion', 0):.0%} (azar ≈ {al.get('azar', 0):.0%}) · "
                                        f"fase {al.get('fase_media')} amarrada al "
                                        f"{al.get('concentracion_fase', 0):.0%}")
        else:
            t.add_row("Música", f"sin pulso marcado (claridad {a['claridad_pulso']}) · "
                                f"brillo {a['brillo_hz']:.0f} Hz — atmosférica")
        ac = a.get("cortes_en_acentos") or {}
        t.add_row("Cortes en acentos", f"{ac.get('fraccion', 0):.0%} (azar ≈ {ac.get('azar', 0):.0%})")
    else:
        t.add_row("Música", "sin audio")
    comp = r["composicion"]
    t.add_row("Composición", ", ".join(f"{k} ×{v}" for k, v in comp["conteo"].items())
              + f" · alternancia {comp['alternancia']:.0%}"
              + (f" · {comp['con_barras_negras']} con barras negras" if comp["con_barras_negras"] else ""))
    t.add_row("Luz", f"luma {r['luz']['luma_mediana']} · saturación {r['luz']['saturacion_mediana']}")
    t.add_row("Paleta", "  ".join(c["hex"] for c in r["paleta"]))
    t.add_row("Sugerencia", json.dumps(r["sugerencia_cinereel"], ensure_ascii=False))
    console.print(t)
    console.print(f"📐 {destino}")


# ------------------------------------------------------------------
@app.command()
def candidates(
    criterio: str = typer.Argument(
        ..., help="tipo:valor — mes:2026-07 · inicial:m · decada:2000 · "
                  "director:refn · genero:thriller · keyword:venganza · "
                  "idioma:ko · tag:violenta"),
    min_rating: float = typer.Option(0.0, help="Rating mínimo de la película."),
    libres: bool = typer.Option(False, help="Solo películas con alguna escena sin publicar."),
):
    """Candidatas para un criterio, marcando escenas ya publicadas.

    El selector INFORMA; no arma el reel. La curaduría (qué entra) es humana:
    esto es el fallback por consola del asistente de MyCinema (B6)."""
    if ":" not in criterio:
        console.print("[red]Formato: tipo:valor (p.ej. mes:2026-07)[/red]")
        raise typer.Exit(1)
    tipo, valor = criterio.split(":", 1)
    try:
        cands = selector.candidates(tipo, valor, min_rating=min_rating,
                                    solo_con_libres=libres)
    except ValueError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(1)
    if not cands:
        console.print("Sin candidatas para ese criterio.")
        raise typer.Exit(0)

    table = Table(title=f"Candidatas · {tipo}={valor}")
    for col in ("Película", "Escena", "In → Out", "Estado"):
        table.add_column(col)
    libres_n = 0
    for c in cands:
        cab = f"{c.movie.title} ({c.movie.year})"
        for i, sc in enumerate(c.scenes):
            if sc.publicada:
                estado = "[yellow]publicada: " + ", ".join(sc.published_in) + "[/yellow]"
            else:
                estado = "[green]libre[/green]"
                libres_n += 1
            table.add_row(cab if i == 0 else "", sc.scene.note or sc.scene.id,
                          f"{sc.scene.in_} → {sc.scene.out}", estado)
    console.print(table)
    console.print(f"{len(cands)} películas · {libres_n} escenas libres")


# ------------------------------------------------------------------
@published_app.command("add")
def published_add(
    manifest: Path = typer.Option(..., help="Manifiesto del build ya publicado."),
    reel: Optional[str] = typer.Option(None, help="Slug del reel (default: derivado del manifiesto)."),
    fecha: Optional[str] = typer.Option(None, help="Fecha de publicación YYYY-MM-DD (default: hoy)."),
):
    """Registra en published.json las escenas de un build ya subido a Instagram.

    Publicar es un acto humano (B7/A3): se corre DESPUÉS de subir. La unidad
    de 'no repetir' es la ESCENA, así que se registra por scene_id."""
    data = json.loads(Path(manifest).read_text(encoding="utf-8"))
    m = Manifest.from_legacy(data) if "mes" in data else Manifest.model_validate(data)
    slug = reel or f"{m.titulo.replace(' ', '_')}_{m.theme}"
    pub_fecha = date.fromisoformat(fecha) if fecha else date.today()

    entries: list[PublishedEntry] = []
    sin_id = 0
    for c in m.peliculas:
        if not c.scene_id:
            sin_id += 1
            continue
        cabeza = c.scene_id.split("-")[0]
        tmdb = int(cabeza) if cabeza.isdigit() else None
        entries.append(PublishedEntry(scene_id=c.scene_id, tmdb_id=tmdb,
                                      reel=slug, published_at=pub_fecha))
    if not entries:
        console.print("[yellow]Ningún clip tiene scene_id; nada que registrar "
                      "(manifiesto viejo o legacy).[/yellow]")
        raise typer.Exit(1)

    path = catalog.registrar_publicadas(entries)
    console.print(f"✅ {len(entries)} escenas registradas como publicadas en «{slug}»")
    if sin_id:
        console.print(f"[yellow]{sin_id} clips sin scene_id se omitieron.[/yellow]")
    console.print(f"📄 {path}")


# ------------------------------------------------------------------
@scene_app.command("ls")
def scene_ls(tag: Optional[str] = typer.Option(None)):
    """Lista las escenas del banco (opcionalmente filtradas por tag)."""
    movies = catalog.load_all()
    table = Table(title=f"Banco de escenas ({catalog.scene_bank_dir()})")
    for col in ("Película", "Año", "Escena", "In → Out", "Tags", "Int."):
        table.add_column(col)
    for mv in movies:
        for s in mv.scenes:
            if tag and tag not in s.tags:
                continue
            table.add_row(mv.title, str(mv.year), s.note or s.id,
                          f"{s.in_} → {s.out}", ", ".join(s.tags), str(s.intensity))
    console.print(table)


@scene_app.command("index")
def scene_index():
    """Regenera movies.json (índice del banco)."""
    path = catalog.rebuild_index()
    console.print(f"✅ Índice regenerado: {path}")


# ------------------------------------------------------------------
@set_app.command("map")
def set_map(image: Path, name: Optional[str] = typer.Option(None)):
    """Mapea las 4 esquinas de la TV de un set (ventana interactiva OpenCV).
    Guarda el JSON del set en scene_bank/sets/."""
    import cv2
    import numpy as np  # noqa: F401

    img = cv2.imread(str(image))
    if img is None:
        console.print(f"[red]No se pudo leer {image}[/red]")
        raise typer.Exit(1)

    h, w = img.shape[:2]
    scale = min(800 / h, 1.0)
    view = cv2.resize(img, (int(w * scale), int(h * scale)))
    points: list[list[int]] = []

    def on_click(event, x, y, flags, params):
        if event == cv2.EVENT_LBUTTONDOWN and len(points) < 4:
            points.append([int(x / scale), int(y / scale)])
            cv2.circle(view, (x, y), 5, (0, 0, 255), -1)
            cv2.imshow("Mapeo de TV - 4 esquinas", view)

    console.print("Clic en las 4 esquinas: Arriba-Izq → Arriba-Der → Abajo-Der → Abajo-Izq")
    cv2.imshow("Mapeo de TV - 4 esquinas", view)
    cv2.setMouseCallback("Mapeo de TV - 4 esquinas", on_click)
    while len(points) < 4:
        if cv2.waitKey(50) == 27:
            raise typer.Exit(1)
    cv2.destroyAllWindows()

    set_name = name or image.stem
    sets_dir = catalog.scene_bank_dir() / "sets"
    sets_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(image, sets_dir / image.name)
    data = {
        "schema_version": 1, "name": set_name, "image": image.name,
        "prompt": None, "seed": None, "tv_corners": points,
        "screen_glow": 0.35, "ken_burns_zoom": 1.04, "compatible_moods": [],
    }
    dest = sets_dir / f"{set_name}.json"
    dest.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    console.print(f"✅ Set guardado: {dest}")


@app.command()
def ambient(set_name: str, video: Path, inicio: str, fin: str,
            output: Optional[Path] = typer.Option(None)):
    """Renderiza un clip en Formato Ambiente (película dentro de la TV del set)."""
    from .render.ambient import render_ambient
    dest = output or config.resolve(config.load()["paths"]["output_dir"]) / \
        f"ambient_{set_name}_{int(time.time())}.mp4"
    dest.parent.mkdir(parents=True, exist_ok=True)
    with console.status(f"Renderizando Formato Ambiente ({set_name})..."):
        render_ambient(set_name, str(video), inicio, fin, dest)
    console.print(f"🏆 {dest}")


if __name__ == "__main__":
    app()
