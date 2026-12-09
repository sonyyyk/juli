"""Render the JULI mark to transparent square PNGs.

16-32 px come from the simplified small mark (assets/icons/juli-small.svg: three thicker
lines), 48 px and larger from the full mark (assets/icons/juli.svg). The mark is not
square and its viewBox has empty space around it, so the mark is fitted by its real
drawn bounds (line widths and the dot included, found from the alpha of a large
rendering) by its longer side into the square with a thin margin, and centred.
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
SCALABLE = ICONS / "juli-icon.svg"   # the full mark with a square viewBox around its drawn bounds
MARGIN = 0.015  # of the side, on every edge (the letter fills the square)
MIN_MARGIN_PX = 0.5  # small sizes: antialiasing must not touch the edge
PROBE = 2048    # px: the size of the rendering that finds the drawn bounds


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
    if source is None and target == TARGET:
        written.append(write_scalable())
    return written


def write_scalable(path: Path = SCALABLE) -> Path:
    """The full mark for the icon theme's ``scalable`` folder: the same SVG with only its
    viewBox replaced by a square around the drawn bounds (``MARGIN`` on the longer side)."""
    import re

    bounds = drawn_bounds(SOURCE)
    side = max(bounds.width(), bounds.height()) / (1 - 2 * MARGIN)
    x = bounds.center().x() - side / 2
    y = bounds.center().y() - side / 2
    box = f"{x:.2f} {y:.2f} {side:.2f} {side:.2f}"
    svg, count = re.subn(r'viewBox="[^"]*"', f'viewBox="{box}"', SOURCE.read_text(), count=1)
    if count != 1:
        raise ValueError(f"no viewBox in {SOURCE}")
    path.write_text(svg)
    return path


def drawn_bounds(source: Path):
    """The drawn part of the SVG in viewBox units (QRectF), from a large rendering."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QImage, QPainter

    renderer = _renderer(source)
    box = renderer.viewBoxF()
    scale = PROBE / max(box.width(), box.height())
    width, height = round(box.width() * scale), round(box.height() * scale)
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF(0, 0, width, height))
    painter.end()
    alpha = image.convertToFormat(QImage.Format.Format_Alpha8)
    stride = alpha.bytesPerLine()
    data = bytes(alpha.constBits())
    rows = [y for y in range(height) if any(data[y * stride:y * stride + width])]
    columns = [x for x in range(width) if any(data[y * stride + x] for y in rows)]
    if not rows:
        raise ValueError(f"nothing is drawn: {source}")
    return QRectF(box.x() + columns[0] / scale, box.y() + rows[0] / scale,
                  (columns[-1] + 1 - columns[0]) / scale, (rows[-1] + 1 - rows[0]) / scale)


def _renderer(source: Path):
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtSvg import QSvgRenderer

    if QGuiApplication.instance() is None:
        render_image.app = QGuiApplication(sys.argv[:1] + ["-platform", "offscreen"])
    renderer = QSvgRenderer(str(source))
    if not renderer.isValid():
        raise ValueError(f"not a valid SVG: {source}")
    return renderer


def render_image(source: Path, size: int):
    """The SVG on a transparent ``size`` x ``size`` QImage: its drawn bounds fitted by the
    longer side into the square with ``MARGIN`` and centred."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QImage, QPainter

    renderer = _renderer(source)
    bounds = drawn_bounds(source)
    renderer.setViewBox(bounds)
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    margin = max(size * MARGIN, MIN_MARGIN_PX)
    scale = (size - 2 * margin) / max(bounds.width(), bounds.height())
    width, height = bounds.width() * scale, bounds.height() * scale
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF((size - width) / 2, (size - height) / 2, width, height))
    painter.end()
    return image

if __name__ == "__main__":
    for path in render():
        print(path.relative_to(PROJECT))
