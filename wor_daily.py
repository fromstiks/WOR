"""Остальная «Ежедневка» по шагам пользователя (каждое нажатие ждёт свой экран).

  tide      Военная комната -> Прилив -> «Получить добычу» -> ОК -> «Пропустить»
  energy    «+» у энергии -> Очки дружбы: обмен кратно 150, сколько хватает
  friends   Друзья -> «Быстр. получение и подарок» -> снова обмен энергии (если очков >= 150)
  passes    Пропуск золотого дракона (ежедн., еженед., за уровень) и Эльфийский (еженед., испытания, за уровень)
  market    Содружество гномов -> Чёрный рынок: «Умная покупка» -> «Купить», иначе обновить
            (бесплатно/за золото), стоп когда обновление за алмазы
  shops     Магазин гильдии: Древний кристалл (если монет хватает);
            Магазин арены: Большое зелье; Магазин пробуждения: Большое зелье и
            Молот преобразования за эпические жетоны (максимум, иначе по одному)

Покупки за реальные деньги: экраны «Магазин» и покупки пропуска распознаются и закрываются без нажатий.
"""
import time

from wor_arena import PATCH_BOXES, patch_diff, PATCH_OK
from wor_tasks import Tasks, BOTTOM, BACK, TAB_PAUSE

# Варианты образцов одного экрана: старый остаётся, новые добавляются рядом (templates\<имя>.rgb).
# Образец без файла просто не совпадает (patch_diff = 255), так что добавлять сюда безопасно.
VARIANTS = {
    # «Пропуск»: по умолчанию раскрыт Пропуск золотого дракона (тёмный фон) или Эльфийский (светлый)
    "pass_screen": ("pass_screen", "pass_screen_elf"),
    "pass_gold_open": ("pass_gold_open", "pass_gold_open_2"),
    "pass_elf_open": ("pass_elf_open", "pass_elf_open_2"),
}

PATCH_BOXES.update({
    "war_screen": (70, 5, 330, 38),
    "tide_screen": (70, 5, 320, 38),
    "tide_confirm": (260, 190, 700, 285),
    "energy_dlg": (330, 78, 630, 110),
    "fp_dlg": (390, 90, 570, 118),
    "friends_screen": (15, 25, 150, 58),
    "pass_screen": (85, 5, 240, 38),
    "pass_gold_open": (35, 130, 200, 270),
    "pass_elf_open": (35, 205, 200, 345),
    "pass_screen_elf": (85, 5, 240, 38),       # вариант: по умолчанию раскрыт Эльфийский пропуск
    "pass_gold_open_2": (35, 130, 200, 270),
    "pass_elf_open_2": (35, 205, 200, 345),
    "bm_screen": (75, 5, 330, 38),
    "bm_tab_black": (290, 55, 400, 92),
    "bm_confirm": (330, 125, 630, 160),
    "bm_refresh_dlg": (400, 158, 560, 186),
    "shop_tab_guild": (425, 55, 520, 92),
    "shop_tab_arena": (520, 55, 615, 92),
    "shop_tab_awaken": (715, 55, 810, 92),
    "dlg_ancient": (270, 140, 690, 180),
    "dlg_big_potion": (290, 140, 670, 180),
    "dlg_hammer": (255, 100, 705, 135),
    "hammer_epic_price": (538, 380, 575, 414),
})
# окна на тёмном размытом фоне похожи друг на друга — для них строгий порог
STRICT = {"tide_confirm": 9, "bm_confirm": 9, "bm_refresh_dlg": 9, "dlg_ancient": 12,
          "dlg_big_potion": 12, "dlg_hammer": 12, "hammer_epic_price": 12, "energy_dlg": 12,
          "fp_dlg": 12}

WAR_ROOM = (757, 392)
TIDE = (856, 300)
TIDE_LOOT = (100, 447)
DLG_OK = (577, 349)
SKIP = (862, 45)
ENERGY_PLUS = (478, 22)
FP_EXCHANGE = (796, 392)
FP_PLUS, FP_MINUS, FP_BUY, FP_CANCEL = (676, 345), (283, 345), (580, 398), (380, 398)
DLG_CLOSE = (897, 52)
FRIENDS = (50, 197)
FRIENDS_QUICK = (326, 431)
FRIENDS_CLOSE = (918, 68)
PASS_ICON = (763, 50)
GOLD_HEADER, ELF_HEADER = (112, 95), (112, 318)
GOLD_TABS = [("ежедневные", (95, 202), (763, 487)), ("еженедельные", (95, 252), (763, 487)),
             ("за уровень", (95, 152), (447, 498))]
ELF_TABS = [("еженедельные", (95, 276), (772, 491)), ("испытания", (95, 328), (772, 491)),
            ("за уровень", (95, 227), (447, 498))]
GNOME = (600, 318)
BM_SMART, BM_REFRESH = (710, 505), (862, 505)
BM_BUY = (555, 386)
BM_CHECKBOX, BM_REFRESH_OK = (313, 302), (577, 356)
TAB_BLACK, TAB_GUILD, TAB_ARENA, TAB_AWAKEN = (350, 72), (467, 72), (565, 72), (762, 72)
BUY_OK, BUY_CANCEL = (577, 357), (380, 357)
HAMMER_PLUS, HAMMER_MINUS, HAMMER_BUY, HAMMER_CANCEL = (600, 313), (357, 313), (577, 397), (380, 397)
ANCIENT_AFTER_SCROLL = (718, 330)
ARENA_POTION = (563, 170)
AWAKEN_POTION = (875, 170)
HAMMER_AFTER_SCROLL = (563, 300)
MAX_MARKET_ROUNDS = 25

# Что покупаем (замер 27.11.2026 на Chapalax). Позиции — по координатам; прокрутка — scroll_down() раз от начала.
# Недельные товары после покупки до сброса не открываются — тогда просто пропуск.
TAB_GUILD2, TAB_ARENA2, TAB_AWAKEN2 = (435, 72), (548, 72), (745, 72)
SHOP_PLAN = [
    (TAB_GUILD2, "Магазин гильдии", [
        (0, (878, 190), "Редкий кристалл призыва (гильдия)"),
        (1, (718, 330), "Древний кристалл призыва"),
    ]),
    (TAB_ARENA2, "Магазин арены", [
        (0, (563, 170), "Большое зелье (арена)"),
        (0, (408, 340), "Редкий кристалл призыва (арена)"),
        (1, (408, 210), "Легендарная сущность артефакта"),
    ]),
    (TAB_AWAKEN2, "Магазин пробуждения", [
        # фиолетовые — ЭПИЧЕСКИЕ жетоны пробуждения, золотые — ЛЕГЕНДАРНЫЕ: за золотые ничего не покупаем
        (0, (875, 170), "Большое зелье (пробуждение)"),
        (1, (408, 150), "Легендарный магический кристалл (эпич. жетоны)"),
        (1, (408, 320), "Молот преобразования (эпич. жетоны)"),
    ]),
]


def _gold(r, g, b):
    return r > 190 and g > 120 and b < 100


def _blue(r, g, b):
    return b > 150 and b > r + 50


def red_count(fr, box):
    x1, y1, x2, y2 = box
    return sum(1 for y in range(y1, y2) for x in range(x1, x2)
               if (lambda c: c[0] > 170 and c[1] < 100 and c[2] < 110)(fr.rgb(x, y)))


class Daily(Tasks):
    def on(self, fr, name):
        if fr is None:
            return False
        # у экрана может быть несколько вариантов (другой фон и т.п.) — подходит любой записанный образец
        return any(patch_diff(fr, n) < STRICT.get(name, PATCH_OK) for n in VARIANTS.get(name, (name,)))

    def scroll_down(self):
        self.b.shell("input swipe 640 400 640 150 800")
        time.sleep(2.0)

    def scroll_up(self):
        self.b.shell("input swipe 640 150 640 450 800")
        time.sleep(2.0)

    # ---------- Прилив ----------
    def tide(self):
        if self.done("tide"):
            return self.b.log("Прилив: сегодня уже сделан")
        if not self.at_main("Прилив"):
            return
        self.tap(WAR_ROOM, "Военная комната")
        if not self.wait("war_screen", 20):
            self.b.log("Прилив: Военная комната не открылась"); return self.to_main()
        self.tap(TIDE, "Прилив")
        if not self.wait("tide_screen", 20):
            self.b.log("Прилив: экран не открылся"); return self.to_main()
        time.sleep(1.0)
        self.tap(TIDE_LOOT, "Получить добычу")
        if self.wait("tide_confirm", 8):
            self.tap(DLG_OK, "ОК")
        # «Истребление» идёт с кнопкой «Пропустить» справа сверху — жмём, пока не вернёмся на экран прилива
        time.sleep(2.0)
        t_end = time.time() + 60
        while time.time() < t_end:
            fr = self.b.grab()
            if self.on(fr, "tide_screen"):
                break
            if fr and self.b.find_blue_text(fr):
                self.tap(BOTTOM, "закрыть награду")
            else:
                self.tap(SKIP, "Пропустить")
            time.sleep(2.0)
        self.b.log("Прилив: добыча получена")
        self.mark("tide")
        self.to_main()

    # ---------- Энергия за дружбу ----------
    def exchange_energy(self):
        """Обмен очков дружбы: максимум кратно 150, на который хватает. -> обменяно ли."""
        if not self.at_main("Энергия"):
            return False
        self.tap(ENERGY_PLUS, "+ энергия")
        if not self.wait("energy_dlg", 10):
            self.b.log("Энергия: окно не открылось"); self.to_main(); return False
        self.tap(FP_EXCHANGE, "Очки дружбы")
        if not self.wait("fp_dlg", 8):
            self.b.log("Энергия: окно обмена не открылось"); self.to_main(); return False
        time.sleep(0.8)
        price_box = (578, 388, 622, 410)      # только цифры цены, без красного сердечка
        if red_count(self.b.grab(), price_box) > 20:
            self.b.log("Энергия: очков дружбы меньше 150 — не меняю")
            self.tap(FP_CANCEL, "Отмена"); time.sleep(1.5); self.to_main(); return False
        n = 1
        for _ in range(5):                      # больше 600 за раз не бывает
            self.tap(FP_PLUS, "+"); time.sleep(0.8)
            if red_count(self.b.grab(), price_box) > 20:
                self.tap(FP_MINUS, "−"); time.sleep(0.8)
                break
            n += 1
        self.tap(FP_BUY, "обменять")
        time.sleep(2.0)
        self.close_rewards(max_taps=3)
        self.b.log(f"Энергия: обменяно {n * 150} очков дружбы на {n * 30} энергии")
        self.to_main()
        return True

    def energy(self):
        if self.done("energy"):
            return self.b.log("Энергия: сегодня уже обменяна")
        self.exchange_energy()
        self.mark("energy")

    def friends(self):
        if self.done("friends"):
            return self.b.log("Друзья: сегодня уже сделано")
        if not self.at_main("Друзья"):
            return
        self.tap(FRIENDS, "Друзья")
        if not self.wait("friends_screen", 15):
            self.b.log("Друзья: экран не открылся"); return self.to_main()
        time.sleep(1.0)
        self.tap(FRIENDS_QUICK, "Быстр. получение и подарок")
        time.sleep(2.5)
        self.b.log("Друзья: очки дружбы получены и отправлены")
        self.mark("friends")
        self.tap(FRIENDS_CLOSE, "закрыть")
        time.sleep(2.0)
        self.to_main()
        time.sleep(1.5)
        self.exchange_energy()                  # после сбора очков — снова обмен

    # ---------- Пропуска ----------
    def open_pass(self):
        from wor_quests import icons_dy
        dy = icons_dy(self.b.grab())             # баннер вверху справа сдвигает значок вниз
        self.tap((PASS_ICON[0], PASS_ICON[1] + dy), "Пропуск" + (" (значки сдвинуты баннером)" if dy else ""))
        for _ in range(3):
            if self.wait("pass_screen", 8):
                return True
            # открылся экран покупки пропуска (реальные деньги) — назад без нажатий
            self.b.log("Пропуск: открылся экран покупки — выхожу назад, ничего не покупаю")
            self.tap(BACK, "назад")
        return False

    def claim_tabs(self, title, tabs):
        for name, tab, btn in tabs:
            self.tap(tab, f"{title}: {name}")
            time.sleep(TAB_PAUSE + 0.5)
            self.tap(btn, "Получить все")
            time.sleep(2.0)
            n = self.close_rewards(max_taps=4)
            self.b.log(f"{title}, {name}: {'награды получены' if n else 'нечего забирать'}")

    def passes(self):
        if self.done("passes"):
            return self.b.log("Пропуска: сегодня уже собраны")
        if not self.at_main("Пропуска"):
            return
        if not self.open_pass():
            self.b.log("Пропуска: экран не открылся"); return self.to_main()
        ok = True
        for title, header, opened, tabs in (("Пропуск золотого дракона", GOLD_HEADER, "pass_gold_open", GOLD_TABS),
                                            ("Эльфийский пропуск", ELF_HEADER, "pass_elf_open", ELF_TABS)):
            got = None
            for attempt in range(3):              # игра может подвиснуть — ждём и тапаем ещё раз
                got = self.wait(opened, 4)
                if got:
                    break
                self.tap(header, title)
                time.sleep(TAB_PAUSE)
            if got:
                time.sleep(TAB_PAUSE)
                self.claim_tabs(title, tabs)
            else:
                ok = False
                self.b.log(f"Пропуска: не открылся {title}")
        if ok:
            self.mark("passes")
        self.to_main()

    # ---------- Содружество гномов ----------
    def open_gnome(self):
        if not self.at_main("Содружество гномов"):
            return False
        self.tap(GNOME, "Содружество гномов")
        if not self.wait("bm_screen", 20):
            self.b.log("Содружество гномов: экран не открылся"); self.to_main(); return False
        time.sleep(1.0)
        return True

    def market(self):
        if self.done("market"):
            return self.b.log("Чёрный рынок: сегодня уже сделан")
        if not self.open_gnome():
            return
        self.tap(TAB_BLACK, "Чёрный рынок"); time.sleep(TAB_PAUSE)
        bought = refreshed = 0
        for _ in range(MAX_MARKET_ROUNDS):
            if not self.wait("bm_screen", 20):
                self.b.log("Чёрный рынок: потерял экран — выхожу"); break
            self.tap(BM_SMART, "Умная покупка")
            if self.wait("bm_confirm", 6):
                self.tap(BM_BUY, "Купить")
                bought += 1
                time.sleep(2.5)
                self.close_rewards(max_taps=4)
                continue                         # после покупки — ещё раз «Умная покупка»
            fr = self.wait("bm_screen", 10)
            if fr and red_count(fr, (828, 490, 866, 508)) > 15:
                self.b.log("Чёрный рынок: обновление уже за алмазы — стоп"); break
            self.tap(BM_REFRESH, "обновить")
            refreshed += 1
            time.sleep(2.0)
            if self.on(self.b.grab(), "bm_refresh_dlg"):
                self.tap(BM_CHECKBOX, "Не спрашивать сегодня")
                time.sleep(0.6)
                self.tap(BM_REFRESH_OK, "Обновить")
            time.sleep(2.5)
        self.b.log(f"Чёрный рынок: обновлений {refreshed}, покупок {bought}")
        self.mark("market")
        self.to_main()

    def buy_simple(self, card, dlg, what):
        """Тап по товару; если открылось его окно и цена не красная — купить."""
        self.tap(card, what)
        if not self.wait(dlg, 6):
            self.b.log(f"{what}: окно покупки не открылось (распродано?) — пропуск")
            fr = self.b.grab()
            if fr and self.b.find_blue_text(fr):
                self.tap(BOTTOM, "закрыть")
            return False
        time.sleep(0.6)
        if red_count(self.b.grab(), (560, 345, 645, 370)) > 20:
            self.b.log(f"{what}: не хватает валюты — отмена")
            self.tap(BUY_CANCEL, "Отмена"); time.sleep(1.5); return False
        self.tap(BUY_OK, "Купить")
        time.sleep(2.5)
        self.close_rewards(max_taps=3)
        self.b.log(f"{what}: куплено")
        return True

    def buy_hammers(self):
        self.tap(HAMMER_AFTER_SCROLL, "Молот преобразования")
        if not self.wait("dlg_hammer", 6):
            self.b.log("Молот: окно не открылось (распродано?) — пропуск")
            fr = self.b.grab()
            if fr and self.b.find_blue_text(fr):
                self.tap(BOTTOM, "закрыть")
            return
        time.sleep(0.6)
        if not self.on(self.b.grab(), "hammer_epic_price"):
            self.b.log("Молот: это не молот за эпические жетоны — отмена")
            self.tap(HAMMER_CANCEL, "Отмена"); time.sleep(1.5); return
        price = (560, 385, 645, 410)
        if red_count(self.b.grab(), price) > 20:
            self.b.log("Молот: не хватает жетонов даже на один — отмена")
            self.tap(HAMMER_CANCEL, "Отмена"); time.sleep(1.5); return
        n = 1
        for _ in range(5):
            self.tap(HAMMER_PLUS, "+"); time.sleep(0.8)
            if red_count(self.b.grab(), price) > 20:
                self.tap(HAMMER_MINUS, "−"); time.sleep(0.8)
                break
            n += 1
        self.tap(HAMMER_BUY, "Купить")
        time.sleep(2.5)
        self.close_rewards(max_taps=3)
        self.b.log("Молот преобразования: куплено максимум, на что хватило эпических жетонов")

    # ---------- Магазины по координатам (27.11.2026: после обновления окна сдвинулись, образцы не совпадают) ----------
    def dlg_buy_y(self, fr):
        """Окно покупки: синяя «Отмена» слева и золотая цена справа. -> y кнопок (357 / 397) или None."""
        if fr is None:
            return None
        for y0 in (357, 397):
            gold = sum(1 for y in range(y0 - 14, y0 + 14, 2) for x in range(500, 655, 2) if _gold(*fr.rgb(x, y)))
            blue = sum(1 for y in range(y0 - 14, y0 + 14, 2) for x in range(300, 460, 2) if _blue(*fr.rgb(x, y)))
            if gold >= 400 and blue >= 400:
                return y0
        return None

    def buy_card(self, card, what):
        """Тап по товару -> окно с ценой -> (ползунок «+» до максимума, пока цена не красная) -> купить.
        Распродан / недельный лимит исчерпан — окно не открывается, пропуск."""
        self.tap(card, what)
        y0 = None
        for _ in range(5):
            time.sleep(0.8)
            y0 = self.dlg_buy_y(self.b.grab())
            if y0:
                break
        if not y0:
            self.b.log(f"{what}: окно покупки не открылось (распродано / уже куплено) — пропуск")
            return False
        price = (560, y0 - 12, 645, y0 + 12)
        if red_count(self.b.grab(), price) > 20:
            self.b.log(f"{what}: не хватает валюты — отмена")
            self.tap((380, y0), "Отмена"); time.sleep(1.5); return False
        n = 1
        if y0 == 397:                                   # окно с ползунком количества
            for _ in range(5):
                self.tap((600, 313), "+"); time.sleep(0.8)
                if red_count(self.b.grab(), price) > 20:
                    self.tap((357, 313), "−"); time.sleep(0.8)
                    break
                n += 1
        self.tap((577, y0), "Купить")
        time.sleep(2.5)
        self.close_rewards(max_taps=3)
        self.b.log(f"{what}: куплено" + (" (максимум, сколько можно)" if y0 == 397 else ""))
        return True

    def shop_tab(self, tab, name):
        self.tap(tab, name)
        time.sleep(TAB_PAUSE + 1.0)
        self.scroll_up(); self.scroll_up()             # к началу списка

    def shops(self):
        if self.done("shops"):
            return self.b.log("Магазины: сегодня уже сделано")
        if not self.open_gnome():
            return
        for tab, tab_name, items in SHOP_PLAN:
            self.shop_tab(tab, tab_name)
            scrolled = 0
            for scrolls, card, what in items:
                while scrolled < scrolls:
                    self.scroll_down(); scrolled += 1
                self.buy_card(card, what)
        self.mark("shops")
        self.to_main()

    def shops_old(self):
        """Прежний вариант (по образцам окон) — оставлен на случай, если вид окон вернётся."""
        if not self.open_gnome():
            return
        # Магазин гильдии — Древний кристалл (внизу списка)
        self.tap(TAB_GUILD, "Магазин гильдии")
        if self.wait("shop_tab_guild", 10):
            time.sleep(TAB_PAUSE)
            self.scroll_down()
            self.buy_simple(ANCIENT_AFTER_SCROLL, "dlg_ancient", "Древний кристалл призыва")
        # Магазин арены — Большое зелье
        self.tap(TAB_ARENA, "Магазин арены")
        if self.wait("shop_tab_arena", 10):
            time.sleep(TAB_PAUSE)
            self.scroll_up()
            self.buy_simple(ARENA_POTION, "dlg_big_potion", "Большое зелье (арена)")
        # Магазин пробуждения — Большое зелье и Молот
        self.tap(TAB_AWAKEN, "Магазин пробуждения")
        if self.wait("shop_tab_awaken", 10):
            time.sleep(TAB_PAUSE)
            self.scroll_up()
            self.buy_simple(AWAKEN_POTION, "dlg_big_potion", "Большое зелье (пробуждение)")
            self.scroll_down()
            self.buy_hammers()
        self.mark("shops")
        self.to_main()

    # пропуска здесь не собираем: они идут отдельным этапом в самом конце цикла (wor_bot, этап quests) —
    # там игра иногда показывает обучение по новому сезону, из которого бот не всегда может выйти
    def run(self, which=("tide", "energy", "friends", "market", "shops")):
        for name in which:
            try:
                getattr(self, name)()
            except Exception as e:
                self.b.log(f"{name}: ошибка {e!r}")
                self.to_main()
            time.sleep(2)
