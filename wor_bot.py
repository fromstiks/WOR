"""
Watcher of Realms + BlueStacks 5 — автозапуск, закрытие всплывающих окон, запуск макроса.

Что делает:
  * запускает BlueStacks и игру (если не запущены);
  * окно входа "Google Play Игры" -> жмёт "Отмена";
  * всплывающее окно игры:
      - есть синяя надпись снизу ("Коснитесь, чтобы закрыть/продолжить") -> тап по ней;
      - есть крестик справа сверху (красный/зелёный/белый) -> тап по нему;
  * как только виден главный экран без окон -> жмёт F12 в BlueStacks (ваш макрос);
  * дальше постоянно следит и закрывает новые окна; если игра вылетела — перезапускает.

Запуск:   python wor_bot.py          (или start_wor.bat)
Опции:    --no-macro      не нажимать F12
          --no-launch     не запускать игру, только следить
          --dry-run       ничего не нажимать, только писать в лог, что найдено
          --snap          сохранить скриншот в shots/
          --duration N    работать N секунд и выйти
Остановка: Ctrl+C

Без сторонних библиотек: только Python 3 и HD-Adb.exe из BlueStacks.
Рассчитано на разрешение эмулятора 960x540 (координаты масштабируются под другое).
"""
import argparse
import ctypes
import datetime
import json
import os
import re
import struct
import subprocess
import sys
import threading
import time
import zlib

# ---------------- настройки ----------------
BS_DIR = r"C:\Program Files\BlueStacks_nxt"
ADB = os.path.join(BS_DIR, "HD-Adb.exe")
PLAYER = os.path.join(BS_DIR, "HD-Player.exe")
BS_CONF = r"D:\Soft\BS\BlueStacks_nxt\bluestacks.conf"
INSTANCE = None           # None = первый запущенный экземпляр (или Pie64); можно --instance Pie64_1
PACKAGE = "com.td.watcherofrealms"
WINDOW_TITLE = None       # берётся из display_name экземпляра в bluestacks.conf

MACRO_KEY = 0x7B          # VK_F12 (меняется --macro-key F1..F12)
MAIN_STABLE_SEC = 5       # сколько секунд подряд главный экран без окон перед следующей задачей
                          # (реклама успевает появиться за 5 с; каждое окно сбрасывает отсчёт)
AD_WINDOW_SEC = 8         # после запуска макроса: закрывать окна только в течение
                          # стольких секунд после прихода на главный экран
                          # (каждое закрытое окно продлевает срок — для цепочки окон).
                          # Всё остальное время скрипт ничего не нажимает, чтобы не мешать макросу.
MACRO_ONCE = True         # жать F12 один раз за запуск игры
POLL = 1.0                # пауза между проверками, сек
AFTER_TAP = 1.2           # пауза после тапа, сек

NATIVE_CLOSE_IDS = ["com.google.android.gms.optional_games:id/signin_cancel_button"]
NATIVE_CLOSE_TEXTS = ["Отмена", "Cancel", "Не сейчас", "Not now"]

HERE = os.path.dirname(os.path.abspath(__file__))
SHOTS_DIR = os.path.join(HERE, "shots")
# -------------------------------------------

NO_WINDOW = 0x08000000 if os.name == "nt" else 0
BASE_W, BASE_H = 960, 540
device = None
DRY = False


LOG_DIR = os.path.join(HERE, "logs")


def log(msg):
    line = time.strftime("[%H:%M:%S] ") + (f"[{INSTANCE}] " if INSTANCE else "") + msg
    print(line, flush=True)
    try:  # дублируем в logs\wor_ГГГГММДД.log
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(os.path.join(LOG_DIR, time.strftime("wor_%Y%m%d.log")), "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d ") + line + "\n")
    except OSError:
        pass


# ================= ADB =================
def adb(*args, binary=False, timeout=20):
    cmd = [ADB] + (["-s", device] if device else []) + list(args)
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired:
        return b"" if binary else ""
    return r.stdout if binary else r.stdout.decode("utf-8", "replace")


def shell(cmd, **kw):
    return adb("shell", cmd, **kw)


def is_player_running():
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq HD-Player.exe"],
                         capture_output=True, text=True, creationflags=NO_WINDOW).stdout
    return "HD-Player.exe" in out


def read_instances():
    """{instance: {'port': int, 'name': str}} из bluestacks.conf"""
    conf = BS_CONF
    if not os.path.exists(conf):
        try:
            import winreg
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\BlueStacks_nxt")
            conf = os.path.join(winreg.QueryValueEx(k, "UserDefinedDir")[0], "bluestacks.conf")
        except OSError:
            return {}
    inst = {}
    for line in open(conf, encoding="utf-8", errors="replace"):
        m = re.match(r'bst\.instance\.([\w]+)\.(adb_port|display_name)="(.*)"', line.strip())
        if m:
            d = inst.setdefault(m.group(1), {"port": 0, "name": "BlueStacks App Player"})
            if m.group(2) == "adb_port":
                d["port"] = int(m.group(3) or 0)
            else:
                d["name"] = m.group(3)
    return inst


def online_devices():
    out = subprocess.run([ADB, "devices"], capture_output=True, text=True,
                         creationflags=NO_WINDOW).stdout
    return [l.split()[0] for l in out.splitlines()[1:] if l.strip().endswith("device")]


def device_candidates(port):
    return [f"127.0.0.1:{port}", f"emulator-{port - 1}"]


def connect():
    global device, INSTANCE, WINDOW_TITLE
    inst = read_instances()
    if not INSTANCE:
        # ищем уже запущенный экземпляр
        for name, d in inst.items():
            subprocess.run([ADB, "connect", f"127.0.0.1:{d['port']}"], capture_output=True,
                           timeout=10, creationflags=NO_WINDOW)
        online = online_devices()
        for name, d in inst.items():
            if any(c in online for c in device_candidates(d["port"])):
                INSTANCE = name; break
        INSTANCE = INSTANCE or "Pie64"
    info = inst.get(INSTANCE, {"port": 5555, "name": "BlueStacks App Player"})
    WINDOW_TITLE = info["name"]
    log(f"Экземпляр {INSTANCE} «{WINDOW_TITLE}», ADB-порт {info['port']}")

    cands = device_candidates(info["port"])
    subprocess.run([ADB, "connect", cands[0]], capture_output=True, timeout=10, creationflags=NO_WINDOW)
    if not any(c in online_devices() for c in cands):
        start_emulator()
    for i in range(120):
        subprocess.run([ADB, "connect", cands[0]], capture_output=True, timeout=10,
                       creationflags=NO_WINDOW)
        if i and i % 10 == 0 and not game_hwnd() and not any(c in online_devices() for c in cands):
            log("Окна BlueStacks нет (закрыли?) — запускаю снова")   # окно закрылось, пока ждали загрузку
            start_emulator()
        for d in cands:
            device = d
            if shell("getprop sys.boot_completed", timeout=5).strip() == "1":
                log(f"ADB подключён: {d}")
                if GAME_WINDOW != "normal":
                    threading.Timer(4.0, apply_game_window).start()    # окно успевает появиться
                    log("Окно игры: " + ("скрываю" if GAME_WINDOW == "hide" else "сворачиваю"))
                return
        time.sleep(3)
    sys.exit("Не удалось подключиться к BlueStacks по ADB")


def find_shortcut():
    """Ярлык окна на рабочем столе: <имя экземпляра>.lnk (Chapalax.lnk, Stix.lnk)."""
    names = [f"{WINDOW_TITLE}.lnk"] if WINDOW_TITLE else []
    for d in (os.path.join(os.environ.get("USERPROFILE", ""), "Desktop"),
              os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "Desktop")):
        for n in names:
            p = os.path.join(d, n)
            if os.path.exists(p):
                return p
    return None


def start_emulator():
    # повторный запуск уже открытого окна сворачивает игру на главный экран BlueStacks — не делаем
    if WINDOW_TITLE and ctypes.windll.user32.FindWindowW(None, WINDOW_TITLE):
        log(f"Окно «{WINDOW_TITLE}» уже открыто — жду ADB, ярлык не запускаю")
        return
    lnk = find_shortcut()
    if lnk:
        log(f"Запускаю окно BlueStacks по ярлыку {os.path.basename(lnk)}")
        os.startfile(lnk)
    else:
        log("Ярлык не найден — запускаю HD-Player напрямую")
        subprocess.Popen([PLAYER, "--instance", INSTANCE])


GAME_WINDOW = "normal"      # normal | minimize | hide — вид окна BlueStacks во время работы бота


def game_hwnd():
    return ctypes.windll.user32.FindWindowW(None, WINDOW_TITLE) if WINDOW_TITLE else 0


def apply_game_window(mode=None):
    """Свернуть/скрыть окно BlueStacks (бот работает через ADB, окно ему не нужно)."""
    mode = mode or GAME_WINDOW
    h = game_hwnd()
    if not h or mode == "normal":
        return
    ctypes.windll.user32.ShowWindow(h, 0 if mode == "hide" else 6)   # SW_HIDE / SW_MINIMIZE


def show_game_window():
    h = game_hwnd()
    if h:
        ctypes.windll.user32.ShowWindow(h, 9)                           # SW_RESTORE


def kill_emulator():
    """Закрыть окно этого экземпляра (по HWND окна — работает и для скрытого окна)."""
    h = game_hwnd()
    if h:
        pid = ctypes.c_ulong()
        ctypes.windll.user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value:
            subprocess.run(["taskkill", "/PID", str(pid.value), "/F"], capture_output=True,
                           creationflags=NO_WINDOW)
            return
    title = (WINDOW_TITLE or "").replace("'", "''")
    ps = (f"Get-Process HD-Player -ErrorAction SilentlyContinue | "
          f"Where-Object {{ $_.MainWindowTitle -eq '{title}' }} | "
          "ForEach-Object { Stop-Process -Id $_.Id -Force }")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True,
                   creationflags=NO_WINDOW, timeout=60)


def focus_raw():
    return shell("dumpsys window | grep mCurrentFocus")


def current_focus():
    out = focus_raw()
    m = re.search(r"u0 ([\w.]+)/([\w.$]+)", out)
    return (m.group(1), m.group(2)) if m else ("", "")


def game_running():
    return bool(shell(f"pidof {PACKAGE}").strip())


def restart_game(reason):
    log(f"Перезапуск игры: {reason}")
    shell(f"am force-stop {PACKAGE}")
    time.sleep(2)
    launch_game()


def tap(x, y, why=""):
    if DRY:
        log(f"  [dry-run] тап {int(x)},{int(y)} {why}")
        return
    shell(f"input tap {int(x)} {int(y)}")


LAST_BACK = 0.0             # время последнего «назад» — после него окно с OK может быть «Покинуть игру?»
UPDATE_EXTRA = 15 * 60      # после «обновить клиент» даём столько на скачивание и перезапуск
UPDATE_BTN_BOX = (260, 280, 700, 440)   # где ищем кнопку окна (центр экрана)


def _gold_px(r, g, b):
    return r > 190 and g > 120 and b < 100


def _blue_px(r, g, b):
    return b > 150 and b > r + 50


def is_loading_screen(fr):
    """Экран загрузки «Создаем фэнтези-мир…»: внизу полоса прогресса (синяя заполненная + тёмно-коричневая пустая).
    Цвета сравниваются по соотношению каналов — признак держится и под затемнением от окна поверх."""
    for y in (492, 496):
        n = 0
        for x in range(50, 910, 4):
            r, g, b = fr.rgb(x, y)
            if (b > 60 and b > 2 * r) or (max(r, g, b) < 90 and r >= g >= b and r - b >= 8):
                n += 1
        if n < 180:
            return False
    return True


RES_TITLE_BOX = (330, 170, 630, 197)        # «- Обнаружены новые ресурсы -»


def update_dialog(fr):
    """Окно «нужно обновить клиент» на экране загрузки -> (x, y) кнопки подтверждения или None.
    Только поверх экрана загрузки (не Пантеон, не предложения, не «Покинуть игру?»).
    Кнопка подтверждения в игре золотая (рядом может быть синяя «Отмена»); если кнопка одна синяя — она."""
    if fr is None:
        return None
    # окно «- Обнаружены новые ресурсы -» (24.11.2026, перед загрузкой: «Позже» / «OK (рекоменд.)»):
    # фон размыт, полосы загрузки нет — узнаём по заголовку (templates\res_dialog.rgb), жмём золотую справа
    try:
        if HERE not in sys.path:
            sys.path.insert(0, HERE)
        from wor_arena import PATCH_BOXES, patch_diff, PATCH_OK
        PATCH_BOXES["res_dialog"] = RES_TITLE_BOX
        if any(patch_diff(_Shifted(fr, dy), "res_dialog") < PATCH_OK for dy in range(-30, 31, 6)):
            pts = [(x, y) for y in range(300, 400, 3) for x in range(480, 680, 3) if _gold_px(*fr.rgb(x, y))]
            if len(pts) >= 60:
                xs, ys = sorted(p[0] for p in pts), sorted(p[1] for p in pts)
                return xs[len(xs) // 2], ys[len(ys) // 2]
    except Exception:
        pass
    if time.time() - LAST_BACK < 20 or not is_loading_screen(fr):
        return None
    x1, y1, x2, y2 = UPDATE_BTN_BOX
    gold, blue = [], []
    for y in range(y1, y2, 3):
        for x in range(x1, x2, 3):
            c = fr.rgb(x, y)
            if _gold_px(*c):
                gold.append((x, y))
            elif _blue_px(*c):
                blue.append((x, y))
    pts = gold if len(gold) >= 250 else blue if len(blue) >= 250 and len(gold) < 60 else None
    if not pts:
        return None
    xs, ys = sorted(p[0] for p in pts), sorted(p[1] for p in pts)
    if xs[-1] - xs[0] > 260 or ys[-1] - ys[0] > 90:     # не кнопка, а что-то большое (арт заставки)
        return None
    return xs[len(xs) // 2], ys[len(ys) // 2]


def press_update(fr, where):
    """Нажать подтверждение обновления клиента; снимок — в logs для проверки. -> True, если нажали."""
    xy = update_dialog(fr)
    if not xy:
        return False
    log(f"{where}: окно на экране загрузки (похоже на «обновить клиент») — подтверждаю, жду скачивания")
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        png = adb("exec-out", "screencap", "-p", binary=True)
        if png:
            with open(os.path.join(LOG_DIR, time.strftime("update_%Y%m%d_%H%M%S.png")), "wb") as f:
                f.write(png)
    except Exception:
        pass
    tap(*fr.to_screen(*xy), "подтвердить обновление")
    return True


NOTICE_TITLE_BOX = (395, 170, 565, 197)     # заголовок «- Примечание -» (образец templates\notice_title.rgb)
NOTICE_BTN_SEARCH = (395, 290, 565, 430)    # где искать золотую «ОК» (окно растёт от числа строк текста)


class _Shifted:
    def __init__(self, fr, dy):
        self.fr, self.dy = fr, dy

    def rgb(self, x, y):
        return self.fr.rgb(x, min(max(y + self.dy, 0), 539))


def notice_ok(fr=None):
    """Окно «- Примечание -» с одной золотой «ОК» (напр. «Необработанные награды за ключи от завершенных битв»):
    «Назад» его не закрывает — жмём «ОК». -> True, если нажали."""
    fr = fr or grab()
    if not fr:
        return False
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    from wor_arena import PATCH_BOXES, patch_diff, PATCH_OK
    PATCH_BOXES["notice_title"] = NOTICE_TITLE_BOX
    if patch_diff(fr, "notice_title") >= 255:
        return False                                    # образца нет
    if not any(patch_diff(_Shifted(fr, dy), "notice_title") < PATCH_OK for dy in range(-40, 41, 4)):
        return False
    x1, y1, x2, y2 = NOTICE_BTN_SEARCH
    pts = [(x, y) for y in range(y1, y2, 3) for x in range(x1, x2, 3)
           if (lambda r, g, b: r > 190 and g > 120 and b < 100)(*fr.rgb(x, y))]
    if len(pts) < 60:
        return False
    # кнопка одна и по центру — по бокам на той же высоте нет ни золотой, ни синей (не диалог «Отмена/Купить»)
    ys = sorted(p[1] for p in pts)
    cy = ys[len(ys) // 2]
    side = sum(1 for x in list(range(220, 385, 4)) + list(range(575, 740, 4)) for y in range(cy - 10, cy + 11, 4)
               if (lambda r, g, b: (r > 190 and g > 120 and b < 100) or (b > 150 and b > r + 50))(*fr.rgb(x, y)))
    if side > 8:
        return False
    cx = sorted(p[0] for p in pts)[len(pts) // 2]
    log("Окно «Примечание» — жму «ОК»")
    tap(*fr.to_screen(cx, cy), "ОК (Примечание)")
    time.sleep(2)
    return True


def go_back(attempt):
    """Шаг «назад»: нечётные попытки — стрелка в углу, чётные — системный «Назад» (ESC).
    Лишний ESC на главном открывает профиль, следующий возвращает — вызывающий проверяет экран каждый раз.
    Окно «Примечание» (его «Назад» не закрывает) — сначала жмём в нём «ОК»."""
    global LAST_BACK
    LAST_BACK = time.time()
    try:
        if notice_ok():
            return
    except Exception as e:
        log(f"Примечание: ошибка {e!r}")
    if attempt % 2:
        tap(34, 22, "стрелка назад")
    else:
        if not DRY:
            shell("input keyevent 4")
        log("  «Назад» (ESC)")


def launch_game():
    log("Запускаю Watcher of Realms")
    shell(f"monkey -p {PACKAGE} -c android.intent.category.LAUNCHER 1")


def close_native_popup():
    shell("uiautomator dump /sdcard/wor_ui.xml")
    nodes = re.findall(r"<node [^>]*>", shell("cat /sdcard/wor_ui.xml"))

    def center(n):
        x1, y1, x2, y2 = map(int, re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', n).groups())
        return (x1 + x2) / 2, (y1 + y2) / 2

    for n in nodes:
        if any(f'resource-id="{rid}"' in n for rid in NATIVE_CLOSE_IDS):
            tap(*center(n), "Отмена"); return "Отмена (id)"
    for n in nodes:
        if 'clickable="true"' in n and any(f'text="{t}"' in n for t in NATIVE_CLOSE_TEXTS):
            tap(*center(n), "кнопка по тексту"); return "кнопка по тексту"
    if not DRY:
        shell("input keyevent 4")
    return "Назад"


# ================= Экран =================
class Frame:
    """Скриншот: RGBA/RGB байты + размеры. Координаты детекторов заданы для 960x540."""

    def __init__(self, w, h, bpp, buf):
        self.w, self.h, self.bpp, self.buf = w, h, bpp, buf
        self.sx, self.sy = w / BASE_W, h / BASE_H

    def rgb(self, x, y):
        i = (int(y * self.sy) * self.w + int(x * self.sx)) * self.bpp
        b = self.buf
        return b[i], b[i + 1], b[i + 2]

    def to_screen(self, x, y):
        return x * self.sx, y * self.sy


def grab():
    data = adb("exec-out", "screencap", binary=True)
    if len(data) < 16:
        return None
    w, h, fmt = struct.unpack("<3I", data[:12])
    for hdr in (16, 12):  # заголовок 16 байт на Android 9+, 12 — на старых
        if len(data) - hdr == w * h * 4:
            return Frame(w, h, 4, memoryview(data)[hdr:])
    return None


def png_read(path):
    """Мини-декодер PNG (для тестов на сохранённых скриншотах)."""
    data = open(path, "rb").read()
    pos, idat = 8, b""
    while pos < len(data):
        ln, = struct.unpack(">I", data[pos:pos + 4]); typ = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + ln]; pos += 12 + ln
        if typ == b"IHDR":
            w, h, _, ct = struct.unpack(">IIBB", body[:10])
        elif typ == b"IDAT":
            idat += body
    bpp = {6: 4, 2: 3}[ct]
    raw = zlib.decompress(idat); stride = w * bpp
    out = bytearray(h * stride); prev = bytearray(stride); p = 0
    for y in range(h):
        f = raw[p]; p += 1
        line = bytearray(raw[p:p + stride]); p += stride
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0; b = prev[i]; c = prev[i - bpp] if i >= bpp else 0
            if f == 1: line[i] = (line[i] + a) & 255
            elif f == 2: line[i] = (line[i] + b) & 255
            elif f == 3: line[i] = (line[i] + (a + b) // 2) & 255
            elif f == 4:
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else (b if pb <= pc else c))) & 255
        out[y * stride:(y + 1) * stride] = line; prev = line
    return Frame(w, h, bpp, out)


# ---- детектор 1: синяя надпись снизу ("Коснитесь, чтобы ...") ----
def find_blue_text(fr):
    xs, ys = [], []
    for y in range(506, 527):
        for x in range(330, 630):
            r, g, b = fr.rgb(x, y)
            if b >= 110 and b - r >= 25 and b - g >= 20:
                xs.append(x); ys.append(y)
    if not (300 <= len(xs) <= 2500):
        return None
    # настоящая подсказка — синие буквы на тёмном фоне; синие карточки/кнопки (экран рейдов)
    # заливают синим и полосы над и под строкой
    def band(y1, y2):
        return sum(1 for y in range(y1, y2, 2) for x in range(330, 630, 2)
                   if (lambda c: c[2] >= 110 and c[2] - c[0] >= 25 and c[2] - c[1] >= 20)(fr.rgb(x, y)))
    if band(482, 502) > 200 or band(528, 540) > 75:
        return None
    xs.sort(); ys.sort()
    return xs[len(xs) // 2], ys[len(ys) // 2], len(xs)


# ---- детектор 2: крестик в правом верхнем углу ----
X_REGION = (800, 0, 960, 140)   # x1, y1, x2, y2


def find_close_x(fr):
    x1, y1, x2, y2 = X_REGION
    for thr in (190, 130):
        mask = set()
        for y in range(y1, y2):
            for x in range(x1, x2):
                r, g, b = fr.rgb(x, y)
                if (r * 299 + g * 587 + b * 114) // 1000 >= thr:
                    mask.add((x, y))
        seen = set()
        for start in mask:
            if start in seen:
                continue
            comp, stack = [], [start]
            seen.add(start)
            while stack:
                p = stack.pop(); comp.append(p)
                px, py = p
                for q in ((px + 1, py), (px - 1, py), (px, py + 1), (px, py - 1),
                          (px + 1, py + 1), (px - 1, py - 1), (px + 1, py - 1), (px - 1, py + 1)):
                    if q in mask and q not in seen:
                        seen.add(q); stack.append(q)
            hit = x_shape(comp)
            if hit:
                return hit
    return None


def x_shape(comp):
    n = len(comp)
    if n < 25:
        return None
    xs = [p[0] for p in comp]; ys = [p[1] for p in comp]
    bx0, bx1, by0, by1 = min(xs), max(xs), min(ys), max(ys)
    w, h = bx1 - bx0 + 1, by1 - by0 + 1
    if not (10 <= w <= 50 and 10 <= h <= 50 and 0.75 <= w / h <= 1.33):
        return None
    fill = n / (w * h)
    if not (0.12 <= fill <= 0.55):
        return None
    d1 = d2 = near = 0
    for x, y in comp:
        u = (x - bx0) / (w - 1); v = (y - by0) / (h - 1)
        a, b = abs(u - v), abs(u + v - 1)
        if min(a, b) <= 0.17:
            near += 1
            if a <= 0.17: d1 += 1
            if b <= 0.17: d2 += 1
    if near / n >= 0.85 and d1 >= n * 0.3 and d2 >= n * 0.3:
        # концы обеих диагоналей должны быть заняты (отсекает "V", "Λ", "/" и т.п.)
        cs = set(comp); k = max(2, w // 5)
        corners = [(bx0, by0), (bx1, by0), (bx0, by1), (bx1, by1)]
        def corner_hit(cx, cy):
            return any((cx + dx * (1 if cx == bx0 else -1), cy + dy * (1 if cy == by0 else -1)) in cs
                       for dx in range(k) for dy in range(k))
        if all(corner_hit(cx, cy) for cx, cy in corners):
            return (bx0 + bx1) / 2, (by0 + by1) / 2, w
    return None


# ---- детектор 3: главный экран (яркие кнопки "Испытание" и "Кампания") ----
def is_main_screen(fr):
    def yellow(x, y):
        r, g, b = fr.rgb(x, y); return r >= 180 and g >= 120 and b <= 90
    def blue(x, y):
        r, g, b = fr.rgb(x, y); return b >= 200 and r <= 120
    return sum(yellow(x, 470) for x in (770, 785, 800)) >= 2 and \
           sum(blue(x, 470) for x in (860, 875, 890)) >= 2


def analyze(fr):
    """-> ('text'|'x'|'main'|None, info)"""
    t = find_blue_text(fr)
    if t:
        return "text", t
    x = find_close_x(fr)
    if x:
        return "x", x
    if is_main_screen(fr):
        return "main", None
    return None, None


# ================= F12 в BlueStacks =================
def focus_window(hwnd):
    """Вывести окно на передний план (обход запрета Windows для фоновых процессов)."""
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)
    fg = user32.GetForegroundWindow()
    fg_thread = user32.GetWindowThreadProcessId(fg, None)
    me = kernel32.GetCurrentThreadId()
    user32.AttachThreadInput(me, fg_thread, True)
    user32.keybd_event(0x12, 0, 0, 0)        # Alt разрешает смену переднего окна
    user32.keybd_event(0x12, 0, 2, 0)
    user32.ShowWindow(hwnd, 5)
    user32.BringWindowToTop(hwnd)
    user32.SetForegroundWindow(hwnd)
    user32.SetFocus(hwnd)
    user32.AttachThreadInput(me, fg_thread, False)
    time.sleep(0.5)
    return user32.GetForegroundWindow() == hwnd


def macro_started_since(t0):
    """В журнале макросов BlueStacks есть старт макроса (не самого окна) в этом окне после t0."""
    try:
        logs = json.load(open(MACRO_LOGS, encoding="utf-8-sig")).get("Logs", [])
    except (OSError, ValueError):
        return False
    for e in logs:
        if e.get("Source") != WINDOW_TITLE or e.get("Activity") == WINDOW_TITLE or e.get("Status") != 0:
            continue
        try:
            ts = datetime.datetime.strptime(e.get("Timestamp", ""), "%Y%m%dT%H%M%S").timestamp()
        except ValueError:
            continue
        if ts >= t0 - 2:
            return True
    return False


def press_macro_key():
    """F12 в окно BlueStacks; успех проверяется по журналу макросов, до 3 попыток."""
    if DRY:
        log("  [dry-run] F12"); return True
    user32 = ctypes.windll.user32
    hwnd = user32.FindWindowW(None, WINDOW_TITLE)
    if not hwnd:
        log("Окно BlueStacks не найдено — F12 не нажат"); return False
    for attempt in range(1, 4):
        # макрос жмёт вслепую по координатам — запускать только поверх главного экрана игры
        fr = grab()
        if current_focus()[0] != PACKAGE or not (fr and is_main_screen(fr)):
            log("F12 отменён: на экране не главный экран игры")
            return False
        t0 = time.time()
        if not focus_window(hwnd):
            log(f"F12: окно «{WINDOW_TITLE}» не удалось вывести на передний план (попытка {attempt}/3)")
            time.sleep(2)
            continue
        scan = user32.MapVirtualKeyW(MACRO_KEY, 0)
        user32.keybd_event(MACRO_KEY, scan, 0, 0)
        time.sleep(0.08)
        user32.keybd_event(MACRO_KEY, scan, 2, 0)
        for _ in range(10):
            time.sleep(0.5)
            if macro_started_since(t0):
                if GAME_WINDOW != "normal":
                    threading.Timer(3.0, apply_game_window).start()
                log("Главный экран — нажат F12, макрос запущен")
                return True
        log(f"F12 нажат, но макрос не стартовал (попытка {attempt}/3)")
    log("Макрос так и не запустился — продолжаю без него")
    return False
    return True


# ================= основной цикл =================
class Watchdog:
    """Следит, чтобы окно BlueStacks и игра загрузились и не вылетали.

    * эмулятор пропал из ADB (окно закрылось/вылетело) -> снова открыть по ярлыку;
    * окно Android «приложение остановлено / не отвечает» -> закрыть и перезапустить игру;
    * процесс игры исчез -> перезапуск;
    * игра грузится дольше LOAD_TIMEOUT или экран загрузки застыл на FREEZE_SEC -> перезапуск;
    * слишком много перезапусков игры подряд -> перезапуск всего окна BlueStacks.
    """
    LOAD_TIMEOUT = 300
    FREEZE_SEC = 120
    MAX_GAME_RESTARTS = 4

    def __init__(self, enabled):
        self.enabled = enabled
        self.loaded = False
        self.load_started = time.time()
        self.restarts = 0
        self.total = 0              # всего перезапусков игры/окна (основной цикл по нему узнаёт о сбоях)
        self.last_sig, self.static_since = None, time.time()
        self.adb_fail = 0

    def game_started(self):
        self.loaded = False
        self.load_started = time.time()
        self.last_sig, self.static_since = None, time.time()

    def mark_loaded(self):
        if not self.loaded:
            log(f"Игра загрузилась за {max(0, int(time.time() - self.load_started))} с")
            self.loaded = True
            self.loaded_at = time.time()      # от этого момента считаем «2 мин не на главном» (загрузка не в счёт)
            self.restarts = 0

    def _restart_game(self, reason):
        self.total += 1
        self.restarts += 1
        if self.restarts > self.MAX_GAME_RESTARTS:
            self.restart_emulator(f"{self.restarts - 1} перезапусков игры подряд не помогли")
            return
        restart_game(f"{reason} (попытка {self.restarts}/{self.MAX_GAME_RESTARTS})")
        self.game_started()

    def restart_emulator(self, reason):
        log(f"Перезапуск окна BlueStacks: {reason}")
        self.total += 1
        kill_emulator()
        time.sleep(8)
        connect()
        launch_game()
        self.restarts = 0
        self.game_started()

    def check(self, raw_focus, pkg):
        """-> True, если что-то чинили (основному циклу стоит пропустить итерацию)."""
        if not self.enabled:
            return False
        # 1. эмулятор недоступен
        if not raw_focus.strip():
            self.adb_fail += 1
            if not getattr(self, "adb_lost_since", 0):
                self.adb_lost_since = time.time()
            if self.adb_fail >= 5:
                global device
                online = online_devices()
                # тот же эмулятор может отвечать по другому адресу (127.0.0.1:5555 <-> emulator-5554)
                port = read_instances().get(INSTANCE, {}).get("port", 0)
                alt = [d for d in device_candidates(port) if d in online and d != device] if port else []
                if device not in online and alt:
                    log(f"ADB: переключаюсь на {alt[0]}")
                    device = alt[0]
                    self.adb_fail, self.adb_lost_since = 0, 0
                    return False
                if device not in online:
                    # при загрузке Android связь ADB ненадолго пропадает — сначала переподключаемся,
                    # окно перезапускаем, только если связи нет ADB_LOST_SEC подряд и процесс окна жив/мёртв — всё равно
                    lost = time.time() - self.adb_lost_since
                    # пока игра не загрузилась (Android ещё стартует) — ждём весь тайм-аут загрузки, а не 90 с:
                    # убитое на загрузке окно в следующий раз грузится ещё дольше (проверка диска) — круг
                    limit = ADB_LOST_SEC if self.loaded else max(ADB_LOST_SEC, self.LOAD_TIMEOUT)
                    if lost < limit:
                        if self.adb_fail % 5 == 0:
                            for d in device_candidates(port) if port else [device]:
                                subprocess.run([ADB, "connect", d], capture_output=True, timeout=10,
                                               creationflags=NO_WINDOW)
                            log(f"ADB: связь пропала ({int(lost)} с) — переподключаюсь")
                        return False
                    log(f"BlueStacks не отвечает по ADB {int(lost)} с (окно закрыто или вылетело)")
                    self.adb_fail, self.adb_lost_since = 0, 0
                    self.restart_emulator("эмулятор недоступен")
                    return True
            return False
        self.adb_fail, self.adb_lost_since = 0, 0
        # 2. системное окно о падении/зависании
        if re.search(r"Application (Error|Not Responding)|Не отвечает|остановлено", raw_focus):
            log(f"Android сообщает о сбое: {raw_focus.strip()[-80:]}")
            shell("input keyevent 4")
            self._restart_game("игра упала")
            return True
        # 3. процесс игры исчез
        if pkg != PACKAGE and time.time() - self.load_started > 25 and not game_running():
            self._restart_game("процесс игры не запущен (вылет)")
            return True
        # 4. загрузка: окно «обновить клиент», таймаут и застывший экран
        if not self.loaded and pkg == PACKAGE:
            if press_update(grab(), "Загрузка"):
                # скачивание и перезапуск клиента: таймаут загрузки и «застывший экран» отодвигаем
                self.load_started = time.time() + UPDATE_EXTRA - self.LOAD_TIMEOUT
                self.last_sig, self.static_since = None, time.time() + UPDATE_EXTRA
                return True
            if time.time() - self.load_started > self.LOAD_TIMEOUT:
                # идёт скачивание ресурсов: экран загрузки на месте и картинка (полоса) меняется — ждём дальше,
                # но не дольше LOAD_MAX_SEC; застывший экран ловит проверка ниже (FREEZE_SEC)
                lf = grab()
                if (lf is not None and is_loading_screen(lf) and time.time() - self.static_since < self.FREEZE_SEC
                        and time.time() - self.load_started < LOAD_MAX_SEC):
                    if time.time() - getattr(self, "dl_logged", 0) > 120:
                        self.dl_logged = time.time()
                        log(f"Загрузка идёт уже {int(time.time() - self.load_started)} с (скачивание?) — жду")
                else:
                    self._restart_game(f"игра не загрузилась за {int(time.time() - self.load_started)} с")
                    return True
            fr = grab()
            if fr:
                if HERE not in sys.path:
                    sys.path.insert(0, HERE)
                import wor_arena
                sig = wor_arena.signature(fr)
                if self.last_sig is not None and wor_arena.sig_diff(sig, self.last_sig) < wor_arena.STATIC_DIFF:
                    if time.time() - self.static_since > self.FREEZE_SEC:
                        self._restart_game(f"экран загрузки не меняется {self.FREEZE_SEC} с")
                        return True
                else:
                    self.static_since = time.time()
                self.last_sig = sig
        return False


WD = None
ARENA_LEAVE_MIN = 0         # >0 — нет противников и до обновления дольше N мин: уйти (окна арены по кругу)
ARENA_RUN = 0               # >0 — столько боёв в этот заход (--arena-run), без учёта дневного счётчика
ARENA_FIGHTS = 1           # боёв на арене за игровые сутки (--arena-fights), 0 = без ограничения
LOAD_MAX_SEC = 20 * 60      # загрузка с движущейся полосой (скачивание ресурсов) — ждём не дольше
ADB_LOST_SEC = 90           # связь ADB пропала: столько секунд пробуем переподключиться, потом перезапуск окна
STAGE_STUCK_SEC = 120       # после этапа 2 мин не можем выйти на главный экран -> этап сорвался:
                             # 1-й раз — перезапуск окна и повтор этапа, 2-й — перезапуск игры и пропуск этапа
STAGE_NAMES = {"mine": "Рудник", "guild": "Гильдия", "daily": "Ежедневка", "raid": "Рейд",
               "rewards": "Награды", "arena": "Арена", "retry": "Повторный заход",
               "quests": "Задания и пропуска", None: "Вход в игру"}
PASS_EXIT_SEC = 150         # после пропусков: не вышли на главный за 2,5 мин -> закрыть окно, к следующему
STUCK_OFF_MAIN_SEC = 20    # столько секунд НЕПОДВИЖНОГО экрана (не главный, без окон) -> «назад».
                            # Бои и рейды не считаются: там картинка всё время меняется и отсчёт сбрасывается.
MACRO_LOGS = os.path.join(os.path.dirname(BS_CONF), "Engine", "UserData", "InputMapper", "UserScripts",
                          "MacroLogs.json")
MACRO_MAX_SEC = 40 * 60     # макрос дольше этого — считаем законченным


def macro_finished_since(t0):
    """True, если в журнале макросов BlueStacks есть завершение макроса в этом окне после момента t0."""
    try:
        logs = json.load(open(MACRO_LOGS, encoding="utf-8-sig")).get("Logs", [])
    except (OSError, ValueError):
        return False
    for e in logs:
        if e.get("Source") != WINDOW_TITLE or e.get("Status") == 0:
            continue
        try:
            ts = datetime.datetime.strptime(e.get("Timestamp", ""), "%Y%m%dT%H%M%S").timestamp()
        except ValueError:
            continue
        if ts >= t0 - 2:
            return True
    return False


def run(a):
    global WD
    if HERE not in sys.path:
        sys.path.insert(0, HERE)          # python -I не добавляет папку скрипта — для wor_arena и др.
    connect()
    wd = WD = Watchdog(enabled=not a.no_launch)
    if not a.no_launch and current_focus()[0] != PACKAGE:
        launch_game()
        wd.game_started()
    elif current_focus()[0] == PACKAGE:
        wd.game_started()   # игра уже открыта — проверим, что дойдёт до главного экрана

    # порядок: [макрос в начале] -> mine -> guild -> daily -> raid -> arena -> quests -> retry
    #          -> [макрос в конце] -> done
    global MACRO_KEY
    MACRO_KEY = 0x6F + int(a.macro_key.upper().lstrip("F"))     # F1=0x70 ... F12=0x7B
    macro_at_start = a.macro and a.macro_when == "start"
    macro_at_end = a.macro and a.macro_when == "end"
    stage = "macro" if macro_at_start else "mine"
    after_macro = "mine" if macro_at_start else "finish"
    macro_t0 = 0.0
    off_main_since, stuck_backs, last_sig = 0.0, 0, None
    macro_running = False         # после F12 — режим "не мешать макросу"
    main_streak = 0               # с какого момента главный экран без окон
    last_clean = None             # последний экран без окон: 'main' / 'other'
    arrived_at = 0.0              # когда пришли на главный экран (или закрыли окно на нём)
    skipped_logged = False
    t_end = time.time() + a.duration if a.duration else None
    # защита от срывов этапа: этап, после которого игра упала или застряла не на главном экране,
    # 1-й раз повторяем (после перезапуска), 2-й раз — пропускаем
    last_ran = None               # последний запущенный этап
    fails = {}                    # этап -> сколько раз сорвался
    last_main_at = time.time()    # когда последний раз видели главный экран
    seen_restarts = wd.total

    def stage_failed(cur):
        """Учесть срыв этапа last_ran -> (с какого этапа продолжать, повтор ли это)."""
        n = fails.get(last_ran, 0) + 1
        fails[last_ran] = n
        name = STAGE_NAMES.get(last_ran, last_ran)
        if n == 1 or last_ran is None:
            log(f"Этап «{name}» сорвался — после перезапуска повторяю его")
            return (last_ran or cur), True
        log(f"Этап «{name}» сорвался повторно ({n}-й раз) — пропускаю, иду дальше")
        return cur, False

    while not t_end or time.time() < t_end:
        raw = focus_raw()
        m = re.search(r"u0 ([\w.]+)/([\w.$]+)", raw)
        pkg, act = (m.group(1), m.group(2)) if m else ("", "")

        if wd.check(raw, pkg):
            if stage == "wait_macro":
                macro_running = False      # игра перезапущена — макрос сбился, ждать его нет смысла
                stage = after_macro
            elif wd.total != seen_restarts and stage != "done" and last_ran is not None:
                # игра упала / перезапущена после этапа last_ran: 1-й раз повторяем его, 2-й — пропускаем
                stage, _ = stage_failed(stage)
            seen_restarts = wd.total
            main_streak = 0; last_clean = None; last_main_at = time.time()
            off_main_since, stuck_backs = 0.0, 0
            time.sleep(5)
            continue

        if pkg in ("com.google.android.gms", "com.android.vending"):
            log(f"Окно {act.split('.')[-1]} ({pkg}) -> {close_native_popup()}")
            time.sleep(AFTER_TAP); continue

        if pkg == PACKAGE:
            fr = grab()
            kind, info = analyze(fr) if fr else (None, None)
            now = time.time()

            if kind in ("text", "x", "main"):
                wd.mark_loaded()
            if kind in ("text", "x"):
                main_streak = 0
                allowed = (not macro_running) or (now - arrived_at <= AD_WINDOW_SEC)
                if not allowed:
                    if not skipped_logged:
                        log("Окно не на главном экране — это макрос, не трогаю")
                        skipped_logged = True
                    time.sleep(POLL); continue
                if kind == "text":
                    log(f"Реклама: надпись снизу -> тап ({info[0]},{info[1]})")
                    tap(*fr.to_screen(info[0], info[1]), "надпись")
                else:
                    log(f"Реклама: крестик -> тап ({int(info[0])},{int(info[1])}, размер {info[2]})")
                    tap(*fr.to_screen(info[0], info[1]), "крестик")
                arrived_at = time.time()  # за этим окном может прийти следующее
                time.sleep(AFTER_TAP); continue

            if kind == "main":
                if last_clean != "main":
                    arrived_at = now       # пришли на главный экран
                    skipped_logged = False
                    if macro_running:
                        log("Главный экран — слежу за рекламой")
                last_clean = "main"
                if not main_streak:
                    main_streak = now
                last_main_at = now
                # ---- этапы: рудник -> гильдия -> рейд -> [макрос F12 -> ждём конец] -> арена -> задания ----
                if stage != "done" and now - main_streak >= MAIN_STABLE_SEC:
                    if stage in STAGE_NAMES:
                        last_ran = stage
                    if stage == "mine":
                        run_promo()                # сразу после входа: промокоды с канала -> награда на почту
                        if not a.no_mine:
                            run_tasks(("mine",))
                        stage = "guild"
                    elif stage == "guild":
                        if not a.no_guild:
                            run_tasks(("guild",))
                            run_titans()           # Руины титанов: раз в неделю (сброс в понедельник), иначе сразу пропуск
                        stage = "daily"
                    elif stage == "daily":
                        if not a.no_daily:
                            run_daily()
                        stage = "raid"
                    elif stage == "raid":
                        if not a.no_raid:
                            run_raid()
                            run_conquest()         # «Отважное завоевание»: раз в день смотрим, есть ли событие
                        stage = "rewards"
                    elif stage == "rewards":
                        # награды по значкам: Пантеон, пристань, почта, гильдия, Оракул, друзья, автосбор
                        if not a.no_quests:
                            run_quests(final=False)
                        stage = "arena"
                    elif stage == "macro":
                        log(f"Макрос: жму {a.macro_key.upper()} "
                            f"({'сразу после входа' if after_macro == 'mine' else 'в конце цикла'})")
                        if press_macro_key():
                            macro_t0, macro_running = time.time(), True
                            stage = "wait_macro"
                        else:
                            stage = after_macro
                    elif stage == "wait_macro":
                        if macro_finished_since(macro_t0) or now - macro_t0 > MACRO_MAX_SEC:
                            log(f"Макрос закончился ({int((now - macro_t0) / 60)} мин)")
                            macro_running = False
                            stage = after_macro
                        else:
                            time.sleep(POLL); continue
                    elif stage == "arena":
                        if not a.no_arena:
                            run_arena()            # не получилась — просто идём дальше
                        stage = "retry"
                    elif stage == "quests":
                        # в самом конце: пропуска и «Задания» — собрать всё, что набежало за день
                        if not a.no_quests:
                            run_quests(final=True)
                        if not a.no_daily:
                            run_daily(("passes",))     # пропуска — последними
                        # защита: обучение по новому сезону пропуска может не выпустить на главный экран
                        if not ensure_main(timeout=PASS_EXIT_SEC):
                            log(f"Пропуск: за {PASS_EXIT_SEC // 60} мин не вернулись на главный экран — "
                                f"закрываю окно, перехожу к следующему")
                            if a.exit_when_done:
                                log("ЦИКЛ ЗАВЕРШЁН (без пропусков)")   # GUI: окно пройдено, не перезапускать
                                kill_emulator()
                                return
                        stage = "macro" if macro_at_end else "finish"
                        macro_at_end = False
                    elif stage == "retry":
                        # второй заход по тому, что сорвалось (сделанное за день задачи пропускают сами)
                        log("Повторный заход по несделанным задачам")
                        if not a.no_mine:
                            run_tasks(("mine",))
                        if not a.no_guild:
                            run_tasks(("guild",))
                        if not a.no_daily:
                            run_daily()
                        if not a.no_raid:
                            run_raid()
                        stage = "quests"
                    elif stage == "finish":
                        stage = "done"
                        # промокоды, что не удалось ввести после входа (окно перекрыл баннер и т.п.) — ещё раз
                        # перед выходом; если ввелись — забрать награду с почты
                        try:
                            if HERE not in sys.path:
                                sys.path.insert(0, HERE)
                            import wor_promo
                            if wor_promo.pending_for(INSTANCE or "default"):
                                log("Промокоды: не введены после входа — пробую перед выходом")
                                run_promo()
                                if not wor_promo.pending_for(INSTANCE or "default") and not a.no_quests:
                                    run_quests(final=False)        # почта с наградой за код
                        except Exception as e:
                            log(f"Промокоды: ошибка {e!r}")
                        if a.exit_when_done:
                            log("ЦИКЛ ЗАВЕРШЁН")
                            if a.close_window:
                                log(f"Закрываю окно «{WINDOW_TITLE}»")
                                kill_emulator()
                            return
                        log("Цикл завершён. Дальше только слежу за рекламой и вылетами.")
                    main_streak = 0; last_clean = None; last_main_at = time.time()
                    continue
            else:
                main_streak = 0
                if kind is None and fr:
                    last_clean = "other"
                # застряли не на главном экране (задача вышла не туда, подвисание) — выбираемся сами
                # 2 мин не можем выйти на главный экран (кнопка «Назад» не помогает) — этап сорвался
                if (wd.loaded and not macro_running and stage != "done"
                        and now - max(last_main_at, getattr(wd, "loaded_at", 0)) > STAGE_STUCK_SEC):
                    log(f"{STAGE_STUCK_SEC // 60} мин не можем вернуться на главный экран")
                    stage, again = stage_failed(stage)
                    if again:
                        wd.restart_emulator("бот застрял")          # 1-й раз — перезапуск окна
                    else:
                        wd._restart_game("бот застрял повторно")   # 2-й раз — перезапуск игры
                    seen_restarts = wd.total
                    main_streak = 0; last_clean = None; last_main_at = time.time()
                    off_main_since, stuck_backs = 0.0, 0
                    time.sleep(5)
                    continue
                if (kind is None and (wd.loaded or now - wd.load_started > 60)
                        and not macro_running and stage != "done" and not (fr and is_loading_screen(fr))):
                    # бой/рейд/загрузка — картинка движется: это не застревание, отсчёт заново
                    import wor_arena
                    sig = wor_arena.signature(fr) if fr else None
                    if sig and last_sig and wor_arena.sig_diff(sig, last_sig) >= wor_arena.STATIC_DIFF:
                        off_main_since, stuck_backs = 0.0, 0
                    last_sig = sig
                    if not off_main_since:
                        off_main_since = now
                    elif now - off_main_since > STUCK_OFF_MAIN_SEC:
                        stuck_backs += 1
                        log(f"Экран не главный и не меняется {int(now - off_main_since)} с — "
                            f"назад (попытка {stuck_backs})")
                        go_back(stuck_backs)
                        off_main_since = time.time() - STUCK_OFF_MAIN_SEC + 6   # следующая попытка через 6 с
                else:
                    off_main_since, stuck_backs = 0.0, 0
            if kind == "main":
                off_main_since, stuck_backs = 0.0, 0
        elif pkg and not a.no_launch and "launcher" in pkg.lower() and time.time() - wd.load_started > 15:
            log("Игры нет на экране (свернулась?) — открываю снова")
            launch_game()
            wd.game_started()
            if stage == "wait_macro":
                macro_running = False
                stage = after_macro
            main_streak = 0; last_clean = None
            time.sleep(10)

        time.sleep(POLL)


def ensure_main(timeout=420):
    """Для режимов «Только …»: открыть игру (если закрыта), закрыть рекламу и дождаться
    главного экрана, стабильного MAIN_STABLE_SEC секунд. -> True/False."""
    t_end = time.time() + timeout
    launched_at = 0.0
    stable = 0.0
    backs = 0
    while time.time() < t_end:
        pkg, act = current_focus()
        if pkg in ("com.google.android.gms", "com.android.vending"):
            log(f"Окно {act.split('.')[-1]} -> {close_native_popup()}")
            time.sleep(AFTER_TAP); continue
        if pkg != PACKAGE:
            # процесс игры жив (заставка/загрузка ещё без фокуса) — не перезапускаем поверх, ждём до 2 мин
            running = game_running()
            if (not running and time.time() - launched_at > 30) or (running and time.time() - launched_at > 120):
                launch_game()
                launched_at = time.time()
            time.sleep(3); continue
        fr = grab()
        kind, info = analyze(fr) if fr else (None, None)
        if kind == "text":
            tap(*fr.to_screen(info[0], info[1]), "надпись"); stable = 0
            time.sleep(AFTER_TAP); continue
        if kind == "x":
            tap(*fr.to_screen(info[0], info[1]), "крестик"); stable = 0
            time.sleep(AFTER_TAP); continue
        if kind == "main":
            stable = stable or time.time()
            if time.time() - stable >= MAIN_STABLE_SEC:
                return True
        else:
            stable = 0
            if kind is None and press_update(fr, "Запуск игры"):
                t_end = max(t_end, time.time() + UPDATE_EXTRA)   # ждём скачивание и перезапуск клиента
                launched_at = time.time() + UPDATE_EXTRA - 120    # и не жмём «назад» всё это время
                time.sleep(5); continue
            # игра открыта, но не на главном экране (давно запущена) — назад
            if launched_at == 0 or time.time() - launched_at > 120:
                backs += 1
                go_back(backs)
                time.sleep(3); continue
        time.sleep(POLL)
    return False


def run_arena():
    """Своя задача "Арена" (wor_arena.py): бои по правилам, затем возврат на главный экран."""
    try:
        if HERE not in sys.path:
            sys.path.insert(0, HERE)   # python -I не добавляет папку скрипта
        import wor_arena
        ar = wor_arena.Arena(sys.modules[__name__], fights=ARENA_FIGHTS)
        ar.run_limit = ARENA_RUN
        ar.leave_after = ARENA_LEAVE_MIN * 60
        n = ar.run()
        log(f"Арена: проведено боёв в этот заход: {n}")
        if ar.deferred:
            log(f"Арена: ОТЛОЖЕНО (сыграно {n}) — вернусь после других окон")
        elif getattr(ar, "failed", False):
            log(f"Арена: СБОЙ (сыграно {n}) — окно вернётся в очередь")
        if ar.results:
            summary = f"Арена {WINDOW_TITLE or INSTANCE}: {ar.tally()}"
            log("ИТОГ " + summary)      # в Telegram отдельно не шлём: счёт арены идёт в общую таблицу
        if ar.stuck:
            log("Арена: экран застыл — возвращаюсь на главный экран (без перезапуска игры)")
            ar.close()
    except Exception as e:  # задача не должна ронять бота
        log(f"Арена: ошибка {e!r}")


def run_raid(dry=False):
    """Своя задача "Рейд для снаряжения III" (wor_raid.py): 5 быстрых зачисток раз в день."""
    try:
        if HERE not in sys.path:
            sys.path.insert(0, HERE)
        import wor_raid
        wor_raid.Raid(sys.modules[__name__], dry=dry).run()
    except Exception as e:
        log(f"Рейд: ошибка {e!r}")


def run_conquest():
    """Событие «Отважное завоевание» (wor_conquest.py): 250 быстрых зачисток в рейде; потом неделю не проверяем."""
    try:
        if HERE not in sys.path:
            sys.path.insert(0, HERE)
        import wor_conquest
        wor_conquest.Conquest(sys.modules[__name__]).run()
    except Exception as e:
        log(f"Завоевание: ошибка {e!r}")


def run_tasks(which):
    """Свои задачи вместо макроса (wor_tasks.py): рудник, гильдия."""
    try:
        if HERE not in sys.path:
            sys.path.insert(0, HERE)
        import wor_tasks
        wor_tasks.Tasks(sys.modules[__name__]).run(which)
    except Exception as e:
        log(f"Задачи {which}: ошибка {e!r}")


def run_titans():
    """Гильдия → Руины титанов (раз в неделю, после сброса в понедельник)."""
    try:
        if HERE not in sys.path:
            sys.path.insert(0, HERE)
        import wor_titans
        wor_titans.Titans(sys.modules[__name__]).run()
    except Exception as e:
        log(f"Руины титанов: ошибка {e!r}")


def run_promo():
    """Профиль -> Настройки -> «Выкупить код»: ввести подтверждённые промокоды (награда придёт на почту)."""
    try:
        if HERE not in sys.path:
            sys.path.insert(0, HERE)
        import wor_promo
        wor_promo.sync(log)                        # канал читается раз в сутки (общий для всех окон)
        todo = wor_promo.pending_for(INSTANCE or "default")
        if todo:
            log("Выкуп кодов: " + ", ".join(todo))
            global PROMO_MAIL
            PROMO_MAIL = True                          # «Награды» откроют почту даже без значка
            wor_promo.redeem(sys.modules[__name__])
            ensure_main(timeout=60)
    except Exception as e:
        log(f"Промокоды: ошибка {e!r}")


def run_daily(which=None):
    """Остальная «Ежедневка» (wor_daily.py): прилив, энергия, друзья, пропуска, чёрный рынок, магазины."""
    try:
        if HERE not in sys.path:
            sys.path.insert(0, HERE)
        import wor_daily
        d = wor_daily.Daily(sys.modules[__name__])
        d.run(which) if which else d.run()
    except Exception as e:
        log(f"Ежедневка: ошибка {e!r}")


def run_quests(final=True):
    """Награды по значкам (wor_quests.py). final=False — всё, кроме пропусков и «Заданий»
    (Пантеон, пристань, почта, гильдия, Оракул, друзья, автосбор); final=True — пропуска и «Задания» в конце."""
    try:
        if HERE not in sys.path:
            sys.path.insert(0, HERE)
        import wor_quests
        wor_quests.Quests(sys.modules[__name__]).run(final=final)
    except Exception as e:
        log(f"Задания: ошибка {e!r}")


def selftest(paths):
    """python wor_bot.py --test shot1.png shot2.png ... — проверка детекторов на скриншотах."""
    for p in paths:
        t = time.time(); fr = png_read(p); t1 = time.time()
        kind, info = analyze(fr)
        print(f"{os.path.basename(p)}: {kind} {info if info else ''}  ({time.time() - t1:.2f}s)")


def main():
    global DRY, ARENA_FIGHTS, ARENA_RUN, ARENA_LEAVE_MIN, GAME_WINDOW
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-macro", action="store_true", help="(по умолчанию макрос и так выключен)")
    ap.add_argument("--macro", action="store_true", help="запускать записанный макрос BlueStacks")
    ap.add_argument("--macro-key", default="F12", help="клавиша макроса: F1..F12")
    ap.add_argument("--macro-when", default="end", choices=["start", "end"],
                    help="start — сразу после входа в игру, end — в конце цикла")
    ap.add_argument("--no-mine", action="store_true", help="не собирать рудник")
    ap.add_argument("--no-guild", action="store_true", help="не делать гильдию (дракон, задания гильдии)")
    ap.add_argument("--no-launch", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--snap", action="store_true")
    ap.add_argument("--duration", type=int, default=0)
    ap.add_argument("--exit-when-done", action="store_true", help="выйти после полного цикла")
    ap.add_argument("--close-window", action="store_true", help="с --exit-when-done: закрыть окно BlueStacks")
    ap.add_argument("--test", nargs="+")
    ap.add_argument("--instance", help="Pie64, Pie64_1, ... (по умолчанию — запущенный)")
    ap.add_argument("--no-arena", action="store_true", help="не делать бои на арене")
    ap.add_argument("--arena-fights", type=int, default=1, help="боёв на арене за сутки, 0 — без ограничения")
    ap.add_argument("--arena-run", type=int, default=0,
                    help="боёв в этот заход (поверх уже сыгранных за сутки); итог побед/поражений в лог и Telegram")
    ap.add_argument("--arena-leave-min", type=int, default=0,
                    help="нет противников и до бесплатного обновления дольше N мин — выйти (окна по кругу)")
    ap.add_argument("--game-window", default="normal", choices=["normal", "minimize", "hide"],
                    help="окно BlueStacks во время работы: как есть / свернуть / скрыть")
    ap.add_argument("--arena-only", action="store_true", help="только арена (игра уже открыта)")
    ap.add_argument("--no-raid", action="store_true", help="не делать рейд для снаряжения")
    ap.add_argument("--no-quests", action="store_true", help="не собирать награды в «Заданиях»")
    ap.add_argument("--no-daily", action="store_true", help="без прилива/энергии/друзей/пропусков/рынка/магазинов")
    ap.add_argument("--only", help="только эти задачи через запятую: mine,guild,tide,energy,friends,"
                                   "passes,market,shops,raid,arena,quests (игра на главном экране)")
    ap.add_argument("--quests-only", action="store_true", help="только «Задания → Получить все»")
    ap.add_argument("--raid-only", action="store_true", help="только рейд (игра на главном экране)")
    ap.add_argument("--raid-check", action="store_true", help="с --raid-only: пройти экраны, но нажать «Отмена»")
    a = ap.parse_args()
    DRY = a.dry_run
    ARENA_FIGHTS = max(0, a.arena_fights)
    ARENA_RUN = max(0, a.arena_run)
    ARENA_LEAVE_MIN = max(0, a.arena_leave_min)
    GAME_WINDOW = a.game_window
    if a.instance:
        global INSTANCE
        INSTANCE = a.instance

    if a.test:
        return selftest(a.test)
    if a.arena_only:
        connect()
        run_arena()
        return
    if a.raid_only:
        connect()
        run_raid(dry=a.raid_check)
        return
    if a.only:
        if HERE not in sys.path:
            sys.path.insert(0, HERE)
        connect()
        on_arena = False
        if a.only.split(",")[0].strip() == "arena":
            # уже стоим в списке арены — не выходим на главный экран, бьём сразу
            try:
                import wor_arena
                fr = grab()
                on_arena = bool(fr) and wor_arena.Arena.is_arena_list(None, fr)
            except Exception:
                on_arena = False
        if not on_arena and not ensure_main():
            log("Не удалось дойти до главного экрана игры — задачи не выполнены")
            if a.exit_when_done and a.close_window:
                log(f"Закрываю окно «{WINDOW_TITLE}»")       # зависшее окно не оставляем открытым
                kill_emulator()
            return
        for t in [x.strip() for x in a.only.split(",") if x.strip()]:
            if t in ("mine", "guild"):
                run_tasks((t,))
            elif t in ("tide", "energy", "friends", "passes", "market", "shops"):
                run_daily((t,))
            elif t == "raid":
                run_raid()
            elif t == "conquest":
                run_conquest()
            elif t == "conquest_claim":
                import wor_conquest
                wor_conquest.Conquest(sys.modules[__name__]).claim_now()
            elif t == "arena":
                run_arena()
            elif t == "quests":
                run_quests(final=True)
            elif t == "rewards":
                run_quests(final=False)
            elif t == "titans":
                run_titans()
            elif t == "promo":
                run_promo()
            else:
                log(f"неизвестная задача: {t}")
            time.sleep(2)
            ensure_main(timeout=120)      # реклама после задачи / перед следующей
        log("Готово: задачи выполнены, реклама закрыта")
        if a.exit_when_done and a.close_window:
            log(f"Закрываю окно «{WINDOW_TITLE}»")
            kill_emulator()
        return
    if a.quests_only:
        connect()
        run_quests()
        return
    if a.snap:
        connect()
        os.makedirs(SHOTS_DIR, exist_ok=True)
        p = os.path.join(SHOTS_DIR, time.strftime("shot_%Y%m%d_%H%M%S.png"))
        data = adb("exec-out", "screencap", "-p", binary=True)
        open(p, "wb").write(data)
        log(f"Скриншот: {p}")
        return
    try:
        run(a)
    except KeyboardInterrupt:
        pass
    log("Остановлено")


if __name__ == "__main__":
    main()
