"""Сбор наград по значкам-подаркам на главном экране (после арены, в конце цикла).

Значок награды — красный квадратик с белым подарком; простая красная/оранжевая точка — НЕ награда.
Маршрут снят вживую (Facebook, 12.11.2026):
  * Задания        — вкладки Ежедн./Еженед./Ежемес. -> «Получить все» (если активна, золотая);
                     «Испытания» (подписки VK/YouTube...) не трогаем;
  * меню ≡ -> Почта — «Получить все» (окно наград появляется через 3–5 с) -> «Удалить прочтенные»;
                     «Центр игрока» (веб-страница с пополнениями) не трогаем;
  * Гильдия        — «Задания гильдии» -> золотые «Получить»;
  * Испытание Оракула — «Забытый дворец» -> личные награды со значком;
  * Пропуск (баннер) — вкладки со значком слева -> «Получить все»
                     (НИКОГДА не «Купить ур.» и не «Улучшить пропуск»);
  * Друзья         — «Помощь друзей» -> сундучки «Ежедн. очки»;
  * автосбор (шатёр в центре) — «Награды автосбора».
Никогда не трогаем: «Магазин» (внизу слева — покупки за деньги) и «События».
"""
import time

BACK_ARROW = (30, 22)
QUESTS_BTN = (537, 470)

# значок на главном экране (центр) -> что делать
MAIN_BADGES = {
    "quests": (551, 449),
    "guild": (478, 450),
    "menu": (705, 42),
    "oracle": (848, 23),
    "pass": (779, 24),
    "friends": (61, 183),
}
SCENE = (150, 60, 650, 420)      # значки в самой сцене (шатёр автосбора и т.п.) — положение зависит от прокрутки
NEVER = {"shop": (73, 430), "events": (920, 24)}
# Ряд значков справа вверху (пропуск, Оракул, «События») стоит то на y≈50, то на y≈150 —
# когда игра показывает баннер вверху справа («Повышение шанса» и т.п.). Узнаём по «Событиям».
ICONS_DY = 100
_EVENTS_RGB = (93, 102, 75)            # средний цвет зелёной иконки «События»


import os as _os

# Баннеры бывают разной высоты, поэтому ряд значков сдвигается на разное расстояние.
# Ищем саму картинку «Событий» (образец templates\events_icon.rgb) по вертикали в правом верхнем углу.
EVENTS_BOX = (888, 26, 922, 62)        # иконка «События» без баннера (значки наверху)
EVENTS_FILE = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "templates", "events_icon.rgb")
EVENTS_MAX_DY = 230                    # дальше вниз значки не уезжают
EVENTS_MATCH = 30                      # средняя разница каналов: меньше — это «События»
_events_tpl = []


def save_events_icon(fr):
    """Записать образец иконки «События» с главного экрана без баннера."""
    x1, y1, x2, y2 = EVENTS_BOX
    data = bytearray()
    for y in range(y1, y2):
        for x in range(x1, x2):
            data += bytes(fr.rgb(x, y))
    _os.makedirs(_os.path.dirname(EVENTS_FILE), exist_ok=True)
    with open(EVENTS_FILE, "wb") as f:
        f.write(bytes(data))
    _events_tpl.clear()


def find_events_dy(fr, step=2):
    """-> (сдвиг значков вниз, разница с образцом) или (None, 255), если образца нет."""
    if not _events_tpl:
        try:
            _events_tpl.append(open(EVENTS_FILE, "rb").read())
        except OSError:
            return None, 255.0
    ref = _events_tpl[0]
    x1, y1, x2, y2 = EVENTS_BOX
    w = x2 - x1

    def diff(dy, s):
        tot = n = 0
        for y in range(y1, y2, s):
            for x in range(x1, x2, s):
                i = ((y - y1) * w + (x - x1)) * 3
                r, g, b = fr.rgb(x, y + dy)
                tot += abs(r - ref[i]) + abs(g - ref[i + 1]) + abs(b - ref[i + 2])
                n += 3
        return tot / n
    coarse = min(range(0, EVENTS_MAX_DY + 1, step * 2), key=lambda d: diff(d, 4))   # грубо
    best = min(range(max(0, coarse - 4), min(EVENTS_MAX_DY, coarse + 4) + 1), key=lambda d: diff(d, 2))
    return best, diff(best, 2)


def icons_dy(fr):
    """-> сдвиг правого верхнего ряда значков вниз (0 — значки наверху, без баннера)."""
    if fr is None:
        return 0
    dy, d = find_events_dy(fr)
    if dy is not None and d < EVENTS_MATCH:
        return dy
    # запасной способ (как раньше): только два положения — наверху или на ICONS_DY ниже

    def dist(box):
        x1, y1, x2, y2 = box
        px = [fr.rgb(x, y) for y in range(y1, y2, 4) for x in range(x1, x2, 4)]
        return sum(abs(sum(p[i] for p in px) / len(px) - _EVENTS_RGB[i]) for i in range(3))
    return ICONS_DY if dist((885, 130, 925, 170)) < dist((885, 30, 925, 70)) else 0


def shifted_badges(dy):
    """Значки главного экрана с учётом сдвига правого верхнего ряда."""
    out = dict(MAIN_BADGES)
    if dy:
        out["oracle"] = (MAIN_BADGES["oracle"][0], MAIN_BADGES["oracle"][1] + dy)
        out["pass"] = (MAIN_BADGES["pass"][0], MAIN_BADGES["pass"][1] + dy)
    return out


def _red(r, g, b):
    return r > 190 and g < 95 and b < 95


def big_red_emblem(fr, x, y):
    """Не значок-подарок, а крупная красная эмблема здания (напр. «Чертоги иллюзий Малрика» в сцене):
    у подарка красное кончается в ~12 px от центра, у эмблемы продолжается дальше (+28 против 0..7)."""
    def red_in(r):
        return sum(1 for yy in range(max(0, y - r), min(540, y + r)) for xx in range(max(0, x - r), min(960, x + r))
                   if _red(*fr.rgb(xx, yy)))
    return red_in(22) - red_in(12) > 15


def _red_loose(r, g, b):
    # мелкие значки (у личных наград Оракула) внутри темнее — только для таких мест, в сцене даёт ложные
    return r > 150 and r > g + 70 and r > b + 70


def _white(r, g, b):
    return r > 200 and g > 190 and b > 190


def find_gifts(fr, box=(0, 0, 960, 540), loose=False):
    """Значки-подарки (красный квадратик ~13px с белым рисунком) -> [(x, y)] центров.
    loose — для мелких значков (Оракул): мягче цвет и меньше точек."""
    x1, y1, x2, y2 = box
    red = _red_loose if loose else _red
    need = 30 if loose else 40
    seen, out = set(), []
    for y in range(y1, y2, 2):
        for x in range(x1, x2, 2):
            if (x // 14, y // 14) in seen or not red(*fr.rgb(x, y)):
                continue
            ax, ay = max(0, x - 9), max(0, y - 9)
            rs = [(i, j) for j in range(ay, min(540, ay + 18)) for i in range(ax, min(960, ax + 18))
                  if red(*fr.rgb(i, j))]
            if len(rs) < need:
                continue
            cx = sum(i for i, _ in rs) // len(rs)
            cy = sum(j for _, j in rs) // len(rs)
            wh = sum(1 for j in range(cy - 5, cy + 6) for i in range(cx - 5, cx + 6)
                     if 0 <= i < 960 and 0 <= j < 540 and _white(*fr.rgb(i, j)))
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    seen.add((cx // 14 + dx, cy // 14 + dy))
            if wh >= 6 and not any(abs(cx - a) < 12 and abs(cy - b) < 12 for a, b in out):
                out.append((cx, cy))
    return out


def count(fr, box, pred, step=2):
    x1, y1, x2, y2 = box
    return sum(1 for y in range(y1, y2, step) for x in range(x1, x2, step) if pred(*fr.rgb(x, y)))


def gold(r, g, b):
    return r > 190 and g > 120 and b < 100


def blue(r, g, b):
    return b > 150 and b > r + 40


class Quests:
    def __init__(self, bot):
        self.b = bot
        self.got = []
        self.failed = []      # разделы, где значок был, а собрать не вышло — в отчёт
        self.touched = []     # разделы, куда заходили в этот раз

    # ---------- общее ----------
    def snap(self, tag):
        """Снимок экрана в shots/ — когда что-то пошло не так (для разбора)."""
        import os
        try:
            os.makedirs(self.b.SHOTS_DIR, exist_ok=True)
            p = os.path.join(self.b.SHOTS_DIR, time.strftime("rw_%H%M%S_") +
                             f"{getattr(self.b, 'INSTANCE', '')}_{tag}.png")
            open(p, "wb").write(self.b.adb("exec-out", "screencap", "-p", binary=True))
            return os.path.basename(p)
        except Exception:
            return ""

    def grab(self):
        return self.b.grab() or (time.sleep(1.5) or self.b.grab())

    def tap(self, x, y, what, wait=3.0):
        self.b.tap(x, y, what)
        time.sleep(wait)

    def close_rewards(self, wait_first=6):
        """Окно «Поздравляем!» с «Коснитесь, чтобы закрыть» — ждём (бывает с задержкой) и закрываем."""
        t_end = time.time() + wait_first
        closed = False
        while time.time() < t_end:
            fr = self.grab()
            txt = fr and self.b.find_blue_text(fr)
            if txt:
                self.b.tap(*fr.to_screen(txt[0], txt[1]), "Коснитесь, чтобы закрыть")
                time.sleep(2)
                closed = True
                t_end = time.time() + 2       # бывает второе окно
                continue
            if closed:
                break
            time.sleep(1)
        return closed

    def back_to_main(self):
        for n in range(1, 11):
            fr = self.grab()
            if fr and self.b.is_main_screen(fr):
                return True
            if fr and self.b.notice_ok(fr):              # «Примечание» с «ОК» — «Назад» его не закрывает
                continue
            txt = fr and n % 3 == 0 and self.b.find_blue_text(fr)
            if txt:                                   # окно «Коснитесь, чтобы закрыть» мешает выйти
                self.b.tap(*fr.to_screen(txt[0], txt[1]), "Коснитесь, чтобы закрыть")
            elif n > 6:
                self.b.shell("input keyevent 4")       # упорнее: ESC
            else:
                self.b.go_back(n)
            time.sleep(2.5)
        self.b.log("Награды: не вернулись на главный экран — дальше разберётся основной цикл · снимок "
                   + self.snap("stuck"))
        return False

    # ---------- разделы ----------
    def quests(self):
        self.tap(*QUESTS_BTN, "Задания", 4)
        for name, tab in (("ежедневные", (100, 95)), ("еженедельные", (100, 162)), ("ежемесячные", (100, 228))):
            self.tap(*tab, f"Задания: {name}", 2.5)
            fr = self.grab()
            if fr and count(fr, (720, 480, 910, 508), gold) >= 400:
                self.tap(815, 493, "Получить все", 1)
                if self.close_rewards():
                    self.got.append(f"задания ({name})")
        self.tap(*BACK_ARROW, "назад", 3)

    def menu(self):
        self.tap(693, 58, "меню", 2.5)
        fr = self.grab()
        forced, self.force_mail = getattr(self, "force_mail", False), False
        if fr and (forced or find_gifts(fr, (800, 130, 880, 160))):   # значок на «Почте» (или после промокода)
            self.tap(829, 175, "Почта", 3)
            fr = self.grab()
            if fr and count(fr, (55, 422, 180, 448), gold) >= 150:
                self.tap(116, 435, "Почта: Получить все", 1)
                if self.close_rewards(wait_first=8):
                    self.got.append("почта")
            fr = self.grab()
            if fr and count(fr, (212, 422, 335, 448), blue) >= 150:
                self.tap(273, 434, "Почта: Удалить прочтенные", 2.5)
            self.tap(929, 72, "закрыть почту", 2.5)
        else:
            # значок меню бывает от «Центра игрока» (его не трогаем) — это не ошибка
            self.b.log("Меню: на «Почте» наград нет (значок меню — от других пунктов)")
            self.tap(916, 58, "закрыть меню", 2.5)
            return False
        self.tap(916, 58, "закрыть меню", 2.5)
        if forced and "почта" not in self.got:
            self.b.log("Почта: награды за промокод пока нет")
            return False

    def guild(self):
        self.tap(482, 470, "Гильдия", 4)
        self.tap(120, 236, "Задания гильдии", 3)
        for _ in range(4):
            fr = self.grab()
            hit = None
            for y in range(190, 500, 4):
                if fr and count(fr, (812, y - 8, 902, y + 8), gold, step=2) >= 200:
                    hit = y + 4
                    break
            if not hit:
                break
            self.tap(857, hit, "Получить (задание гильдии)", 1)
            if self.close_rewards():
                self.got.append("задания гильдии")
        self.tap(40, 22, "назад", 3)
        if "задания гильдии" not in self.got:
            # значок гильдии бывает и от других разделов («Взнос», магазин) — их не трогаем, это не ошибка
            self.b.log("Гильдия: в заданиях гильдии забирать нечего (значок — от других разделов)")
            return False

    def oracle(self):
        self.tap(838, 50 + icons_dy(self.grab()), "Испытание Оракула", 4)
        fr = self.grab()
        if not (fr and find_gifts(fr, (250, 100, 700, 160))):
            self.b.log(f"Оракул: значка над испытанием нет · снимок {self.snap('oracle')}")
        else:
            self.tap(355, 260, "Забытый дворец", 4)
            if not find_gifts(self.grab(), (430, 455, 960, 505), loose=True):
                self.b.log(f"Оракул: личных наград со значком нет · снимок {self.snap('oracle2')}")
            for _ in range(6):
                fr = self.grab()
                g = fr and find_gifts(fr, (430, 455, 960, 505), loose=True)
                if not g:
                    break
                gx, gy = g[0]
                self.tap(gx - 12, gy + 14, "личная награда Оракула", 1)
                if self.close_rewards():
                    self.got.append("Испытание Оракула")
                else:
                    break
        self.back_to_main()           # «назад» только пока не главный (лишнее нажатие открывает профиль)
        if "Испытание Оракула" not in self.got:
            return False              # значок есть, а личных наград со значком нет — не ошибка (снимок сохранён)

    def passes(self):
        self.tap(765, 50 + icons_dy(self.grab()), "Пропуск", 4)
        tried = set()
        for _ in range(12):
            fr = self.grab()
            # значки слева: и у заголовков пропусков (раскрывают список), и у вкладок под ними;
            # вкладку, где награды не нашлось, второй раз не жмём — берём следующую сверху
            g = [p for p in (find_gifts(fr, (170, 55, 205, 360)) if fr else []) if p[1] // 12 not in tried]
            if not g:
                break
            gx, gy = min(g, key=lambda p: p[1])
            tried.add(gy // 12)
            self.tap(90, gy + 17, "вкладка пропуска", 3)
            fr = self.grab()
            if not fr:
                continue
            # страница заданий: золотая «Получить все» справа внизу
            if count(fr, (668, 472, 862, 502), gold) >= 400:
                self.tap(765, 487, "Пропуск: Получить все", 1)
                if self.close_rewards():
                    self.got.append("пропуск")
            # страница наград за уровень: СИНЯЯ «Получить все» слева (справа — «Улучшить пропуск», не трогаем)
            elif count(fr, (370, 486, 525, 508), blue) >= 300:
                self.tap(447, 497, "Пропуск: Получить все (уровни)", 1)
                if self.close_rewards():
                    self.got.append("пропуск (уровни)")
            else:
                self.b.log(f"Пропуск: вкладка y={gy} — активной «Получить все» нет, беру следующую")
        self.tap(*BACK_ARROW, "назад", 3)

    def friends(self):
        self.tap(49, 196, "Друзья", 3)
        fr = self.grab()
        if fr and find_gifts(fr, (20, 290, 95, 325)):
            self.tap(50, 335, "Помощь друзей", 3)
            fr = self.grab()
            g = fr and find_gifts(fr, (690, 380, 880, 410))
            if g:
                self.tap(g[0][0] - 12, g[0][1] + 14, "сундучок «Ежедн. очки»", 3)
                self.got.append("помощь друзей")
        self.tap(918, 68, "закрыть друзей", 3)

    def autocollect(self, x=345, y=102):
        self.tap(x, y + 3, "значок в сцене (автосбор?)", 3.5)
        fr = self.grab()
        from wor_arena import PATCH_BOXES, patch_diff, PATCH_OK
        PATCH_BOXES["malrik_screen"] = (75, 6, 330, 36)
        if fr and patch_diff(fr, "malrik_screen") < PATCH_OK:
            # «Чертоги иллюзий Малрика» — не автосбор, ничего не трогаем, сразу назад
            self.b.log("Награды: это «Чертоги иллюзий Малрика», не автосбор — выхожу")
            self.tap(*BACK_ARROW, "назад", 2.5)
            return self.back_to_main()
        if fr and self.b.find_blue_text(fr):      # окно автосбора открыто
            self.tap(370, 288, "награда автосбора", 1)
            if self.close_rewards():
                self.got.append("автосбор")
        fr = self.grab()
        if fr and not self.b.is_main_screen(fr) and self.b.find_blue_text(fr):
            self.tap(812, 120, "закрыть автосбор", 2.5)
        self.back_to_main()

    # ---------- левая часть главного экрана: Пантеон и пристань ----------
    def scroll_main_left(self):
        for _ in range(2):
            self.b.shell("input swipe 200 260 900 260 600")
            time.sleep(1.2)

    def scroll_main_right(self):
        for _ in range(2):
            self.b.shell("input swipe 900 260 200 260 600")
            time.sleep(1.2)

    @staticmethod
    def stone_rows(fr):
        """Этапы испытания слева: [(y_центра_камешков, все_три_синие)] сверху вниз.
        Камешки в столбцах x=71/95/119; у синего ~40 синих точек вокруг центра, у серого 0."""
        bl = lambda r, g, b: b > 180 and b > r + 50
        prof = []
        for y in range(76, 506, 2):
            prof.append((y, [sum(1 for dy in range(-6, 7, 2) for dx in range(-6, 7, 2)
                                 if bl(*fr.rgb(x + dx, y + dy))) for x in (71, 95, 119)]))
        rows, cur = [], []
        for y, c in prof:
            if max(c) >= 4:
                cur.append((y, c))
            elif cur:
                y0, c0 = max(cur, key=lambda t: max(t[1]))
                rows.append((y0, all(v >= 6 for v in c0)))
                cur = []
        return rows

    def sweep_trial(self, name):
        """Внутри испытания: найти этап с тремя синими камешками (листая вверх), быстрая зачистка."""
        import wor_raid
        from wor_arena import patch_diff, PATCH_OK
        target = None
        for _ in range(7):
            fr = self.grab()
            full = [y for y, ok in (self.stone_rows(fr) if fr else []) if ok]
            if full:
                target = max(full)                # нижний из видимых = самый высокий номер этапа
                break
            self.b.shell("input swipe 95 150 95 330 600")     # листаем вверх
            time.sleep(1.5)
        if target is None:
            self.b.log(f"Пантеон, {name}: нет этапа с тремя камешками · снимок {self.snap('panth_nostage')}")
            return False
        self.tap(95, target - 14, f"Пантеон, {name}: этап с тремя камешками", 2.5)
        self.tap(553, 449, "Быстрая зачистка", 2.5)
        t_end = time.time() + 8
        while time.time() < t_end:
            fr = self.grab()
            if fr and patch_diff(fr, "raid_sweep_dlg") < PATCH_OK:
                break
            time.sleep(0.8)
        else:
            self.b.log(f"Пантеон, {name}: окно быстрой зачистки не открылось (попытки на сегодня кончились?)"
                       f" · снимок {self.snap('panth_nodlg')}")
            return False
        self.tap(*wor_raid.START_BTN, "Начать", 3)
        for _ in range(6):                        # окно результата -> «ОК»
            fr = self.grab()
            if fr and patch_diff(fr, "raid_result") < PATCH_OK:
                self.tap(*wor_raid.OK_BTN, "ОК", 2)
                continue
            break
        self.close_rewards()
        self.got.append(f"Пантеон: {name}")
        return True

    def pantheon(self):
        self.tap(678, 282, "Пантеон", 3.5)
        # первый вход за день — сначала ежедневная награда (сундук Гипериона), потом полное окно Пантеона
        shot = self.snap("panth_enter")
        if self.close_rewards(wait_first=5):
            self.got.append("Пантеон: ежедневная награда")
            self.b.log(f"Пантеон: ежедневная награда собрана · снимок входа {shot}")
            time.sleep(1.5)
        self.tap(173, 252, "Пантеон: первый значок", 3)
        self.tap(665, 453, "Вперёд", 4)              # синяя «Вперёд» (НЕ «Улучшить» справа)
        for _ in range(2):                           # список испытаний — в самый левый край
            self.b.shell("input swipe 150 250 900 250 600")
            time.sleep(1.2)
        ok = 0
        # области цифр «0/1» (замер по снимку: красные цифры x 152–160 и 381–393, y 112–128)
        for name, x, chances in (("обычное испытание", 107, (140, 110, 175, 130)),
                                 ("второе испытание", 270, (370, 110, 405, 130))):
            # «Сегодняшние шансы: 0/1» — уже пройдено (цифры красные); «1/1» — можно проходить
            fr = self.grab()
            left = fr and count(fr, chances, lambda r, g, b: r > 170 and g < 90 and b < 90, step=1)
            if left and left >= 6:
                self.b.log(f"Пантеон, {name}: шансы 0/1 — сегодня уже пройдено")
                ok += 1
                continue
            self.tap(x, 397, f"Вперёд — {name}", 4)
            ok += bool(self.sweep_trial(name))
            self.tap(*BACK_ARROW, "назад", 3)       # обратно к списку испытаний
        self.back_to_main()
        return ok == 2

    def pier(self):
        """Кораблик на пристани: точка есть и нет таймера -> «Отправиться в путь».
        Кнопку ещё не видели — пока режим обучения: снимок и назад."""
        self.tap(397, 177, "кораблик на пристани", 3)
        try:
            p = self.b.SHOTS_DIR + "\\pier_" + time.strftime("%Y%m%d_%H%M%S") + "_learn.png"
            import os
            os.makedirs(self.b.SHOTS_DIR, exist_ok=True)
            open(p, "wb").write(self.b.adb("exec-out", "screencap", "-p", binary=True))
            self.b.log(f"Пристань: кнопку «Отправиться в путь» ещё не знаю — снимок {p}")
        except Exception:
            pass
        self.back_to_main()

    def _day_file(self):
        import os
        return os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            f"pantheon_state_{getattr(self.b, 'INSTANCE', 'x')}.json")

    def pantheon_done_today(self):
        import json
        from wor_day import game_day
        try:
            return json.load(open(self._day_file(), encoding="utf-8")).get("date") == game_day()
        except (OSError, ValueError):
            return False

    def mark_pantheon(self):
        import json
        from wor_day import game_day
        json.dump({"date": game_day()}, open(self._day_file(), "w", encoding="utf-8"))

    def left_side(self):
        self.scroll_main_left()
        fr = self.grab()
        if self.pantheon_done_today():
            self.b.log("Пантеон: сегодня уже пройден")
        elif fr:
            # значок-подарок у дракона бывает не всегда — пока за сутки не пройден, заходим по маркеру
            self.b.log("Пантеон: захожу (сегодня ещё не пройден)")
            self.touched.append("Пантеон")
            try:
                if self.pantheon():
                    self.mark_pantheon()  # оба испытания зачищены — до завтра не заходим
                else:
                    self.failed.append("Пантеон")
            except Exception as e:
                self.b.log(f"Пантеон: ошибка {e!r}")
            self.scroll_main_left()
        fr = self.grab()
        # точка у кораблика (красная/оранжевая); при таймере точки нет
        if fr and count(fr, (403, 150, 430, 175), lambda r, g, b: r > 200 and g < 160 and b < 90, step=1) >= 15:
            self.b.log("Награды: кораблик на пристани ждёт")
            try:
                self.pier()
            except Exception as e:
                self.b.log(f"Пристань: ошибка {e!r}")
        self.scroll_main_right()

    # ---------- дневной прогресс (для отчёта: что сделано за игровые сутки) ----------
    def save_progress(self, final):
        """rewards_state_<инстанс>.json: {"date", "badges": True, "final": True, "got": [...]}."""
        import json, os
        from wor_day import game_day
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         f"rewards_state_{getattr(self.b, 'INSTANCE', 'x')}.json")
        try:
            st = json.load(open(p, encoding="utf-8-sig"))
        except (OSError, ValueError):
            st = {}
        if st.get("date") != game_day():
            st = {"date": game_day(), "got": []}
        st["final" if final else "badges"] = True
        st["got"] = sorted(set(st.get("got", [])) | set(self.got))
        # «не вышло» — за этот заход; то, что потом собралось, из списка убираем
        fails = (set(st.get("failed", [])) - set(self.touched)) | set(self.failed)
        # раздел, уже собранный за эти сутки (значок висит и после сбора), — не «не вышло»
        got_l = [g.lower() for g in st["got"]]
        st["failed"] = sorted(f for f in fails if not any(g.startswith(f.lower()) for g in got_l))
        json.dump(st, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    # ---------- проход ----------
    def run(self, final=True):
        """final=False — всё, кроме пропусков и «Заданий» (+ Пантеон и пристань слева);
        final=True — только пропуска и «Задания»: в самом конце, когда за день всё уже начислено."""
        fr = self.grab()
        if not (fr and self.b.is_main_screen(fr)):
            self.b.log("Награды: не на главном экране — пропуск")
            return False
        last = {"pass", "quests"}
        done = {k for k in MAIN_BADGES if (k in last) != final}
        for _ in range(10):
            fr = self.grab()
            if not (fr and self.b.is_main_screen(fr)):
                if not self.back_to_main():
                    break                               # не выйти (обучение и т.п.) — дальше решает основной цикл
                fr = self.grab()
            gifts =find_gifts(fr) if fr else []
            todo = [k for k, (x, y) in shifted_badges(icons_dy(fr)).items() if k not in done
                    and any(abs(x - a) < 15 and abs(y - b) < 15 for a, b in gifts)]
            if getattr(self.b, "PROMO_MAIL", False) and "menu" not in done and "menu" not in todo:
                todo.insert(0, "menu")                 # в этом цикле вводили промокод — почту открываем без значка
                self.force_mail = True
                self.b.PROMO_MAIL = False
                self.b.log("Награды: введён промокод — проверяю почту")
            if not todo and final:
                break
            if not todo:
                scene = [g for g in gifts if SCENE[0] <= g[0] <= SCENE[2] and SCENE[1] <= g[1] <= SCENE[3]
                         and ("scene", g[0] // 30, g[1] // 30) not in done and not big_red_emblem(fr, *g)]
                if not scene:
                    break
                gx, gy = scene[0]
                done.add(("scene", gx // 30, gy // 30))
                self.b.log(f"Награды: значок в сцене ({gx},{gy})")
                try:
                    self.autocollect(gx - 15, gy + 5)
                except Exception as e:
                    self.b.log(f"Награды: ошибка в сцене: {e!r}")
                continue
            k = todo[0]
            done.add(k)
            self.b.log(f"Награды: значок на «{ {'quests': 'Задания', 'guild': 'Гильдия', 'menu': 'Меню/Почта', 'oracle': 'Испытание Оракула', 'pass': 'Пропуск', 'friends': 'Друзья'}[k] }»")
            # каждый раздел сам по себе: сорвался — пишем в «не вышло» и идём к следующему
            label = {'quests': 'Задания', 'guild': 'Гильдия', 'menu': 'Почта', 'oracle': 'Испытание Оракула',
                     'pass': 'Пропуск', 'friends': 'Друзья'}[k]
            before = len(self.got)
            self.touched.append(label)
            res = None
            try:
                res = getattr(self, "passes" if k == "pass" else k)()
            except Exception as e:
                self.b.log(f"Награды: ошибка в разделе {k}: {e!r}")
            if len(self.got) == before and res is not False:     # False — «собирать нечего», не ошибка
                self.failed.append(label)
                self.b.log(f"Награды: «{label}» — значок был, но ничего не собрано, иду дальше")
            if not self.back_to_main():
                break                                   # не выйти на главный — не крутимся тут, выходим
        fr = self.grab()
        stuck = not (fr and self.b.is_main_screen(fr))
        if not final and not stuck:
            self.left_side()
        if not stuck:
            self.back_to_main()
        self.save_progress(final)
        self.b.log("Награды: собрано — " + (", ".join(self.got) if self.got else "нечего собирать"))
        return True
