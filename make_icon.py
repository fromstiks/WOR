"""Рисует иконку wor.ico (и wor.png 256px) без сторонних библиотек.
Тема: золотой щит со скрещёнными мечами и магическим кристаллом на тёмно-фиолетовом фоне."""
import math
import os
import struct
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
N = 256
SS = 3          # суперсэмплинг 3x3


def lerp(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(len(a)))


def over(dst, src):
    """Альфа-смешивание: src=(r,g,b,a) поверх dst."""
    a = src[3]
    if a <= 0:
        return dst
    oa = a + dst[3] * (1 - a)
    if oa <= 0:
        return (0, 0, 0, 0)
    return tuple((src[i] * a + dst[i] * dst[3] * (1 - a)) / oa for i in range(3)) + (oa,)


def in_poly(x, y, pts):
    inside = False
    j = len(pts) - 1
    for i in range(len(pts)):
        xi, yi = pts[i]; xj, yj = pts[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def seg_dist(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    cx, cy = ax + t * dx, ay + t * dy
    return math.hypot(px - cx, py - cy), t


def shield_pts(cx, top, w, h, n=60):
    """Контур щита: прямой верх со скруглёнными углами, бока, остриё вниз."""
    pts = []
    hw = w / 2
    pts += [(cx - hw, top + 10), (cx - hw + 10, top), (cx + hw - 10, top), (cx + hw, top + 10)]
    for i in range(n + 1):                      # правый бок к острию (кривая)
        t = i / n
        x = cx + hw * (1 - t ** 2.6)
        y = top + 10 + (h - 10) * (0.45 * t + 0.55 * t ** 2.2) / 1.0
        pts.append((x, y))
    for i in range(n, -1, -1):
        t = i / n
        x = cx - hw * (1 - t ** 2.6)
        y = top + 10 + (h - 10) * (0.45 * t + 0.55 * t ** 2.2)
        pts.append((x, y))
    return pts


OUTER = shield_pts(128, 46, 138, 172)
INNER = shield_pts(128, 58, 112, 146)
RIM = shield_pts(128, 52, 126, 160)

GOLD_T, GOLD_B = (255, 226, 120), (176, 110, 24)
RED_T, RED_B = (150, 28, 48), (58, 8, 22)
STEEL_A, STEEL_B = (238, 244, 252), (120, 134, 156)


def sword(px, py, hx, hy, tx, ty):
    """Меч от рукояти (hx,hy) к острию (tx,ty) -> цвет или None."""
    L = math.hypot(tx - hx, ty - hy)
    ux, uy = (tx - hx) / L, (ty - hy) / L
    vx, vy = -uy, ux
    rx, ry = px - hx, py - hy
    s = rx * ux + ry * uy          # вдоль
    d = rx * vx + ry * vy          # поперёк
    # навершие
    if math.hypot(s + 6, d) < 9:
        return (230, 180, 70, 1)
    # рукоять
    if 0 <= s <= 30 and abs(d) <= 5:
        return (90, 40, 30, 1) if int(s / 5) % 2 else (130, 60, 40, 1)
    # гарда
    if 30 <= s <= 40 and abs(d) <= 22:
        g = 1 - abs(d) / 22 * 0.35
        return (255 * g, 205 * g, 90 * g, 1)
    # клинок с сужением к острию
    if 40 <= s <= L:
        half = 9 * min(1.0, (L - s) / 26)
        if abs(d) <= half:
            t = (d / max(half, 0.1) + 1) / 2
            c = lerp(STEEL_A, STEEL_B, t)
            if abs(d) < 1.2 and s < L - 20:     # дол
                c = lerp(c, (90, 100, 120), 0.5)
            return c + (1,)
    return None


def sample(x, y):
    col = (0, 0, 0, 0)
    # фон: скруглённый квадрат, радиальный градиент
    r = 44
    qx, qy = max(abs(x - 128) - (128 - r), 0), max(abs(y - 128) - (128 - r), 0)
    if math.hypot(qx, qy) <= r:
        dist = math.hypot(x - 128, y - 110) / 170
        c = lerp((96, 52, 160), (22, 10, 42), min(1, dist))
        col = over(col, c + (1,))
        # сияние за щитом
        glow = max(0, 1 - math.hypot(x - 128, y - 120) / 120)
        col = over(col, (255, 190, 90, 0.45 * glow ** 2))
    else:
        return col
    # мечи за щитом (крест-накрест)
    for hx, hy, tx, ty in ((52, 214, 214, 42), (204, 214, 42, 42)):
        c = sword(x, y, hx, hy, tx, ty)
        if c:
            col = over(col, c)
    # щит: тень, золотая окантовка, красное поле
    if in_poly(x - 4, y - 6, OUTER):
        col = over(col, (0, 0, 0, 0.35))
    if in_poly(x, y, OUTER):
        t = (y - 46) / 172
        col = over(col, lerp(GOLD_T, GOLD_B, t) + (1,))
        if not in_poly(x, y, RIM):
            col = over(col, (255, 245, 200, 0.35 * (1 - t)))
    if in_poly(x, y, INNER):
        t = (y - 58) / 146
        col = over(col, lerp(RED_T, RED_B, t) + (1,))
        # узор: вертикальная золотая полоса
        if abs(x - 128) < 3:
            col = over(col, (230, 180, 70, 0.55))
    # кристалл (ромб) в центре щита
    gx, gy = 128, 124
    k = abs(x - gx) / 24 + abs(y - gy) / 34
    if k <= 1:
        t = (x - gx + y - gy) / 60 + 0.5
        c = lerp((150, 245, 255), (30, 90, 220), max(0, min(1, t)))
        col = over(col, c + (1,))
        if k > 0.85:
            col = over(col, (240, 250, 255, 0.5))
        if x < gx and y < gy and k < 0.55:
            col = over(col, (255, 255, 255, 0.45))
    # искорка
    sx, sy = 160, 92
    ax, ay = abs(x - sx), abs(y - sy)
    if (ax < 2.6 * max(0.0, 1 - ay / 11) and ay < 11) or (ay < 2.6 * max(0.0, 1 - ax / 11) and ax < 11):
        col = over(col, (255, 255, 255, 0.9))
    return col


def render():
    img = []
    offs = [(i + 0.5) / SS for i in range(SS)]
    for y in range(N):
        row = []
        for x in range(N):
            acc = [0.0, 0.0, 0.0, 0.0]
            for oy in offs:
                for ox in offs:
                    r, g, b, a = sample(x + ox, y + oy)
                    acc[0] += r * a; acc[1] += g * a; acc[2] += b * a; acc[3] += a
            n = SS * SS
            a = acc[3] / n
            row.append((acc[0] / acc[3], acc[1] / acc[3], acc[2] / acc[3], a) if acc[3] else (0, 0, 0, 0))
        img.append(row)
    return img


def downscale(img, size):
    f = N / size
    out = []
    for y in range(size):
        row = []
        for x in range(size):
            acc = [0.0] * 4
            cnt = 0
            for yy in range(int(y * f), int((y + 1) * f)):
                for xx in range(int(x * f), int((x + 1) * f)):
                    r, g, b, a = img[yy][xx]
                    acc[0] += r * a; acc[1] += g * a; acc[2] += b * a; acc[3] += a
                    cnt += 1
            row.append((acc[0] / acc[3], acc[1] / acc[3], acc[2] / acc[3], acc[3] / cnt) if acc[3] else (0, 0, 0, 0))
        out.append(row)
    return out


def png_bytes(img):
    h, w = len(img), len(img[0])
    raw = b"".join(b"\x00" + bytes(
        v for (r, g, b, a) in row for v in (int(min(255, r)), int(min(255, g)), int(min(255, b)),
                                             int(round(min(1, a) * 255)))) for row in img)

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def main():
    big = render()
    sizes = [256, 128, 64, 48, 32, 24, 16]
    pngs = [png_bytes(big if s == 256 else downscale(big, s)) for s in sizes]
    open(os.path.join(HERE, "wor.png"), "wb").write(pngs[0])
    head = struct.pack("<HHH", 0, 1, len(sizes))
    off = 6 + 16 * len(sizes)
    dirs, data = b"", b""
    for s, p in zip(sizes, pngs):
        dirs += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(p), off + len(data))
        data += p
    open(os.path.join(HERE, "wor.ico"), "wb").write(head + dirs + data)
    print("wor.ico, wor.png готовы")


if __name__ == "__main__":
    main()
