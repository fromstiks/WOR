"""Разбор кадров из ocr_unsure: python wor_unsure.py file.rgba [out.png] — PNG + отладка чтения БС."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import wor_bot
import wor_ocr
from wor_arena import MY_BS_BOX, LIST_COL


def load_rgba(path):
    raw = open(path, "rb").read()
    w = int.from_bytes(raw[:4], "little"); h = int.from_bytes(raw[4:8], "little")
    return wor_bot.Frame(w, h, 4, memoryview(raw)[8:])


def to_png(fr, out):
    import struct, zlib
    rows = []
    for y in range(fr.h):
        row = bytearray()
        for x in range(fr.w):
            i = (y * fr.w + x) * 4
            row += bytes(fr.buf[i:i + 3])
        rows.append(b"\x00" + bytes(row))
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    open(out, "wb").write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", fr.w, fr.h, 8, 2, 0, 0, 0))
                          + chunk(b"IDAT", zlib.compress(b"".join(rows), 3)) + chunk(b"IEND", b""))


if __name__ == "__main__":
    fr = load_rgba(sys.argv[1])
    if len(sys.argv) > 2:
        to_png(fr, sys.argv[2])
    print("строки моего БС:", wor_ocr.find_number_lines(fr, *MY_BS_BOX))
    for t, b in wor_ocr.find_number_lines(fr, *MY_BS_BOX):
        print(wor_ocr.read_number(fr, MY_BS_BOX[0], t - 1, MY_BS_BOX[2], b + 1, debug=True))
    print("строки противников:", wor_ocr.find_number_lines(fr, *LIST_COL))
