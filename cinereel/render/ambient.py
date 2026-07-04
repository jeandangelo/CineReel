"""Formato Ambiente: la escena proyectada dentro de un televisor en un
set generado con IA (evolución del chroma_injector original).

Mejoras clave sobre el original:
- Los frames NO se escriben con cv2.VideoWriter('mp4v') (calidad pobre):
  se pipean crudos por stdin a FFmpeg y se codifican con libx264 CRF.
- Glow de pantalla: la luminancia media de cada frame modula un halo
  alrededor de la TV -> la tele se siente realmente encendida.
- Ken Burns sutil sobre el set para que la imagen fija respire.
- Los sets viven como datos (scene_bank/sets/<nombre>.json) con sus
  4 esquinas mapeadas por `cinereel set map`.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import cv2
import numpy as np
from pydantic import BaseModel

from .. import config
from ..models import parse_ts


class AmbientSet(BaseModel):
    schema_version: int = 1
    name: str
    image: str
    prompt: str | None = None
    seed: int | None = None
    tv_corners: list[list[int]]  # 4 puntos: TL, TR, BR, BL
    screen_glow: float = 0.35
    ken_burns_zoom: float = 1.04
    compatible_moods: list[str] = []


def load_set(name: str) -> AmbientSet:
    sets_dir = config.resolve(config.load()["paths"]["scene_bank"]) / "sets"
    with open(sets_dir / f"{name}.json", encoding="utf-8") as f:
        data = json.load(f)
    s = AmbientSet.model_validate(data)
    # La imagen se resuelve relativa a la carpeta de sets.
    s.image = str(sets_dir / s.image)
    return s


def _glow_mask(shape: tuple[int, int], corners: np.ndarray, radius: int = 90) -> np.ndarray:
    """Halo suave alrededor del polígono de la TV (float 0..1)."""
    h, w = shape
    mask = np.zeros((h, w), dtype=np.uint8)
    cv2.fillConvexPoly(mask, corners.astype(np.int32), 255)
    dilated = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (radius, radius)))
    halo = cv2.GaussianBlur(dilated, (0, 0), radius / 2).astype(np.float32) / 255.0
    # El halo no debe pintar sobre la pantalla misma.
    halo[mask > 0] = 0.0
    return halo


def render_ambient(set_name: str, video_path: str, inicio: str, fin: str,
                   dest: Path) -> Path:
    aset = load_set(set_name)
    cfg = config.load()
    ffmpeg = cfg["paths"]["ffmpeg"]
    fps_out = cfg["canvas"]["fps"]

    bg = cv2.imread(aset.image)
    if bg is None:
        raise FileNotFoundError(f"No se encontró la imagen del set: {aset.image}")
    H, W = bg.shape[:2]

    start_sec = parse_ts(inicio)
    duration = parse_ts(fin) - start_sec

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise FileNotFoundError(f"No se pudo abrir la película: {video_path}")
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(start_sec * src_fps))
    total_out_frames = int(duration * fps_out)

    corners = np.array(aset.tv_corners, dtype=np.float32)
    center = corners.mean(axis=0)
    corners_exp = np.array([p + (p - center) * 0.05 for p in corners], dtype=np.float32)

    tv_mask = np.zeros((H, W), dtype=np.uint8)
    cv2.fillConvexPoly(tv_mask, corners.astype(np.int32), 255)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    tv_mask = cv2.dilate(tv_mask, kernel, iterations=4)
    tv_mask_inv = cv2.bitwise_not(tv_mask)
    halo = _glow_mask((H, W), corners)

    temp_silent = dest.with_suffix(".silent.mp4")
    encoder = subprocess.Popen(
        [
            ffmpeg, "-y", "-f", "rawvideo", "-pix_fmt", "bgr24",
            "-s", f"{W}x{H}", "-r", str(fps_out), "-i", "-",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18",
            "-pix_fmt", "yuv420p", str(temp_silent),
        ],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    # Conversión de framerate por muestreo (src_fps -> fps_out).
    src_frame_idx, last = -1, None
    for i in range(total_out_frames):
        want = int(i * src_fps / fps_out)
        while src_frame_idx < want:
            ok, frame = cap.read()
            if not ok:
                break
            last = frame
            src_frame_idx += 1
        if last is None:
            break

        v_h, v_w = last.shape[:2]
        src_pts = np.array([[0, 0], [v_w - 1, 0], [v_w - 1, v_h - 1], [0, v_h - 1]],
                           dtype=np.float32)
        matrix = cv2.getPerspectiveTransform(src_pts, corners_exp)
        warped = cv2.warpPerspective(last, matrix, (W, H))

        # Glow modulado por el brillo del frame de la película.
        brightness = float(last.mean()) / 255.0
        tint = last.reshape(-1, 3).mean(axis=0)  # color promedio BGR
        glow_strength = aset.screen_glow * (0.4 + 0.6 * brightness)
        glow_layer = (halo[..., None] * tint[None, None, :] * glow_strength)
        lit_bg = np.clip(bg.astype(np.float32) + glow_layer, 0, 255).astype(np.uint8)

        room = cv2.bitwise_and(lit_bg, lit_bg, mask=tv_mask_inv)
        screen = cv2.bitwise_and(warped, warped, mask=tv_mask)
        composite = cv2.add(room, screen)

        # Ken Burns sutil sobre el frame COMPUESTO: la habitación y la
        # pantalla se mueven juntas y la alineación TV<->película se conserva.
        t = i / max(total_out_frames - 1, 1)
        zoom = 1.0 + (aset.ken_burns_zoom - 1.0) * t
        M = cv2.getRotationMatrix2D((W / 2, H / 2), 0, zoom)
        composite = cv2.warpAffine(composite, M, (W, H), flags=cv2.INTER_LINEAR)

        encoder.stdin.write(composite.tobytes())

    cap.release()
    encoder.stdin.close()
    encoder.wait()

    # Mux del audio original (downmix estéreo, como el original).
    h, m = int(start_sec // 3600), int((start_sec % 3600) // 60)
    s = start_sec % 60
    ts = f"{h:02d}:{m:02d}:{s:06.3f}"
    r = cfg["render"]
    subprocess.run([
        ffmpeg, "-y", "-ss", ts, "-t", f"{duration:.3f}", "-i", video_path,
        "-i", str(temp_silent),
        "-map", "1:v:0", "-map", "0:a:0?",
        "-c:v", "copy", "-c:a", "aac", "-ac", "2", "-b:a", r["audio_bitrate"],
        str(dest),
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    temp_silent.unlink(missing_ok=True)
    return dest
