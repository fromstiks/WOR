"""Задача "Арена" для wor_bot.

Правила (от пользователя):
  * мой БС — справа у "Команда"; противники — список по центру (3 видно, ещё 2 ниже);
  * бить, только если БС противника <= моего; каждого — не больше одного раза;
  * если противник слабее больше чем на 100 000 — поставить галочку x2;
  * подходящих нет -> обновить список, только БЕСПЛАТНО (раз в 15 мин), платно (20 рубинов) — никогда;
  * в день 1–2 боя (FIGHTS_PER_DAY);
  * бой: "-1" -> экран "Команда" -> "Автобитва" -> ждать конца -> "Назад".
Если хоть одна цифра БС распознана неуверенно — противник пропускается.
"""
import datetime
import json
import os
import time

import wor_ocr
import sys as _sys
_sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))) if os.path.dirname(os.path.abspath(__file__)) not in _sys.path else None
from wor_day import game_day   # игровые сутки: сброс в 10:00  # noqa: E402

FIGHTS_PER_DAY = 1      # одного боя в день хватает
X2_GAP = 80_000       # слабее на столько и больше — ставим x2 (если галочка есть)
MIN_GAP = 10_000      # оба БС округлены до десятков тысяч: бить, если у противника первые две цифры меньше
REFRESH_EVERY = 15 * 60
BATTLE_TIMEOUT = 6 * 60
STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "arena_state.json")


def state_path(instance):
    """Своё состояние у каждого экземпляра BlueStacks: arena_state_Pie64_1.json и т.п."""
    base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, f"arena_state_{instance}.json") if instance else STATE_FILE
UNSURE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ocr_unsure")

ARENA_ICON = (833, 395)       # на главном экране
WEEKLY_CLAIM = (480, 467)     # «Получить» в окне «Еженедельные награды» арены
POPUP_OK = (480, 362)         # «Понятно» в окне «Получено за защиту от других игроков»
BACK_ARROW = (30, 22)         # стрелка назад в арене
REFRESH_BTN = (678, 153)
CONFIRM_BTN = (577, 349)      # "Подтвердить" в окне обновления
AUTOBATTLE_BTN = (840, 402)   # "Автобитва" на экране "Команда"
BACK_BTN = (816, 486)         # "Назад" после боя
LIST_COL = (529, 170, 600, 535)
MY_BS_BOX = (860, 380, 915, 415)


PATCH_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates")
PATCH_OK = 22          # средняя разница каналов < этого — совпало
PATCH_BOXES = {
    "btn_autobattle": (785, 397, 925, 420),   # "Автобитва" на экране "Команда"
    "btn_start": (785, 452, 925, 475),        # "Начать" на экране "Команда"
    "btn_back": (750, 480, 900, 507),         # "Назад" после боя
    "arena_weekly": (250, 60, 710, 100),      # заголовок «Еженедельные награды» при входе в арену
}
_patches = {}


def save_patch(fr, name):
    x1, y1, x2, y2 = PATCH_BOXES[name]
    data = bytearray()
    for y in range(y1, y2):
        for x in range(x1, x2):
            data += bytes(fr.rgb(x, y))
    os.makedirs(PATCH_DIR, exist_ok=True)
    with open(os.path.join(PATCH_DIR, name + ".rgb"), "wb") as f:
        f.write(bytes(data))
    _patches.pop(name, None)


def patch_diff(fr, name, step=2):
    """Средняя разница пикселей области с эталоном (0 = идентично, 255 = противоположно)."""
    if name not in _patches:
        try:
            _patches[name] = open(os.path.join(PATCH_DIR, name + ".rgb"), "rb").read()
        except OSError:
            return 255.0
    ref = _patches[name]
    x1, y1, x2, y2 = PATCH_BOXES[name]
    w = x2 - x1
    tot = n = 0
    for y in range(y1, y2, step):
        for x in range(x1, x2, step):
            i = ((y - y1) * w + (x - x1)) * 3
            r, g, b = fr.rgb(x, y)
            tot += abs(r - ref[i]) + abs(g - ref[i + 1]) + abs(b - ref[i + 2])
            n += 3
    return tot / n if n else 255.0


STUCK_SEC = 20         # экран НЕПОДВИЖЕН столько секунд во время боя -> игра зависла
                       # (сам бой идёт ~2 мин, но картинка в нём всё время меняется)
STATIC_DIFF = 2.0      # средняя разница сигнатур кадров ниже — "кадр не изменился"


def signature(fr):
    """Грубый отпечаток кадра: 24x14 точек, яркость."""
    return [sum(fr.rgb(20 + x * 40, 15 + y * 37)) // 3 for y in range(14) for x in range(24)]


def arena_tab(fr):
    """Экран арены: светлая вкладка «Бой» слева (замер: арена ~1390 точек; главный, «Галерея», итог боя, окна — 0–97)."""
    if fr is None:
        return False
    return sum(1 for y in range(70, 112, 2) for x in range(20, 205, 2)
               if (lambda r, g, b: r > 190 and g > 175 and b > 140 and r - b < 70)(*fr.rgb(x, y))) >= 800


def my_digits():
    """Образцы для СВОЕГО БС: общие + digits_me.json (шрифт там рисуется чуть иначе: 8 путалась с 0).
    Чужие БС читаются только по общим образцам."""
    d = {k: list(v) for k, v in wor_ocr.load_digits().items()}
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "digits_me.json"), encoding="utf-8") as f:
            for k, v in json.load(f).items():
                d.setdefault(k, []).extend(v)
    except (OSError, ValueError):
        pass
    return d


def rnd(v):
    """БС по правилу пользователя: только сотни и десятки тысяч — 465 233 -> 460 000."""
    return v // 10_000 * 10_000


def sig_diff(a, b):
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


class Arena:
    def __init__(self, bot, fights=None):
        self.b = bot          # модуль wor_bot (grab, tap, shell, log, is_main_screen, find_blue_text...)
        # боёв за игровые сутки: из настроек окна; 0 — без ограничения (пока не остановят)
        self.limit = FIGHTS_PER_DAY if fights is None else max(0, int(fights))
        self.state_file = state_path(getattr(bot, "INSTANCE", None))
        self.st = self.load()
        self.stuck = False    # игра зависла — нужен перезапуск
        self.run_limit = 0    # >0 — столько боёв в этот заход, без учёта дневного счётчика
        self.leave_after = 0  # >0 (с): нет противников и до бесплатного обновления дольше — уходим к другому окну
        self.deferred = False # ушли, не доиграв (окна по кругу)
        self.results = []     # итоги боёв этого захода: "win" / "loss" / "?"
        self.failed = False   # сбой (окно поверх, список не читается) — GUI повторит окно позже

    # ---------- итог боя ----------
    @staticmethod
    def result_of(fr):
        """Итог по экрану конца боя: справа от очков «1883/1950» зелёное «+12» — победа, красное «-8» — поражение.
        (замер на 25 снимках: победа — зелёных 43–52, красных 0; поражение — зелёных 0, красных 41–53)"""
        green = red = 0
        for y in range(96, 128):
            for x in range(440, 660):
                r, g, b = fr.rgb(x, y)
                if g > 150 and g > r + 50 and g > b + 40:
                    green += 1
                elif r > 170 and r > g + 70 and r > b + 70:
                    red += 1
        if green >= 15 and red < 8:
            return "win", green, red
        if red >= 15 and green < 8:
            return "loss", green, red
        return "?", green, red

    def save_result_shot(self, tag):
        """Снимок экрана итога (PNG) — для проверки и донастройки распознавания победы."""
        try:
            d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots", "arena")
            os.makedirs(d, exist_ok=True)
            p = os.path.join(d, time.strftime("%Y%m%d_%H%M%S_") + tag + ".png")
            open(p, "wb").write(self.b.adb("exec-out", "screencap", "-p", binary=True))
            return p
        except Exception as e:
            self.b.log(f"Арена: снимок итога не сохранён ({e!r})")
            return None

    def result_from_list(self, bs):
        """После боя напротив противника (у «x2» / «-1») появляется плашка «Победа» (золотая)
        или «Поражение» (красная). Ищем строку этого противника и решаем по цвету.
        Вырезку плашки сохраняем в shots/arena — для донастройки цветов."""
        time.sleep(1.5)
        want, best = str(bs), None        # best: (совпавших цифр, итог, оранж., синих)
        for view in range(2):
            if view == 0:
                self.scroll_top()
            else:
                self.scroll_down()
            fr = self.b.grab()
            if not fr:
                continue
            for t, bt in wor_ocr.find_number_lines(fr, *LIST_COL):
                res, orange, blue = self.row_state(fr, t)
                if res == "?":
                    continue              # кнопка оранжевая — с этим не бились
                # цифры читаем «как есть»: после боя одна-две цифры могут прочитаться неверно
                s = wor_ocr.read_digits_loose(fr, LIST_COL[0], t - 1, LIST_COL[2], bt + 1)
                same = sum(a == b for a, b in zip(s, want)) if len(s) == len(want) else 0
                if s == want:
                    self.save_crop(fr, (595, max(0, t - 5), 695, min(539, t + 90)), f"{bs}_{res}")
                    return res, orange, blue
                if same >= len(want) - 2 and (best is None or same > best[0]):
                    best = (same, res, orange, blue)
        if best:
            return best[1], best[2], best[3]
        self.b.log(f"Арена: строку {bs:,} после боя в списке не нашёл")
        return "?", 0, 0

    def page_results(self):
        """Сколько на странице (верх + низ) плашек «Победа» и синих «-1» (поражений) -> (побед, поражений).
        Итог очередного боя = какой счётчик вырос (правило пользователя: не искать строку, а считать)."""
        rows = []                         # (цифры как прочитались, итог) — чтобы строку из обоих видов не считать дважды
        for view in range(2):
            if view == 0:
                self.scroll_top()
            else:
                self.scroll_down()
            fr = self.b.grab() or (time.sleep(1.5) or self.b.grab())
            if not fr:
                continue
            for t, bt in wor_ocr.find_number_lines(fr, *LIST_COL):
                res, _, _ = self.row_state(fr, t)
                if res == "?":
                    continue
                s = wor_ocr.read_digits_loose(fr, LIST_COL[0], t - 1, LIST_COL[2], bt + 1)
                if any(r == res and len(s) == len(s2) and sum(a == b for a, b in zip(s, s2)) >= len(s) - 2
                       for s2, r in rows):
                    continue
                rows.append((s, res))
        return sum(r == "win" for _, r in rows), sum(r == "loss" for _, r in rows)

    def row_state(self, fr, t):
        """Кнопка «-1» строки: оранжевая — боя не было («?»); СИНЯЯ — поражение;
        кнопок нет, вместо них золотые лавры «Победа» — победа.
        (замер: не играли — оранж. 289; поражение — синих 285; победа — 0/0, золота 178)"""
        y = t + 70
        if y + 7 > 539:
            return "?", 0, 0
        btn = (612, y - 7, 672, y + 7)
        orange = self.count(fr, btn, lambda r, g, b: r >= 190 and 115 <= g <= 180 and b <= 100, step=1)
        blue = self.count(fr, btn, lambda r, g, b: b >= 150 and b > r + 50 and g >= 80, step=1)
        gold = self.count(fr, (595, max(0, t - 5), 695, min(539, t + 90)),
                          lambda r, g, b: r >= 170 and 110 <= g <= 190 and b <= 110, step=1)
        if blue >= 150:
            return "loss", orange, blue
        if orange < 50 and blue < 50 and gold >= 60:
            return "win", orange, blue
        return "?", orange, blue

    def save_crop(self, fr, box, tag):
        try:
            from PIL import Image
            x1, y1, x2, y2 = box
            im = Image.new("RGB", (x2 - x1, y2 - y1))
            im.putdata([fr.rgb(x, y) for y in range(y1, y2) for x in range(x1, x2)])
            d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots", "arena")
            os.makedirs(d, exist_ok=True)
            im.save(os.path.join(d, time.strftime("%Y%m%d_%H%M%S_") + tag + ".png"))
        except Exception as e:
            self.b.log(f"Арена: вырезка не сохранена ({e!r})")

    def tally(self):
        w = self.results.count("win"); l = self.results.count("loss"); u = self.results.count("?")
        s = f"сыграно {len(self.results)}: побед {w}, поражений {l}"
        return s + (f", не распознано {u}" if u else "")

    # ---------- состояние ----------
    def load(self):
        today = game_day()
        try:
            st = json.load(open(self.state_file, encoding="utf-8-sig"))
        except (OSError, ValueError):
            st = {}
        if st.get("date") != today:
            st = {"date": today, "fights": 0, "fought": [], "last_refresh": st.get("last_refresh", 0)}
        return st

    def save(self):
        json.dump(self.st, open(self.state_file, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    def done_today(self):
        return self.limit > 0 and self.st["fights"] >= self.limit

    # ---------- экраны ----------
    def is_arena_list(self, fr):
        """Список арены: светлая вкладка «Бой» слева и читается мой БС у «Команда».
        Строки противников не требуем: на ранге «Повелитель» почти все — «Неизвестный противник» («500K≈»)."""
        return arena_tab(fr) and bool(wor_ocr.find_number_lines(fr, *MY_BS_BOX))

    @staticmethod
    def count(fr, box, pred, step=2):
        x1, y1, x2, y2 = box
        return sum(1 for y in range(y1, y2, step) for x in range(x1, x2, step) if pred(*fr.rgb(x, y)))

    def is_team_screen(self, fr):
        """Экран "Команда": кнопки "Автобитва" и "Начать" совпадают с эталоном."""
        return patch_diff(fr, "btn_autobattle") < PATCH_OK and patch_diff(fr, "btn_start") < PATCH_OK

    def has_back_button(self, fr):
        """Кнопка "Назад" после боя совпадает с эталоном."""
        return patch_diff(fr, "btn_back") < PATCH_OK

    def refresh_is_free(self, fr):
        timer = self.count(fr, (615, 158, 662, 163), lambda r, g, b: (r + g + b) / 3 > 95, step=1)
        free_line = self.count(fr, (560, 152, 662, 158), lambda r, g, b: (r + g + b) / 3 > 95, step=1)
        return timer == 0 and free_line >= 15

    def minus_button_visible(self, fr, t):
        y = t + 70
        if y + 8 > 535:
            return False
        return self.count(fr, (612, y - 7, 672, y + 7), lambda r, g, b: r >= 170 and g >= 110 and b <= 120) >= 40

    # ---------- чтение ----------
    def read_my_bs(self, fr, rough=False):
        """rough — если целиком не читается, берём по первым двум цифрам НИЖНЮЮ границу («46x,xxx» -> 460 000):
        так разница с противником получается не меньше настоящей — лишнего боя не будет."""
        digits = my_digits()
        for t, bt in wor_ocr.find_number_lines(fr, *MY_BS_BOX):
            v, m = wor_ocr.read_number(fr, MY_BS_BOX[0], t - 1, MY_BS_BOX[2], bt + 1, digits=digits)
            if v:
                return rnd(v)
            # правило пользователя: БС — только сотни и десятки тысяч; первых двух цифр достаточно
            p = wor_ocr.read_prefix(fr, MY_BS_BOX[0], t - 1, MY_BS_BOX[2], bt + 1, digits=digits)
            if p:
                return p[0]
            self.save_unsure(fr, "me")
        return None

    def opponents(self, fr):
        """-> [(БС или None, y_top_строки)] видимых противников.
        Для неуверенных строк цифры «как есть» кладём в self.loose[y_top]."""
        out = []
        self.loose = {}
        self.rough = {}                           # y_top -> (мин, макс, подпись) по первым цифрам / числу цифр
        for t, bt in wor_ocr.find_number_lines(fr, *LIST_COL):
            v, m = wor_ocr.read_number(fr, LIST_COL[0], t - 1, LIST_COL[2], bt + 1)
            if v is None:
                self.save_unsure(fr, f"opp_y{t}")
                self.loose[t] = wor_ocr.read_digits_loose(fr, LIST_COL[0], t - 1, LIST_COL[2], bt + 1)
                p = wor_ocr.read_prefix(fr, LIST_COL[0], t - 1, LIST_COL[2], bt + 1)
                if p:
                    self.rough[t] = (p[0], p[1], f"≈{str(p[0])[:2]}" + "x" * (len(str(p[0])) - 2))
                else:
                    # даже первые цифры не читаются — хватит числа цифр: 5-значный БС (< 100 000) слабее 6-значного
                    n = wor_ocr.digit_count(fr, LIST_COL[0], t - 1, LIST_COL[2], bt + 1)
                    if n:
                        self.rough[t] = (10 ** (n - 1), 10 ** n - 1, f"{n}-значный")
            out.append((v, t))
        return out

    def save_unsure(self, fr, tag):
        try:
            os.makedirs(UNSURE_DIR, exist_ok=True)
            raw = bytes(fr.buf)
            path = os.path.join(UNSURE_DIR, time.strftime("%Y%m%d_%H%M%S_") + tag + ".rgba")
            if not os.path.exists(path):
                with open(path, "wb") as f:
                    f.write(fr.w.to_bytes(4, "little") + fr.h.to_bytes(4, "little") + raw)
        except OSError:
            pass

    # ---------- действия ----------
    def wait(self, cond, timeout, every=1.0):
        t_end = time.time() + timeout
        while time.time() < t_end:
            fr = self.b.grab()
            if fr and cond(fr):
                return fr
            time.sleep(every)
        return None

    def scroll_top(self):
        for _ in range(3):
            self.b.shell("input swipe 695 230 695 520 400")   # x=695 — полоса прокрутки, не герой (долгое нажатие на героя открывает «Галерею»)
            time.sleep(0.9)
        time.sleep(0.6)                           # список ещё доезжает после свайпа

    def scroll_down(self):
        self.b.shell("input swipe 695 480 695 200 500")
        time.sleep(1.2)

    def open(self):
        fr = self.b.grab()
        if fr and self.is_arena_list(fr):
            return fr
        if not (fr and self.b.is_main_screen(fr)):
            self.b.log("Арена: не на главном экране — пропуск")
            return None
        self.b.tap(*ARENA_ICON, "Арена")
        # при входе может всплыть окно («Получено за защиту от других игроков», награды сезона и т.п.)
        t_end = time.time() + 40
        while time.time() < t_end:
            time.sleep(1.5)
            fr = self.b.grab()
            if not fr:
                continue
            if self.is_arena_list(fr):
                time.sleep(1.0)
                return self.b.grab()
            if patch_diff(fr, "arena_weekly") < PATCH_OK:
                # «Еженедельные награды» (сезон прошлой недели окончен) — кнопка «Получить», бывает по 2 раза подряд
                self.b.log("Арена: «Еженедельные награды» — забираю")
                self.b.tap(*WEEKLY_CLAIM, "Получить")
                time.sleep(3)
                continue
            txt = self.b.find_blue_text(fr)
            if txt:
                self.b.log("Арена: окно при входе — закрываю")
                self.b.tap(*fr.to_screen(txt[0], txt[1]), "Коснитесь, чтобы закрыть")
                time.sleep(1.5)
                continue
            x = self.b.find_close_x(fr)
            if x:
                self.b.log("Арена: окно с крестиком при входе — закрываю")
                self.b.tap(*fr.to_screen(x[0], x[1]), "крестик")
                time.sleep(1.5)
        self.b.log("Арена: экран списка не открылся")
        self.save_result_shot("open_fail")        # снимок: что было на экране вместо списка
        return None

    def close_popup(self, fr):
        """Окно поверх арены с золотой «Понятно» («Получено за защиту от других игроков» и т.п.) -> закрыть."""
        if not fr:
            return False
        gold = self.count(fr, (400, 332, 560, 372), lambda r, g, b: r > 190 and g > 120 and b < 100)
        if gold < 300:                            # на списке тут ~10, на окне ~900
            return False
        self.b.log("Арена: окно поверх списка — «Понятно»")
        self.b.tap(*POPUP_OK, "Понятно")
        time.sleep(2)
        return True

    def ensure_list(self):
        """Убедиться, что на экране список арены. Если нет (случайно открылась «Галерея» героя,
        окно поверх и т.п.) — «назад», а если не помогло — на главный и заново в арену. -> bool"""
        fr = self.b.grab()
        if fr and self.is_arena_list(fr):
            return True
        time.sleep(2)                             # кадр мог попасть на анимацию — второй взгляд
        fr = self.b.grab()
        if fr and self.is_arena_list(fr):
            return True
        if self.close_popup(fr) and self.wait(self.is_arena_list, 5):
            return True
        self.b.log("Арена: ушли со списка — возвращаюсь")
        self.save_result_shot("lost")             # снимок: что было на экране вместо списка
        self.b.go_back(1)                         # стрелка назад: из «Галереи» / окна героя — в список
        if self.wait(self.is_arena_list, 6):
            return True
        self.close()
        if self.open():
            self.b.log("Арена: список снова открыт")
            return True
        self.b.log("Арена: вернуться к списку не удалось — выхожу из арены")
        return False

    def close(self):
        for n in range(1, 9):
            fr = self.b.grab()
            if fr and self.b.is_main_screen(fr):
                return
            self.b.go_back(n)                     # стрелка / ESC по очереди
            if self.wait(self.b.is_main_screen, 5):
                return
        self.b.log("Арена: не вернулись на главный экран")

    def pick(self, my_bs):
        """Идёт по списку сверху вниз (верх, потом низ) и берёт ПЕРВОГО подходящего
        (БС слабее моего на MIN_GAP+, ещё не бились, кнопка «-1» оранжевая) -> (БС, y_top) или None."""
        self.scroll_top()
        self.rows_seen = 0                        # 0 строк за оба вида — мы не на списке
        cands = {}                                # БС -> номер вида (0 верх, 1 низ)
        for view in range(2):
            fr = self.b.grab() or (time.sleep(1.5) or self.b.grab())
            if not fr:
                self.b.log("Арена: не удалось снять экран")
                return None
            for bs, t in self.opponents(fr):
                self.rows_seen += 1
                if self.row_state(fr, t)[0] != "?":
                    continue                      # у строки плашка «Победа»/«Поражение» — с ним уже бились
                label = None                      # как показывать БС в логе (для грубого чтения — «≈47xxxx»)
                if bs is None and t in self.rough:
                    # целиком не прочитали: первых двух цифр достаточно («38x,xxx» -> 380 000)
                    lo, hi, est = self.rough[t]
                    if est.startswith("≈"):
                        bs, label = lo, est
                    elif len(str(hi)) < len(str(my_bs)):  # прочитали только число цифр: меньше, чем у меня
                        bs, label = rnd(my_bs - MIN_GAP), est
                    else:
                        self.b.log(f"Арена: в списке {est} — первые цифры не читаются — пропуск")
                        continue
                if bs is None:
                    s, me = self.loose.get(t, ""), str(my_bs)
                    if len(s) == len(me) and s[:2].isdigit() and int(s[:2]) * 10 ** (len(s) - 2) > my_bs:
                        # первые две цифры уже больше моих — точно сильнее (бить по неуверенному всё равно не будем)
                        self.b.log(f"Арена: в списке ≈{s[:2]}x,xxx — сильнее моего — пропуск")
                    else:
                        self.b.log(f"Арена: БС в строке y={t} не распознан уверенно — пропуск")
                    continue
                if bs in cands:
                    continue
                ok_bs = rnd(bs) <= my_bs - MIN_GAP     # оба БС округлены вниз до десятков тысяч
                fought = bs in self.st["fought"]
                tag = ("уже бились — пропуск" if ok_bs and fought else "подходит" if ok_bs else
                       "сильнее моего — пропуск" if bs > my_bs else f"слабее меньше чем на {MIN_GAP:,} — пропуск")
                self.b.log(f"Арена: в списке {label or f'{bs:,} (≈{rnd(bs):,})'} — {tag}")
                if ok_bs and not fought and self.minus_button_visible(fr, t):
                    return bs, t                  # первый подходящий — сразу в бой (правило пользователя)
                cands[bs] = view
            if view == 0:
                self.scroll_down()
        return None

    def fight(self, bs, t, my_bs):
        self.last_end = "?"                       # итог по экрану конца боя (заполняет note())
        if my_bs - rnd(bs) > X2_GAP:
            self.b.log(f"Арена: разница {my_bs - rnd(bs):,} > {X2_GAP:,} — ставлю x2")
            self.b.tap(630, t + 11, "x2")
            time.sleep(0.8)
        self.b.log(f"Арена: бой с {bs:,} («-1»)")
        self.b.tap(642, t + 70, "-1")
        fr = self.wait(self.is_team_screen, 20)
        if not fr:
            self.b.log("Арена: экран «Команда» не появился — отмена")
            return False
        started = False
        for attempt in range(3):
            time.sleep(2.0)                       # экран дорисовывается — ранний тап теряется
            self.b.tap(*AUTOBATTLE_BTN, "Автобитва")
            if self.wait(lambda f: not self.is_team_screen(f), 12):
                started = True
                break
            self.b.log(f"Арена: «Автобитва» не сработала, повтор {attempt + 2}/3")
        if not started:
            self.b.log("Арена: бой не начался — выхожу")
            return False
        self.b.log("Арена: бой начался")
        self.st["fights"] += 1
        self.st["fought"].append(bs)
        self.save()
        # ждём конца боя: кнопка "Назад", надпись "Коснитесь..." или снова список
        t_end = time.time() + BATTLE_TIMEOUT
        time.sleep(20)
        last_sig, static_since = None, time.time()
        result, pokes = None, 0

        def note(fr):
            nonlocal result
            if result is None:
                result, g, r = self.result_of(fr)
                self.last_end = result
                self.save_result_shot(f"{bs}_end")   # снимок экрана конца боя (итог считаем по плашкам в списке)

        while time.time() < t_end:
            fr = self.b.grab()
            if not fr:
                time.sleep(2); continue
            if self.b.is_main_screen(fr):
                # после итога всплыло окно (напр. повышение ранга), «Назад» увёл на главный — бой окончен
                self.b.log("Арена: бой окончен, оказались на главном — снова в арену")
                return bool(self.open())
            sig = signature(fr)
            if last_sig is not None and sig_diff(sig, last_sig) < STATIC_DIFF:
                if time.time() - static_since > STUCK_SEC:
                    if pokes < 2:
                        # неподвижный экран после боя — обычно итог; жмём «Назад» и «коснитесь», а не сдаёмся
                        pokes += 1
                        note(fr)
                        self.b.log(f"Арена: экран стоит {STUCK_SEC} с — жму «Назад» (попытка {pokes}/2)")
                        self.b.tap(*BACK_BTN, "Назад")
                        time.sleep(3)
                        static_since = time.time(); last_sig = None
                        continue
                    self.b.log(f"Арена: экран не меняется {STUCK_SEC} с — игра зависла")
                    self.stuck = True
                    self.results.append(result or "?")
                    return False
            else:
                static_since = time.time()
            last_sig = sig
            if self.is_arena_list(fr):
                self.b.log("Арена: бой окончен, снова список")
                return True               # итог считает run() по числу плашек на странице
            if self.has_back_button(fr):
                note(fr)
                self.b.log("Арена: «Назад»")
                self.b.tap(*BACK_BTN, "Назад")
                time.sleep(3); continue
            txt = self.b.find_blue_text(fr)
            if txt:
                self.b.tap(*fr.to_screen(txt[0], txt[1]), "Коснитесь, чтобы продолжить")
                time.sleep(2); continue
            time.sleep(2)
        self.b.log("Арена: бой не закончился за отведённое время")
        return False

    def try_refresh(self):
        if time.time() - self.st.get("last_refresh", 0) < REFRESH_EVERY:
            return False
        self.scroll_top()
        fr = self.b.grab()
        if not (fr and self.refresh_is_free(fr)):
            self.b.log("Арена: бесплатное обновление ещё недоступно")
            return False
        self.b.log("Арена: бесплатно обновляю противников")
        self.b.tap(*REFRESH_BTN, "обновить")
        time.sleep(1.5)
        self.b.tap(*CONFIRM_BTN, "Подтвердить")
        self.st["last_refresh"] = time.time()
        self.save()
        time.sleep(2.5)
        return True

    def run(self):
        """Один заход: открыть арену, провести бои по правилам, вернуться. -> число боёв."""
        self.st = self.load()
        if self.run_limit:
            # заход на N боёв: дневной лимит сдвигается на N от уже сыгранного
            self.limit = self.st["fights"] + self.run_limit
        if self.done_today():
            self.b.log(f"Арена: сегодня уже {self.st['fights']} боя(ёв) — пропуск")
            return 0
        fr = self.open()
        if not fr:
            self.failed = True
            return 0
        my_bs = None
        for i in range(4):
            fr = self.b.grab()
            if self.close_popup(fr):
                continue
            my_bs = self.read_my_bs(fr, rough=(i >= 2))   # последние попытки — хотя бы по первым цифрам
            if my_bs:
                break
            time.sleep(1)
        if not my_bs:
            fr = self.b.grab()
            if fr:
                self.save_unsure(fr, "me_none")
            self.b.log("Арена: мой БС не распознан — без боёв")
            self.failed = True
            self.close(); return 0
        self.b.log(f"Арена: мой БС {my_bs:,}; боёв за сутки: "
                   f"{'без ограничения' if self.limit == 0 else self.limit} (уже {self.st['fights']})")
        done = 0
        base = self.page_results()        # плашки, что уже были на странице до наших боёв
        lost = 0                          # подряд: список не читается / вернуться не вышло
        no_free = 0                       # подряд: дождались, а бесплатное обновление по экрану недоступно
        while not self.done_today():
            target = self.pick(my_bs)
            fr0 = self.b.grab() if not target and self.rows_seen == 0 else None
            if fr0 is not None and arena_tab(fr0):
                self.rows_seen = -1               # экран арены, но чисел нет (все «Неизвестный противник») — просто нет подходящих
            if not target and self.rows_seen == 0:
                # ни одной строки противников и не экран арены (открылась «Галерея» героя, окно поверх…)
                lost += 1
                if lost > 2 or not self.ensure_list():
                    self.b.log("Арена: список противников не читается — выхожу из арены")
                    self.failed = True                     # GUI повторит окно позже (не больше 2 раз)
                    break
                base = self.page_results()
                continue
            lost = 0
            if not target:
                forced = self.st.get("last_refresh", 0) == 0
                if self.try_refresh():
                    no_free = 0
                    base = self.page_results()        # новый список — счёт с нуля
                    continue
                if forced:
                    no_free += 1
                    if no_free >= 3:
                        # таймер ждали, а кнопка так и не стала бесплатной — не крутимся часами
                        self.b.log("Арена: бесплатное обновление не появилось после ожидания — выхожу из арены")
                        self.failed = True                     # GUI повторит окно позже (не больше 2 раз)
                        break
                if self.limit == 0 or self.run_limit:
                    # бесконечный режим или заход на N боёв: ждём бесплатного обновления списка (раз в 15 мин)
                    left = max(0, int(REFRESH_EVERY - (time.time() - self.st.get("last_refresh", 0))))
                    if self.leave_after and left > self.leave_after:
                        self.b.log(f"Арена: подходящих нет, до обновления ~{left // 60 + 1} мин — "
                                   f"ОТЛОЖЕНО, перехожу к следующему окну")
                        self.deferred = True
                        break
                    self.b.log(f"Арена: подходящих нет — жду бесплатного обновления (~{left // 60 + 1} мин)")
                    t_end = time.time() + max(60, left + 5)
                    while time.time() < t_end:
                        time.sleep(30)
                        # ничего не нажимаем: раньше тап по «синему тексту» попадал в героя внизу
                        # списка и открывал «Галерею» — бот потом часами ждал не на том экране
                    if not self.ensure_list():
                        self.failed = True                     # GUI повторит окно позже (не больше 2 раз)
                        break
                    self.st["last_refresh"] = 0                    # проверить кнопку по экрану
                    base = self.page_results()
                    continue
                self.b.log("Арена: подходящих противников нет")
                break
            if not self.fight(target[0], target[1], my_bs):
                if getattr(self, "last_end", "?") in ("win", "loss"):
                    # бой был, итог виден на экране конца боя — в счёт, даже если потом что-то пошло не так
                    k = "wins" if self.last_end == "win" else "losses"
                    self.st[k] = self.st.get(k, 0) + 1
                    self.save()
                    self.b.log(f"Арена: итог — {'ПОБЕДА' if self.last_end == 'win' else 'ПОРАЖЕНИЕ'} (по экрану итога)")
                    if not self.stuck:
                        self.results.append(self.last_end)
                    break
                self.b.log("Арена: бой не начался (закончились билеты?) — выхожу")
                break
            done += 1
            now = self.page_results()
            res = getattr(self, "last_end", "?")   # по экрану итога (цвет «+N»/«-N» у очков)
            if res == "?":                         # запасной способ — по плашкам в списке
                res = "win" if now[0] > base[0] else "loss" if now[1] > base[1] else "?"
            self.b.log(f"Арена: итог — {'ПОБЕДА' if res == 'win' else 'ПОРАЖЕНИЕ' if res == 'loss' else 'не распознан'}"
                       f" (на странице побед {now[0]}, поражений {now[1]}; до боя {base[0]}/{base[1]})")
            self.results.append(res)
            if res in ("win", "loss"):            # счёт за сутки — для таблицы в Telegram («⚔ Stix 3:1»)
                k = "wins" if res == "win" else "losses"
                self.st[k] = self.st.get(k, 0) + 1
                self.save()
            base = now
            total = f"/{self.run_limit}" if self.run_limit else ""
            self.b.log(f"Арена: бой {done}{total} — {self.tally()}")
            if self.limit == 0:
                self.b.log(f"Арена: боёв сегодня {self.st['fights']} (без ограничения, остановка — кнопкой ■)")
            # после боя список мог обновиться — БС соперников читаем заново, мой БС тот же
        if self.stuck:
            self.failed = True     # GUI вернёт окно в очередь (иначе оно выпадает из круга)
            return done            # закрывать нечего — бот перезапустит игру
        self.close()
        return done
