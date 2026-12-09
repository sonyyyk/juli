"""Render the JULI mark to transparent square PNGs.

16-32 px come from the simplified small mark (assets/icons/juli-small.svg: three thicker
lines), 48 px and larger from the full mark (assets/icons/juli.svg). The mark is not
square: it is fitted by its longer side into a square with a small margin and centred.
Uses QtSvg from PySide6 (already a desktop dependency), so no extra tools are needed.
Run from the repository root:

    .venv/bin/python deploy/desktop/render_icons.py
"""

import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent.parent
ICONS = PROJECT / "assets" / "icons"
SOURCE = ICONS / "juli.svg"          # the full mark (docs/design/brand/juli-mark-dark.svg)
SMALL_SOURCE = ICONS / "juli-small.svg"  # docs/design/brand/juli-mark-small.svg
SMALL_MAX = 32                       # px: up to this size the small mark is used
TARGET = ICONS / "png"
SIZES = (16, 24, 32, 48, 64, 128, 256, 512)
MARGIN = 0.06  # of the side, on every edge


def source_for(size: int) -> Path:
    return SMALL_SOURCE if size <= SMALL_MAX else SOURCE


def png_path(size: int) -> Path:
    return TARGET / f"juli-{size}.png"


def render(source: Path | None = None, target: Path = TARGET, sizes=SIZES) -> list[Path]:
    """Write ``juli-<size>.png`` for every size; ``source`` forces one SVG for all sizes."""
    target.mkdir(parents=True, exist_ok=True)
    written = []
    for size in sizes:
        image = render_image(source or source_for(size), size)
        path = target / f"juli-{size}.png"
        if not image.save(str(path), "PNG"):
            raise OSError(f"cannot write {path}")
        written.append(path)
    return written


def render_image(source: Path, size: int):
    """The SVG on a transparent ``size`` x ``size`` QImage, centred with ``MARGIN``."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QGuiApplication, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    if QGuiApplication.instance() is None:
        render_image.app = QGuiApplication(sys.argv[:1] + ["-platform", "offscreen"])
    renderer = QSvgRenderer(str(source))
    if not renderer.isValid():
        raise ValueError(f"not a valid SVG: {source}")
    box = renderer.viewBoxF()
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    scale = size * (1 - 2 * MARGIN) / max(box.width(), box.height())
    width, height = box.width() * scale, box.height() * scale
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF((size - width) / 2, (size - height) / 2, width, height))
    painter.end()
    return image


if __name__ == "__main__":
    for path in render():
        print(path.relative_to(PROJECT))
