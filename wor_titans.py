"""Гильдия → «Руины титанов» (еженедельно, сброс в понедельник).

Разделы слева по очереди: Апокалипсис I, Апокалипсис II, Матрица I. В каждом:
  «Получить награды» (если есть) → сундук → «Доп. награды»: молот или кристалл укрепления,
  иначе средняя → «Бой» → «Автобитва» (только если синяя: серая = первый бой нужно пройти вручную)
  → ждём конец боя, как в Драконовой пади → назад к следующему разделу.
Закрытый раздел (замок) или уже пройденный («Бой» серый) — пропускаем.
"""
import datetime
import json
import os
import time

from wor_arena import PATCH_BOXES, PATCH_DIR, patch_diff, PATCH_OK
from wor_day import game_day
from wor_tasks import Tasks, GUILD_BTN, GUILD_INFO_TAB, BACK, BOTTOM, FINISH_BTN, TAB_PAUSE

PATCH_BOXES.update({
    "ruins_screen": (100, 8, 320, 40),         # заголовок «Руины титанов»
    "ruins_choice": (355, 65, 605, 108),       # «Доп. награды»
    "ruins_auto_on": (785, 397, 925, 420),     # синяя «Автобитва» на экране «Команда»
    "ruins_complete": (330, 90, 640, 150),     # «COMPLETE» после боя
    "ruins_save_ok": (300, 212, 660, 265),     # «Герои… будут заблокированы. Сохранить отряд?»
    "matrix_teams": (75, 5, 330, 38),          # Матрица: «Изменить команды» (две формы)
})
HERE = os.path.dirname(os.path.abspath(__file__))
RUINS_CARD = (780, 180)
SECTIONS = [("Апокалипсис I", (125, 90)), ("Апокалипсис II", (125, 155)), ("Матрица I", (125, 220))]
STAGES = {"Матрица I": 2}       # боёв в разделе за неделю (в Матрице два этапа подряд), остальным — 1
CLAIM = (478, 474)
CLAIM_BOX = (405, 460, 555, 490)
FIGHT = (866, 477)
FIGHT_BOX = (805, 462, 928, 492)
AUTO = (847, 408)
SAVE_FINISH = (840, 493)        # «Сохранить», после него на том же месте — «Завершить»
SAVE_OK = (577, 369)            # «ОК» в «Герои … будут заблокированы. Сохранить отряд?»
NOSAVE_BOX = (575, 478, 735, 508)   # синяя «Не сохранять» — есть только до сохранения
# экран команды: Апокалипсис — «Автобитва» y≈408, Матрица (экран формы) — y≈398; ищем синюю в общей полосе
AUTO_BOX = (760, 380, 935, 430)
TEAM_START_BOX = (760, 440, 935, 485)       # золотая «Начать» (замер 916–1005; на экране руин «Бой» — 262)
# Матрица, «Изменить команды»: «Бой» у формы «Оплот» и у «Разрушителя заклинаний» (золотая = ещё не пройдена)
MATRIX_FORMS = [((782, 205), (705, 185, 860, 225)), ((782, 410), (705, 392, 860, 432))]
# окно «… будут заблокированы. Начать бой? / Сохранить?»: синяя «Отмена» и золотая «ОК» (y 349 или 369)
DLG_OK_BOX = (490, 330, 665, 392)
DLG_CANCEL_BOX = (295, 330, 470, 392)
# «Доп. награды»: три карточки; иконка и кнопка «Получить»
SLOTS = [((185, 215, 250, 285), (217, 370)), ((447, 215, 512, 285), (479, 370)), ((709, 215, 774, 285), (742, 370))]
WANT = ("ruins_ico_hammer", "ruins_ico_crystal")      # молот или кристалл укрепления, иначе средняя
ICON_OK = 25
BATTLE_TIMEOUT = 10 * 60


def week_key():
    """Понедельник текущей игровой недели (сброс — в понедельник в 10:00)."""
    d = datetime.date.fromisoformat(game_day())
    return (d - datetime.timedelta(days=d.weekday())).isoformat()


def _gold(r, g, b):
    return r > 190 and g > 120 and b < 100


def _blue(r, g, b):
    return b > 150 and b > r + 50


def count(fr, box, pred, step=2):
    x1, y1, x2, y2 = box
    return sum(1 for y in range(y1, y2, step) for x in range(x1, x2, step) if pred(*fr.rgb(x, y)))


def icon_diff(fr, name, box, step=2):
    try:
        ref = open(os.path.join(PATCH_DIR, name + ".rgb"), "rb").read()
    except OSError:
        return 255.0
    x1, y1, x2, y2 = box
    w = x2 - x1
    tot = n = 0
    for y in range(y1, y2, step):
        for x in range(x1, x2, step):
            i = ((y - y1) * w + (x - x1)) * 3
            r, g, b = fr.rgb(x, y)
            tot += abs(r - ref[i]) + abs(g - ref[i + 1]) + abs(b - ref[i + 2])
            n += 3
    return tot / n if n else 255.0


_title_px = None


def title_match(fr):
    """Доля белых пикселей букв эталона «Руины титанов», которые белые и на кадре (0..1)."""
    global _title_px
    x1, y1, x2, y2 = PATCH_BOXES["ruins_screen"]
    if _title_px is None:
        try:
            ref = open(os.path.join(PATCH_DIR, "ruins_screen.rgb"), "rb").read()
        except OSError:
            return 0.0
        w = x2 - x1
        _title_px = [(x1 + (i // 3) % w, y1 + (i // 3) // w) for i in range(0, len(ref), 3 * 2)
                     if min(ref[i], ref[i + 1], ref[i + 2]) > 215]
        _title_px = [(x, y) for x, y in _title_px if x < 268]     # только буквы, без «!» и светлого фона справа
    if not _title_px:
        return 0.0
    # Матрица (фиолетовый фон): буквы бледнее и сдвинуты на 1–2 px — порог 140 и лучший из сдвигов
    # белая вспышка в бою тоже «совпадает» (30.11 бой приняли за экран руин): вокруг букв должно быть темнее
    lit = sum(min(fr.rgb(x, y)) > 200 for x in range(108, 268) for y in range(10, 38)) / (160 * 28)
    if lit > 0.6:
        return 0.0
    return max(sum(1 for x, y in _title_px if min(fr.rgb(x + dx, y + dy)) > 140)
               for dx in (-2, -1, 0, 1) for dy in (0, 1)) / len(_title_px)


class Titans(Tasks):
    def __init__(self, bot):
        super().__init__(bot)
        self.wpath = os.path.join(HERE, f"titans_state_{getattr(bot, 'INSTANCE', 'default')}.json")
        try:
            w = json.load(open(self.wpath, encoding="utf-8-sig"))
        except (OSError, ValueError):
            w = {}
        self.w = w if w.get("week") == week_key() else {"week": week_key()}

    def on(self, fr, name):
        # заголовок «Руины титанов» — на разном фоне (Апокалипсис красный, Матрица фиолетовая): сверяем только белые буквы
        if name == "ruins_screen":
            return fr is not None and title_match(fr) >= 0.5     # замер 30.11: Апокалипсис 0.99, Матрица 0.64–0.69, чужие ≤ 0.31
        return super().on(fr, name)

    def wmark(self, key, val=True):
        self.w[key] = val
        json.dump(self.w, open(self.wpath, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    def snap(self, tag):
        try:
            return self.b.save_shot(f"titans_{tag}") if hasattr(self.b, "save_shot") else ""
        except Exception:
            return ""

    # ---------- проход ----------
    def run(self):
        if self.w.get("done"):
            return self.b.log("Руины титанов: на этой неделе уже пройдены — пропуск")
        if not self.at_main("Руины титанов"):
            return False
        self.b.log("Руины титанов: открываю")
        self.tap(GUILD_BTN, "Гильдия")
        if not self.wait("guild_screen", 15):
            self.b.log("Руины титанов: гильдия не открылась")
            return self.to_main() and False
        self.tap(GUILD_INFO_TAB, "Информация о гильдии")
        time.sleep(TAB_PAUSE)
        self.tap(RUINS_CARD, "Руины титанов")
        if not self.wait("ruins_screen", 15):
            self.b.log("Руины титанов: экран не открылся")
            return self.to_main() and False
        time.sleep(1.5)
        manual, failed = [], False
        for name, xy in SECTIONS:
            if self.w.get(name):
                self.b.log(f"{name}: на этой неделе уже пройден")
                continue
            try:
                res = self.section(name, xy)
            except Exception as e:
                self.b.log(f"{name}: ошибка {e!r}")
                res = "error"
            if res == "manual":
                manual.append(name)
            elif res == "error":
                failed = True                               # неделю не закрываем — повторить в следующий раз
            if not self.on(self.b.grab(), "ruins_screen"):
                self.back_to_ruins()
        if manual:
            self.wmark("manual", manual)
        elif not failed:
            self.wmark("done")
        self.to_main()
        return True

    def section(self, name, xy):
        self.tap(xy, name)
        time.sleep(TAB_PAUSE + 0.5)
        fr = self.b.grab()
        if fr and count(fr, CLAIM_BOX, _gold) >= 300:          # замер: кнопка есть 690, нет 56
            self.b.log(f"{name}: «Получить награды»")
            self.tap(CLAIM, "Получить награды")
            time.sleep(2.0)
            self.claim_flow(name)
            time.sleep(1.0)
            fr = self.b.grab()
        need = STAGES.get(name, 1)
        res = "skip"
        while self.w.get(f"{name}:боёв", 0) < need:
            fr = self.b.grab()
            if not (fr and count(fr, FIGHT_BOX, _gold) >= 150):
                self.b.log(f"{name}: «Бой» неактивен (закрыто или уже пройдено) — пропуск")
                break
            res = self.fight_once(name)
            if res == "locked":
                self.wmark(name)
                return "skip"
            if res != "ok":
                return res
            self.wmark(f"{name}:боёв", self.w.get(f"{name}:боёв", 0) + 1)
            if need > 1:
                self.b.log(f"{name}: этап {self.w[f'{name}:боёв']}/{need} пройден")
            time.sleep(2)
        if self.w.get(f"{name}:боёв", 0) >= need:
            self.wmark(name)
        return res

    def fight_once(self, name):
        """«Бой» → [Матрица: «Изменить команды» → «Бой» у непройденной формы → «Начать бой?» ОК]
        → экран команды → «Автобитва» (только синяя) → конец боя."""
        self.tap(FIGHT, "Бой")
        team = None
        saw_teams = False         # Матрица открыта не на всех аккаунтах (25.11: только Stix)
        form_tapped = False       # «ОК» жмём только в «Начать бой?» сразу после выбора формы Матрицы —
        for _ in range(12):       # не в других окнах (например, покупка ключей, если их 0)
            time.sleep(1.0)
            fr = self.b.grab()
            if not fr:
                continue
            if patch_diff(fr, "matrix_teams") < PATCH_OK:
                saw_teams = True
                form = next((xy for xy, box in MATRIX_FORMS if count(fr, box, _gold) >= 300), None)
                if not form:
                    self.b.log(f"{name}: обе формы уже пройдены")
                    self.tap(BACK, "назад")
                    self.wait("ruins_screen", 10)
                    return "done"
                self.b.log(f"{name}: форма {1 if form == MATRIX_FORMS[0][0] else 2} — «Бой»")
                self.tap(form, "Бой (форма)")
                form_tapped = True
                continue
            if form_tapped and self.dialog_ok(fr, f"{name}: «Начать бой?» — ОК"):
                form_tapped = False
                continue
            if count(fr, TEAM_START_BOX, _gold) >= 700:            # экран команды: «Начать» внизу справа
                time.sleep(1.5)                                     # «Автобитва» прорисовывается не сразу
                team = self.b.grab()
                break
        if team is None and name.startswith("Матрица") and not saw_teams:
            self.b.log(f"{name}: «Изменить команды» не открылось — раздел закрыт на этом аккаунте, пропуск до след. недели")
            self.tap(BACK, "назад")
            return "locked"
        if team is None:
            self.b.log(f"{name}: экран команды не открылся")
            return "error"
        ys = [y for y in range(AUTO_BOX[1], AUTO_BOX[3], 2) for x in range(AUTO_BOX[0], AUTO_BOX[2], 4)
              if _blue(*team.rgb(x, y))]
        if len(ys) < 300:
            self.b.log(f"{name}: «Автобитва» неактивна — первый бой нужно пройти вручную, пропускаю")
            self.tap(BACK, "назад")
            self.back_to_ruins()
            return "manual"
        self.b.log(f"{name}: «Автобитва»")
        self.tap((847, sum(ys) // len(ys)), "Автобитва")
        if self.wait_battle_end(name):
            return "ok"
        return "error"

    def dialog_ok(self, fr, why):
        """Окно с «Отмена» (синяя) и «ОК» (золотая) посередине — жмём ОК. -> True, если было."""
        gold_ys = [y for y in range(DLG_OK_BOX[1], DLG_OK_BOX[3], 2) for x in range(DLG_OK_BOX[0], DLG_OK_BOX[2], 2)
                   if _gold(*fr.rgb(x, y))]
        if len(gold_ys) >= 500 and count(fr, DLG_CANCEL_BOX, _blue) >= 400:
            self.b.log(why)
            self.tap((577, sum(gold_ys) // len(gold_ys)), "ОК")
            time.sleep(3)
            return True
        return False

    def claim_flow(self, name):
        """Сундук → «Доп. награды» (выбор) → сундук, пока не вернёмся на экран руин."""
        picked = False
        for _ in range(15):
            time.sleep(1.2)
            fr = self.b.grab()
            if not fr:
                continue
            if self.on(fr, "ruins_screen") and not self.b.find_blue_text(fr):
                return
            if not picked and self.on(fr, "ruins_choice"):
                diffs = [(min(icon_diff(fr, w, box) for w in WANT), i) for i, (box, _) in enumerate(SLOTS)]
                best, i = min(diffs)
                if best >= ICON_OK:
                    i = 1
                    self.b.log(f"{name}: доп. награда — молота и кристалла нет, беру среднюю")
                else:
                    self.b.log(f"{name}: доп. награда — {'молот/кристалл'} (карточка {i + 1}, отличие {best:.0f})")
                self.tap(SLOTS[i][1], "Получить (доп. награда)")
                picked = True
                time.sleep(2.0)
                continue
            self.tap(BOTTOM, "закрыть награду")

    def wait_battle_end(self, name):
        """Конец боя: COMPLETE → «Сохранить» → «ОК» (герои блокируются) → COMPLETE → «Завершить» → экран руин.
        «Сохранить» — всегда (решение пользователя 16.11)."""
        time.sleep(8)
        t_end = time.time() + BATTLE_TIMEOUT
        saved = asked = False
        while time.time() < t_end:
            fr = self.b.grab()
            if asked and fr and self.dialog_ok(fr, f"{name}: «… будут заблокированы. Сохранить?» — ОК"):
                saved, asked = True, False
                continue
            if fr and patch_diff(fr, "ruins_complete") < PATCH_OK + 8:
                if count(fr, NOSAVE_BOX, _blue) >= 300 and not saved:
                    asked = True
                    self.b.log(f"{name}: бой окончен — «Сохранить» результат")
                    self.tap(SAVE_FINISH, "Сохранить")
                    time.sleep(3)
                    continue
                self.b.log(f"{name}: результат сохранён — «Завершить»")
                self.tap(SAVE_FINISH, "Завершить")
                time.sleep(6)
                self.back_to_ruins()
                return saved
            if self.on(fr, "btn_back"):
                self.b.log(f"{name}: бой окончен — «Назад»")
                self.tap((816, 486), "Назад")
                time.sleep(4)
                self.back_to_ruins()
                return True
            if self.ruins_after_battle(fr):
                time.sleep(5)                                   # одиночный кадр мог быть вспышкой — смотрим ещё раз
                if not self.ruins_after_battle(self.b.grab()):
                    continue
                self.snap("after_battle")
                self.b.log(f"{name}: вернулись на экран руин")
                return True
            time.sleep(10)
        self.b.log(f"{name}: конец боя не дождался за {BATTLE_TIMEOUT // 60} мин")
        return False

    def ruins_after_battle(self, fr):
        """Строже, чем on("ruins_screen"): в бою светлый фон сходил за заголовок (30.11 бой прервали).
        Нужна ещё зелёная плашка таймера под «Расчет через» (замер: на экране руин ~550, в бою 0)."""
        if not self.on(fr, "ruins_screen"):
            return False
        n = 0
        for x in range(790, 930, 2):
            for y in range(78, 95, 2):
                r, g, b = fr.rgb(x, y)
                n += g > r + 20 and g > b + 15 and 55 < g < 170
        return n >= 300

    def back_to_ruins(self):
        for _ in range(10):                                # после «Завершить» ещё экран загрузки
            fr = self.b.grab()
            if self.on(fr, "ruins_screen"):
                return True
            if fr and patch_diff(fr, "ruins_complete") < PATCH_OK + 8:
                self.tap(SAVE_FINISH, "Сохранить/Завершить")
            elif fr and self.b.find_blue_text(fr):
                self.tap(BOTTOM, "закрыть окно")
            elif (fr and count(fr, TEAM_START_BOX, _gold) >= 700) or patch_diff(fr, "matrix_teams") < PATCH_OK:
                self.tap(BACK, "назад")                     # экран команды / форм — внизу герои, тапать нельзя
            else:
                self.tap(BOTTOM, "закрыть окно")
            time.sleep(3)
        return False
