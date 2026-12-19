"""Ingeniería inversa de edits de referencia (formato → receta).

Toma un edit que a Jean le gusta (un reel de Instagram, un edit de YouTube)
y mide su ESTRUCTURA, no su contenido: dónde corta, cuánto dura cada plano,
cómo caen los cortes sobre la música, qué luz y qué color tiene cada plano,
y si abre/cierra con fundido. El resultado es una receta JSON que se puede
traducir a tema + manifiesto de CineReel.

Deliberadamente sin modelos de visión ni dependencias nuevas: OpenCV y
numpy (ya en el proyecto) + ffmpeg para decodificar el audio.

  video.py   → planos (cortes), luminancia, color, fundidos
  audio.py   → envolvente de ataques, tempo y beats
  receta.py  → combina ambos, clasifica el montaje y escribe la receta
  linea.py   → PNG de línea de tiempo para comparar con la percepción
"""
