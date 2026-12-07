"""Задача «Отважное завоевание» (событие в «Зале событий», идёт ~4 дня, потом перерыв).

Маршрут (снят вживую на Stix 24.11.2026):
  главный -> «События» -> в списке слева «Отважное завоевание» (место в списке меняется — ищем по картинке)
  -> «Вперёд» -> «Рейды» -> «Рейд для снаряжения» -> «Вперёд» у III -> этап выше текущего (непройденного)
  -> «Быстрая зачистка» -> MAX (40 за раз; последняя партия — 10 плюсиком) -> «Начать»
  -> каждые 5 с смотрим, не появилась ли «ОК» -> «ОК» -> «Поздравляем» закрыть -> снова «Быстрая зачистка».
Всего 250 зачисток (6×40 + 10). Если MAX ставит меньше нужного — не хватает энергии: «Отмена»,
«+» у энергии -> «Большое зелье энергии» (+200) -> «Использовать» -> плюсом до 5 штук (+1000) -> «Использовать N».
НИКОГДА не трогаем в окне энергии «Алмаз» и «Очки дружбы» (правая часть окна).

Расписание: прошли 250 — PAUSE_DAYS дня не проверяем; потом каждый день смотрим, есть ли событие.
Защита от повтора: если на странице события полоса очков (3-й ряд наград) уже заполнена дальше 3400 очков —
это то же событие, что мы уже прошли (или очки набраны иначе): зачистки не делаем, ставим «выполнено» и
снова ждём PAUSE_DAYS дня. Новое событие начинается с нуля — полоса пустая, и зачистки запускаются.
Состояние: conquest_state_<окно>.json {"done": день, "progress": N, "progress_day": день}.
"""
import datetime
import json
import os
import time

from wor_arena import PATCH_BOXES, patch_diff, PATCH_OK
import wor_raid
from wor_day import game_day

HERE = os.path.dirname(os.path.abspath(__file__))
TOTAL = 250
BATCH = 40
PAUSE_DAYS = 3              # после выполнения — 3 дня не проверяем (было 7: пропускали новое событие)
BAR_Y = 459                 # полоса очков 3-го ряда наград (3400 / 4100 / 5000 / 6000 очков)
BAR_X_DONE = 330            # золотая здесь = набрано больше ~3400 очков = событие уже пройдено
PROGRESS_KEEP_DAYS = 5      # недоделанный прогресс старше — это уже прошлое событие, начинаем с нуля
POTIONS = 5                 # доливка: 5 больших зелий = +1000 энергии
OK_WAIT = 6 * 60            # зачистка 40 раз идёт ~1,5 мин; ждём «ОК» не дольше 6 мин

PATCH_BOXES.update({
    "cq_hall": (80, 5, 270, 38),            # «Зал событий»
    "cq_label": (42, 252, 142, 294),        # пункт «Отважное завоевание» (ищем по высоте)
    "cq_page": (755, 378, 905, 402),        # «Текущие очки:» на странице события
    "cq_n40": (462, 203, 488, 219),         # «40» в «Выполнить быструю зачистку: 40 р.»
    "cq_n10": (462, 203, 488, 219),         # «10»
    "cq_energy_win": (340, 80, 620, 110),   # «Восстановить энергию»
    "cq_potion_big": (85, 145, 215, 190),   # «Большое зелье энергии» (первая карточка)
    "cq_use_dlg": (360, 100, 600, 130),     # «Использовать предмет»
})

EVENTS_ICON = (905, 50)          # «События» на главном (+ сдвиг от баннера)
LIST_X = (42, 142)
LIST_Y = (60, 520)
CONQ_GO = (835, 471)             # «Вперёд» на странице события
CLAIM_ALL = (295, 141)           # «Получить все» — награды за очки события (золотая, если есть что забрать)
CLAIM_BOX = (252, 130, 340, 154)
SWEEP_MAX = (735, 248)
SWEEP_PLUS = (679, 248)
SWEEP_START = (572, 434)
SWEEP_CANCEL = (380, 434)
SWEEP_OK = (676, 435)
ENERGY_PLUS = (911, 22)
POTION_USE = (152, 391)          # «Использовать» у «Большого зелья энергии»
USE_PLUS = (597, 321)
USE_OK = (565, 398)
ENERGY_CLOSE = (897, 52)


def _gold(r, g, b):
    return r > 190 and g > 120 and b < 100


class _Shift:
    def __init__(self, fr, dy):
        self.fr, self.dy = fr, dy

    def rgb(self, x, y):
        return self.fr.rgb(x, min(max(y + self.dy, 0), 539))


class Conquest:
    def __init__(self, bot):
        self.b = bot
        inst = getattr(bot, "INSTANCE", None) or "default"
        self.state_file = os.path.join(HERE, f"conquest_state_{inst}.json")
        self.raid = wor_raid.Raid(bot)
        try:
            self.st = json.load(open(self.state_file, encoding="utf-8-sig"))
        except (OSError, ValueError):
            self.st = {}

    # ---------- состояние ----------
    def save(self):
        json.dump(self.st, open(self.state_file, "w", encoding="utf-8"), ensure_ascii=False)

    @staticmethod
    def _days_since(day):
        try:
            return (datetime.date.fromisoformat(game_day()) - datetime.date.fromisoformat(day)).days
        except (TypeError, ValueError):
            return 10 ** 6

    def progress(self):
        if self._days_since(self.st.get("progress_day")) > PROGRESS_KEEP_DAYS:
            return 0
        return int(self.st.get("progress", 0))

    def add_progress(self, n):
        self.st["progress"] = self.progress() + n
        self.st["progress_day"] = game_day()
        self.save()

    # ---------- экран ----------
    def on(self, fr, name, lim=PATCH_OK, step=2):
        return fr is not None and patch_diff(fr, name, step=step) < lim

    def wait(self, cond, timeout, every=1.0):
        t_end = time.time() + timeout
        while time.time() < t_end:
            fr = self.b.grab()
            if fr is not None and cond(fr):
                return fr
            time.sleep(every)
        return None

    def tap(self, xy, why, pause=2.0):
        self.b.tap(*xy, why)
        time.sleep(pause)

    def find_label(self, fr):
        """y-сдвиг пункта «Отважное завоевание» в списке слева или None."""
        y1 = PATCH_BOXES["cq_label"][1]
        best = None
        for dy in range(LIST_Y[0] - y1, LIST_Y[1] - PATCH_BOXES["cq_label"][3] + 1, 3):
            d = patch_diff(_Shift(fr, dy), "cq_label", step=3)
            if best is None or d < best[1]:
                best = (dy, d)
        if best and best[1] < PATCH_OK:
            return best[0]
        return None

    def close_congrats(self, tries=3):
        for _ in range(tries):
            fr = self.b.grab()
            txt = fr is not None and self.b.find_blue_text(fr)
            if not txt:
                return
            self.b.tap(*fr.to_screen(txt[0], txt[1]), "Коснитесь, чтобы закрыть")
            time.sleep(2)

    # ---------- маршрут ----------
    def open_event(self):
        """Главный -> «События» -> «Отважное завоевание». -> True / False (события нет) / None (сбой)."""
        from wor_quests import icons_dy
        fr = self.b.grab()
        if not (fr and self.b.is_main_screen(fr)):
            self.b.log("Завоевание: не на главном экране — пропуск")
            return None
        self.tap((EVENTS_ICON[0], EVENTS_ICON[1] + icons_dy(fr)), "События", 3.5)
        fr = self.wait(lambda f: self.on(f, "cq_hall"), 15)
        if not fr:
            self.b.log("Завоевание: «Зал событий» не открылся")
            return None
        time.sleep(1.0)
        dy = None
        for attempt in range(3):                   # пункта не видно — листаем список вниз
            fr = self.b.grab()
            dy = self.find_label(fr) if fr else None
            if dy is not None:
                break
            self.b.shell("input swipe 100 420 100 160 600")
            time.sleep(1.5)
        if dy is None:
            return False
        bx = PATCH_BOXES["cq_label"]
        self.tap(((bx[0] + bx[2]) // 2, (bx[1] + bx[3]) // 2 + dy), "Отважное завоевание", 3)
        if not self.wait(lambda f: self.on(f, "cq_page"), 10):
            self.b.log("Завоевание: страница события не открылась")
            return None
        return True

    def claim(self):
        """На странице события: «Получить все» за очки, если кнопка золотая. -> True, если забрали."""
        fr = self.b.grab()
        if fr is None:
            return False
        x1, y1, x2, y2 = CLAIM_BOX
        gold = sum(1 for y in range(y1, y2, 2) for x in range(x1, x2, 2) if _gold(*fr.rgb(x, y)))
        if gold < 150:
            return False
        self.tap(CLAIM_ALL, "Получить все (награды за очки)", 3)
        self.close_congrats()
        self.b.log("Завоевание: награды за очки забраны («Получить все»)")
        return True

    @staticmethod
    def bar_gold(fr, x, y=BAR_Y):
        """Светлая золотая заливка полосы очков в точке (x, y): R>200, G>170, B<230."""
        hits = 0
        for dy in (-2, -1, 0, 1, 2):
            r, g, b = fr.rgb(x, y + dy)
            if r > 200 and g > 170 and b < 230:
                hits += 1
        return hits >= 2

    def already_done(self, fr):
        """На странице события очков уже больше ~3400: это событие мы прошли (в новом полоса пустая)."""
        return fr is not None and all(self.bar_gold(fr, x) for x in (BAR_X_DONE - 40, BAR_X_DONE, BAR_X_DONE + 10))

    def to_stage(self):
        """Страница события -> «Вперёд» -> Рейд для снаряжения III -> этап выше текущего (с быстрой зачисткой)."""
        r = self.raid
        # по координатам с паузами (без проверки экранов по образцам — вид экранов рейда меняется)
        self.tap(CONQ_GO, "Вперёд", 5)
        self.tap(wor_raid.EQUIP_RAID, "Рейд для снаряжения", 4)
        self.tap(wor_raid.EQUIP_III_GO, "Вперёд — III", 6)
        fr = self.b.grab()
        if r.on(fr, "raid_sweep_btn"):
            return True
        y = r.selected_row(fr)
        for _ in range(5):                          # список этапов может ещё доезжать до выбранного
            if y is not None and y - wor_raid.ROW_STEP >= 80:
                break
            time.sleep(1.2)
            fr = self.b.grab()
            if r.on(fr, "raid_sweep_btn"):
                return True
            y = r.selected_row(fr)
        if y is None or y - wor_raid.ROW_STEP < 80:
            self.b.log("Завоевание: не нашёл выбранный этап в списке")
            return False
        self.b.log(f"Завоевание: этап выше текущего (y={y - wor_raid.ROW_STEP})")
        self.tap((64, y - wor_raid.ROW_STEP), "этап выше", 1)
        return bool(r.wait("raid_sweep_btn", 8))

    def set_count(self, n):
        """В окне быстрой зачистки поставить n (40 — MAX, 10 — плюсом). -> True, если на экране ровно n."""
        if n == BATCH:
            self.tap(SWEEP_MAX, "MAX", 1.5)
        else:
            for _ in range(n - 1):
                self.b.tap(*SWEEP_PLUS, "+")
                time.sleep(0.6)
            time.sleep(1.0)
        fr = self.b.grab()
        name = {40: "cq_n40", 10: "cq_n10"}.get(n)
        if not name:
            return True                             # образца нет — верим плюсикам
        return self.on(fr, name, lim=3, step=1)

    def refill_energy(self):
        """«+» у энергии -> «Большое зелье энергии» x POTIONS. -> True, если использовали."""
        self.tap(ENERGY_PLUS, "+ энергия", 3)
        fr = self.wait(lambda f: self.on(f, "cq_energy_win"), 8)
        if not fr:
            self.b.log("Завоевание: окно «Восстановить энергию» не открылось")
            return False
        if not self.on(fr, "cq_potion_big"):
            self.b.log("Завоевание: первой карточкой не «Большое зелье энергии» — ничего не трогаю")
            self.tap(ENERGY_CLOSE, "закрыть", 2)
            return False
        self.tap(POTION_USE, "Использовать (большое зелье)", 2.5)
        if not self.wait(lambda f: self.on(f, "cq_use_dlg"), 6):
            self.b.log("Завоевание: окно «Использовать предмет» не открылось (зелья кончились?)")
            self.tap(ENERGY_CLOSE, "закрыть", 2)
            return False
        for _ in range(POTIONS - 1):
            self.b.tap(*USE_PLUS, "+")
            time.sleep(0.6)
        self.tap(USE_OK, f"Использовать {POTIONS}", 3)
        self.close_congrats()
        fr = self.b.grab()
        if self.on(fr, "cq_energy_win"):
            self.tap(ENERGY_CLOSE, "закрыть окно энергии", 2)
        self.b.log(f"Завоевание: долил энергию — {POTIONS} больших зелий (+{POTIONS * 200})")
        return True

    def sweep(self, n):
        """Одна партия быстрой зачистки на n. -> True, если «ОК» нажали (партия засчитана)."""
        r = self.raid
        for attempt in range(2):
            self.tap(wor_raid.SWEEP_BTN, "Быстрая зачистка", 1)
            if not r.wait("raid_sweep_dlg", 10):
                return False
            if self.set_count(n):
                break
            self.tap(SWEEP_CANCEL, "Отмена", 2)
            if attempt or not self.refill_energy():
                self.b.log(f"Завоевание: не получается поставить {n} зачисток (энергия/билеты?) — стоп")
                return False
            time.sleep(1.0)
        self.tap(SWEEP_START, "Начать", 3)
        # зачистка идёт сама; каждые 5 с смотрим, не появилась ли золотая «ОК»
        ok = self.wait(lambda f: r.on(f, "raid_result") and
                       sum(1 for y in range(422, 450, 2) for x in range(610, 745, 3) if _gold(*f.rgb(x, y))) >= 200,
                       OK_WAIT, every=5)
        if not ok:
            self.b.log("Завоевание: «ОК» после зачистки не дождался")
            return False
        self.tap(SWEEP_OK, "ОК", 3)
        self.close_congrats()
        return bool(r.wait("raid_sweep_btn", 10))

    # ---------- задача ----------
    def run(self):
        done = self.st.get("done")
        if done and self._days_since(done) < PAUSE_DAYS:
            self.b.log(f"Завоевание: выполнено {done} — {PAUSE_DAYS} дн. не проверяю")
            return False
        left = TOTAL - self.progress()
        if left <= 0:
            self.st.update({"done": game_day(), "progress": 0})
            self.save()
            return False
        ev = self.open_event()
        if ev is False:
            self.b.log("Завоевание: события «Отважное завоевание» сейчас нет — проверю завтра")
            self.raid.back_to_main()
            return False
        if ev is None:
            self.raid.back_to_main()
            return False
        self.claim()                                # что накопилось с прошлого раза
        time.sleep(1.0)
        if self.already_done(self.b.grab()):
            self.b.log(f"Завоевание: на странице события уже набрано больше 3400 очков — зачистки не нужны, "
                       f"следующая проверка через {PAUSE_DAYS} дн.")
            self.st.update({"done": game_day(), "progress": 0, "progress_day": game_day()})
            self.save()
            self.raid.back_to_main()
            return False
        if not self.to_stage():
            self.raid.back_to_main()
            return False
        self.b.log(f"Завоевание: осталось {left} быстрых зачисток из {TOTAL}")
        while left > 0:
            n = BATCH if left >= BATCH else left
            if not self.sweep(n):
                break
            self.add_progress(n)
            left = TOTAL - self.progress()
            self.b.log(f"Завоевание: +{n} зачисток, сделано {self.progress()}/{TOTAL}")
        if left <= 0:
            self.st.update({"done": game_day(), "progress": 0, "progress_day": game_day()})
            self.save()
            self.b.log(f"Завоевание: готово — {TOTAL} быстрых зачисток; следующая проверка через неделю")
        self.raid.back_to_main()
        self.claim_now()                            # очки за зачистки -> награды на странице события
        return left <= 0

    def claim_now(self):
        """Зайти на страницу события и забрать награды за очки (отдельно: --only conquest_claim)."""
        ev = self.open_event()
        if ev:
            if not self.claim():
                self.b.log("Завоевание: наград за очки забирать нечего")
        self.raid.back_to_main()
