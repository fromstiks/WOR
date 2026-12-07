"""Распознавание оранжевых чисел БС (боевая сила) в Watcher of Realms без сторонних библиотек.

Как работает:
  * пиксель "оранжевый" -> интенсивность 0..1 (по разнице R-B и яркости R);
  * символы режутся по пустым столбцам маски;
  * каждый символ усредняется в сетку GW x GH (по высоте строки) -> вектор;
  * вектор сравнивается (корреляция) с образцами цифр из digits.json.
Образцы добавляются: python wor_ocr.py learn shot.png x1 y1 x2 y2 486,821
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
DIGITS_FILE = os.path.join(HERE, "digits.json")
GW, GH = 6, 10


def intensity(r, g, b):
    v = min((r - b - 30) / 110.0, (r - 70) / 120.0)
    return 0.0 if v <= 0 else (1.0 if v >= 1 else v)


def region(fr, x1, y1, x2, y2):
    return [[intensity(*fr.rgb(x, y)) for x in range(x1, x2)] for y in range(y1, y2)]


def glyphs(img, on=0.35):
    """-> [(x_start, x_end, y_top, y_bot)] символов слева направо."""
    h = len(img); w = len(img[0]) if h else 0
    cols = [sum(img[y][x] >= on for y in range(h)) for x in range(w)]
    out, x = [], 0
    while x < w:
        if cols[x]:
            s = x
            while x < w and cols[x]:
                x += 1
            ys = [y for y in range(h) if any(v >= on for v in img[y][s:x])]
            out.append([s, x, min(ys), max(ys) + 1])
        else:
            x += 1
    return out


def split_line(img, on=0.35):
    gl = glyphs(img, on)
    if not gl:
        return [], 0, 0
    hs = sorted(g[3] - g[2] for g in gl)
    hmax = hs[-1]
    tall = [g for g in gl if g[3] - g[2] >= hmax * 0.7]
    tops = sorted(g[2] for g in tall); bots = sorted(g[3] for g in tall)
    top = tops[len(tops) // 2]; bot = bots[len(bots) // 2]
    # запятая, прилипшая справа к цифре: столбцы, где чернила только ниже 60% высоты
    out = []
    for g in gl:
        if g[3] > bot and g[1] - g[0] >= 6:
            cut = g[1]
            while cut - 1 > g[0] and not any(img[y][cut - 1] >= on for y in range(top, int(top + (bot - top) * 0.6))):
                cut -= 1
            if g[0] + 3 <= cut < g[1]:
                ys = [y for y in range(len(img)) if any(v >= on for v in img[y][g[0]:cut])]
                out.append([g[0], cut, min(ys), max(ys) + 1])
                ys = [y for y in range(len(img)) if any(v >= on for v in img[y][cut:g[1]])]
                out.append([cut, g[1], min(ys), max(ys) + 1])
                continue
            # запятая, прилипшая СЛЕВА к цифре («469,959» на арене Chapalax): столбцы слева без чернил вверху
            cut = g[0]
            while cut + 1 < g[1] and not any(img[y][cut] >= on for y in range(top, int(top + (bot - top) * 0.6))):
                cut += 1
            if g[0] < cut <= g[0] + 4 and cut + 3 <= g[1]:
                ys = [y for y in range(len(img)) if any(v >= on for v in img[y][g[0]:cut])]
                ys2 = [y for y in range(len(img)) if any(v >= on for v in img[y][cut:g[1]])]
                if ys and ys2:
                    out.append([g[0], cut, min(ys), max(ys) + 1])
                    out.append([cut, g[1], min(ys2), max(ys2) + 1])
                    continue
        out.append(g)
    # слипшиеся цифры: символ шире 1.5 медианной ширины режем по самому "пустому" столбцу
    # (медиана не годится, если слиплась половина цифр — тогда берём ширину по высоте строки)
    widths = sorted(g[1] - g[0] for g in out if not is_comma(g, top, bot))
    if widths:
        mw = min(widths[len(widths) // 2], max(6, round((bot - top) * 0.8)))
        for _ in range(3):                # 3 слипшиеся цифры режутся за два прохода
            res, changed = [], False
            for g in out:
                w = g[1] - g[0]
                # шире 11 px одна цифра не бывает — это слипшиеся (когда слиплась половина цифр, медиана врёт)
                if not is_comma(g, top, bot) and (w > mw * 1.5 or w > 11) and w >= 9:
                    inner = range(g[0] + 3, g[1] - 3)
                    cut = min(inner, key=lambda x: sum(img[y][x] for y in range(top, bot)))
                    for a, b in ((g[0], cut), (cut + 1, g[1])):
                        ys = [y for y in range(len(img)) if any(v >= on for v in img[y][a:b])]
                        if ys:
                            res.append([a, b, min(ys), max(ys) + 1])
                    changed = True
                else:
                    res.append(g)
            out = res
            if not changed:
                break
    return out, top, bot


def is_comma(g, top, bot):
    h = g[3] - g[2]
    if g[2] < top + (bot - top) * 0.45:          # цифры начинаются у верха строки, запятая — ниже середины
        return False
    # узкая запятая может прихватить край соседней цифры (плотный шрифт, «466,098» в арене) — тогда она выше
    return h <= (bot - top) * 0.5 or (g[1] - g[0] <= 4 and h <= (bot - top) * 0.75)


CW, CH = 12, 14   # холст символа
ZC, ZR = 3, 5     # сетка зон
NZ = ZC * ZR
ZONE_W = 1.0      # вес зонного признака


def vector(img, g, top, bot):
    """Символ -> холст CW x CH (сырые пиксели, по центру; высота строки приводится к 11)."""
    s, e = g[0], g[1]
    w, h = e - s, bot - top
    th = 11
    canvas = [0.0] * (CW * CH)
    ox = (CW - w) // 2
    oy = (CH - th) // 2
    for ty in range(th):
        sy = top + int((ty + 0.5) * h / th)
        if sy >= len(img):
            continue
        for x in range(w):
            cx = ox + x
            if 0 <= cx < CW:
                canvas[(oy + ty) * CW + cx] = img[sy][s + x]
    # зоны 3x5: максимум яркости в каждой (топология цифры, устойчиво к сдвигу на 1 px)
    zones = []
    for zy in range(ZR):
        ya, yb = top + int(zy * h / ZR), top + int((zy + 1) * h / ZR)
        for zx in range(ZC):
            xa, xb = s + int(zx * w / ZC), s + int((zx + 1) * w / ZC)
            m = 0.0
            for y in range(ya, max(yb, ya + 1)):
                if y < len(img):
                    for x in range(xa, max(xb, xa + 1)):
                        if x < len(img[0]):
                            m = max(m, img[y][x])
            zones.append(m)
    return canvas + zones + [w / 10.0]   # последний элемент — ширина символа


def _corr(a, b):
    n = len(a)
    ma, mb = sum(a) / n, sum(b) / n
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    da = sum((x - ma) ** 2 for x in a) ** 0.5
    db = sum((y - mb) ** 2 for y in b) ** 0.5
    return num / (da * db) if da and db else 0.0


def _shift(c, dx, dy):
    out = [0.0] * (CW * CH)
    for y in range(CH):
        sy = y - dy
        if 0 <= sy < CH:
            for x in range(CW):
                sx = x - dx
                if 0 <= sx < CW:
                    out[y * CW + x] = c[sy * CW + sx]
    return out


def corr(a, b):
    """Лучшая корреляция со сдвигами ±1 px; штраф за разную ширину символа."""
    n = CW * CH
    ca, cb = a[:n], b[:n]
    best = max(_corr(_shift(ca, dx, dy), cb) for dx in (-1, 0, 1) for dy in (-1, 0, 1))
    za, zb = a[n:n + NZ], b[n:n + NZ]
    zd = sum(abs(x - y) for x, y in zip(za, zb)) / NZ
    return best - ZONE_W * zd - abs(a[-1] - b[-1]) * 0.5


def load_digits():
    try:
        return json.load(open(DIGITS_FILE, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def chars_of(fr, box):
    img = region(fr, *box)
    gl, top, bot = split_line(img)
    if not gl or bot - top < 7:
        return None
    out = []
    for g in gl:
        if is_comma(g, top, bot):
            continue
        out.append((g, vector(img, g, top, bot)))
    return out


def classify(vec, digits):
    best, bs, second = None, -2.0, -2.0
    for d, samples in digits.items():
        sc = max(corr(vec, s) for s in samples)
        if sc > bs:
            best, bs, second = d, sc, bs
        elif sc > second:
            second = sc
    return best, bs, second


MIN_SCORE = 0.50    # минимальное сходство цифры с образцом
MIN_MARGIN = 0.05   # минимальный отрыв лучшей цифры от второй (на проверке все ошибки ниже)


def read_number(fr, x1, y1, x2, y2, digits=None, min_score=MIN_SCORE, min_margin=MIN_MARGIN,
                debug=False):
    """-> (число, худший_отрыв) если все цифры уверенные; иначе (None, худший_отрыв).
    Число без запятой или с неверной длиной тоже None."""
    digits = digits if digits is not None else load_digits()
    ch = chars_of(fr, (x1, y1, x2, y2))
    if not ch or not digits or not (4 <= len(ch) <= 8):
        return None, 0.0
    s, worst = "", 1.0
    for g, v in ch:
        if g[1] - g[0] > 12:
            if debug:
                print(f"   слипшиеся x{g[0]}-{g[1]}")
            return None, 0.0
        d, sc, sec = classify(v, digits)
        if debug:
            print(f"   {d} {sc:.2f} (2-й {sec:.2f}) x{g[0]}-{g[1]}")
        s += d
        if sc < min_score:
            worst = min(worst, 0.0)
        worst = min(worst, sc - sec)
    if worst < min_margin:
        return None, worst
    return int(s), worst


def read_prefix(fr, x1, y1, x2, y2, k=2, digits=None):
    """Грубое чтение БС: сколько всего цифр и первые k уверенно -> (мин, макс) или None.
    Пример: «46x,xxx» -> (460000, 469999). Хватает для решения «бить или нет», когда целиком не читается."""
    digits = digits if digits is not None else load_digits()
    ch = chars_of(fr, (x1, y1, x2, y2))
    if not ch or not digits or not (4 <= len(ch) <= 8) or len(ch) <= k:
        return None
    lead = ""
    for g, v in ch[:k]:
        if g[1] - g[0] > 12:
            return None
        d, sc, sec = classify(v, digits)
        if sc < MIN_SCORE or sc - sec < MIN_MARGIN:
            return None
        lead += d
    if lead[0] == "0":
        return None
    unit = 10 ** (len(ch) - k)
    return int(lead) * unit, (int(lead) + 1) * unit - 1


def digit_count(fr, x1, y1, x2, y2):
    """Сколько цифр в числе, даже если сами цифры не читаются -> int или 0 (не уверен).
    Считаем по запятой: после неё всегда ровно 3 цифры, перед ней 1–3. Распавшаяся на куски цифра
    даёт «лишние» символы — тогда либо 0, либо число выглядит БОЛЬШЕ (безопасно: такого не бьём)."""
    img = region(fr, x1, y1, x2, y2)
    gl, top, bot = split_line(img)
    if not gl or bot - top < 7:
        return 0
    commas = [i for i, g in enumerate(gl) if is_comma(g, top, bot)]
    if len(commas) != 1:
        return 0
    before, after = commas[0], len(gl) - commas[0] - 1
    if after != 3 or not (1 <= before <= 3) or any(g[1] - g[0] > 12 for g in gl):
        return 0
    return before + 3


def read_digits_loose(fr, x1, y1, x2, y2, digits=None):
    """Цифры строки без проверки уверенности -> строка (может содержать ошибки) или ''."""
    digits = digits if digits is not None else load_digits()
    ch = chars_of(fr, (x1, y1, x2, y2))
    if not ch or not digits:
        return ""
    return "".join(classify(v, digits)[0] or "?" for g, v in ch)


def learn(fr, box, text, digits):
    ch = chars_of(fr, box)
    want = [c for c in text if c.isdigit()]
    if not ch or len(ch) != len(want):
        raise ValueError(f"{text}: найдено символов {len(ch) if ch else 0}, ожидалось {len(want)}")
    for (g, v), c in zip(ch, want):
        digits.setdefault(c, []).append([round(x, 3) for x in v])


def find_number_lines(fr, x1, y1, x2, y2):
    """Строки оранжевого текста в колонке -> [(y_top, y_bot)]."""
    rows = [sum(intensity(*fr.rgb(x, y)) >= 0.35 for x in range(x1, x2)) for y in range(y1, y2)]
    lines, y = [], 0
    while y < len(rows):
        if rows[y] >= 3:
            s = y
            while y < len(rows) and rows[y] >= 1:
                y += 1
            if 8 <= y - s <= 16 and looks_like_number(fr, (x1, y1 + s - 1, x2, y1 + y + 1)):
                lines.append((y1 + s, y1 + y))
        else:
            y += 1
    return lines


def looks_like_number(fr, box):
    """Строка похожа на число БС: 4..8 символов-цифр нормальной ширины и хотя бы одна запятая."""
    img = region(fr, *box)
    gl, top, bot = split_line(img)
    if not gl or not (8 <= bot - top <= 15):
        return False
    commas = [g for g in gl if is_comma(g, top, bot)]
    digs = [g for g in gl if not is_comma(g, top, bot)]
    return bool(commas) and 4 <= len(digs) <= 8 and all(2 <= g[1] - g[0] <= 10 for g in digs)


if __name__ == "__main__":
    import sys
    sys.path.insert(0, HERE)
    import wor_bot
    cmd = sys.argv[1]
    if cmd == "learn":          # learn shot.png x1 y1 x2 y2 486,821
        fr = wor_bot.png_read(sys.argv[2])
        d = load_digits()
        learn(fr, tuple(map(int, sys.argv[3:7])), sys.argv[7], d)
        json.dump(d, open(DIGITS_FILE, "w", encoding="utf-8"))
        print({k: len(v) for k, v in sorted(d.items())})
    elif cmd == "lines":        # lines shot.png x1 y1 x2 y2 [dbg]
        fr = wor_bot.png_read(sys.argv[2])
        dbg = len(sys.argv) > 7
        for t, b in find_number_lines(fr, *map(int, sys.argv[3:7])):
            print(t, b, read_number(fr, int(sys.argv[3]), t - 1, int(sys.argv[5]), b + 1, debug=dbg))
