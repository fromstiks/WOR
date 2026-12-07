"""Watcher of Realms — окно управления ботом (светлый 3D-неоморфизм, tkinter).

Запуск: start_wor.bat (или pythonw wor_gui.py).
Бот (wor_bot.py) запускается отдельным процессом на каждый экземпляр BlueStacks,
его вывод идёт в журнал окна и в logs\\wor_ГГГГММДД.log.
"""
import ctypes
import datetime
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox
import sys as _sys
_sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))) if os.path.dirname(os.path.abspath(__file__)) not in _sys.path else None
from wor_day import game_day   # игровые сутки: сброс в 10:00  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
BOT = os.path.join(HERE, "wor_bot.py")
INSTANCES = {"Chapalax": "Pie64_1", "Stix": "Pie64"}
RESTART_DELAY = 15
NO_WINDOW = 0x08000000
GUI_LOG = os.path.join(HERE, "logs", "gui.log")


def gui_log(msg):
    """Журнал запусков окна и ошибок (pythonw ошибок не показывает) -> logs\\gui.log."""
    try:
        os.makedirs(os.path.dirname(GUI_LOG), exist_ok=True)
        if os.path.exists(GUI_LOG) and os.path.getsize(GUI_LOG) > 512_000:
            os.replace(GUI_LOG, GUI_LOG + ".old")
        with open(GUI_LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


def _excepthook(t, v, tb):
    import traceback
    gui_log("ОШИБКА:\n" + "".join(traceback.format_exception(t, v, tb)))


sys.excepthook = _excepthook
threading.excepthook = lambda a: _excepthook(a.exc_type, a.exc_value, a.exc_traceback)

# ---------- DPI: чёткая картинка на экранах со масштабом 125–150% ----------
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass

# ---------- палитры (неоморфизм) ----------
THEMES = {
    "light": dict(BG="#E3E8F0", LIGHT="#FFFFFF", DARK="#A3B1C6", TEXT="#2F3B4E", MUTED="#7C8AA0",
                  ACCENT="#5865F2", GREEN="#22B573", RED="#E5484D", AMBER="#E9A23B", KNOB="#F4F6FA",
                  INFO="#2E8BC0", TEAL="#0F9D8A"),
    "dark": dict(BG="#2B2F38", LIGHT="#3A3F4B", DARK="#17191F", TEXT="#E4E8F0", MUTED="#8C95A8",
                 ACCENT="#7C87FF", GREEN="#35C98A", RED="#FF6B6F", AMBER="#F2B45A", KNOB="#4A505E",
                 INFO="#5DB2E6", TEAL="#3CC7B4"),
}
BG = LIGHT = DARK = TEXT = MUTED = ACCENT = GREEN = RED = AMBER = KNOB = INFO = TEAL = None
SETTINGS_FILE = os.path.join(HERE, "settings.json")


def load_settings():
    try:
        s = json.load(open(SETTINGS_FILE, encoding="utf-8-sig"))
    except (OSError, ValueError):
        s = {}
    return {"theme": s.get("theme", "light"), "lang": s.get("lang", "ru"), "scale": int(s.get("scale", 100)),
            "macro_key": s.get("macro_key", "F12"), "macro_when": s.get("macro_when", "end"),
            "glass": bool(s.get("glass", True)), "arena_fights": int(s.get("arena_fights", 1)),
            "tg_greet": bool(s.get("tg_greet", False)), "tray": bool(s.get("tray", True)),
            "game_window": s.get("game_window", "normal")}


def save_settings(s):
    json.dump(s, open(SETTINGS_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def titlebar_theme(win):
    """Тёмный системный заголовок окна для тёмной темы (Windows 10 1809+ / 11)."""
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        val = ctypes.c_int(1 if load_settings()["theme"] == "dark" else 0)
        for attr in (20, 19):          # DWMWA_USE_IMMERSIVE_DARK_MODE (новые / старые сборки Win10)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), ctypes.sizeof(val)) == 0:
                break
        # перерисовать рамку
        w, h = win.winfo_width(), win.winfo_height()
        win.geometry(f"{w + 1}x{h}")
        win.update_idletasks()
        win.geometry(f"{w}x{h}")
    except Exception:
        pass


def apply_theme(name):
    g = globals()
    for k, v in THEMES.get(name, THEMES["light"]).items():
        g[k] = v


apply_theme(load_settings()["theme"])

LANG = load_settings()["lang"]
STR = {
    "subtitle": ("Бот для BlueStacks · реклама · арена · рейд · ежедневка",
                 "BlueStacks bot · ads · arena · raid · dailies"),
    "windows": ("ОКНА  (отметьте, какие прогонять)", "WINDOWS  (tick the ones to run)"),
    "launch": ("ЗАПУСК", "LAUNCH"),
    "seq": ("По очереди, по одному окну", "One window at a time"),
    "close": ("Закрывать окно после цикла", "Close window after cycle"),
    "tasks": ("ЗАДАЧИ ПОЛНОГО ЦИКЛА", "FULL CYCLE TASKS"),
    "sw_arena": ("Арена, боёв", "Arena, fights"),
    "fights_tip": ("0 = без ограничения", "0 = unlimited"),
    "sw_raid": ("Рейд для снаряжения III ×5", "Gear raid III ×5"),
    "sw_macro": ("Макрос ({hk}, {when})", "Macro ({hk}, {when})"),
    "mw_start": ("сразу", "at start"), "mw_end": ("в конце", "at end"),
    "set_macro": ("МАКРОС BLUESTACKS", "BLUESTACKS MACRO"),
    "macro_key": ("Клавиша макроса (как в менеджере макросов)", "Macro hotkey (as in Macro Manager)"),
    "macro_when": ("Когда запускать", "When to run"),
    "mw_start_l": ("Сразу после входа", "Right after login"), "mw_end_l": ("В конце цикла", "At end of cycle"),
    "settings": ("Настройки", "Settings"),
    "start": ("Запустить", "Start"),
    "stop": ("Остановить", "Stop"),
    "quick": ("БЫСТРЫЕ ДЕЙСТВИЯ", "QUICK ACTIONS"),
    "q_open": ("Открыть окна BlueStacks", "Open BlueStacks windows"),
    "q_tg": ("Отчёт в Telegram", "Report to Telegram"),
    "q_snap": ("Скриншот экрана", "Screenshot"),
    "q_log": ("Открыть лог за день", "Open today's log"),
    "q_shots": ("Папка скриншотов", "Screenshots folder"),
    "q_clear": ("Очистить журнал", "Clear log"),
    "mode": ("РЕЖИМ", "MODE"),
    "journal": ("ЖУРНАЛ", "LOG"),
    "m_full": ("Полный цикл", "Full cycle"),
    "m_ads": ("Только реклама", "Ads only"),
    "m_arena": ("Только арена", "Arena only"),
    "m_raid": ("Только рейд", "Raid only"),
    "m_raidcheck": ("Проверка рейда", "Raid dry run"),
    "m_guild": ("Только гильдия", "Guild only"),
    "h_guild": ("Откроет игру сам: Драконова падь (если не пройдена) и задания гильдии.",
                "Opens the game itself: Dragon's Lair (if not done) and guild quests."),
    "h_full": ("Отмеченные окна по очереди: весь цикл → закрыть окно → следующее → отчёт в Telegram.",
               "Ticked windows one by one: full cycle → close window → next → Telegram report."),
    "h_ads": ("Игра уже открыта: только закрывать рекламу и окно Google Play Игры.",
              "Game already open: only close ads and the Google Play Games popup."),
    "h_arena": ("Откроет игру сам: 1 бой на арене с самым слабым противником (x2, бесплатное обновление).",
                "Opens the game itself: 1 arena fight vs the weakest (x2, free refresh)."),
    "h_raid": ("Откроет игру сам: «Рейд для снаряжения III», быстрая зачистка ×5.",
               "Opens the game itself: “Gear raid III”, quick sweep ×5."),
    "h_raidcheck": ("Проходит все экраны рейда, но вместо «Начать» жмёт «Отмена» — энергия не тратится.",
                    "Walks all raid screens but presses “Cancel” instead of “Start” — no energy spent."),
    "st_idle": ("Ожидает", "Idle"), "st_queued": ("В очереди", "Queued"), "st_running": ("Работает", "Running"),
    "st_done": ("Готово", "Done"), "st_error": ("Ошибка", "Error"), "st_stopped": ("Остановлен", "Stopped"),
    "row_sub": ("Задачи {t}/10 · Рейд {r} · Арена {a}", "Tasks {t}/10 · Raid {r} · Arena {a}"),
    "ready": ("Готово к запуску. Отметьте окна, выберите режим и нажмите ▶.",
              "Ready. Tick windows, pick a mode and press ▶."),
    "none_ticked": ("Не отмечено ни одного окна.", "No windows ticked."),
    "stopping": ("Остановка…", "Stopping…"),
    "set_title": ("Настройки", "Settings"),
    "set_theme": ("ТЕМА", "THEME"), "th_light": ("Светлая", "Light"), "th_dark": ("Тёмная", "Dark"),
    "set_lang": ("ЯЗЫК ИНТЕРФЕЙСА", "INTERFACE LANGUAGE"),
    "set_scale": ("МАСШТАБ ОКНА", "WINDOW SCALE"),
    "set_bg": ("ФОН", "BACKGROUND"), "bg_glass": ("Стекло", "Glass"), "bg_plain": ("Обычный", "Plain"),
    "restart_note": ("Тема, язык, масштаб и фон применятся после перезапуска окна.",
                     "Theme, language, scale and background apply after the window restarts."),
    "restart_now": ("Применить и перезапустить окно", "Apply and restart window"),
    "busy_restart": ("Бот работает — применю после его остановки и перезапуска окна.",
                     "Bot is running — will apply after it stops and the window restarts."),
    "tg_bad_chat": ("Chat ID — это число (например 642163018), не имя бота.",
                    "Chat ID is a number (e.g. 642163018), not the bot name."),
    "set_tg": ("TELEGRAM-БОТ", "TELEGRAM BOT"),
    "tg_token": ("Токен бота (от @BotFather)", "Bot token (from @BotFather)"),
    "tg_chat": ("Chat ID (ваш чат с ботом)", "Chat ID (your chat with the bot)"),
    "tg_find": ("Найти chat_id", "Find chat_id"),
    "tg_check": ("Проверить", "Test"),
    "tg_save": ("Сохранить", "Save"),
    "tg_greet": ("Сообщать в Telegram о запуске программы", "Tell Telegram when the program starts"),
    "set_win": ("ОКНО ПРОГРАММЫ", "APP WINDOW"),
    "opt_tray": ("Сворачивать в трей (и при закрытии)", "Minimize to tray (also on close)"),
    "opt_autostart": ("Автозапуск с Windows (сразу в трее)", "Start with Windows (in tray)"),
    "opt_gamewin": ("Окна игры (BlueStacks) во время работы бота", "Game windows (BlueStacks) while bot runs"),
    "gw_normal": ("Как есть", "As is"), "gw_minimize": ("Свернуть", "Minimize"), "gw_hide": ("Скрыть", "Hide"),
    "tray_open": ("Открыть", "Open"), "tray_run": ("Запустить отмеченные", "Run ticked"),
    "tray_stop": ("Стоп", "Stop"), "tray_exit": ("Выход", "Exit"),
    "tray_hidden": ("Бот свёрнут в трей — двойной щелчок по значку откроет окно.",
                    "Bot is in the tray — double-click the icon to open."),
    "done_btn": ("Готово", "Done"),
    "tg_hint": ("Напишите боту любое сообщение, затем «Найти chat_id».",
                "Message your bot once, then press “Find chat_id”."),
    "tg_saved": ("Сохранено.", "Saved."),
    "tg_checking": ("Проверяю…", "Testing…"),
    "tg_test_msg": ("✅ Проверка связи: WoR бот работает.", "✅ Connection test: WoR bot is working."),
    "tg_need_token": ("Сначала вставьте токен.", "Paste the token first."),
    "tg_found": ("Найден chat_id: {id}", "Found chat_id: {id}"),
    "tg_nomsg": ("Сообщений нет — напишите боту и повторите.", "No messages — write to the bot and retry."),
}


def tr(key, **kw):
    v = STR.get(key, (key, key))[0 if LANG == "ru" else 1]
    return v.format(**kw) if kw else v


def status_color(key):
    return {"idle": MUTED, "queued": AMBER, "running": GREEN, "done": GREEN,
            "error": RED, "stopped": MUTED}.get(key, MUTED)
FONT = "Segoe UI"
SYMB = "Segoe MDL2 Assets"   # системный шрифт значков Windows 10/11 — чёткий при любом масштабе
MONO = "Consolas"

S = 1.0  # масштаб (выставляется по DPI)


def px(v):
    return int(round(v * S))


def fs(size):
    """Размер шрифта с учётом масштаба из настроек."""
    return max(6, int(round(size * load_settings()["scale"] / 100.0)))


def blend(c1, c2, t):
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(a[k] + (b[k] - a[k]) * t) for k in range(3))


def rrect(cv, x1, y1, x2, y2, r, **kw):
    r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    p = [x1 + r, y1, x1 + r, y1, x2 - r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y1 + r,
         x2, y2 - r, x2, y2 - r, x2, y2, x2 - r, y2, x2 - r, y2, x1 + r, y2, x1 + r, y2,
         x1, y2, x1, y2 - r, x1, y2 - r, x1, y1 + r, x1, y1 + r, x1, y1]
    return cv.create_polygon(p, smooth=True, **kw)


def neu_raised(cv, x1, y1, x2, y2, r, depth=10, face=BG, tags=(), gloss=False):
    """Выпуклая форма: тёмная тень справа-снизу, светлая слева-сверху."""
    off = depth * 0.55
    for i in range(depth, 0, -1):
        k = (1 - i / depth) ** 1.4
        rrect(cv, x1 + off - i * 0.6, y1 + off - i * 0.6, x2 + off + i * 0.6, y2 + off + i * 0.6, r + i * 0.6,
              fill=blend(BG, DARK, 0.15 + 0.7 * k), outline="", tags=tags)
        rrect(cv, x1 - off - i * 0.6, y1 - off - i * 0.6, x2 - off + i * 0.6, y2 - off + i * 0.6, r + i * 0.6,
              fill=blend(BG, LIGHT, 0.15 + 0.85 * k), outline="", tags=tags)
    aa_rrect(cv, x1, y1, x2, y2, r, face, tags=tags)
    if not gloss:
        return
    # лёгкий блик сверху
    rrect(cv, x1 + 1, y1 + 1, x2 - 1, y1 + (y2 - y1) * 0.5, r, fill=blend(face, LIGHT, 0.25), outline="",
          tags=tags)
    rrect(cv, x1 + 1, y1 + (y2 - y1) * 0.35, x2 - 1, y2 - 1, r, fill=face, outline="", tags=tags)


def neu_inset(cv, x1, y1, x2, y2, r, depth=7, face=None, tags=()):
    """Вдавленная форма: тень внутри слева-сверху, свет внутри справа-снизу."""
    face = face or blend(BG, DARK, 0.06)
    aa_rrect(cv, x1, y1, x2, y2, r, blend(BG, LIGHT, 0.85), tags=tags)
    rim = blend(BG, DARK, 0.75)
    aa_rrect(cv, x1, y1, x2 - 2, y2 - 2, r, rim, tags=tags)
    for i in range(1, depth + 1):
        k = (i / depth) ** 0.8
        rrect(cv, x1 + i * 0.8, y1 + i * 0.8, x2 - 2, y2 - 2, max(1, r - i * 0.3),
              fill=blend(rim, face, k), outline="", tags=tags)
    aa_rrect(cv, x1 + depth * 0.8, y1 + depth * 0.8, x2 - 3, y2 - 3, max(1, r - depth * 0.4), face, tags=tags)


# ======================= сглаживание (Tk рисует фигуры без антиалиасинга) =======================
import base64 as _b64
import struct as _struct
import zlib as _zlib

_IMG_CACHE = {}
_SS = 4   # 4x4 субпикселя на пиксель


def _png(w, h, rgba_rows):
    raw = b"".join(b"\x00" + bytes(r) for r in rgba_rows)

    def chunk(t, d):
        return _struct.pack(">I", len(d)) + t + d + _struct.pack(">I", _zlib.crc32(t + d) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", _struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", _zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def _rgb(col):
    return int(col[1:3], 16), int(col[3:5], 16), int(col[5:7], 16)


def aa_image(key, w, h, inside, color):
    """Картинка w×h цвета color, прозрачность = доля субпикселей внутри фигуры inside(x, y)."""
    k = (key, w, h, color)
    img = _IMG_CACHE.get(k)
    if img is not None:
        return img
    r, g, b = _rgb(color)
    offs = [(i + 0.5) / _SS for i in range(_SS)]
    n = _SS * _SS
    rows = []
    for y in range(h):
        row = bytearray()
        for x in range(w):
            cov = 0
            for oy in offs:
                for ox in offs:
                    if inside(x + ox, y + oy):
                        cov += 1
            row += bytes((r, g, b, (cov * 255) // n))
        rows.append(row)
    img = tk.PhotoImage(data=_b64.b64encode(_png(w, h, rows)), format="png")
    _IMG_CACHE[k] = img
    return img


def aa_paint(key, w, h, sample):
    """Картинка w×h: цвет каждой точки = среднее sample(x, y) -> (r, g, b, a) по субпикселям."""
    img = _IMG_CACHE.get(key)
    if img is not None:
        return img
    offs = [(i + 0.5) / 3 for i in range(3)]
    rows = []
    for y in range(h):
        row = bytearray()
        for x in range(w):
            ar = ag = ab = aa = 0.0
            for oy in offs:
                for ox in offs:
                    r, g, b, a = sample(x + ox, y + oy)
                    ar += r * a; ag += g * a; ab += b * a; aa += a
            if aa > 0:
                row += bytes((int(ar / aa), int(ag / aa), int(ab / aa), int(aa / 9 * 255)))
            else:
                row += b"\x00\x00\x00\x00"
        rows.append(row)
    img = tk.PhotoImage(data=_b64.b64encode(_png(w, h, rows)), format="png")
    _IMG_CACHE[key] = img
    return img


def _over(dst, src):
    a = src[3]
    if a <= 0:
        return dst
    oa = a + dst[3] * (1 - a)
    return tuple((src[i] * a + dst[i] * dst[3] * (1 - a)) / oa for i in range(3)) + (oa,)


def switch_image(w, h, on, enabled):
    """Переключатель целиком: вдавленная дорожка-пилюля + круглая ручка с мягкой тенью."""
    M = 3                                   # запас по краям под тень, чтобы ничего не обрезалось
    tw_, th_ = w - 2 * M, h - 2 * M         # сама дорожка
    pad = max(3, th_ * 0.17)
    rr = th_ / 2
    track_on = _rgb(blend(BG, ACCENT, 0.55))
    track_off = _rgb(blend(BG, DARK, 0.22))
    base = track_on if (on and enabled) else track_off
    if not enabled:
        base = _rgb(blend(BG, DARK, 0.12))
    knob = _rgb(ACCENT if (on and enabled) else (KNOB if enabled else blend(BG, DARK, 0.25)))
    hi = _rgb(LIGHT)
    kr = rr - pad
    kcx = M + ((tw_ - rr) if on else rr)
    kcy = M + rr

    def sample(x, y):
        col = (0, 0, 0, 0.0)
        # дорожка (координаты внутри неё)
        lx, ly = x - M, y - M
        dx = max(rr - lx, 0, lx - (tw_ - rr))
        d = (dx * dx + (ly - rr) ** 2) ** 0.5
        if d <= rr:
            edge = min(1.0, (rr - d) * 1.2)             # мягкий край
            t = (ly / th_)
            shade = 0.82 + 0.18 * t                       # вдавленность: верх темнее
            c = tuple(min(255, v * shade) for v in base)
            col = _over(col, c + (edge,))
            if ly > th_ * 0.62:                           # светлый отблеск снизу
                col = _over(col, hi + (0.18 * (ly / th_ - 0.62) / 0.38 * edge,))
        # тень ручки (мягкая, вниз-вправо)
        sd = ((x - kcx - 0.8) ** 2 + (y - kcy - 1.2) ** 2) ** 0.5
        if sd < kr + 2.2:
            col = _over(col, (0, 0, 0, 0.20 * max(0.0, min(1.0, (kr + 2.2 - sd) / 2.6))))
        # ручка
        kd = ((x - kcx) ** 2 + (y - kcy) ** 2) ** 0.5
        if kd <= kr:
            g = 1.0 - 0.10 * ((y - (kcy - kr)) / (2 * kr))  # лёгкий вертикальный градиент
            c = tuple(min(255, v * g + 255 * 0.06) for v in knob)
            col = _over(col, c + (min(1.0, (kr - kd) * 1.4),))
            hd = ((x - kcx + kr * 0.3) ** 2 + (y - kcy + kr * 0.35) ** 2) ** 0.5
            if hd < kr * 0.45:
                col = _over(col, hi + (0.35 * (1 - hd / (kr * 0.45)),))
        return col
    return aa_paint(("switch", w, h, on, enabled, BG, ACCENT), w, h, sample)


def aa_rrect(cv, x1, y1, x2, y2, r, fill, tags=()):
    """Скруглённый прямоугольник с гладкими углами: 2 прямоугольника + 4 сглаженных угла."""
    x1, y1, x2, y2 = int(round(x1)), int(round(y1)), int(round(x2)), int(round(y2))
    r = int(round(max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))))
    if r < 2:
        return cv.create_rectangle(x1, y1, x2, y2, fill=fill, width=0, tags=tags)
    cv.create_rectangle(x1 + r, y1, x2 - r, y2, fill=fill, width=0, tags=tags)
    cv.create_rectangle(x1, y1 + r, x2, y2 - r, fill=fill, width=0, tags=tags)
    for q, (cx, cy, px_, py_) in enumerate(((r, r, x1, y1), (0, r, x2 - r, y1),
                                             (r, 0, x1, y2 - r), (0, 0, x2 - r, y2 - r))):
        img = aa_image(("corner", q, r), r, r,
                       lambda x, y, cx=cx, cy=cy: (x - cx) ** 2 + (y - cy) ** 2 <= r * r, fill)
        cv.create_image(px_, py_, image=img, anchor="nw", tags=tags)
        cv._aa_keep = getattr(cv, "_aa_keep", []) + [img]


def aa_disc(cv, x1, y1, x2, y2, fill, tags=()):
    """Гладкий круг/эллипс в рамке (x1,y1)-(x2,y2)."""
    x1, y1 = int(x1), int(y1)
    w, h = max(1, int(round(x2)) - x1), max(1, int(round(y2)) - y1)
    rx, ry = w / 2, h / 2
    img = aa_image(("disc",), w, h, lambda x, y: ((x - rx) / rx) ** 2 + ((y - ry) / ry) ** 2 <= 1, fill)
    cv.create_image(x1, y1, image=img, anchor="nw", tags=tags)
    cv._aa_keep = getattr(cv, "_aa_keep", []) + [img]


def aa_triangle(cv, pts, fill, tags=()):
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    x1, y1 = int(min(xs)), int(min(ys))
    w, h = int(max(xs)) - x1 + 1, int(max(ys)) - y1 + 1
    loc = [(px_ - x1, py_ - y1) for px_, py_ in pts]

    def inside(x, y):
        s = None
        for i in range(3):
            ax, ay = loc[i]; bx, by = loc[(i + 1) % 3]
            v = (bx - ax) * (y - ay) - (by - ay) * (x - ax)
            if s is None:
                s = v >= 0
            elif (v >= 0) != s:
                return False
        return True
    img = aa_image(("tri", tuple(loc)), w, h, inside, fill)
    cv.create_image(x1, y1, image=img, anchor="nw", tags=tags)
    cv._aa_keep = getattr(cv, "_aa_keep", []) + [img]


# ======================= матовое стекло (имитация) =======================
GLASS_VER = 4
GLASS_BLOBS = {   # (x, y, радиус — доли окна; цвет; сила)
    "light": [(0.12, 0.18, 0.42, "#B9A7FF", 0.85), (0.88, 0.10, 0.38, "#8FD3FF", 0.80),
              (0.55, 0.92, 0.45, "#FFD59A", 0.75), (0.95, 0.80, 0.35, "#FFB3C7", 0.55),
              (0.40, 0.45, 0.30, "#A6B8FF", 0.45)],
    "dark": [(0.12, 0.18, 0.45, "#4B3CB8", 0.85), (0.88, 0.12, 0.40, "#1E6AA6", 0.75),
             (0.55, 0.95, 0.48, "#8A5418", 0.70), (0.95, 0.80, 0.36, "#7A2A56", 0.60),
             (0.40, 0.45, 0.30, "#2E3D99", 0.45)],
}
GLASS_TINT = {"light": 0.80, "dark": 0.82}      # насколько панель «матовая» (доля цвета BG)


def glass_composite(W, H, panels, theme):
    """Картинка всего окна: размытые цветные пятна + матовые панели (скругл., кромка, тень). Кэш на диске."""
    import hashlib
    key = hashlib.md5(repr((GLASS_VER, W, H, panels, theme, BG)).encode()).hexdigest()[:12]
    cache_dir = os.path.join(HERE, "cache")
    path = os.path.join(cache_dir, f"glass_{theme}_{key}.png")
    if os.path.exists(path):
        return tk.PhotoImage(file=path)
    base = _rgb(BG)
    blobs = [(bx * W, by * H, br * max(W, H), _rgb(col), s) for bx, by, br, col, s in GLASS_BLOBS[theme]]
    import math
    # фон в половинном разрешении (он всё равно размыт)
    hw, hh = W // 2 + 1, H // 2 + 1
    half = []
    for y in range(hh):
        row = []
        fy = y * 2
        for x in range(hw):
            fx = x * 2
            r, g, b = base
            for cx, cy, rad, col, s in blobs:
                d2 = ((fx - cx) ** 2 + (fy - cy) ** 2) / (rad * rad)
                if d2 < 4.5:
                    t = s * math.exp(-d2 * 1.6)
                    r += (col[0] - r) * t; g += (col[1] - g) * t; b += (col[2] - b) * t
            row.append((r, g, b))
        half.append(row)
    tint = GLASS_TINT[theme]
    light = theme == "light"
    rows = []
    for y in range(H):
        hrow = half[y // 2]
        out = bytearray()
        for x in range(W):
            r, g, b = hrow[x // 2]
            a_in, edge, shadow = 0.0, 0.0, 0.0
            for (x1, y1, x2, y2, rr) in panels:
                if x1 - 24 <= x <= x2 + 24 and y1 - 24 <= y <= y2 + 28:
                    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
                    dx = max(abs(x + 0.5 - cx) - ((x2 - x1) / 2 - rr), 0)
                    dy = max(abs(y + 0.5 - cy) - ((y2 - y1) / 2 - rr), 0)
                    sd = (dx * dx + dy * dy) ** 0.5 - rr          # <0 внутри
                    a = max(0.0, min(1.0, 0.5 - sd))
                    if a > a_in:
                        a_in = a
                        edge = max(0.0, 1 - abs(sd + 1.0))       # тонкая кромка у края
                    # тень: смещена вниз
                    dys = max(abs(y + 0.5 - cy - 6) - ((y2 - y1) / 2 - rr), 0)
                    sds = (dx * dx + dys * dys) ** 0.5 - rr
                    if sds > -2:
                        shadow = max(shadow, max(0.0, 1 - (sds + 2) / 22))
            if shadow and a_in < 1:
                k = (0.10 if light else 0.25) * shadow * shadow * (1 - a_in)
                r, g, b = r * (1 - k), g * (1 - k), b * (1 - k)
            if a_in > 0:
                fr, fg, fb = (r + (base[0] - r) * tint, g + (base[1] - g) * tint, b + (base[2] - b) * tint)
                hsh = (x * 374761393 + y * 668265263) & 0xFFFFFFFF
                hsh = ((hsh ^ (hsh >> 13)) * 1274126177) & 0xFFFFFFFF
                n = ((hsh >> 16) & 15) / 15.0 - 0.5                  # «зерно» матового стекла
                amp = 3.0 if light else 1.6
                fr += n * amp; fg += n * amp; fb += n * amp
                if edge:
                    e = edge * (0.55 if light else 0.18)
                    fr += (255 - fr) * e; fg += (255 - fg) * e; fb += (255 - fb) * e
                r, g, b = r + (fr - r) * a_in, g + (fg - g) * a_in, b + (fb - b) * a_in
            out += bytes((max(0, min(255, int(r))), max(0, min(255, int(g))), max(0, min(255, int(b))), 255))
        rows.append(out)
    os.makedirs(cache_dir, exist_ok=True)
    open(path, "wb").write(_png(W, H, rows))
    return tk.PhotoImage(file=path)


def glass_crop(full, x, y, w, h):
    img = tk.PhotoImage(width=max(1, w), height=max(1, h))
    img.tk.call(img, "copy", full, "-from", x, y, x + w, y + h, "-to", 0, 0)
    return img


# ======================= виджеты =======================
class NeuCanvas(tk.Canvas):
    def __init__(self, parent, w, h, margin=14):
        self.m = px(margin)
        self.w, self.h = px(w), px(h)
        self._glass = None
        super().__init__(parent, width=self.w + 2 * self.m, height=self.h + 2 * self.m, bg=BG,
                         highlightthickness=0, bd=0)

    def set_glass(self, img):
        self._glass = img
        self.redraw_glass()
        if hasattr(self, "draw"):
            self.draw()

    def redraw_glass(self):
        if self._glass is not None:
            self.create_image(0, 0, image=self._glass, anchor="nw", tags="glassbg")
            self.tag_lower("glassbg")

    def delete(self, *args):
        super().delete(*args)
        if args and args[0] == "all":
            self.redraw_glass()

    @property
    def box(self):
        return self.m, self.m, self.m + self.w, self.m + self.h


class NeuButton(NeuCanvas):
    """Кнопка: выпуклая, при нажатии/выборе — вдавленная."""

    def __init__(self, parent, text, icon="", command=None, w=150, h=46, r=14, accent=TEXT,
                 font_size=10, selectable=False, margin=14):
        super().__init__(parent, w, h, margin=margin)
        self.text, self.icon, self.command = text, icon, command
        self.r, self.accent, self.fs = px(r), accent, font_size
        self.selected = False
        self.pressed = False
        self.hover = False
        self.enabled = True
        self.selectable = selectable
        self.bind("<Enter>", lambda e: self._set(hover=True))
        self.bind("<Leave>", lambda e: self._set(hover=False, pressed=False))
        self.bind("<ButtonPress-1>", lambda e: self._set(pressed=True))
        self.bind("<ButtonRelease-1>", self._release)
        self.draw()

    def _set(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)
        self.draw()

    def _release(self, e):
        was = self.pressed
        self._set(pressed=False)
        if was and self.enabled and self.command and 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height():
            self.command()

    def set_selected(self, v):
        self._set(selected=v)

    def set_enabled(self, v):
        self._set(enabled=v)

    def draw(self):
        self.delete("all")
        x1, y1, x2, y2 = self.box
        sunk = self.pressed or self.selected
        if sunk:
            neu_inset(self, x1, y1, x2, y2, self.r, depth=px(6))
        else:
            neu_raised(self, x1, y1, x2, y2, self.r, depth=px(9))
        if not self.enabled:
            col = blend(MUTED, BG, 0.4)
        elif self.selected:
            col = self.accent if self.accent != TEXT else ACCENT
        else:
            col = blend(TEXT, ACCENT, 0.35) if self.hover else TEXT
        cy = (y1 + y2) / 2 + (1 if sunk else 0)
        if self.icon and self.text:
            self.create_text(x1 + px(22), cy, text=self.icon, fill=col, font=(SYMB, fs(self.fs + 3)))
            self.create_text(x1 + px(42), cy, text=self.text, fill=col, font=(FONT, fs(self.fs), "bold"), anchor="w")
        else:
            self.create_text((x1 + x2) / 2, cy, text=self.icon or self.text, fill=col,
                             font=(SYMB if self.icon else FONT, self.fs + (3 if self.icon else 0),
                                   "bold" if not self.icon else "normal"))


class NeuSwitch(NeuCanvas):
    """Переключатель с подписью."""

    def __init__(self, parent, text, value=True, w=270, h=34, command=None, icon=""):
        super().__init__(parent, w, h, margin=6)
        self.text, self.value, self.command, self.icon = text, value, command, icon
        self.enabled = True
        self.bind("<Button-1>", self._toggle)
        self.draw()

    def set_enabled(self, v):
        self.enabled = v
        self.draw()

    def _toggle(self, e=None):
        if not self.enabled:
            return
        self.value = not self.value
        self.draw()
        if self.command:
            self.command()

    def draw(self):
        self.delete("all")
        x1, y1, x2, y2 = self.box
        cy = (y1 + y2) / 2
        tcol = TEXT if self.enabled else blend(MUTED, BG, 0.3)
        tx = x1 + px(4)
        if self.icon:
            self.create_text(tx + px(8), cy, text=self.icon, fill=ACCENT if (self.value and self.enabled) else tcol,
                             font=(SYMB, fs(11)))
            tx += px(26)
        self.create_text(tx, cy, text=self.text, anchor="w", fill=tcol, font=(FONT, fs(10)))
        tw, th = px(48) + 6, px(24) + 6           # +6: запас под тень (3 px с каждой стороны)
        tx1, ty1 = x2 - px(2) - tw, int((y1 + y2 - th) / 2)
        img = switch_image(tw, th, self.value, self.enabled)
        self.create_image(tx1, ty1, image=img, anchor="nw")
        self._img = img


class NeuSegment(NeuCanvas):
    """Сегментированный выбор (вдавленная дорожка, выбранный — выпуклый)."""

    def __init__(self, parent, options, value, w=290, h=44, command=None):
        super().__init__(parent, w, h, margin=10)
        self.options, self.value, self.command = options, value, command
        self.bind("<Button-1>", self._click)
        self.draw()

    def _click(self, e):
        x1, _, x2, _ = self.box
        i = int((e.x - x1) / ((x2 - x1) / len(self.options)))
        if 0 <= i < len(self.options) and self.options[i] != self.value:
            self.value = self.options[i]
            self.draw()
            if self.command:
                self.command()

    def draw(self):
        self.delete("all")
        x1, y1, x2, y2 = self.box
        neu_inset(self, x1, y1, x2, y2, px(14), depth=px(6))
        n = len(self.options)
        sw = (x2 - x1) / n
        for i, opt in enumerate(self.options):
            sx1, sx2 = x1 + i * sw + px(5), x1 + (i + 1) * sw - px(5)
            sel = opt == self.value
            if sel:
                neu_raised(self, sx1, y1 + px(5), sx2, y2 - px(5), px(10), depth=px(5))
            self.create_text((sx1 + sx2) / 2, (y1 + y2) / 2, text=opt,
                             fill=ACCENT if sel else MUTED, font=(FONT, 10, "bold" if sel else "normal"))


class RoundButton(NeuCanvas):
    """Большая круглая кнопка Старт/Стоп."""

    def __init__(self, parent, d=96, command=None):
        super().__init__(parent, d, d, margin=18)
        self.command = command
        self.running = False
        self.pressed = False
        self.bind("<ButtonPress-1>", lambda e: self._p(True))
        self.bind("<ButtonRelease-1>", self._release)
        self.draw()

    def _p(self, v):
        self.pressed = v
        self.draw()

    def _release(self, e):
        was = self.pressed
        self._p(False)
        if was and self.command:
            self.command()

    def set_running(self, v):
        self.running = v
        self.draw()

    def draw(self):
        self.delete("all")
        x1, y1, x2, y2 = self.box
        dpt = px(14)
        if self.pressed:
            neu_inset(self, x1, y1, x2, y2, (x2 - x1) / 2, depth=px(9))
        else:
            off = dpt * 0.5
            for i in range(dpt, 0, -1):
                k = (1 - i / dpt) ** 1.4
                self.create_oval(x1 + off - i * .7, y1 + off - i * .7, x2 + off + i * .7, y2 + off + i * .7,
                                 fill=blend(BG, DARK, 0.15 + 0.7 * k), outline="")
                self.create_oval(x1 - off - i * .7, y1 - off - i * .7, x2 - off + i * .7, y2 - off + i * .7,
                                 fill=blend(BG, LIGHT, 0.15 + 0.85 * k), outline="")
            aa_disc(self, x1, y1, x2, y2, BG)
            g = (x2 - x1) * 0.12
            aa_disc(self, x1 + g, y1 + g, x2 - g, y2 - g, blend(BG, LIGHT, 0.3))
            aa_disc(self, x1 + g * 1.6, y1 + g * 1.6, x2 - g * 1.2, y2 - g * 1.2, BG)
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        s = (x2 - x1) * 0.18
        if self.running:
            aa_rrect(self, cx - s, cy - s, cx + s, cy + s, px(5), RED)
        else:
            aa_triangle(self, [(cx - s * 0.7, cy - s * 1.1), (cx - s * 0.7, cy + s * 1.1), (cx + s * 1.15, cy)],
                        ACCENT)


class StatusCard(NeuCanvas):
    """Карточка экземпляра: индикатор, состояние, арена/рейд за сегодня."""

    def __init__(self, parent, name, w=300, h=104):
        super().__init__(parent, w, h, margin=16)
        self.name = name
        self.state, self.color = "Остановлен", MUTED
        self.arena, self.raid = "—", "—"
        self.draw()

    def update_info(self, state, color, arena, raid):
        if (state, color, arena, raid) != (self.state, self.color, self.arena, self.raid):
            self.state, self.color, self.arena, self.raid = state, color, arena, raid
            self.draw()

    def draw(self):
        self.delete("all")
        x1, y1, x2, y2 = self.box
        neu_raised(self, x1, y1, x2, y2, px(20), depth=px(12), gloss=False)
        # индикатор со свечением
        cx, cy, r = x1 + px(30), y1 + px(32), px(7)
        for i in range(px(9), 0, -1):
            self.create_oval(cx - r - i, cy - r - i, cx + r + i, cy + r + i,
                             fill=blend(BG, self.color, 0.35 * (1 - i / px(9))), outline="")
        self.create_oval(cx - r, cy - r, cx + r, cy + r, fill=self.color, outline="")
        self.create_oval(cx - r * .5, cy - r * .6, cx + r * .1, cy - r * .05, fill=blend(self.color, LIGHT, .55),
                         outline="")
        self.create_text(x1 + px(50), cy - px(1), text=self.name, anchor="w", fill=TEXT,
                         font=(FONT, 13, "bold"))
        self.create_text(x2 - px(20), cy, text=self.state, anchor="e", fill=self.color, font=(FONT, 10, "bold"))
        # чипы
        for i, (label, val) in enumerate((("Арена", self.arena), ("Рейд", self.raid))):
            bx1 = x1 + px(20) + i * px(132)
            bx2, by1, by2 = bx1 + px(120), y1 + px(58), y1 + px(88)
            neu_inset(self, bx1, by1, bx2, by2, px(12), depth=px(4))
            self.create_text(bx1 + px(12), (by1 + by2) / 2, text=label, anchor="w", fill=MUTED, font=(FONT, 9))
            self.create_text(bx2 - px(12), (by1 + by2) / 2, text=val, anchor="e", fill=TEXT,
                             font=(FONT, 10, "bold"))


class InstanceRow(NeuCanvas):
    """Строка окна BlueStacks: галочка, имя, статус, прогресс за сегодня."""

    def __init__(self, parent, name, w=300, h=50, checked=True, command=None):
        super().__init__(parent, w, h, margin=8)
        self.name, self.checked, self.command = name, checked, command
        self.state, self.color, self.sub = tr("st_idle"), MUTED, ""
        self.bind("<Button-1>", self._toggle)
        self.draw()

    def _toggle(self, e=None):
        self.checked = not self.checked
        self.draw()
        if self.command:
            self.command()

    def update_info(self, state, color, sub):
        if (state, color, sub) != (self.state, self.color, self.sub):
            self.state, self.color, self.sub = state, color, sub
            self.draw()

    def draw(self):
        self.delete("all")
        x1, y1, x2, y2 = self.box
        neu_raised(self, x1, y1, x2, y2, px(14), depth=px(7))
        cy = (y1 + y2) / 2
        bs = px(22)
        bx1, by1 = x1 + px(12), cy - bs / 2
        if self.checked:
            aa_rrect(self, bx1, by1, bx1 + bs, by1 + bs, px(6), ACCENT)
            self.create_text(bx1 + bs / 2, cy, text="", fill="#FFFFFF", font=(SYMB, fs(11)))
        else:
            neu_inset(self, bx1, by1, bx1 + bs, by1 + bs, px(6), depth=px(3))
        self.create_text(x1 + px(46), cy - px(8), text=self.name, anchor="w",
                         fill=TEXT if self.checked else MUTED, font=(FONT, fs(11), "bold"))
        self.create_text(x1 + px(46), cy + px(10), text=self.sub, anchor="w", fill=MUTED, font=(FONT, fs(8)))
        r = px(5)
        dx = x2 - px(14)
        aa_disc(self, dx - r, cy - r, dx + r, cy + r, self.color)
        self.create_text(dx - px(12), cy, text=self.state, anchor="e", fill=self.color, font=(FONT, fs(9), "bold"))


def load_instances():
    """{Имя окна: Pie64_x} из bluestacks.conf — новые окна BlueStacks появляются сами."""
    try:
        if HERE not in sys.path:
            sys.path.insert(0, HERE)
        import wor_bot
        inst = wor_bot.read_instances()
        if inst:
            return {d["name"]: k for k, d in sorted(inst.items())}
    except Exception:
        pass
    return dict(INSTANCES)


# ======================= приложение =======================
MODES = [
    ("full", ""),
    ("ads", ""),
    ("arena", ""),
    ("raid", ""),
    ("guild", ""),
]
LOOP_MODES = {"full", "ads"}


class App:
    def __init__(self, root):
        global S
        self.root = root
        S = max(1.0, root.winfo_fpixels("1i") / 96.0) * load_settings()["scale"] / 100.0
        root.title("Watcher of Realms — бот")
        root.configure(bg=BG)
        root.resizable(False, False)
        self.q = queue.Queue()
        self.procs = {}          # имя экземпляра -> dict(proc, stop, args, loop)
        self.mode = "full"
        self.started_at = time.time()          # для ответа на «🟢 В сети»
        self.instances = load_instances()
        self.status = {n: "idle" for n in self.instances}
        self.queue_info = None   # последовательный прогон: dict(stop, proc)
        self.build()
        self.log_line(tr("ready"), "muted")
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.tray = None
        self._quitting = False
        self._hint_shown = False
        if "--shot" not in sys.argv and load_settings()["tray"]:
            try:
                import wor_tray
                self.tray = wor_tray.Tray("WoR Bot", lambda: root.after(0, self.show),
                                          lambda: root.after(0, self.tray_run),
                                          lambda: root.after(0, self.stop_all),
                                          lambda: root.after(0, self.quit),
                                          {k: tr("tray_" + k) for k in ("open", "run", "stop", "exit")})
                root.bind("<Unmap>", self._on_unmap)
            except Exception as e:
                self.log_line(f"Трей недоступен: {e}", "err")
                gui_log(f"трей недоступен: {e!r}")
        self.root.after(100, self.pump)
        self.root.after(500, self.refresh_status)
        if "--shot" not in sys.argv:          # проверочный снимок окна не должен слушать Telegram
            threading.Thread(target=self.tg_listener, daemon=True).start()
            self.root.after(self.LIVE_MS, self.tg_live_tick)
            self.schedule_auto_full()
        try:
            root.iconbitmap(default=os.path.join(HERE, "wor.ico"))
        except tk.TclError:
            pass
        root.after(50, lambda: titlebar_theme(root))

    # ---------- построение ----------
    def card(self, parent, w, h):
        cv = tk.Canvas(parent, width=px(w), height=px(h), bg=BG, highlightthickness=0)
        if self.glass:
            self._cards.append((cv, w, h))
        else:
            neu_raised(cv, px(16), px(16), px(w - 16), px(h - 16), px(24), depth=px(14), gloss=False)
        return cv

    def apply_glass(self):
        """Собрать картинку окна со стеклом и подложить нужный кусок под каждый холст."""
        self.root.update_idletasks()
        main = self.main
        W, H = int(main.cget("width")), int(main.cget("height"))
        panels = []
        for cv, w, h in self._cards:
            x, y = cv.winfo_x(), cv.winfo_y()
            panels.append((x + px(16), y + px(16), x + px(w - 16), y + px(h - 16), px(22)))
        theme = load_settings()["theme"]
        full = glass_composite(W, H, tuple(panels), theme)
        self._glass_full = full
        main.create_image(0, 0, image=full, anchor="nw", tags="glassbg")
        main.tag_lower("glassbg")
        keep = []

        def walk(w):
            for ch in w.winfo_children():
                if isinstance(ch, tk.Canvas):
                    x = ch.winfo_rootx() - main.winfo_rootx()
                    y = ch.winfo_rooty() - main.winfo_rooty()
                    img = glass_crop(full, x, y, ch.winfo_width(), ch.winfo_height())
                    keep.append(img)
                    if isinstance(ch, NeuCanvas):
                        ch.set_glass(img)
                    else:
                        ch.create_image(0, 0, image=img, anchor="nw", tags="glassbg")
                        ch.tag_lower("glassbg")
                walk(ch)
        walk(main)
        self._glass_keep = keep

    def build(self):
        self.glass = load_settings().get("glass", True)
        self._cards = []
        W, H = 1080, 720
        main = tk.Canvas(self.root, width=px(W), height=px(H), bg=BG, highlightthickness=0)
        main.pack()
        self.main = main

        # заголовок
        main.create_text(px(40), px(42), text="Watcher of Realms", anchor="w", fill=TEXT,
                         font=(FONT, fs(20), "bold"))
        main.create_text(px(42), px(74), text=tr("subtitle"),
                         anchor="w", fill=MUTED, font=(FONT, fs(10)))
        self.clock = main.create_text(px(W - 40), px(48), text="", anchor="e", fill=MUTED, font=(FONT, fs(11)))

        # ---- левая колонка: окна и настройки ----
        left = self.card(main, 380, 600)
        main.create_window(px(20), px(100), window=left, anchor="nw")
        left.create_text(px(44), px(50), text=tr("windows"), anchor="w", fill=MUTED,
                         font=(FONT, fs(9), "bold"))
        self.rows = {}
        names = list(self.instances)[:5]
        step = 58 if len(names) <= 4 else 50
        for i, name in enumerate(names):
            r = InstanceRow(left, name, w=300, h=46)
            left.create_window(px(30), px(58 + i * step), window=r, anchor="nw")
            self.rows[name] = r

        y0 = 58 + max(len(names), 1) * step + 14
        left.create_text(px(44), px(y0), text=tr("launch"), anchor="w", fill=MUTED, font=(FONT, fs(9), "bold"))
        self.sw_seq = NeuSwitch(left, tr("seq"), True, icon="")
        self.sw_close = NeuSwitch(left, tr("close"), True, icon="")
        for i, sw in enumerate((self.sw_seq, self.sw_close)):
            left.create_window(px(36), px(y0 + 10 + i * 34), window=sw, anchor="nw")

        y1 = y0 + 104
        left.create_text(px(44), px(y1), text=tr("tasks"), anchor="w", fill=MUTED,
                         font=(FONT, fs(9), "bold"))
        self.sw_arena = NeuSwitch(left, tr("sw_arena"), True, icon="")
        self.sw_raid = NeuSwitch(left, tr("sw_raid"), True, icon="")
        _ms = load_settings()
        self.sw_macro = NeuSwitch(left, tr("sw_macro", hk=_ms["macro_key"],
                                           when=tr("mw_" + _ms["macro_when"])), False, icon="")
        for i, sw in enumerate((self.sw_arena, self.sw_raid, self.sw_macro)):
            left.create_window(px(36), px(y1 + 10 + i * 34), window=sw, anchor="nw")
        # поле «боёв» (0 = без ограничения) — между подписью и переключателем арены
        self.fights_var = tk.StringVar(value=str(load_settings()["arena_fights"]))
        fe = tk.Entry(left, textvariable=self.fights_var, width=3, justify="center", relief="flat", bd=0,
                      bg=blend(BG, DARK, 0.10), fg=ACCENT, insertbackground=TEXT, font=(FONT, fs(10), "bold"),
                      highlightthickness=1, highlightbackground=blend(BG, DARK, 0.35), highlightcolor=ACCENT)
        left.create_window(px(222), px(y1 + 10 + 23), window=fe, anchor="center", width=px(34), height=px(22))
        self.fights_var.trace_add("write", lambda *_: self.save_fights())

        gear = NeuButton(left, tr("settings"), "\uE713", command=self.open_settings, w=170, h=34, r=12,
                         font_size=9, margin=6)
        left.create_window(px(30), px(526), window=gear, anchor="nw")

        # ---- центр: старт + подсказка ----
        mid = self.card(main, 300, 290)
        main.create_window(px(400), px(100), window=mid, anchor="nw")
        self.start = RoundButton(mid, d=104, command=self.toggle_run)
        mid.create_window(px(150), px(118), window=self.start)
        self.start_lbl = mid.create_text(px(150), px(198), text=tr("start"), fill=TEXT, font=(FONT, fs(12), "bold"))
        self.hint = mid.create_text(px(150), px(222), text="", fill=MUTED, font=(FONT, fs(9)), width=px(236),
                                    justify="center", anchor="n")

        # ---- центр низ: быстрые действия ----
        quick = self.card(main, 300, 310)
        main.create_window(px(400), px(390), window=quick, anchor="nw")
        quick.create_text(px(44), px(50), text=tr("quick"), anchor="w", fill=MUTED, font=(FONT, fs(9), "bold"))
        acts = [("", tr("q_open"), self.open_windows),
                ("", tr("q_tg"), lambda: threading.Thread(target=self.send_report, daemon=True).start()),
                ("", tr("q_snap"), self.snapshot), ("", tr("q_log"), self.open_log),
                ("", tr("q_shots"), lambda: os.startfile(os.path.join(HERE, "shots"))),
                ("", tr("q_clear"), self.clear_log)]
        for i, (ic, tx, cmd) in enumerate(acts):
            b = NeuButton(quick, tx, ic, command=cmd, w=220, h=30, r=11, font_size=9, margin=6)
            quick.create_window(px(34), px(60 + i * 40), window=b, anchor="nw")

        # ---- правая колонка: режим + журнал ----
        modes = self.card(main, 362, 290)
        main.create_window(px(708), px(100), window=modes, anchor="nw")
        modes.create_text(px(44), px(48), text=tr("mode"), anchor="w", fill=MUTED, font=(FONT, fs(9), "bold"))
        self.mode_btns = {}
        for i, (key, icon) in enumerate(MODES):
            b = NeuButton(modes, tr("m_" + key), icon, command=lambda k=key: self.set_mode(k), w=280, h=32, r=12,
                          selectable=True, font_size=9, margin=6)
            modes.create_window(px(34), px(60 + i * 42), window=b, anchor="nw")
            self.mode_btns[key] = b

        logc = self.card(main, 362, 310)
        main.create_window(px(708), px(390), window=logc, anchor="nw")
        logc.create_text(px(44), px(48), text=tr("journal"), anchor="w", fill=MUTED, font=(FONT, fs(9), "bold"))
        neu_inset(logc, px(30), px(62), px(332), px(282), px(16), depth=px(7))
        inner = blend(BG, DARK, 0.06)
        self.log = tk.Text(logc, bg=inner, fg=TEXT, font=(MONO, fs(9)), bd=0, highlightthickness=0, wrap="word",
                           padx=px(6), pady=px(4), cursor="arrow")
        logc.create_window(px(40), px(72), window=self.log, anchor="nw", width=px(284), height=px(202))
        for tag, col in (("muted", MUTED), ("ad", INFO), ("arena", ACCENT), ("raid", TEAL),
                         ("err", RED), ("ok", GREEN), ("macro", AMBER)):
            self.log.tag_configure(tag, foreground=col)
        self.log.configure(state="disabled")

        self.set_mode("full")
        self.tick_clock()
        if self.glass:
            # координаты встроенных панелей известны только после показа окна
            def go():
                try:
                    self.main.wait_visibility()
                    self.root.update()
                    self.apply_glass()
                except tk.TclError:
                    pass                       # окно закрыли раньше, чем оно показалось
            self.root.after(30, go)

    # ---------- режимы ----------
    def set_mode(self, key):
        self.mode = key
        for k, b in self.mode_btns.items():
            b.set_selected(k == key)
        self.mid_hint(tr("h_" + key))
        en = key == "full"
        for sw in (self.sw_arena, self.sw_raid, self.sw_macro):
            sw.set_enabled(en)

    def arena_fights(self):
        v = self.fights_var.get().strip()
        return int(v) if v.isdigit() else 1

    def save_fights(self):
        v = self.fights_var.get().strip()
        if v and not v.isdigit():
            self.fights_var.set("".join(ch for ch in v if ch.isdigit()))
            return
        s = load_settings()
        s["arena_fights"] = self.arena_fights()
        save_settings(s)

    def mid_hint(self, t):
        self.start.master.itemconfigure(self.hint, text=t)

    def args_for(self, inst):
        a = ["--instance", inst]
        m = self.mode
        a += ["--arena-fights", str(self.arena_fights()), "--game-window", load_settings()["game_window"]]
        if m == "full":
            if not self.sw_arena.value:
                a.append("--no-arena")
            if not self.sw_raid.value:
                a.append("--no-raid")
            if self.sw_macro.value:
                ms = load_settings()
                a += ["--macro", "--macro-key", ms["macro_key"], "--macro-when", ms["macro_when"]]
        elif m == "ads":
            a += ["--no-launch", "--no-macro", "--no-arena", "--no-raid"]
        elif m == "arena":
            a += ["--only", "arena"]
            run = getattr(self, "arena_run", None)       # из Telegram: боёв в этот заход
            if run == 0:
                a += ["--arena-fights", "0"]              # без ограничения (последний ключ главнее)
            elif run:
                a += ["--arena-run", str(run)]
        elif m == "raid":
            a += ["--only", "raid"]
        elif m == "raidcheck":
            a += ["--raid-only", "--raid-check"]
        elif m == "guild":
            a += ["--only", "guild"]
        return a

    def selected_instances(self):
        return [n for n, r in self.rows.items() if r.checked]

    def set_status(self, name, state):
        self.q.put(("status", name, state, None))

    # ---------- процессы ----------
    def toggle_run(self):
        if self.procs or self.queue_info:
            self.stop_all()
        else:
            self.start_selected()

    def start_selected(self):
        names = self.selected_instances()
        if not names:
            self.log_line(tr("none_ticked"), "err")
            return
        arena_seq = self.mode == "arena" and getattr(self, "arena_seq", False)
        self.run_mode = self.mode                 # что сейчас запущено (полный цикл важнее арены)
        if self.mode == "full":
            self.mark_full_started()
            self.promo_check()
        if (self.mode == "full" and self.sw_seq.value) or arena_seq:
            self.queue_info = {"stop": False, "proc": None}
            for n in names:
                self.status[n] = "queued"
            # аргументы считаем сейчас: arena_run сбрасывается сразу после запуска
            args = {n: self.args_for(self.instances[n]) for n in names}
            threading.Thread(target=self.seq_worker, args=(names, args, arena_seq), daemon=True).start()
            self.start.set_running(True)
            self.start.master.itemconfigure(self.start_lbl, text=tr("stop"))
            return
        for n, name in enumerate(names):
            args = self.args_for(self.instances[name])
            self.procs[name] = {"proc": None, "stop": False, "args": args, "loop": self.mode in LOOP_MODES}
            self.status[name] = "running"
            threading.Thread(target=self.worker, args=(name, n * 5), daemon=True).start()
        self.start.set_running(True)
        self.start.master.itemconfigure(self.start_lbl, text=tr("stop"))

    # ---------- автозапуск полного цикла вечером ----------
    AUTO_FULL_HOUR = 21     # в 21:00: если с 10:00 (начало игровых суток) полный цикл не запускали — запускаем
    DAY_START_HOUR = 10
    AUTO_STATE = os.path.join(HERE, "auto_state.json")

    def _auto_state(self):
        try:
            return json.load(open(self.AUTO_STATE, encoding="utf-8-sig"))
        except (OSError, ValueError):
            return {}

    def mark_full_started(self):
        """Запомнить, что полный цикл сегодня (по календарю) уже запускали — вручную, из Telegram или сам."""
        st = self._auto_state()
        st["full_started"] = time.strftime("%Y-%m-%d %H:%M:%S")
        try:
            json.dump(st, open(self.AUTO_STATE, "w", encoding="utf-8"))
        except OSError:
            pass

    def schedule_auto_full(self, delay_s=None):
        """Один таймер на ближайшие 21:00 (или через delay_s секунд — повтор, если окна были заняты)."""
        if delay_s is None:
            now = datetime.datetime.now()
            at = now.replace(hour=self.AUTO_FULL_HOUR, minute=0, second=0, microsecond=0)
            if at <= now:
                at += datetime.timedelta(days=1)
            delay_s = (at - now).total_seconds()
        self.root.after(int(delay_s * 1000), self.auto_full_fire)

    def auto_full_fire(self):
        try:
            now = datetime.datetime.now()
            day_start = now.replace(hour=self.DAY_START_HOUR, minute=0, second=0, microsecond=0)
            if now < day_start:
                day_start -= datetime.timedelta(days=1)
            last = self._auto_state().get("full_started", "")
            try:
                last_t = datetime.datetime.strptime(last, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                last_t = None
            if last_t and last_t >= day_start:
                gui_log(f"автозапуск {self.AUTO_FULL_HOUR}:00: полный цикл сегодня уже запускали ({last}) — не нужен")
                return self.schedule_auto_full()
            if self.running_full():               # полный цикл уже идёт — отметка стоит, но на всякий случай
                return self.schedule_auto_full()
            self.schedule_auto_full()             # следующий — завтра в 21:00
            names = list(self.rows)
            if not names:
                return
            msg = (f"Автозапуск {self.AUTO_FULL_HOUR}:00: с {self.DAY_START_HOUR}:00 полный цикл не запускали — "
                   f"запускаю все окна по очереди ({', '.join(names)})")
            self.log_line(msg, "ok")
            gui_log(msg)
            try:
                if HERE not in sys.path:
                    sys.path.insert(0, HERE)
                import wor_report
                self.tg_async(lambda: wor_report.send("🕘 " + msg))
            except Exception:
                pass
            # арена и т.п. работает — остановить, закрыть окна и запустить полный цикл
            self.full_preempt("Автозапуск", lambda: self.tg_start(names, "full"))   # tg_start отметит full_started
        except Exception as e:
            gui_log(f"автозапуск: ошибка {e!r}")

    def running_full(self):
        return bool(self.procs or self.queue_info) and getattr(self, "run_mode", None) == "full"

    def full_preempt(self, who, start):
        """Запуск полного цикла важнее арены и прочих режимов: если работает не полный цикл —
        остановить ботов, закрыть все окна BlueStacks и потом вызвать start().
        -> False, если уже идёт полный цикл (ничего не делаем), иначе True."""
        try:
            external = bool(self.external_bots())     # бот, запущенный из консоли (арена вручную и т.п.)
        except Exception:
            external = False
        if not (self.procs or self.queue_info or external):
            start()
            return True
        if self.running_full():
            return False
        msg = f"{who}: запуск всех окон важнее — останавливаю {getattr(self, 'run_mode', '') or 'бота'} и закрываю окна"
        self.log_line(msg, "macro")
        gui_log(msg)
        self.close_all_windows()
        t0 = time.time()

        def wait():
            if (self.procs or self.queue_info) and time.time() - t0 < 60:
                return self.root.after(1000, wait)
            self.root.after(8000, start)          # окна BlueStacks успевают закрыться
        self.root.after(1000, wait)
        return True

    def promo_check(self):
        """Перед полным циклом: новые промокоды с t.me/BIFFGAMESofficial -> лог + буфер обмена.
        Сами коды вводит бот на каждом окне (этап «Выкуп кодов»)."""
        def log(msg):
            self.log_line(msg, "ok" if "найден новый" in msg else "muted")
            try:                                   # и в общий лог — его видно в Telegram «📜 Лог»
                os.makedirs(os.path.join(HERE, "logs"), exist_ok=True)
                with open(os.path.join(HERE, "logs", time.strftime("wor_%Y%m%d.log")), "a", encoding="utf-8") as f:
                    f.write(time.strftime("%Y-%m-%d [%H:%M:%S] ") + msg + "\n")
            except OSError:
                pass
        try:
            if HERE not in sys.path:
                sys.path.insert(0, HERE)
            import wor_promo
            new = wor_promo.sync(log, force=True)
            if new:
                self.root.clipboard_clear()
                self.root.clipboard_append("\n".join(new))
                log("Промокоды: скопировано в буфер обмена — " + ", ".join(new))
        except Exception as e:
            log(f"Промокоды: ошибка проверки {e!r}")

    def worker(self, name, delay):
        time.sleep(delay)
        info = self.procs.get(name)
        while info and not info["stop"]:
            cmd = [sys.executable.replace("pythonw.exe", "python.exe"), "-I", "-X", "utf8", BOT] + info["args"]
            self.q.put(("line", name, f"▶ {name}: wor_bot.py {' '.join(info['args'])}", "muted"))
            try:
                p = subprocess.Popen(cmd, cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL, creationflags=NO_WINDOW,
                                     encoding="utf-8", errors="replace", bufsize=1)
            except OSError as e:
                self.q.put(("line", name, f"Не удалось запустить: {e}", "err"))
                break
            info["proc"] = p
            for line in p.stdout:
                self.q.put(("line", name, line.rstrip(), None))
            rc = p.wait()
            if info["stop"] or not info["loop"] or rc == 0:
                self.q.put(("line", name, f"■ {name}: бот остановлен (код {rc})", "muted"))
                break
            self.q.put(("line", name, f"[!] {name}: бот упал (код {rc}), перезапуск через {RESTART_DELAY} с", "err"))
            for _ in range(RESTART_DELAY * 2):
                if info["stop"]:
                    break
                time.sleep(0.5)
        self.q.put(("done", name, None, None))

    SEQ_TIMEOUT = 2 * 3600     # одно окно не дольше 2 часов
    SEQ_TRIES = 2              # попыток на окно, если бот упал

    def close_other_windows(self, keep):
        """Закрыть окна BlueStacks других персонажей (по заголовку окна), кроме keep.
        Вызывается в очереди, когда других ботов нет — компьютер тянет только одно окно."""
        others = [n for n in self.instances if n != keep]
        if not others:
            return
        flt = " -or ".join(f"$_.MainWindowTitle -eq '{n.replace(chr(39), '')}'" for n in others)
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-Command",
                                f"Get-Process HD-Player -ErrorAction SilentlyContinue | ? {{ {flt} }} | "
                                "% { $_.MainWindowTitle; Stop-Process -Id $_.Id -Force }"],
                               capture_output=True, encoding="utf-8", errors="replace", timeout=30,
                               creationflags=NO_WINDOW)
            for t in r.stdout.split():
                self.q.put(("line", "", f"Очередь: закрыл лишнее окно «{t}»", "muted"))
        except Exception:
            pass

    ARENA_LEAVE_MIN = 10      # арена по кругу: до бесплатного обновления дольше — уходим к другому окну

    def seq_worker(self, names, pre_args=None, arena=False):
        """Окна по очереди: полный цикл (или арена ×N) -> (закрыть окно) -> следующее.
        Одно окно за раз — несколько окон сразу компьютер не тянет."""
        qi = self.queue_info
        py = sys.executable.replace("pythonw.exe", "python.exe")
        done_ok = []
        # арена по кругу: нет противников и до обновления > ARENA_LEAVE_MIN мин — окно уходит в конец очереди
        # и потом добирает оставшиеся бои (left[name]: сколько ещё; 0 = без ограничения)
        queue = list(names)
        left = {}
        retry = {}                                # сбои арены по окнам (повтор не больше 2 раз)
        for n in names:
            a0 = list((pre_args or {}).get(n) or [])
            left[n] = int(a0[a0.index("--arena-run") + 1]) if "--arena-run" in a0 else 0
        while queue:
            name = queue.pop(0)
            if qi["stop"]:
                break
            self.close_other_windows(name)        # одно окно за раз: лишние открытые окна закрываем
            args = list((pre_args or {}).get(name) or self.args_for(self.instances[name])) + ["--exit-when-done"]
            if self.sw_close.value or arena:          # арена по очереди — окно закрываем всегда
                args.append("--close-window")
            if arena:
                if "--arena-run" in args and left[name]:
                    args[args.index("--arena-run") + 1] = str(left[name])
                if queue:                                 # одно окно осталось — пусть ждёт обновления на месте
                    args += ["--arena-leave-min", str(self.ARENA_LEAVE_MIN)]
            ok = False
            deferred = False
            failed = False
            fought = 0
            for attempt in range(1, self.SEQ_TRIES + 1):
                if qi["stop"]:
                    break
                self.set_status(name, "running")
                what = "арена" if arena else "полный цикл"
                self.q.put(("line", name, f"▶ {name}: {what} (попытка {attempt}/{self.SEQ_TRIES})", "ok"))
                try:
                    p = subprocess.Popen([py, "-I", "-X", "utf8", BOT] + args, cwd=HERE,
                                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                         stdin=subprocess.DEVNULL, creationflags=NO_WINDOW,
                                         encoding="utf-8", errors="replace", bufsize=1)
                except OSError as e:
                    self.q.put(("line", name, f"Не удалось запустить: {e}", "err"))
                    break
                qi["proc"] = p
                t0 = time.time()
                killer = threading.Timer(self.SEQ_TIMEOUT, lambda pp=p: pp.poll() is None and pp.terminate())
                killer.daemon = True
                killer.start()
                finished = False
                for line in p.stdout:
                    if "ЦИКЛ ЗАВЕРШЁН" in line or "Готово: задачи выполнены" in line:
                        finished = True
                    if "Арена: ОТЛОЖЕНО" in line:
                        deferred = True
                    if "Арена: СБОЙ" in line:
                        failed = True
                    if "Арена: проведено боёв в этот заход:" in line:
                        try:
                            fought = int(line.rsplit(":", 1)[1])
                        except ValueError:
                            pass
                    self.q.put(("line", name, line.rstrip(), None))
                rc = p.wait()
                killer.cancel()
                if qi["stop"]:
                    break
                if finished:
                    ok = True
                    self.q.put(("line", name, f"■ {name}: цикл пройден за {int((time.time() - t0) / 60)} мин", "ok"))
                    break
                self.q.put(("line", name, f"[!] {name}: бот завершился без конца цикла (код {rc})", "err"))
            if qi["stop"]:
                self.set_status(name, "stopped")
                break
            if arena and ok and failed and not deferred:
                # сбой арены (окно поверх, список не читается): не выкидываем окно, а пробуем ещё — до 2 раз
                retry[name] = retry.get(name, 0) + 1
                if retry[name] <= 2:
                    if left[name]:
                        left[name] = max(1, left[name] - fought)
                    queue.append(name)
                    self.set_status(name, "queued")
                    self.q.put(("line", name, f"↻ {name}: сбой арены — повторю после других окон "
                                              f"(повтор {retry[name]}/2)", "err"))
                    time.sleep(5)
                    continue
            if ok and deferred:
                if left[name]:
                    left[name] = max(1, left[name] - fought)
                queue.append(name)
                self.set_status(name, "queued")
                self.q.put(("line", name, f"↻ {name}: противников нет, обновление не скоро — следующее окно"
                                          f"{f', осталось боёв {left[name]}' if left[name] else ''}", "ok"))
                time.sleep(5)
                continue
            self.set_status(name, "done" if ok else "error")
            if ok:
                done_ok.append(name)
            time.sleep(5)
        fails = [n for n in names if n not in done_ok]
        if not qi["stop"]:
            self.q.put(("line", "", "Очередь пройдена: " + (", ".join(done_ok) or "—") +
                        (f". С ошибкой: {', '.join(fails)} — отметьте их и запустите снова." if fails else "."),
                        "ok" if not fails else "err"))
            if arena:
                pass        # отдельных сообщений по арене не шлём — счёт виден в общей таблице («⚔ Stix 3:1 …»)
            else:
                results = {n: ("ok" if n in done_ok else "error") for n in names}
                self.send_report({n: self.instances[n] for n in names}, results)
        self.q.put(("seqdone", "", None, None))

    def send_report(self, instances=None, results=None):
        """Отчёт по окнам в журнал и в Telegram (если настроен telegram.json)."""
        try:
            if HERE not in sys.path:
                sys.path.insert(0, HERE)
            import wor_report
            text, ok = wor_report.build_report(instances or self.instances, results)
            for line in text.splitlines():
                self.q.put(("line", "", line, "ok" if ok else "muted"))
            if not wor_report.config():
                sent, msg = wor_report.send(text)          # вернёт «Telegram не настроен»
            else:                                          # в Telegram — таблица с кнопками, в журнал окна — текст
                t_html, _ = wor_report.build_report_html(instances or self.instances, results)
                sent = bool(wor_report.send_msg(t_html, wor_report.REPORT_KB, html=True))
                msg = "отчёт отправлен в Telegram" if sent else "не удалось отправить отчёт в Telegram"
            self.q.put(("line", "", msg, "ok" if sent else "err"))
        except Exception as e:
            self.q.put(("line", "", f"Отчёт: ошибка {e!r}", "err"))

    def stop_all(self):
        self.root.after(1500, self.show_game_windows)
        if self.queue_info:
            self.queue_info["stop"] = True
            p = self.queue_info.get("proc")
            if p and p.poll() is None:
                try:
                    p.terminate()
                except OSError:
                    pass
        for name, info in list(self.procs.items()):
            info["stop"] = True
            p = info.get("proc")
            if p and p.poll() is None:
                try:
                    p.terminate()
                except OSError:
                    pass
        self.log_line(tr("stopping"), "muted")

    def pump(self):
        try:
            while True:
                kind, name, text, tag = self.q.get_nowait()
                if kind == "line":
                    self.log_line(text, tag)
                elif kind == "tg":
                    self.tg_command(text)
                elif kind == "tgcb":
                    try:
                        self.tg_callback(text, name)
                    except Exception as e:
                        self.log_line(f"Telegram: ошибка кнопки {e!r}", "err")
                elif kind == "status":
                    self.status[name] = text
                elif kind == "seqdone":
                    self.queue_info = None
                    if not self.procs:
                        self.start.set_running(False)
                        self.start.master.itemconfigure(self.start_lbl, text=tr("start"))
                elif kind == "done":
                    self.procs.pop(name, None)
                    self.status[name] = "stopped"
                    if not self.procs and not self.queue_info:
                        self.start.set_running(False)
                        self.start.master.itemconfigure(self.start_lbl, text=tr("start"))
        except queue.Empty:
            pass
        self.root.after(120, self.pump)

    # ---------- журнал ----------
    def log_line(self, text, tag=None):
        if tag is None:
            low = text.lower()
            tag = ("err" if re.search(r"ошибк|завис|не удалось|не дождался|упал", low) else
                   "arena" if "арена" in low else "raid" if "рейд" in low else
                   "ad" if re.search(r"реклам|отмена|окно ", low) else
                   "macro" if "f12" in low else None)
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n", tag or ())
        if int(self.log.index("end-1c").split(".")[0]) > 1500:
            self.log.delete("1.0", "300.0")
        self.log.see("end")
        self.log.configure(state="disabled")

    def clear_log(self):
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    def open_log(self):
        p = os.path.join(HERE, "logs", datetime.date.today().strftime("wor_%Y%m%d.log"))
        if os.path.exists(p):
            os.startfile(p)
        else:
            self.log_line("Сегодняшнего лога ещё нет.", "muted")

    def show_game_windows(self, names=None):
        """Вернуть на экран свёрнутые/скрытые окна BlueStacks."""
        u = ctypes.windll.user32
        for n in (names or list(self.instances)):
            h = u.FindWindowW(None, n)
            if h:
                u.ShowWindow(h, 9)

    def open_windows(self):
        self.show_game_windows(self.selected_instances())
        """Открыть окна выбранных экземпляров по ярлыкам на рабочем столе (Chapalax.lnk, Stix.lnk)."""
        desks = [os.path.join(os.environ.get("USERPROFILE", ""), "Desktop"),
                 os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "Desktop")]
        for name in self.selected_instances():
            if ctypes.windll.user32.FindWindowW(None, name):
                self.log_line(f"Окно {name} уже открыто — показываю", "ok")
                continue                       # повторный запуск свернул бы игру на домашний экран BlueStacks
            lnk = next((os.path.join(d, name + ".lnk") for d in desks
                        if os.path.exists(os.path.join(d, name + ".lnk"))), None)
            if lnk:
                os.startfile(lnk)
                self.log_line(f"Открываю окно {name} по ярлыку", "ok")
            else:
                subprocess.Popen([r"C:\Program Files\BlueStacks_nxt\HD-Player.exe", "--instance",
                                  self.instances[name]])
                self.log_line(f"Ярлык {name}.lnk не найден — открываю HD-Player напрямую", "muted")

    def snapshot(self):
        name = self.selected_instances()[0]

        def job():
            r = subprocess.run([sys.executable.replace("pythonw.exe", "python.exe"), "-I", "-X", "utf8", BOT,
                                "--snap", "--instance", self.instances[name]], cwd=HERE, capture_output=True,
                               encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
            m = re.search(r"Скриншот: (.+\.png)", r.stdout)
            if m and os.path.exists(m.group(1).strip()):
                self.q.put(("line", name, f"Скриншот {name}: {os.path.basename(m.group(1).strip())}", "ok"))
                os.startfile(m.group(1).strip())
            else:
                self.q.put(("line", name, f"Скриншот не получен: {r.stdout.strip()[-200:]}", "err"))

        self.log_line(f"Скриншот {name}…", "muted")
        threading.Thread(target=job, daemon=True).start()

    # ---------- статусы ----------
    def refresh_status(self):
        today = game_day()
        for name, row in self.rows.items():
            inst = self.instances[name]
            try:
                a = json.load(open(os.path.join(HERE, f"arena_state_{inst}.json"), encoding="utf-8-sig"))
                lim = load_settings()["arena_fights"]
                arena = f"{a.get('fights', 0) if a.get('date') == today else 0}/{lim if lim else '∞'}"
            except (OSError, ValueError):
                lim = load_settings()["arena_fights"]
                arena = f"0/{lim if lim else '∞'}"
            try:
                r = json.load(open(os.path.join(HERE, f"raid_state_{inst}.json"), encoding="utf-8-sig"))
                raid = "✓" if r.get("date") == today else "—"
            except (OSError, ValueError):
                raid = "—"
            try:
                t = json.load(open(os.path.join(HERE, f"tasks_state_{inst}.json"), encoding="utf-8-sig"))
                tasks = sum(1 for k, v in t.items() if k != "date" and v) if t.get("date") == today else 0
            except (OSError, ValueError):
                tasks = 0
            key = self.status.get(name, "idle")
            row.update_info(tr("st_" + key), status_color(key), tr("row_sub", t=tasks, r=raid, a=arena))
        self.root.after(2000, self.refresh_status)

    def tick_clock(self):
        self.main.itemconfigure(self.clock, text=time.strftime("%d.%m.%Y  %H:%M"))
        self.root.after(15000, self.tick_clock)

    # ---------- команды из Telegram ----------
    TG_HELP = ("Кнопка «📋 Панель» — статус, выбор режима персонажа и запуск, лог бота.\n"
               "Команды:\n"
               "/run Facebook — полный цикл одного окна\n"
               "/run Stix Chapalax — несколько окон по очереди\n"
               "/run all — все окна по очереди\n"
               "/stop — остановить\n"
               "/rdp — отключить удалённый стол (вернуть сеанс на монитор)\n"
               "/status — что сделано сегодня\n"
               "/windows — список окон")

    def tg_online_text(self, startup=False):
        """Сообщение «программа в сети»: при запуске (если стоит галочка) и по кнопке «🟢 В сети»."""
        up = int(time.time() - getattr(self, "started_at", time.time()))
        head = ("🟢 Программа запущена — можно запускать цикл" if startup else
                f"🟢 В сети · работает {up // 3600} ч {up % 3600 // 60} мин")
        busy = [n for n, st in self.status.items() if st in ("running", "queued")]
        if busy or self.procs or self.queue_info:
            what = {"full": "полный цикл", "arena": "арена"}.get(getattr(self, "run_mode", ""), "бот")
            state = f"Сейчас идёт {what}: " + (", ".join(busy) if busy else "—") + "\n«⏹ Стоп» — остановить"
        else:
            state = "Окна свободны — «▶ Все окна» или «📋 Панель», чтобы запустить цикл"
        last = self._auto_state().get("full_started", "")
        lines = [head, state]
        if last:
            lines.append(f"Последний полный цикл: {last[5:16].replace('-', '.')}")
        lines.append(f"Автозапуск: {self.AUTO_FULL_HOUR}:00, если с {self.DAY_START_HOUR}:00 цикла не было")
        return "\n".join(lines)

    def tg_reply(self, text):
        def job():
            import wor_report
            wor_report.send(text, wor_report.panel_keyboard())
        threading.Thread(target=job, daemon=True).start()

    # ---------- Telegram: панель (вариант B) ----------
    TG_MODES = [("full", "Полный цикл", "Полный"), ("arena", "Только арена", "Арена"),
                ("raid", "Только рейд", "Рейд"), ("guild", "Только гильдия", "Гильдия"),
                ("ads", "Только реклама", "Реклама")]
    TG_MODES_FILE = os.path.join(HERE, "tg_modes.json")

    @staticmethod
    def tg_async(fn, *a):
        threading.Thread(target=fn, args=a, daemon=True).start()

    def tg_modes(self):
        try:
            m = json.load(open(self.TG_MODES_FILE, encoding="utf-8-sig"))
        except (OSError, ValueError):
            m = {}
        keys = {k for k, _, _ in self.TG_MODES}
        return {n: (m.get(n) if m.get(n) in keys else "full") for n in self.instances}

    def _tg_store(self):
        try:
            return json.load(open(self.TG_MODES_FILE, encoding="utf-8-sig"))
        except (OSError, ValueError):
            return {}

    def tg_set_mode(self, name, key):
        m = self._tg_store()
        m[name] = key
        json.dump(m, open(self.TG_MODES_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    def tg_fights(self, name):
        """Боёв на арене для запуска из Telegram: 1 по умолчанию, 0 — без ограничения."""
        v = self._tg_store().get("_fights", {}).get(name, 1)
        return v if isinstance(v, int) and v >= 0 else 1

    def tg_set_fights(self, name, n):
        m = self._tg_store()
        m.setdefault("_fights", {})[name] = max(0, min(99, n))
        json.dump(m, open(self.TG_MODES_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    @staticmethod
    def tg_fights_label(n):
        return "∞" if n == 0 else str(n)

    @staticmethod
    def tg_mode_label(key, short=False):
        for k, full, sh in App.TG_MODES:
            if k == key:
                return sh if short else full
        return key

    def external_bots(self):
        """Боты wor_bot.py, запущенные не этим окном (из консоли/терминала) -> {pid: (инстанс, режим)}."""
        own = {i["proc"].pid for i in self.procs.values() if i.get("proc")}
        if self.queue_info and self.queue_info.get("proc"):
            own.add(self.queue_info["proc"].pid)
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-Command",
                                "Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | "
                                "? { $_.CommandLine -match 'wor_bot\\.py' } | "
                                "% { \"$($_.ProcessId)`t$($_.CommandLine)\" }"],
                               capture_output=True, encoding="utf-8", errors="replace", timeout=20,
                               creationflags=NO_WINDOW)
        except Exception:
            return {}
        out = {}
        for ln in r.stdout.splitlines():
            pid, _, cmd = ln.partition("\t")
            if not pid.strip().isdigit() or int(pid) in own:
                continue
            m = re.search(r"--instance\s+(\S+)", cmd)
            mode = ("Только арена" if "arena" in cmd and "--only" in cmd else
                    "Только рейд" if "--only raid" in cmd else "Только гильдия" if "--only guild" in cmd else
                    "Полный цикл")
            out[int(pid)] = (m.group(1) if m else "", mode)
        return out

    def tg_last_action(self, inst):
        """Последняя строка лога этого окна: «[10:11] Кошмар IV: «Автобитва»»."""
        p = os.path.join(HERE, "logs", datetime.date.today().strftime("wor_%Y%m%d.log"))
        try:
            with open(p, "rb") as f:
                f.seek(max(0, os.path.getsize(p) - 20000))
                lines = f.read().decode("utf-8", "replace").splitlines()
        except OSError:
            return ""
        tag = f"[{inst}]"
        for ln in reversed(lines):
            if tag in ln:
                m = re.search(r"\[(\d\d:\d\d):\d\d\] \[[^\]]+\]\s*(.*)", ln)
                return f"[{m.group(1)}] {m.group(2).strip()}" if m else ln
        return ""

    def tg_status_lines(self):
        import html
        import wor_report
        out = []
        ext = {inst: mode for inst, mode in self.external_bots().values()}
        dot = "🟡" if getattr(self, "tg_blink", True) else "⚪"     # «мигает» при автообновлении панели
        for name, inst in self.instances.items():
            st = self.status.get(name, "idle")
            n = f"<b>{html.escape(name)}</b>"
            if st != "running" and inst in ext:
                out.append(f"{dot} {n} · в игре: {ext[inst]} (запущено вне программы)")
                continue
            if st == "running":
                act = self.tg_last_action(inst)
                out.append(f"{dot} {n} · в игре: {self.tg_mode_label(self.mode)}" +
                           (f"\n      <i>{html.escape(act)}</i>" if act else ""))
                continue
            if st == "queued":
                out.append(f"🕓 {n} · в очереди")
                continue
            miss = wor_report.missing_for(inst)
            out.append(f"✅ {n} · всё сделано" if not miss else f"⚠️ {n} · нет: {html.escape(', '.join(miss))}")
        return out

    def tg_panel(self):
        """-> (текст, кнопки) главной панели."""
        # вид «Таблица» (выбран пользователем 13.11): сетка «задача × окно», под ней — кто сейчас работает
        import html
        import wor_report
        active = [l for l in self.tg_status_lines() if l.startswith(("🟡", "⚪", "🕓"))]
        text = (f"<b>WoR Bot</b> · {time.strftime('%d.%m %H:%M')}\n"
                f"<pre>{html.escape(wor_report.table_text(self.instances))}</pre>" +
                ("\n" + "\n".join(active) if active else ""))
        rows, row = [], []
        for i, name in enumerate(self.instances):
            row.append({"text": f"{name} ▾", "callback_data": f"p:{i}"})
            if len(row) == 3:
                rows.append(row); row = []
        if row:
            rows.append(row)
        rows.append([{"text": "▶ Все", "callback_data": "all"}, {"text": "⏹ Стоп", "callback_data": "stop"},
                     {"text": f"⚔ ×{self.tg_ax()['n']}", "callback_data": "ax"}])
        rows.append([{"text": "📜 Лог", "callback_data": "log:30"}, {"text": "↻", "callback_data": "ref"},
                     {"text": "⋯ Ещё", "callback_data": "more"}])
        return text, {"inline_keyboard": rows}

    @staticmethod
    def tg_more():
        """Редкие действия — за кнопкой «⋯ Ещё»."""
        return ("<b>Ещё</b>", {"inline_keyboard": [
            [{"text": "🎟 Промокоды", "callback_data": "promo"}],
            [{"text": "🧹 Очистить лог", "callback_data": "logclr"}],
            [{"text": "🖥 Отключить RDP", "callback_data": "rdp?"}],
            [{"text": "❌ Закрыть все окна", "callback_data": "closeall?"}],
            [{"text": "← Назад", "callback_data": "ref"}]]})

    @staticmethod
    def tg_rdp_confirm():
        return ("<b>Отключить удалённый стол?</b>\nСеанс вернётся на монитор компьютера, связь по RDP оборвётся. "
                "Компьютер останется разблокированным.",
                {"inline_keyboard": [[{"text": "🖥 Да, отключить", "callback_data": "rdp"},
                                      {"text": "← Отмена", "callback_data": "ref"}]]})

    def rdp_to_console(self):
        """Отключить RDP: ожидание — в фоне, результат — сообщением в Telegram."""
        def job():
            try:
                import wor_rdp
                ok, msg = wor_rdp.to_console()
            except Exception as e:
                ok, msg = False, f"Не удалось отключить RDP: {e!r}"
            gui_log(f"RDP: {msg}")
            self.q.put(("line", "", f"RDP: {msg}", "ok" if ok else "err"))
            import wor_report
            wor_report.send(("🖥 " if ok else "⚠ ") + msg, wor_report.panel_keyboard())
        self.tg_async(job)

    def close_all_windows(self):
        """Остановить ботов (свои и запущенные из консоли) и закрыть все окна BlueStacks."""
        for pid in self.external_bots():
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW)
        if self.procs or self.queue_info:
            self.stop_all()
        r = subprocess.run(["taskkill", "/IM", "HD-Player.exe", "/F"], capture_output=True,
                           encoding="cp866", errors="replace", creationflags=NO_WINDOW)
        self.log_line("Закрыты все окна BlueStacks" if r.returncode == 0
                      else "Открытых окон BlueStacks нет", "muted")
        return r.returncode == 0

    def tg_picker(self, i):
        """-> (текст, кнопки) выбора режима персонажа i."""
        import html
        name = list(self.instances)[i]
        cur = self.tg_modes()[name]
        line = next((l for l in self.tg_status_lines() if f"<b>{html.escape(name)}</b>" in l), "")
        text = f"{line}\n\n<b>{html.escape(name)}</b> — выберите режим и нажмите «Запустить»"
        rows, row = [], []
        for k, full, _ in self.TG_MODES:
            row.append({"text": ("✓ " if k == cur else "") + full, "callback_data": f"m:{i}:{k}"})
            if len(row) == 2:
                rows.append(row); row = []
        if row:
            rows.append(row)
        if cur == "arena":
            n = self.tg_fights(name)
            text += ("\n\nБоёв на арене: <b>" + self.tg_fights_label(n) + "</b>" +
                     (" — без ограничения, до «⏹ Стоп»" if n == 0 else "") +
                     "\n<i>➖ с единицы — ∞ (бесконечно)</i>")
            rows.append([{"text": "➖", "callback_data": f"f:{i}:-1"},
                         {"text": f"Боёв: {self.tg_fights_label(n)}", "callback_data": f"p:{i}"},
                         {"text": "➕", "callback_data": f"f:{i}:1"}])
        rows.append([{"text": f"▶ Запустить {name}", "callback_data": f"r:{i}"},
                     {"text": "← Назад", "callback_data": "ref"}])
        return text, {"inline_keyboard": rows}

    # ---------- «Арена ×N»: выбранные персонажи СТРОГО ПО ОЧЕРЕДИ (одно окно за раз), каждый N боёв ----------
    def tg_ax(self):
        """-> {"n": боёв на каждого, "sel": [имена]} (хранится в tg_modes.json)."""
        ax = self._tg_store().get("_ax", {})
        n = ax.get("n", 10)
        sel = [s for s in ax.get("sel", list(self.instances)) if s in self.instances]
        return {"n": n if isinstance(n, int) and 1 <= n <= 99 else 10, "sel": sel}

    def tg_set_ax(self, **kw):
        m = self._tg_store()
        ax = self.tg_ax()
        ax.update(kw)
        ax["n"] = max(1, min(99, int(ax["n"])))
        m["_ax"] = ax
        json.dump(m, open(self.TG_MODES_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    def tg_ax_view(self):
        import html
        ax = self.tg_ax()
        order = [n for n in self.instances if n in ax["sel"]]
        text = ("<b>⚔ Арена ×N — по очереди</b>\n"
                "Одно окно за раз: персонаж проводит N боёв, его окно закрывается, затем следующий.\n\n"
                f"Боёв на каждого: <b>{ax['n']}</b>\n"
                f"Очередь: {html.escape(' → '.join(order)) if order else '— никто не отмечен'}\n\n"
                "<i>Число можно прислать обычным сообщением, например: 15</i>")
        rows = [[{"text": ("✅ " if n in ax["sel"] else "⬜ ") + n, "callback_data": f"ax:t:{i}"}
                 for i, n in enumerate(self.instances)]]
        rows.append([{"text": "➖", "callback_data": "ax:f:-1"},
                     {"text": f"× {ax['n']}", "callback_data": "ax"},
                     {"text": "➕", "callback_data": "ax:f:1"}])
        rows.append([{"text": str(v), "callback_data": f"ax:s:{v}"} for v in (5, 10, 20)])
        rows.append([{"text": "▶ Запустить", "callback_data": "ax:go"},
                     {"text": "← Назад", "callback_data": "ref"}])
        return text, {"inline_keyboard": rows}

    tg_ax_mid = None          # id сообщения с экраном «Арена ×N» — туда подставляем число из текста
    tg_log_msgs = []          # id сообщений «Лог бота» в чате — удаляются кнопкой «Очистить лог»

    def tg_send_panel(self):
        import wor_report
        text, kb = self.tg_panel()

        def _send():
            mid = wor_report.send_msg(text, kb, html=True)
            if mid:
                self.tg_panel_mid = mid               # эту панель и обновляем живьём
        self.tg_async(_send)

    LIVE_MS = 25000           # автообновление панели, пока окно в игре (индикатор 🟡/⚪ «мигает»)

    def tg_live_tick(self):
        self.root.after(self.LIVE_MS, self.tg_live_tick)
        mid = getattr(self, "tg_panel_mid", None)
        if not mid:
            return
        running = any(s in ("running", "queued") for s in self.status.values()) or bool(self.procs or self.queue_info)
        if not running and not getattr(self, "tg_live_was", False):
            return
        self.tg_live_was = running                    # после остановки — ещё одно обновление, без индикатора
        self.tg_blink = not getattr(self, "tg_blink", True) if running else True
        try:
            import wor_report
            text, kb = self.tg_panel()
        except Exception as e:
            gui_log(f"панель live: {e!r}")
            return
        self.tg_async(lambda: wor_report.edit_msg(mid, text, kb, html=True))

    def tg_log_text(self, n):
        import html
        p = os.path.join(HERE, "logs", datetime.date.today().strftime("wor_%Y%m%d.log"))
        try:
            lines = open(p, encoding="utf-8", errors="replace").read().splitlines()
        except OSError:
            return "Сегодняшнего лога ещё нет."
        mark = self._tg_store().get("_logmark", {})
        if mark.get("file") == os.path.basename(p):
            lines = lines[mark.get("line", 0):]            # после «Очистить лог» — только новое
        if not lines:
            return "<b>Лог бота</b> · новых строк нет (лог очищен)"
        names = {inst: name for name, inst in self.instances.items()}
        out = []
        for ln in lines[-n:]:
            ln = re.sub(r"^\d{4}-\d\d-\d\d ", "", ln)                     # дата — лишняя
            ln = re.sub(r"\[(Pie64(?:_\d+)?)\]", lambda m: f"[{names.get(m.group(1), m.group(1))}]", ln)
            out.append(ln)
        body = "\n".join(out)
        if len(body) > 3700:                                              # лимит сообщения 4096
            body = "…" + body[-3700:]
        return f"<b>Лог бота</b> · последние {len(out)} строк\n<pre>{html.escape(body)}</pre>"

    def tg_log_view(self, n):
        """-> (текст, кнопки) окна лога: последние n строк + «🔄 Обновить» (на месте, без нового сообщения)."""
        text = self.tg_log_text(n).replace("<b>Лог бота</b>", f"<b>Лог бота</b> · {time.strftime('%H:%M:%S')}", 1)
        other = 100 if n < 100 else 30
        kb = {"inline_keyboard": [[{"text": "🔄 Обновить", "callback_data": f"logr:{n}"},
                                   {"text": f"{other} строк", "callback_data": f"logr:{other}"}],
                                  [{"text": "📄 Файл лога", "callback_data": "logf"},
                                   {"text": "🧹 Очистить лог", "callback_data": "logclr:m"}]]}
        return text, kb

    def tg_callback(self, data, cb):
        """Нажатие inline-кнопки панели (поток окна)."""
        import wor_report
        mid = cb.get("message_id")
        names = list(self.instances)
        busy = bool(self.procs or self.queue_info)
        if not busy and (data.startswith("r:") or data == "all") and self.external_bots():
            busy = True                               # бот запущен из консоли — тоже «уже работает»
        note = ""

        def edit(view):
            text, kb = view
            self.tg_async(lambda: wor_report.edit_msg(mid, text, kb, html=True))

        try:
            if data in ("ref", "all", "stop") or data.startswith("r:"):
                self.tg_panel_mid = mid                # с этим сообщением-панелью работают — его и обновляем
            if data == "ref":
                edit(self.tg_panel())
            elif data == "more":
                edit(self.tg_more())
            elif data == "got":
                text = wor_report.got_html(self.instances)
                self.tg_async(lambda: wor_report.send_msg(text, html=True))
            elif data == "promo":                     # промокоды: что найдено и где введено
                import wor_promo
                names = {inst: name for name, inst in self.instances.items()}
                text = wor_promo.status_html(names)
                self.tg_async(lambda: wor_report.send_msg(text, html=True))
            elif data.startswith("p:"):
                edit(self.tg_picker(int(data[2:])))
            elif data.startswith("m:"):
                _, i, key = data.split(":")
                self.tg_set_mode(names[int(i)], key)
                edit(self.tg_picker(int(i)))
            elif data.startswith("f:"):
                _, i, d = data.split(":")
                name = names[int(i)]
                n = self.tg_fights(name)
                n = (0 if n <= 1 else n - 1) if d == "-1" else (1 if n == 0 else n + 1)
                self.tg_set_fights(name, n)
                edit(self.tg_picker(int(i)))
            elif data.startswith("r:"):
                name = names[int(data[2:])]
                if busy:
                    note = "Бот уже работает — сначала ⏹ Стоп"
                else:
                    key = self.tg_modes()[name]
                    what = self.tg_mode_label(key)
                    fights = None
                    if key == "arena":
                        fights = self.tg_fights(name)
                        what += f" ×{self.tg_fights_label(fights)}"
                    self.log_line(f"Telegram: запуск {name} — {what}", "macro")
                    self.tg_start([name], key, fights)
                    note = f"▶ {name}: {what}"
                    edit(self.tg_panel())
            elif data == "all":
                if self.running_full():
                    note = "Полный цикл уже идёт"
                else:
                    self.log_line("Telegram: запуск всех окон по очереди", "macro")
                    preempt = busy
                    self.full_preempt("Telegram", lambda: (self.tg_start(names, "full"), edit(self.tg_panel())))
                    note = ("⏹ Арена остановлена, окна закрываются — затем все окна по очереди" if preempt
                            else "▶ Все окна по очереди, отчёт в конце")
                    edit(self.tg_panel())
            elif data == "ax" or data.startswith("ax:"):
                part = data.split(":")
                if len(part) == 3 and part[1] == "t":
                    name = names[int(part[2])]
                    sel = self.tg_ax()["sel"]
                    self.tg_set_ax(sel=[n for n in names if (n in sel) != (n == name)])
                elif len(part) == 3 and part[1] == "f":
                    self.tg_set_ax(n=self.tg_ax()["n"] + int(part[2]))
                elif len(part) == 3 and part[1] == "s":
                    self.tg_set_ax(n=int(part[2]))
                if data == "ax:go":
                    ax = self.tg_ax()
                    order = [n for n in names if n in ax["sel"]]
                    if busy:
                        note = "Бот уже работает — сначала ⏹ Стоп"
                    elif not order:
                        note = "Отметьте хотя бы одного персонажа"
                    else:
                        self.log_line(f"Telegram: арена ×{ax['n']} по очереди — {', '.join(order)}", "macro")
                        self.tg_start(order, "arena", ax["n"], seq=True)
                        note = f"⚔ По очереди: {' → '.join(order)}, по {ax['n']} боёв"
                        self.tg_ax_mid = None
                        edit(self.tg_panel())
                else:
                    self.tg_ax_mid = mid
                    edit(self.tg_ax_view())
            elif data == "stop":
                ext = self.external_bots()
                for pid in ext:                       # боты, запущенные из консоли, тоже останавливаем
                    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                                   creationflags=NO_WINDOW)
                    self.log_line(f"Telegram: остановлен бот вне программы (PID {pid})", "muted")
                if busy:
                    self.stop_all()
                if busy or ext:
                    note = "⏹ Останавливаю"
                else:
                    note = "Бот и так не запущен"
                self.root.after(2500, lambda: edit(self.tg_panel()))
            elif data == "rdp?":
                edit(self.tg_rdp_confirm())
            elif data == "rdp":
                note = "🖥 Отключаю…"
                self.rdp_to_console()
                edit(self.tg_more())
            elif data == "closeall?":
                edit(("<b>Закрыть все окна BlueStacks?</b>\nБоты будут остановлены, игра во всех окнах закроется.",
                      {"inline_keyboard": [[{"text": "❌ Да, закрыть", "callback_data": "closeall"},
                                            {"text": "← Отмена", "callback_data": "ref"}]]}))
            elif data == "closeall":
                note = "❌ Окна закрыты" if self.close_all_windows() else "Открытых окон нет"
                self.root.after(3000, lambda: edit(self.tg_panel()))
            elif data.startswith("log:") or data.startswith("logr:"):
                # «📜 Лог» — новое сообщение внизу чата (старые сообщения лога удаляются, чтобы не листать);
                # «🔄 Обновить» / «30 ↔ 100 строк» под ним — то же сообщение обновляется на месте
                refresh = data.startswith("logr:")
                n = int(data.split(":")[1])
                text, kb = self.tg_log_view(n)
                if refresh and mid:
                    self.tg_async(lambda: wor_report.edit_msg(mid, text, kb, html=True))
                    note = "🔄 Обновлено"
                else:
                    old = list(self.tg_log_msgs)

                    def job():
                        m = wor_report.send_msg(text, kb, html=True)
                        if m:
                            for x in old:
                                wor_report.delete_msg(x)
                            self.tg_log_msgs[:] = [m]
                    self.tg_async(job)
            elif data in ("logclr", "logclr:m"):
                # лог в Telegram начинается заново: старые сообщения лога удаляются, файл на ПК остаётся целым
                p = os.path.join(HERE, "logs", datetime.date.today().strftime("wor_%Y%m%d.log"))
                try:
                    cnt = len(open(p, encoding="utf-8", errors="replace").read().splitlines())
                except OSError:
                    cnt = 0
                m = self._tg_store()
                m["_logmark"] = {"file": os.path.basename(p), "line": cnt}
                json.dump(m, open(self.TG_MODES_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
                old = list(self.tg_log_msgs)
                if data == "logclr:m" and mid and mid not in old:   # нажато под сообщением лога — его тоже
                    old.append(mid)
                self.tg_log_msgs = []
                self.tg_async(lambda: [wor_report.delete_msg(x) for x in old])
                note = "🧹 Лог очищен — дальше только новые строки"
            elif data == "logf":
                p = os.path.join(HERE, "logs", datetime.date.today().strftime("wor_%Y%m%d.log"))
                self.tg_async(lambda: wor_report.send_file(p, "Лог бота за сегодня"))
        finally:
            self.tg_async(lambda: wor_report.answer_cb(cb["id"], note))

    def tg_start(self, names, mode, fights=None, seq=False):
        """Запуск из Telegram: отметить окна, выбрать режим, старт (полный цикл — по очереди).
        fights — для арены: столько боёв в этот заход, 0 — без ограничения.
        seq — арена по очереди: одно окно за раз, после N боёв окно закрывается, затем следующее."""
        for n, row in self.rows.items():
            row.checked = n in names
            row.draw()
        self.set_mode(mode)
        if mode == "full":
            self.sw_seq.value = True
            self.sw_seq.draw()
        self.arena_run = fights
        self.arena_seq = seq
        try:
            self.start_selected()
        finally:
            self.arena_run = None
            self.arena_seq = False

    def tg_listener(self):
        """Слушает сообщения боту; принимает только из chat_id в telegram.json."""
        if HERE not in sys.path:
            sys.path.insert(0, HERE)
        import wor_report
        self.tg_seen_chats = set()
        token, offset = None, None
        while True:
            cfg = wor_report.config()
            if not cfg or getattr(self, "tg_pause", False):
                time.sleep(3)
                continue
            if cfg["token"] != token:                 # новый токен — старые сообщения пропускаем
                token = cfg["token"]
                _, offset = wor_report.get_updates(None, timeout=0)
                self.q.put(("line", "", "Telegram: жду команды (/help)", "muted"))
                if load_settings()["tg_greet"]:       # галочка «Сообщать о запуске программы в Telegram»
                    wor_report.send(self.tg_online_text(startup=True), wor_report.panel_keyboard())
            allowed = str(cfg["chat_id"])
            msgs, offset = wor_report.get_updates(offset, timeout=20)
            for _uid, chat, text, cb in msgs:
                self.tg_seen_chats.add(chat)
                if chat != allowed:
                    self.q.put(("line", "", f"Telegram: команда из чужого чата {chat} — игнорирую", "err"))
                    if cb:
                        wor_report.answer_cb(cb["id"])
                    continue
                if cb:
                    self.q.put(("tgcb", cb, text, None))
                else:
                    self.q.put(("tg", "", text, None))
            if not msgs:
                time.sleep(1)

    def tg_command(self, text):
        """Выполняется в потоке окна (из pump)."""
        self.log_line(f"Telegram: {text}", "macro")
        # кнопки клавиатуры -> команды
        if text in ("📋 Панель", "/panel", "Панель"):
            return self.tg_send_panel()
        if text in ("🟢 В сети", "В сети", "/online"):
            # отвечает только запущенная программа: нет ответа — значит программа на ПК не запущена
            return self.tg_reply(self.tg_online_text())
        if text.strip().isdigit() and self.tg_ax_mid:
            # открыт экран «Арена ×N» — присланное число = боёв на каждого
            import wor_report
            self.tg_set_ax(n=int(text.strip()))
            mid, (t, kb) = self.tg_ax_mid, self.tg_ax_view()
            self.tg_async(lambda: wor_report.edit_msg(mid, t, kb, html=True))
            return self.tg_reply(f"⚔ Боёв на каждого: {self.tg_ax()['n']} — нажмите «▶ Запустить»")
        if text == "▶ Все окна":
            text = "/run all"
        elif text == "⏹ Стоп":
            text = "/stop"
        elif text == "📊 Статус":
            text = "/status"
        elif text.startswith("▶ "):
            text = "/run " + text[2:].strip()
        parts = text.split()
        cmd = parts[0].lower().split("@")[0] if parts else ""
        if cmd in ("/start", "/help"):
            self.tg_reply(self.TG_HELP)
            return self.tg_send_panel()
        if cmd == "/rdp":
            import wor_report
            text, kb = self.tg_rdp_confirm()
            return self.tg_async(lambda: wor_report.send_msg(text, kb, html=True))
        if cmd == "/windows":
            return self.tg_reply("Окна: " + ", ".join(self.instances))
        if cmd == "/status":
            running = ", ".join(n for n, st in self.status.items() if st in ("running", "queued"))
            if running:
                self.tg_reply(f"Сейчас в работе/очереди: {running}")
            return threading.Thread(target=self.send_report, daemon=True).start()
        if cmd == "/stop":
            if self.procs or self.queue_info:
                self.stop_all()
                return self.tg_reply("⏹ Останавливаю бота")
            return self.tg_reply("Бот и так не запущен")
        if cmd == "/run":
            if self.running_full():
                return self.tg_reply("Полный цикл уже идёт — сначала /stop")
            args = [p.lower() for p in parts[1:]]
            lower = {n.lower(): n for n in self.instances}
            if not args:
                return self.tg_reply("Укажите окна: /run Facebook или /run all\n" + "Окна: " + ", ".join(self.instances))
            if "all" in args or "все" in args:
                names = list(self.instances)
            else:
                bad = [a for a in args if a not in lower]
                if bad:
                    return self.tg_reply(f"Не знаю окна: {', '.join(bad)}\nОкна: " + ", ".join(self.instances))
                names = [lower[a] for a in args]
            busy = bool(self.procs or self.queue_info)
            # полный цикл важнее арены: она останавливается, окна закрываются, потом запуск
            self.full_preempt("Telegram /run", lambda: self.tg_start(names, "full"))
            return self.tg_reply(("⏹ Останавливаю арену и закрываю окна, затем " if busy else "▶ ") +
                                 "запускаю по очереди: " + ", ".join(names) + ". Отчёт пришлю в конце.")
        self.tg_reply("Не понял команду.\n" + self.TG_HELP)

    # ---------- настройки ----------
    def open_settings(self):
        s = getattr(self, "_settings", None)
        try:
            if s and s.top.winfo_exists():
                s.top.deiconify(); s.top.lift(); s.top.focus_force(); return
        except tk.TclError:
            pass
        self._settings = SettingsWindow(self)

    def relaunch(self):
        """Перезапуск окна (применить тему/язык/масштаб)."""
        if self.procs or self.queue_info:
            self.log_line(tr("busy_restart"), "err")
            return False
        py = sys.executable
        if py.lower().endswith("python.exe"):
            pyw = py[:-10] + "pythonw.exe"
            py = pyw if os.path.exists(pyw) else py
        subprocess.Popen([py, "-I", "-X", "utf8", os.path.abspath(__file__)], cwd=HERE)
        self.root.after(200, self.root.destroy)
        return True

    # ---------- трей ----------
    def _on_unmap(self, e):
        if e.widget is self.root and self.root.state() == "iconic" and self.tray and not self._quitting:
            self.root.after(10, self.hide)

    def hide(self):
        self.root.withdraw()
        if self.tray and not self._hint_shown:
            self._hint_shown = True
            self.tray.notify(tr("tray_hidden"))

    def show(self):
        self.root.deiconify()
        self.root.state("normal")
        self.root.lift()
        self.root.focus_force()
        titlebar_theme(self.root)

    def tray_run(self):
        if not (self.procs or self.queue_info):
            self.start_selected()
        elif self.mode == "full" and not self.running_full():
            self.full_preempt("Трей", self.start_selected)     # полный цикл важнее арены

    def quit(self):
        if (self.procs or self.queue_info):
            self.show()
            if not messagebox.askyesno("Watcher of Realms — бот", "Бот работает. Остановить его и выйти?"):
                return
        self._quitting = True
        self.stop_all()
        if self.tray:
            self.tray.stop()
        self.root.after(300, self.root.destroy)

    def on_close(self):
        if self.tray and not self._quitting:      # крестик — в трей, выход — из меню трея
            self.hide()
            return
        self.quit()


class SettingsWindow:
    """Окно настроек: тема, язык, масштаб, Telegram-бот (токен, chat_id, проверка)."""

    def __init__(self, app):
        self.app = app
        st = load_settings()
        self.top = top = tk.Toplevel(app.root)
        top.title(tr("set_title"))
        top.configure(bg=BG)
        top.resizable(False, False)
        top.transient(app.root)
        try:
            top.iconbitmap(os.path.join(HERE, "wor.ico"))
        except tk.TclError:
            pass
        W, H = 560, 1100
        view_h = min(px(H), top.winfo_screenheight() - px(110))     # влезает в экран, остальное — прокруткой
        cv = tk.Canvas(top, width=px(W), height=view_h, bg=BG, highlightthickness=0,
                       scrollregion=(0, 0, px(W), px(H)), yscrollincrement=px(20))
        cv.pack()
        self.cv = cv
        if view_h < px(H):
            def wheel(e):
                cv.yview_scroll(-1 if e.delta > 0 else 1, "units")
            top.bind_all("<MouseWheel>", wheel)
            top.bind("<Destroy>", lambda e: e.widget is top and top.unbind_all("<MouseWheel>"))
        top.after(50, lambda: titlebar_theme(top))
        neu_raised(cv, px(18), px(18), px(W - 18), px(H - 18), px(24), depth=px(12))
        cv.create_text(px(44), px(50), text=tr("set_title"), anchor="w", fill=TEXT, font=(FONT, fs(16), "bold"))

        y = 86
        cv.create_text(px(44), px(y), text=tr("set_theme"), anchor="w", fill=MUTED, font=(FONT, fs(9), "bold"))
        self.themes = {tr("th_light"): "light", tr("th_dark"): "dark"}
        self.seg_theme = NeuSegment(cv, list(self.themes), [k for k, v in self.themes.items() if v == st["theme"]][0],
                                    w=230, h=40)
        cv.create_window(px(34), px(y + 10), window=self.seg_theme, anchor="nw")

        cv.create_text(px(300), px(y), text=tr("set_lang"), anchor="w", fill=MUTED, font=(FONT, fs(9), "bold"))
        self.langs = {"Русский": "ru", "English": "en"}
        self.seg_lang = NeuSegment(cv, list(self.langs), "Русский" if st["lang"] == "ru" else "English", w=220, h=40)
        cv.create_window(px(290), px(y + 10), window=self.seg_lang, anchor="nw")

        y = 168
        cv.create_text(px(44), px(y), text=tr("set_scale"), anchor="w", fill=MUTED, font=(FONT, fs(9), "bold"))
        scales = ["80%", "90%", "100%", "125%", "150%", "200%"]
        self.seg_scale = NeuSegment(cv, scales, f"{st['scale']}%" if f"{st['scale']}%" in scales else "100%",
                                    w=290, h=40)
        cv.create_text(px(352), px(y), text=tr("set_bg"), anchor="w", fill=MUTED, font=(FONT, fs(9), "bold"))
        self.bgs = {tr("bg_glass"): True, tr("bg_plain"): False}
        self.seg_bg = NeuSegment(cv, list(self.bgs), tr("bg_glass") if st["glass"] else tr("bg_plain"),
                                 w=180, h=40)
        cv.create_window(px(340), px(y + 10), window=self.seg_bg, anchor="nw")
        cv.create_window(px(34), px(y + 10), window=self.seg_scale, anchor="nw")
        cv.create_text(px(44), px(y + 76), text=tr("restart_note"), anchor="w", fill=MUTED, font=(FONT, fs(8)))
        b = NeuButton(cv, tr("restart_now"), "\uE72C", command=self.apply_view, w=300, h=34, r=12,
                      font_size=9, margin=6)
        cv.create_window(px(36), px(y + 90), window=b, anchor="nw")

        # --- Макрос ---
        y = 318
        cv.create_text(px(44), px(y), text=tr("set_macro"), anchor="w", fill=MUTED, font=(FONT, fs(9), "bold"))
        cv.create_text(px(44), px(y + 24), text=tr("macro_key"), anchor="w", fill=TEXT, font=(FONT, fs(9)))
        keys = [f"F{i}" for i in range(5, 13)]
        self.seg_mkey = NeuSegment(cv, keys, st["macro_key"] if st["macro_key"] in keys else "F12", w=476, h=38,
                                   command=self.save_macro)
        cv.create_window(px(34), px(y + 32), window=self.seg_mkey, anchor="nw")
        cv.create_text(px(44), px(y + 100), text=tr("macro_when"), anchor="w", fill=TEXT, font=(FONT, fs(9)))
        self.whens = {tr("mw_start_l"): "start", tr("mw_end_l"): "end"}
        self.seg_mwhen = NeuSegment(cv, list(self.whens),
                                    [k for k, v in self.whens.items() if v == st["macro_when"]][0],
                                    w=476, h=38, command=self.save_macro)
        cv.create_window(px(34), px(y + 108), window=self.seg_mwhen, anchor="nw")

        # --- Telegram ---
        y = 508
        cv.create_text(px(44), px(y), text=tr("set_tg"), anchor="w", fill=MUTED, font=(FONT, fs(9), "bold"))
        try:
            cfg = json.load(open(os.path.join(HERE, "telegram.json"), encoding="utf-8-sig"))
        except (OSError, ValueError):
            cfg = {}
        self.e_token = self.entry(y + 30, tr("tg_token"), cfg.get("token", ""), secret=True)
        self.e_chat = self.entry(y + 104, tr("tg_chat"), str(cfg.get("chat_id", "")))
        eye = NeuButton(cv, "", "\uE7B3", command=self.toggle_secret, w=40, h=34, r=12, font_size=9, margin=6)
        cv.create_window(px(470), px(y + 50), window=eye, anchor="nw")

        y2 = y + 186
        for i, (txt, ic, cmd) in enumerate(((tr("tg_find"), "\uE721", self.find_chat),
                                            (tr("tg_check"), "\uE724", self.check),
                                            (tr("tg_save"), "\uE74E", self.save_tg))):
            bb = NeuButton(cv, txt, ic, command=cmd, w=146, h=34, r=12, font_size=9, margin=6)
            cv.create_window(px(34 + i * 162), px(y2), window=bb, anchor="nw")
        self.sw_greet = NeuSwitch(cv, tr("tg_greet"), st["tg_greet"], w=470, command=self.save_greet,
                                  icon="\uE7E7")
        cv.create_window(px(36), px(y2 + 52), window=self.sw_greet, anchor="nw")
        yw = y2 + 140
        cv.create_text(px(44), px(yw), text=tr("set_win"), anchor="w", fill=MUTED, font=(FONT, fs(9), "bold"))
        import wor_tray
        self.sw_tray = NeuSwitch(cv, tr("opt_tray"), st["tray"], w=470, command=self.save_win, icon="\uE8A0")
        cv.create_window(px(36), px(yw + 10), window=self.sw_tray, anchor="nw")
        self.sw_auto = NeuSwitch(cv, tr("opt_autostart"), wor_tray.autostart_enabled(), w=470,
                                 command=self.save_auto, icon="\uE7E8")
        cv.create_window(px(36), px(yw + 46), window=self.sw_auto, anchor="nw")
        cv.create_text(px(44), px(yw + 98), text=tr("opt_gamewin"), anchor="w", fill=TEXT, font=(FONT, fs(9)))
        self.gwins = {tr("gw_normal"): "normal", tr("gw_minimize"): "minimize", tr("gw_hide"): "hide"}
        self.seg_gw = NeuSegment(cv, list(self.gwins),
                                 [k for k, v in self.gwins.items() if v == st["game_window"]][0],
                                 w=476, h=38, command=self.save_gw)
        cv.create_window(px(34), px(yw + 106), window=self.seg_gw, anchor="nw")
        self.msg = cv.create_text(px(44), px(y2 + 104), text=tr("tg_hint"), anchor="w", fill=MUTED,
                                  font=(FONT, fs(9)), width=px(470))
        done = NeuButton(cv, tr("done_btn"), "\uE73E", command=top.destroy, w=140, h=34, r=12, font_size=9, margin=6)
        cv.create_window(px(W - 186), px(H - 82), window=done, anchor="nw")

    def save_gw(self):
        s = load_settings()
        s["game_window"] = self.gwins[self.seg_gw.value]
        save_settings(s)
        self.say(tr("tg_saved"), GREEN)

    def save_win(self):
        s = load_settings()
        s["tray"] = self.sw_tray.value
        save_settings(s)
        self.say(tr("restart_note"), MUTED)

    def save_auto(self):
        import wor_tray
        ok = wor_tray.set_autostart(self.sw_auto.value)
        if self.sw_auto.value and not ok:
            self.sw_auto.value = False
            self.sw_auto.draw()
            self.say("Автозапуск: не удалось создать задание в Планировщике Windows", RED)
        else:
            self.say(tr("tg_saved"), GREEN)

    def save_greet(self):
        s = load_settings()
        s["tg_greet"] = self.sw_greet.value
        save_settings(s)

    def save_macro(self):
        """Клавиша и момент макроса сохраняются сразу (перезапуск окна не нужен)."""
        s = load_settings()
        s.update(macro_key=self.seg_mkey.value, macro_when=self.whens[self.seg_mwhen.value])
        save_settings(s)
        sw = self.app.sw_macro
        sw.text = tr("sw_macro", hk=s["macro_key"], when=tr("mw_" + s["macro_when"]))
        sw.draw()

    def entry(self, y, label, value, secret=False):
        cv = self.cv
        cv.create_text(px(44), px(y), text=label, anchor="w", fill=TEXT, font=(FONT, fs(9)))
        neu_inset(cv, px(36), px(y + 14), px(460), px(y + 52), px(12), depth=px(5))
        e = tk.Entry(cv, bg=blend(BG, DARK, 0.06), fg=TEXT, insertbackground=TEXT, relief="flat", bd=0,
                     font=(MONO, fs(10)), show="•" if secret else "")
        e.insert(0, value)
        cv.create_window(px(50), px(y + 21), window=e, anchor="nw", width=px(396), height=px(24))
        e.bind("<Control-v>", lambda ev: None)       # вставка работает штатно
        return e

    def toggle_secret(self):
        self.e_token.configure(show="" if self.e_token.cget("show") else "•")

    def say(self, text, color=None):
        self.cv.itemconfigure(self.msg, text=text, fill=color or MUTED)

    def values(self):
        return self.e_token.get().strip(), self.e_chat.get().strip()

    def apply_view(self):
        s = load_settings()
        s.update(theme=self.themes[self.seg_theme.value], lang=self.langs[self.seg_lang.value],
                 scale=int(self.seg_scale.value.rstrip("%")), glass=self.bgs[self.seg_bg.value])
        save_settings(s)
        if self.app.relaunch():
            self.top.destroy()
        else:
            self.say(tr("busy_restart"), AMBER)

    def save_tg(self, quiet=False):
        token, chat = self.values()
        json.dump({"token": token, "chat_id": chat}, open(os.path.join(HERE, "telegram.json"), "w",
                                                          encoding="utf-8"), indent=1)
        if not quiet:
            self.say(tr("tg_saved"), GREEN)

    def find_chat(self):
        token, _ = self.values()
        if not token:
            return self.say(tr("tg_need_token"), RED)
        self.say(tr("tg_checking"))

        def job():
            import urllib.request
            ids = set()
            try:
                with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/getUpdates", timeout=20) as r:
                    for u in json.load(r).get("result", []):
                        m = u.get("message") or {}
                        if m.get("chat"):
                            ids.add(str(m["chat"]["id"]))
            except Exception as e:
                return self.top.after(0, lambda: self.say(f"Telegram: {e}", RED))
            ids |= getattr(self.app, "tg_seen_chats", set())

            def done():
                if ids:
                    cid = sorted(ids)[0]
                    self.e_chat.delete(0, "end"); self.e_chat.insert(0, cid)
                    self.say(tr("tg_found", id=", ".join(sorted(ids))), GREEN)
                else:
                    self.say(tr("tg_nomsg"), AMBER)
            self.top.after(0, done)
        threading.Thread(target=job, daemon=True).start()

    def check(self):
        token, chat = self.values()
        if not token:
            return self.say(tr("tg_need_token"), RED)
        if not chat.lstrip("-").isdigit():
            return self.say(tr("tg_bad_chat"), RED)
        self.say(tr("tg_checking"))

        def job():
            import urllib.request, urllib.parse, urllib.error
            data = urllib.parse.urlencode({"chat_id": chat, "text": tr("tg_test_msg")}).encode()
            try:
                with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data=data,
                                            timeout=20) as r:
                    ok = json.load(r).get("ok")
                res = ("✅ OK" if ok else "Telegram: error", GREEN if ok else RED)
            except urllib.error.HTTPError as e:
                try:
                    desc = json.load(e).get("description", "")
                except Exception:
                    desc = ""
                res = (f"Telegram {e.code}: {desc}", RED)
            except Exception as e:
                res = (f"Telegram: {e.__class__.__name__}", RED)
            self.top.after(0, lambda: self.say(*res))
        threading.Thread(target=job, daemon=True).start()


def main():
    shot = "--shot" in sys.argv
    if not shot:
        gui_log(f"запуск: {' '.join(sys.argv[1:]) or '(без параметров)'}")
    root = tk.Tk()
    if not shot:
        import wor_tray
        holder = {}
        if not wor_tray.claim_single(lambda: root.after(0, lambda: holder["app"].show() if "app" in holder else None)):
            gui_log("уже запущено — показал открытое окно и вышел")
            root.destroy()                      # уже запущено — та копия сама покажется
            return
    app = App(root)
    if not shot:
        holder["app"] = app
        if "--tray" in sys.argv:
            if app.tray:
                root.after(200, app.hide)
            gui_log("окно открыто" + (" в трее" if "--tray" in sys.argv and app.tray else ""))
        else:
            gui_log("окно открыто")
        if "--run-full" in sys.argv:            # сразу после старта: полный цикл всех окон по очереди
            def run_full():
                gui_log("--run-full: запускаю полный цикл всех окон")
                app.tg_start(list(app.rows), "full")
            root.after(5000, run_full)
        if "--run-arena" in sys.argv:           # сразу после старта: арена ×N по очереди (как кнопка ⚔ в Telegram)
            def run_arena_seq():
                ax = app.tg_ax()
                order = [n for n in app.rows if n in ax["sel"]]
                gui_log(f"--run-arena: арена ×{ax['n']} по очереди — {', '.join(order)}")
                app.tg_start(order, "arena", ax["n"], seq=True)
            root.after(5000, run_arena_seq)
    if len(sys.argv) > 2 and sys.argv[1] == "--shot":   # служебное: снимок окна для проверки вида
        out = sys.argv[2]
        target = [root]
        if "--settings" in sys.argv:
            def opn():
                app.open_settings()
                app._settings.top.attributes("-topmost", True)
                target[0] = app._settings.top
            root.after(500, opn)

        def shot():
            root.update()
            t = target[0]
            x, y, w, h = t.winfo_rootx(), t.winfo_rooty(), t.winfo_width(), t.winfo_height()
            ps = ("Add-Type -AssemblyName System.Drawing; "
                  f"$b=New-Object System.Drawing.Bitmap({w},{h}); $g=[System.Drawing.Graphics]::FromImage($b); "
                  f"$g.CopyFromScreen({x},{y},0,0,$b.Size); $b.Save('{out}'); $g.Dispose(); $b.Dispose()")
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], creationflags=NO_WINDOW)
            root.destroy()

        root.attributes("-topmost", True)
        root.after(1500, shot)
    root.mainloop()


if __name__ == "__main__":
    main()
