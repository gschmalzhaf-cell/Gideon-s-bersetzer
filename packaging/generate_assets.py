"""Erzeugt die grafischen Assets für App und Inno-Setup-Installer im „Cozy Literary Atelier“-Design.

Wird vor dem Windows-Build (oder beim Erneuern der Paket-Assets) ausgeführt und
schreibt deterministische Dateien nach `packaging/`:
  - `app_icon.ico` (Multi-Size-ICO: 16, 32, 48, 64, 256 px – abgeleitet aus Nano-Banana-Master `src/gideons_uebersetzer/assets/app_icon_256.png`)
  - `wizard_banner.bmp` (164x314 px, 24-Bit-BMP – Seitenbanner für Inno Setup aus `packaging/wizard_banner_art.png` + scharfe Qt-Typografie)
  - `wizard_small.bmp` (55x58 px, 24-Bit-BMP – Kopfbild oben rechts für Inno Setup aus dem App-Emblem)

Fällt auf prozedurale QPainter-Grafik zurück, falls die Master-PNGs fehlen.
Nutzt PySide6 (QPainter/QImage) und verpackt das Multi-Size-ICO direkt mit `struct`,
sodass keine Zusatzabhängigkeit wie Pillow nötig ist.
"""

from __future__ import annotations

import struct
from pathlib import Path

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)

PACKAGING_DIR = Path(__file__).resolve().parent
APP_ASSETS_DIR = PACKAGING_DIR.parent / "src" / "gideons_uebersetzer" / "assets"
ICON_MASTER_PNG = APP_ASSETS_DIR / "app_icon_256.png"
BANNER_MASTER_PNG = PACKAGING_DIR / "wizard_banner_art.png"


def draw_book_badge(painter: QPainter, rect: QRectF) -> None:
    """Fallback: Zeichnet das App-Symbol prozedural (abgerundetes Kastanien-Wappen mit offenem Buch)."""
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    bg_grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
    bg_grad.setColorAt(0.0, QColor("#d07a2e"))
    bg_grad.setColorAt(0.55, QColor("#b5651d"))
    bg_grad.setColorAt(1.0, QColor("#7a3e0d"))

    radius = rect.width() * 0.22
    painter.setPen(QPen(QColor("#f7ead6"), max(1.0, rect.width() * 0.04)))
    painter.setBrush(bg_grad)
    inset = rect.width() * 0.04
    badge_rect = rect.adjusted(inset, inset, -inset, -inset)
    painter.drawRoundedRect(badge_rect, radius, radius)

    cx = rect.center().x()
    cy = rect.center().y() + rect.height() * 0.03
    bw = rect.width() * 0.62
    bh = rect.height() * 0.46
    left_x = cx - bw / 2
    right_x = cx + bw / 2
    top_y = cy - bh / 2
    bot_y = cy + bh / 2
    arch = bh * 0.12

    page_path = QPainterPath()
    page_path.moveTo(cx, top_y + arch)
    page_path.quadTo(cx - bw * 0.25, top_y - arch * 0.4, left_x, top_y + arch * 0.4)
    page_path.lineTo(left_x, bot_y)
    page_path.quadTo(cx - bw * 0.25, bot_y - arch * 0.8, cx, bot_y + arch * 0.5)
    page_path.quadTo(cx + bw * 0.25, bot_y - arch * 0.8, right_x, bot_y)
    page_path.lineTo(right_x, top_y + arch * 0.4)
    page_path.quadTo(cx + bw * 0.25, top_y - arch * 0.4, cx, top_y + arch)

    painter.setPen(QPen(QColor("#5c3211"), max(1.0, rect.width() * 0.03)))
    painter.setBrush(QColor("#fffaf1"))
    painter.drawPath(page_path)

    painter.setPen(QPen(QColor("#b5651d"), max(1.0, rect.width() * 0.035)))
    painter.drawLine(QPointF(cx, top_y + arch), QPointF(cx, bot_y + arch * 0.4))

    if rect.width() >= 32:
        line_pen = QPen(QColor("#c99b68"), max(1.0, rect.width() * 0.028))
        line_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(line_pen)
        for idx, frac in enumerate((0.30, 0.50, 0.70)):
            y = top_y + bh * frac
            painter.drawLine(QPointF(left_x + bw * 0.09, y), QPointF(cx - bw * 0.08, y))
            r_pen = QPen(QColor("#b5651d" if idx == 0 else "#8f4f16"), max(1.0, rect.width() * 0.03))
            r_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(r_pen)
            painter.drawLine(QPointF(cx + bw * 0.08, y), QPointF(right_x - bw * 0.09, y))
            painter.setPen(line_pen)

        ribbon = QPainterPath()
        rx = cx + bw * 0.14
        ry = bot_y - bh * 0.05
        rw = bw * 0.11
        rh = bh * 0.26
        ribbon.moveTo(rx, ry)
        ribbon.lineTo(rx + rw, ry)
        ribbon.lineTo(rx + rw, ry + rh)
        ribbon.lineTo(rx + rw * 0.5, ry + rh * 0.75)
        ribbon.lineTo(rx, ry + rh)
        ribbon.closeSubpath()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#c7462b"))
        painter.drawPath(ribbon)


def _load_master_image(path: Path) -> QImage | None:
    if not path.is_file():
        return None
    img = QImage(str(path))
    return None if img.isNull() else img


def render_icon_image(size: int, master_path: Path = ICON_MASTER_PNG) -> QImage:
    """Rendert das App-Icon in der gewünschten Größe aus dem Nano-Banana-Master (oder QPainter-Fallback)."""
    master = _load_master_image(master_path)
    if master is not None:
        return master.convertToFormat(QImage.Format.Format_ARGB32).scaled(
            size,
            size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    painter = QPainter(img)
    draw_book_badge(painter, QRectF(0, 0, size, size))
    painter.end()
    return img


def build_ico_bytes(sizes: tuple[int, ...] = (16, 32, 48, 64, 256), master_path: Path = ICON_MASTER_PNG) -> bytes:
    """Baut eine gültige Windows-.ico-Datei mit PNG-kodierten Einträgen für alle Größen."""
    png_blobs: list[bytes] = []
    for sz in sizes:
        img = render_icon_image(sz, master_path=master_path)
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        img.save(buf, "PNG")
        buf.close()
        png_blobs.append(bytes(ba))

    header = struct.pack("<HHH", 0, 1, len(sizes))
    offset = 6 + 16 * len(sizes)
    directory = bytearray()
    for sz, blob in zip(sizes, png_blobs):
        w_byte = 0 if sz >= 256 else sz
        h_byte = 0 if sz >= 256 else sz
        directory += struct.pack(
            "<BBBBHHII",
            w_byte,
            h_byte,
            0,      # Farbpalette
            0,      # reserviert
            1,      # Farbebenen
            32,     # Bits pro Pixel
            len(blob),
            offset,
        )
        offset += len(blob)

    return header + bytes(directory) + b"".join(png_blobs)


def generate_wizard_banner(dest: Path, art_path: Path = BANNER_MASTER_PNG) -> Path:
    """Erzeugt das große Seitenbanner (164x314, 24-Bit-BMP) für Inno Setup aus Nano-Banana-Art + scharfer Schrift."""
    w, h = 164, 314
    img = QImage(w, h, QImage.Format.Format_RGB888)
    painter = QPainter(img)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    art = _load_master_image(art_path)
    if art is not None:
        scaled = art.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
        sx = max(0, (scaled.width() - w) // 2)
        sy = max(0, (scaled.height() - h) // 2)
        painter.drawImage(0, 0, scaled, sx, sy, w, h)

        # Sanfte Pergament-Tönung im unteren Bereich für maximalen Schriftkontrast
        fade = QLinearGradient(0, h * 0.46, 0, h)
        fade.setColorAt(0.0, QColor(247, 234, 214, 0))
        fade.setColorAt(0.28, QColor(247, 234, 214, 210))
        fade.setColorAt(1.0, QColor(238, 211, 176, 238))
        painter.fillRect(QRectF(0, h * 0.46, w, h * 0.54), fade)

        # Dezenter Innenrahmen
        painter.setPen(QPen(QColor(215, 190, 158, 170), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(6, 6, w - 12, h - 12), 8, 8)
    else:
        # Prozeduraler Fallback
        grad = QLinearGradient(0, 0, 0, h)
        grad.setColorAt(0.0, QColor("#f7ead6"))
        grad.setColorAt(0.65, QColor("#eed3b0"))
        grad.setColorAt(1.0, QColor("#e3be8e"))
        painter.fillRect(0, 0, w, h, grad)
        painter.setPen(QPen(QColor("#d9c0a0"), 1.5))
        painter.drawRoundedRect(QRectF(8, 8, w - 16, h - 16), 10, 10)
        badge_size = 86
        draw_book_badge(painter, QRectF((w - badge_size) / 2, 34, badge_size, badge_size))

    # Titel & mehrsprachiger Untertitel im ruhigen unteren Bereich
    painter.setPen(QColor("#3f2b1c"))
    f_title = QFont("DejaVu Sans", 11, QFont.Weight.Bold)
    painter.setFont(f_title)
    painter.drawText(
        QRectF(10, 166, w - 20, 42),
        Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap,
        "Gideon's\nÜbersetzer",
    )

    painter.setPen(QColor("#694d36"))
    f_sub = QFont("DejaVu Sans", 7.5)
    painter.setFont(f_sub)
    painter.drawText(
        QRectF(10, 213, w - 20, 46),
        Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap,
        "PDF · EPUB · DOCX\nlokal übersetzen → EPUB",
    )

    # Offline-Pill unten im Banner
    pill_rect = QRectF(14, h - 42, w - 28, 24)
    painter.setPen(QPen(QColor("#b5651d"), 1.0))
    painter.setBrush(QColor("#fffaf1"))
    painter.drawRoundedRect(pill_rect, 11, 11)
    painter.setPen(QColor("#9c4e12"))
    f_pill = QFont("DejaVu Sans", 7, QFont.Weight.Bold)
    painter.setFont(f_pill)
    painter.drawText(pill_rect, Qt.AlignmentFlag.AlignCenter, "100 % Lokal & Privat")

    painter.end()
    img.save(str(dest), "BMP")
    return dest


def generate_wizard_small(dest: Path, master_path: Path = ICON_MASTER_PNG) -> Path:
    """Erzeugt das kleine Kopfbild (55x58, 24-Bit-BMP) oben rechts im Inno-Setup-Assistenten."""
    w, h = 55, 58
    img = QImage(w, h, QImage.Format.Format_RGB888)
    painter = QPainter(img)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    painter.fillRect(0, 0, w, h, QColor("#f7ead6"))
    size = 48
    icon_img = render_icon_image(size, master_path=master_path)
    painter.drawImage(int((w - size) / 2), int((h - size) / 2), icon_img)
    painter.end()
    img.save(str(dest), "BMP")
    return dest


def generate_all(target_dir: Path = PACKAGING_DIR) -> dict[str, Path]:
    import os
    from PySide6.QtGui import QGuiApplication

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    _app = QGuiApplication.instance() or QGuiApplication([])
    target_dir = Path(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    ico_path = target_dir / "app_icon.ico"
    ico_path.write_bytes(build_ico_bytes())
    banner_path = generate_wizard_banner(target_dir / "wizard_banner.bmp")
    small_path = generate_wizard_small(target_dir / "wizard_small.bmp")
    return {"icon": ico_path, "banner": banner_path, "small": small_path}


if __name__ == "__main__":
    paths = generate_all()
    for name, p in paths.items():
        print(f"{name}: {p} ({p.stat().st_size} Bytes)")
