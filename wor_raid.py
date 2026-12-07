"""Задача "Рейд для снаряжения III" — быстрая зачистка 5 раз, раз в день.

Шаги (по записанному макросу "Рейд", но каждый шаг ждёт свой экран):
  главный -> "Рейды" -> "Рейд для снаряжения" -> "Вперёд" у III ->
  слева выбран непройденный этап -> тап по этапу выше (пройденному) ->
  "Быстрая зачистка" -> "+" до "5 р." -> "Начать" -> "ОК" -> "Коснитесь..." -> назад до главного.
"""
import datetime
import json
import os
import time

from wor_arena import PATCH_BOXES, patch_diff, save_patch, PATCH_OK
import sys as _sys
_sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))) if os.path.dirname(os.path.abspath(__file__)) not in _sys.path else None
from wor_day import game_day   # игровые сутки: сброс в 10:00  # noqa: E402

SWEEPS = 5
STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "raid_state.json")


def state_path(instance):
    base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, f"raid_state_{instance}.json") if instance else STATE_FILE

PATCH_BOXES.update({
    "raid_menu": (75, 5, 175, 38),            # заголовок "Рейды"
    "raid_equip_list": (295, 276, 475, 296),  # строка "Рейд для снаряжения III" в списке
    "raid_stage": (78, 8, 330, 32),           # заголовок "Рейд для снаряжения III" — экран этапа
                                              # (раньше узнавали по баннеру события «Неутомимый рейдер» — оно кончилось)
    "raid_sweep_btn": (655, 440, 715, 512),   # кнопка "Быстрая зачистка" (только у пройденного)
    "raid_sweep_dlg": (245, 66, 705, 96),     # "Настроить попытки быстрой зачистки"
    "raid_sweep_5": (474, 201, 490, 217),     # синяя цифра "5" в "Выполнить быструю зачистку: 5 р."
    "raid_result": (235, 30, 730, 72),        # "Детали быстрой зачистки"
})

PATCH_BOXES["raid_equip_title"] = (78, 6, 320, 36)   # заголовок «Рейд для снаряжения» (24.11 строка III сдвинулась)
PATCH_BOXES["raid_stage_2"] = PATCH_BOXES["raid_stage"]       # экран этапа, снят 24.11 (другой фон за заголовком)
VARIANTS = {"raid_equip_list": ("raid_equip_list", "raid_equip_title"),
            "raid_stage": ("raid_stage", "raid_stage_2")}

RAIDS_ICON = (896, 373)
EQUIP_RAID = (313, 258)
EQUIP_III_GO = (702, 319)
SWEEP_BTN = (684, 470)
PLUS_BTN = (679, 248)
START_BTN = (572, 434)
CANCEL_BTN = (380, 434)
OK_BTN = (676, 435)
BACK_ARROW = (30, 22)
ROW_STEP = 52


def learn_patches(frames):
    """frames: {имя_эталона: путь к png} — один раз из записи."""
    import wor_bot
    for name, path in frames.items():
        save_patch(wor_bot.png_read(path), name)


class Raid:
    def __init__(self, bot, dry=False):
        self.b = bot
        self.dry = dry        # проверка: пройти все экраны, но не запускать зачистку
        inst = getattr(bot, "INSTANCE", None)
        self.state_file = state_path(inst)
        self.st = self.load()

    def load(self):
        try:
            return json.load(open(self.state_file, encoding="utf-8-sig"))
        except (OSError, ValueError):
            return {}

    def done_today(self):
        return self.st.get("date") == game_day()

    def mark_done(self):
        self.st = {"date": game_day()}
        json.dump(self.st, open(self.state_file, "w", encoding="utf-8"))

    def on(self, fr, name):
        if fr is None:
            return False
        if name == "raid_sweep_5":   # маленькая цифра — попиксельно и строже
            return patch_diff(fr, name, step=1) < 6    # "5" = 0, "1" = 14
        # у экрана может быть несколько образцов: старый оставляем, новые добавляем рядом
        return any(patch_diff(fr, n) < PATCH_OK for n in VARIANTS.get(name, (name,)))

    def wait(self, name, timeout=15):
        """Переходы (NAV) — образец необязателен: не узнали за 6 с — идём дальше по координатам."""
        nav = name in ("raid_menu", "raid_equip_list", "raid_stage", "raid_sweep_dlg")
        t_end = time.time() + (min(timeout, 6) if nav else timeout)
        while time.time() < t_end:
            fr = self.b.grab()
            if self.on(fr, name):
                return fr
            time.sleep(0.8)
        if nav:
            self.b.log(f"  Рейд: экран {name} по образцу не узнан — иду дальше по координатам")
            return self.b.grab() or True
        self.b.log(f"Рейд: не дождался экрана {name}")
        return None

    def selected_row(self, fr):
        """y центра подсвеченного этапа в списке слева (красная плашка тянется правее x=120)."""
        ys = [y for y in range(80, 505, 2)
              if any((lambda c: c[0] > 150 and c[0] - c[2] > 60)(fr.rgb(x, y)) for x in (121, 124, 127))]
        if not ys:
            return None
        runs, s = [], ys[0]
        for a, b in zip(ys, ys[1:] + [10 ** 6]):
            if b - a > 4:
                runs.append((s, a)); s = b
        big = max(runs, key=lambda r: r[1] - r[0])
        return (big[0] + big[1]) // 2

    def back_to_main(self):
        for _ in range(6):
            fr = self.b.grab()
            if fr and self.b.is_main_screen(fr):
                return True
            if self.on(fr, "raid_result"):
                self.b.tap(*OK_BTN, "ОК")
                time.sleep(2.5); continue
            txt = fr and self.b.find_blue_text(fr)
            if txt:
                self.b.tap(*fr.to_screen(txt[0], txt[1]), "Коснитесь, чтобы закрыть")
                time.sleep(2.0); continue
            back_n = getattr(self, "_back_n", 0) + 1
            self._back_n = back_n
            self.b.go_back(back_n)                # стрелка / ESC по очереди
            time.sleep(2.5)
        self.b.log("Рейд: не вернулись на главный экран")
        return False

    def run(self):
        if self.done_today() and not self.dry:
            self.b.log("Рейд: сегодня уже сделан — пропуск")
            return False
        fr = self.b.grab()
        if not (fr and self.b.is_main_screen(fr)):
            self.b.log("Рейд: не на главном экране — пропуск")
            return False
        ok = self._run()
        self.back_to_main()
        return ok

    def _run(self):
        self.b.log("Рейд: открываю «Рейды»")
        self.b.tap(*RAIDS_ICON, "Рейды")
        if not self.wait("raid_menu", 20):
            return False
        self.b.tap(*EQUIP_RAID, "Рейд для снаряжения")
        if not self.wait("raid_equip_list"):
            return False
        self.b.tap(*EQUIP_III_GO, "Вперёд — III")
        fr = self.wait("raid_stage", 20)
        if not fr:
            return False
        time.sleep(1.0)
        fr = self.b.grab()
        if not self.on(fr, "raid_sweep_btn"):
            y = self.selected_row(fr)
            for _ in range(5):                    # список этапов может ещё доезжать до выбранного
                if y is not None and y - ROW_STEP >= 80:
                    break
                time.sleep(1.2)
                fr = self.b.grab()
                if self.on(fr, "raid_sweep_btn"):
                    break
                y = self.selected_row(fr)
        if not self.on(fr, "raid_sweep_btn"):
            if y is None or y - ROW_STEP < 80:
                self.b.log("Рейд: не нашёл выбранный этап в списке")
                return False
            self.b.log(f"Рейд: выбран непройденный этап (y={y}) — беру предыдущий (y={y - ROW_STEP})")
            self.b.tap(64, y - ROW_STEP, "предыдущий этап")
            fr = self.wait("raid_sweep_btn", 8)
            if not fr:                                # тап мог потеряться, пока список доезжал — ещё раз
                self.b.tap(64, y - ROW_STEP, "предыдущий этап (повтор)")
                fr = self.wait("raid_sweep_btn", 8)
            if not fr:
                self.b.log("Рейд: у предыдущего этапа нет быстрой зачистки")
                return False
        self.b.tap(*SWEEP_BTN, "Быстрая зачистка")
        if not self.wait("raid_sweep_dlg", 10):
            return False
        # по координатам: из 1 плюсом до SWEEPS (образец «5» после обновления игры не совпадает — не нужен)
        time.sleep(0.8)
        for i in range(SWEEPS - 1):
            self.b.tap(*PLUS_BTN, "+")
            time.sleep(0.6)
        time.sleep(0.8)
        if self.dry:
            self.b.log(f"Рейд [проверка]: всё готово к зачистке x{SWEEPS} — жму «Отмена» вместо «Начать»")
            self.b.tap(*CANCEL_BTN, "Отмена")
            time.sleep(1.5)
            return True
        self.b.log(f"Рейд: быстрая зачистка x{SWEEPS} — «Начать»")
        self.b.tap(*START_BTN, "Начать")
        if not self.wait("raid_result", 40):
            return False
        self.mark_done()
        # окно результата дорисовывается — ранний тап теряется; жмём «ОК», пока окно не исчезнет
        for attempt in range(5):
            time.sleep(2.0)
            self.b.tap(*OK_BTN, "ОК")
            time.sleep(1.5)
            if not self.on(self.b.grab(), "raid_result"):
                break
            self.b.log(f"Рейд: «ОК» не сработал, повтор {attempt + 2}/5")
        # "Поздравляем!" — синяя надпись внизу
        t_end = time.time() + 15
        while time.time() < t_end:
            time.sleep(1.2)
            fr = self.b.grab()
            txt = fr and self.b.find_blue_text(fr)
            if txt:
                self.b.tap(*fr.to_screen(txt[0], txt[1]), "Коснитесь, чтобы закрыть")
                break
        self.b.log("Рейд: готово")
        return True
