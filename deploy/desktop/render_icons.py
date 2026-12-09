"""Render the JULI mark (assets/icons/juli.svg) to transparent square PNGs.

The mark is not square (viewBox 256 x 236): it is fitted by its longer side into a
square with a small margin and centred. Uses QtSvg from PySide6 (already a desktop
dependency), so no extra tools are needed. Run from the repository root:

    .venv/bin/python -m deploy.desktop.render_icons
"""

import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent.parent
SOURCE = PROJECT / "assets" / "icons" / "juli.svg"
TARGET = PROJECT / "assets" / "icons" / "png"
SIZES = (16, 24, 32, 48, 64, 128, 256, 512)
MARGIN = 0.06  # of the side, on every edge


def png_path(size: int) -> Path:
    return TARGET / f"juli-{size}.png"


def render(source: Path = SOURCE, target: Path = TARGET, sizes=SIZES) -> list[Path]:
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QGuiApplication, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1] + ["-platform", "offscreen"])
    renderer = QSvgRenderer(str(source))
    if not renderer.isValid():
        raise ValueError(f"not a valid SVG: {source}")
    box = renderer.viewBoxF()
    target.mkdir(parents=True, exist_ok=True)
    written = []
    for size in sizes:
        image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        inner = size * (1 - 2 * MARGIN)
        scale = inner / max(box.width(), box.height())
        width, height = box.width() * scale, box.height() * scale
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer.render(painter, QRectF((size - width) / 2, (size - height) / 2, width, height))
        painter.end()
        path = target / f"juli-{size}.png"
        if not image.save(str(path), "PNG"):
            raise OSError(f"cannot write {path}")
        written.append(path)
    del app
    return written


if __name__ == "__main__":
    for path in render():
        print(path.relative_to(PROJECT))
