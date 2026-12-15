"""Icône de l'application.

    python tools/make_icon.py --from <icône.ico>   importe l'icône fournie (celle de l'utilisateur depuis la V0.8)
    python tools/make_icon.py --monogram           régénère l'ancien monogramme « PM »

Sorties : packaging/app.ico (exécutable et installateur) et app/resources/app_icon.png (256 px, fenêtre).
L'import vérifie la structure du fichier ICO, exige des entrées PNG lisibles dont une de 256 px, et n'écrit
rien si une vérification échoue.
"""
from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
ICO = ROOT / "packaging" / "app.ico"
PNG = ROOT / "app" / "resources" / "app_icon.png"
SIZES = (16, 24, 32, 48, 64, 128, 256)

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath  # noqa: E402


def render(size: int) -> QImage:
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    margin = size * 0.04
    rect = QRectF(margin, margin, size - 2 * margin, size - 2 * margin)
    path = QPainterPath()
    path.addRoundedRect(rect, size * 0.2, size * 0.2)
    gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
    gradient.setColorAt(0, QColor("#4b88f5"))
    gradient.setColorAt(1, QColor("#16233d"))
    p.fillPath(path, gradient)
    font = QFont("Segoe UI")
    font.setBold(True)
    font.setPixelSize(max(6, int(size * 0.42)))
    p.setFont(font)
    p.setPen(QColor("#ffffff"))
    p.drawText(rect, Qt.AlignCenter, "PM")
    p.end()
    return img


def png_bytes(img: QImage) -> bytes:
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(data)


def write_ico(path: Path, images: list[bytes], sizes=SIZES) -> None:
    """Fichier ICO à entrées PNG (format accepté par Windows Vista et suivants)."""
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries, payload = b"", b""
    for size, data in zip(sizes, images):
        dim = 0 if size >= 256 else size            # 0 signifie 256 dans le format ICO
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset + len(payload))
        payload += data
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + entries + payload)


MAX_ICO_BYTES = 2 * 1024 * 1024


def read_ico(data: bytes) -> dict[int, bytes]:
    """Taille → PNG de chaque entrée d'un fichier ICO ; ValueError si le fichier ne convient pas."""
    if len(data) > MAX_ICO_BYTES or len(data) < 6:
        raise ValueError("taille de fichier inattendue")
    reserved, kind, count = struct.unpack("<HHH", data[:6])
    if (reserved, kind) != (0, 1) or not 1 <= count <= 32 or len(data) < 6 + 16 * count:
        raise ValueError("ce n'est pas un fichier ICO")
    entries: dict[int, bytes] = {}
    for i in range(count):
        w, h, _colors, _res, _planes, _bpp, size, offset = struct.unpack("<BBBBHHII", data[6 + 16 * i:22 + 16 * i])
        w, h = w or 256, h or 256
        payload = data[offset:offset + size]
        if w != h or len(payload) != size or payload[:8] != b"\x89PNG\r\n\x1a\n":
            raise ValueError(f"entrée {w}x{h} : PNG carré attendu")
        image = QImage.fromData(payload, "PNG")
        if image.isNull() or (image.width(), image.height()) != (w, h):
            raise ValueError(f"entrée {w}x{h} : image illisible ou de taille différente")
        entries[w] = payload
    missing = {16, 32, 48, 256} - set(entries)
    if missing:
        raise ValueError(f"tailles manquantes : {sorted(missing)}")
    return entries


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])  # noqa: F841 (polices, décodage)
    if argv[:1] == ["--monogram"]:
        images = [png_bytes(render(s)) for s in SIZES]
        write_ico(ICO, images)
        PNG.write_bytes(images[-1])
    elif len(argv) == 2 and argv[0] == "--from":
        data = Path(argv[1]).read_bytes()
        try:
            entries = read_ico(data)
        except ValueError as exc:
            print(f"Icône refusée : {exc}. Rien n'a été modifié.")
            return 1
        ICO.write_bytes(data)
        PNG.write_bytes(entries[256])
        print(f"Icône importée : {len(entries)} tailles ({', '.join(str(s) for s in sorted(entries))} px)")
    else:
        print(__doc__)
        return 2
    print(f"-> {ICO.relative_to(ROOT)}\n-> {PNG.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
