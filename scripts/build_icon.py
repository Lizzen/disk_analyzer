"""Genera icon.ico (16-256 px) a partir de assets/icon/*.svg.

Uso: python scripts/build_icon.py

Los tamaños de 16 a 24 px se dibujan con icon-small.svg (menos detalle, trazos
más gruesos) para que se vean nítidos en la barra de tareas y el Explorador.
Cada tamaño va como PNG dentro del .ico (formato admitido desde Windows Vista).
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "assets" / "icon"
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
SMALL_MAX = 24


def render(svg: Path, size: int) -> bytes:
    renderer = QSvgRenderer(str(svg))
    image = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    renderer.render(painter)
    painter.end()
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.WriteOnly)
    image.save(buf, "PNG")
    return bytes(data)


def write_ico(path: Path, images: list[tuple[int, bytes]]) -> None:
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries, blobs = b"", b""
    for size, png in images:
        dim = 0 if size >= 256 else size          # 0 significa 256 en el formato ICO
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png), offset)
        blobs += png
        offset += len(png)
    path.write_bytes(header + entries + blobs)


def main() -> int:
    app = QGuiApplication.instance() or QGuiApplication(sys.argv)  # noqa: F841 - QPainter necesita la app
    images = []
    for size in SIZES:
        svg = SRC / ("icon-small.svg" if size <= SMALL_MAX else "icon.svg")
        images.append((size, render(svg, size)))
    write_ico(ROOT / "icon.ico", images)
    # PNG para la interfaz y la documentación (la UI no depende del plugin SVG de Qt)
    (SRC / "icon-256.png").write_bytes(render(SRC / "icon.svg", 256))
    # logo de la barra de título (≈20 px lógicos, 64 px para pantallas con escalado)
    (SRC / "logo-small.png").write_bytes(render(SRC / "icon-small.svg", 64))
    print(f"icon.ico: {', '.join(str(s) for s, _ in images)} px")
    return 0


if __name__ == "__main__":
    sys.exit(main())
