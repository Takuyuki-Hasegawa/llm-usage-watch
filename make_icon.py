"""スタートメニューのショートカット用のアイコン icon.ico を作る。

小窓（通知領域）と同じ、緑の丸。PySide6 だけで描き、PNG を並べた .ico にする（ほかのライブラリはいらない）。
  .venv\\Scripts\\python.exe make_icon.py
"""
import struct
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPixmap

COLOR = "#40d6b2"  # いちばん目の見た目（テーマ）の「余裕あり」の色
SIZES = (16, 24, 32, 48, 64, 256)


def png_bytes(size: int) -> bytes:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(COLOR))
    m = size * 0.08
    p.drawEllipse(QRectF(m, m, size - 2 * m, size - 2 * m))
    p.end()
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    pm.save(buf, "PNG")
    return bytes(ba)


def main():
    app = QGuiApplication([])  # 絵を描くのに必要
    images = [png_bytes(s) for s in SIZES]
    # .ico の形：見出し（6バイト）＋1枚ごとの目次（16バイト）＋PNG の中身
    out = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    for s, data in zip(SIZES, images):
        out += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    out += b"".join(images)
    dest = Path(__file__).resolve().parent / "icon.ico"
    dest.write_bytes(out)
    print(dest, len(out), "bytes")
    del app


if __name__ == "__main__":
    main()
