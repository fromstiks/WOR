"""Задачи вместо макроса «Ежедневка» (по шагам пользователя, каждое нажатие ждёт свой экран).

Рудник:  главный -> рудник -> «Получить» -> закрыть окно награды тапом снизу -> назад.
Гильдия: главный -> «Гильдия» -> «Информация о гильдии» -> «Драконова падь» ->
         для Кошмар IV и Кошмар III: выбрать -> «Получить награды» (если есть) ->
         тапы снизу раз в секунду, пока окно наград не закроется -> «Автобитва» ->
         каждые 15 с проверять, не появилась ли «Завершить», -> нажать ->
         назад -> «Задания гильдии» -> жать верхнюю «Получить», пока она есть
         (каждый раз закрывая окно награды) -> назад на главный.
"""
import datetime
import json
import os
import time

from wor_arena import PATCH_BOXES, patch_diff, PATCH_OK
import sys as _sys
_sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))) if os.path.dirname(os.path.abspath(__file__)) not in _sys.path else None
from wor_day import game_day   # игровые сутки: сброс в 10:00  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))

PATCH_BOXES.update({
    "mine_screen": (186, 482, 314, 516),        # кнопка «Улучшить» на экране рудника
    "guild_screen": (95, 8, 250, 38),           # заголовок «Гильдия»
    "guild_info_sel": (25, 68, 220, 128),       # выбрана вкладка «Информация о гильдии»
    "guild_quests_sel": (25, 207, 220, 267),    # выбрана вкладка «Задания гильдии»
    "dragon_screen": (100, 5, 345, 40),         # заголовок «Драконова падь»
    "dragon_claim": (395, 442, 565, 482),       # «Получить награды»
    "dragon_auto": (680, 448, 805, 482),        # «Автобитва»
    "dragon_k4_sel": (40, 410, 210, 446),       # выбран «Кошмар IV»
    "dragon_k3_sel": (40, 345, 210, 381),       # выбран «Кошмар III»
    "guild_finish": (770, 476, 912, 512),       # «Завершить» после боя
    "gq_claim": (808, 214, 908, 240),           # верхняя «Получить» в заданиях гильдии
})

# 24.11.2026 после обновления у заголовков появился значок «!» — новые образцы рядом со старыми
PATCH_BOXES["dragon_screen_2"] = PATCH_BOXES["dragon_screen"]
PATCH_BOXES["dragon_auto_2"] = PATCH_BOXES["dragon_auto"]
TASK_VARIANTS = {"dragon_screen": ("dragon_screen", "dragon_screen_2"),
                 "dragon_auto": ("dragon_auto", "dragon_auto_2")}

# переходы, где образец экрана необязателен (см. Tasks.wait); покупки/траты сюда НЕ добавлять
NAV_SCREENS = {"mine_screen", "guild_screen", "guild_quests_sel", "war_screen", "tide_screen", "friends_screen",
               "energy_dlg", "fp_dlg", "pass_screen", "shop_tab_guild", "shop_tab_arena", "shop_tab_awaken"}
NAV_WAIT = 6

MINE_BUILDING = (741, 199)
MINE_BUILDING_SHIFTED = (752, 222)     # проверено 13.11 при баннере «Повышение шанса»
MINE_CLAIM = (748, 499)
GUILD_BTN = (461, 470)
GUILD_INFO_TAB = (120, 97)
GUILD_QUESTS_TAB = (120, 235)
DRAGON_CARD = (780, 90)
DRAGON_LEVELS = [("Кошмар IV", (130, 428), "dragon_k4_sel"), ("Кошмар III", (130, 363), "dragon_k3_sel")]
DRAGON_CLAIM = (478, 462)
DRAGON_AUTO = (744, 463)
FINISH_BTN = (840, 493)
GQ_CLAIM = (858, 227)
BOTTOM = (480, 515)
BACK = (34, 22)
BATTLE_CHECK_EVERY = 15
TAB_PAUSE = 2.0          # пауза после переключения вкладки/экрана: прогрузка и подвисания игры
BATTLE_TIMEOUT = 10 * 60


def state_path(inst):
    return os.path.join(HERE, f"tasks_state_{inst}.json")


class Tasks:
    def __init__(self, bot):
        self.b = bot
        self.path = state_path(getattr(bot, "INSTANCE", "default"))
        self.st = self.load()

    # ---------- состояние за день ----------
    def load(self):
        today = game_day()
        try:
            st = json.load(open(self.path, encoding="utf-8-sig"))
        except (OSError, ValueError):
            st = {}
        return st if st.get("date") == today else {"date": today}

    def done(self, key):
        return bool(self.st.get(key))

    def mark(self, key):
        self.st[key] = True
        json.dump(self.st, open(self.path, "w", encoding="utf-8"), ensure_ascii=False)

    # ---------- базовые действия ----------
    def on(self, fr, name):
        # у экрана может быть несколько образцов: старый остаётся, новые (после обновлений игры) — рядом
        return fr is not None and any(patch_diff(fr, n) < PATCH_OK for n in TASK_VARIANTS.get(name, (name,)))

    def wait(self, name, timeout=15, every=0.8):
        """Ждём экран по образцу. Для простых переходов (NAV_SCREENS) образец необязателен: игра часто меняет
        вид экранов (24.11 — значок «!» у заголовков), поэтому не узнали за NAV_WAIT с — идём дальше по координатам.
        Экраны перед покупками/тратами сюда не входят — там образец обязателен."""
        t_end = time.time() + (min(timeout, NAV_WAIT) if name in NAV_SCREENS else timeout)
        while time.time() < t_end:
            fr = self.b.grab()
            if self.on(fr, name):
                return fr
            time.sleep(every)
        if name in NAV_SCREENS:
            self.b.log(f"  экран {name} по образцу не узнан — иду дальше по координатам")
            return self.b.grab() or True
        return None

    def tap(self, xy, why):
        self.b.tap(xy[0], xy[1], why)

    def close_rewards(self, until=None, max_taps=15):
        """Тапы снизу раз в секунду, пока видна «Коснитесь, чтобы закрыть» (или пока не появится экран until)."""
        n = 0
        for _ in range(max_taps):
            time.sleep(1.0)
            fr = self.b.grab()
            if until and self.on(fr, until):
                break
            if not until and not (fr and self.b.find_blue_text(fr)):
                break
            self.tap(BOTTOM, "закрыть награду")
            n += 1
        return n

    def to_main(self):
        n = 0
        for _ in range(10):                       # с запасом на подвисания игры
            fr = self.b.grab()
            if fr and self.b.is_main_screen(fr):
                return True
            if fr and self.b.find_blue_text(fr):
                self.tap(BOTTOM, "закрыть окно")
            else:
                n += 1
                self.b.go_back(n)                 # стрелка / ESC по очереди
            time.sleep(3.0)
        self.b.log("Не вернулись на главный экран")
        return False

    def at_main(self, who):
        fr = self.b.grab()
        if fr and self.b.is_main_screen(fr):
            return True
        self.b.log(f"{who}: не на главном экране — пропуск")
        return False

    # ---------- Рудник ----------
    def mine(self):
        if self.done("mine"):
            return self.b.log("Рудник: сегодня уже собран")
        if not self.at_main("Рудник"):
            return False
        self.b.log("Рудник: открываю")
        from wor_quests import icons_dy
        # при баннере вверху справа значок рудника закрыт подписью пропуска — жмём под ней
        self.tap(MINE_BUILDING_SHIFTED if icons_dy(self.b.grab()) else MINE_BUILDING, "рудник")
        if not self.wait("mine_screen", 10):
            self.b.log("Рудник: экран не открылся")
            self.to_main()
            return False
        time.sleep(1.0)
        self.tap(MINE_CLAIM, "Получить")
        time.sleep(1.5)
        n = self.close_rewards()
        self.b.log(f"Рудник: «Получить» нажато{', окно награды закрыто' if n else ' (награды не было)'}")
        self.mark("mine")
        self.to_main()
        return True

    # ---------- Гильдия ----------
    def guild(self):
        if self.done("dragon_k4") and self.done("dragon_k3") and self.done("guild_quests"):
            self.b.log("Гильдия: сегодня уже всё сделано — пропуск")
            return True
        if not self.at_main("Гильдия"):
            return False
        self.b.log("Гильдия: открываю")
        self.tap(GUILD_BTN, "Гильдия")
        if not self.wait("guild_screen", 15):
            self.b.log("Гильдия: экран не открылся")
            self.to_main()
            return False
        ok = True
        if not (self.done("dragon_k4") and self.done("dragon_k3")):
            ok = self.dragon()
        if self.on(self.b.grab(), "dragon_screen"):
            self.tap(BACK, "назад из Драконовой пади")
            self.wait("guild_screen", 10)
        if not self.done("guild_quests"):
            self.guild_quests()
        self.to_main()
        return ok

    def dragon(self):
        self.tap(GUILD_INFO_TAB, "Информация о гильдии")
        time.sleep(TAB_PAUSE)
        self.tap(DRAGON_CARD, "Драконова падь")
        if not self.wait("dragon_screen", 15):
            self.b.log("Драконова падь: экран не открылся")
            return False
        time.sleep(1.0)
        for name, xy, sel in DRAGON_LEVELS:
            key = "dragon_k4" if "IV" in name else "dragon_k3"
            if self.done(key):
                continue
            self.tap(xy, name)
            if not self.wait(sel, 6):
                self.b.log(f"Драконова падь: не удалось выбрать {name}")
                return False
            time.sleep(TAB_PAUSE)
            if self.on(self.b.grab(), "dragon_claim"):
                self.b.log(f"{name}: «Получить награды»")
                self.tap(DRAGON_CLAIM, "Получить награды")
                time.sleep(2.0)
                n = self.close_rewards(until="dragon_screen")
                self.b.log(f"{name}: награды открыты и закрыты ({n} тапов)")
            if not self.on(self.b.grab(), "dragon_auto"):
                self.b.log(f"{name}: нет кнопки «Автобитва» — пропуск")
                continue
            if not self.battle(name):
                return False
            self.mark(key)
        return True

    def battle(self, name):
        self.b.log(f"{name}: «Автобитва»")
        self.tap(DRAGON_AUTO, "Автобитва")
        time.sleep(6)
        fr = self.b.grab()
        if self.on(fr, "dragon_screen"):
            # бой не начался: нет попыток или появилось окно (например, покупка) — не трогаем
            self.b.log(f"{name}: бой не начался (нет попыток?) — закрываю окно и пропускаю")
            if fr and self.b.find_blue_text(fr):
                self.tap(BOTTOM, "закрыть окно")
            return False
        t_end = time.time() + BATTLE_TIMEOUT
        while time.time() < t_end:
            time.sleep(BATTLE_CHECK_EVERY)
            if self.on(self.b.grab(), "guild_finish"):
                self.b.log(f"{name}: бой окончен — «Завершить»")
                self.tap(FINISH_BTN, "Завершить")
                if not self.wait("dragon_screen", 40, every=2):
                    self.b.log(f"{name}: после «Завершить» не вернулись в Драконову падь")
                    return False
                time.sleep(1.0)
                return True
        self.b.log(f"{name}: «Завершить» не появилась за {BATTLE_TIMEOUT // 60} мин")
        return False

    def guild_quests(self):
        self.tap(GUILD_QUESTS_TAB, "Задания гильдии")
        if not self.wait("guild_quests_sel", 10):
            self.b.log("Задания гильдии: вкладка не открылась")
            return False
        time.sleep(TAB_PAUSE)
        got = 0
        for _ in range(8):
            if not self.wait("gq_claim", 4):      # список может прогружаться/подвиснуть
                break
            self.tap(GQ_CLAIM, "Получить")
            got += 1
            time.sleep(2.0)
            self.close_rewards(max_taps=4)
            time.sleep(1.0)
        self.b.log(f"Задания гильдии: получено наград: {got}")
        self.mark("guild_quests")
        return True

    def run(self, which=("mine", "guild")):
        for name in which:
            getattr(self, name)()
            time.sleep(2)
