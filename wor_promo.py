"""Промокоды Watcher of Realms из публичных каналов t.me/BIFFGAMESofficial и t.me/wor_play.

Читает веб-превью каналов (https://t.me/s/<канал>), находит посты со словом
«промокод»/«промо» и вытаскивает все коды поста (бывает по два). Один и тот же код
в разных каналах (и в разном регистре) считается одним. Новые коды запоминает в promo_state.json.

    python wor_promo.py          # показать новые коды (и отметить их как увиденные)
    python wor_promo.py --all    # показать все коды со страницы
"""
import html
import json
import os
import re
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CHANNELS = ("BIFFGAMESofficial", "wor_play")   # оба: в каждом бывают коды, которых нет в другом
CHANNEL = CHANNELS[0]
URL = f"https://t.me/s/{CHANNEL}"
STATE = os.path.join(HERE, "promo_state.json")

# слова, которые могут стоять отдельной строкой рядом с кодом, но кодом не являются
_STOP = {"промокод", "promo", "code", "новый", "new", "watcher", "realms"}
_CODE_RE = re.compile(r"^[A-Za-z0-9_-]{4,24}$")


def fetch(url=URL, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "replace")


def _text(block):
    block = re.sub(r"<br\s*/?>", "\n", block)
    block = re.sub(r"<[^>]+>", "", block)
    return html.unescape(block)


def posts(page):
    """[(post_id, datetime_iso, text)] в порядке страницы (старые → новые)."""
    out = []
    for chunk in page.split('class="tgme_widget_message_wrap')[1:]:
        m = re.search(r'data-post="([^"]+)"', chunk)
        t = re.search(r'class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', chunk, re.S)
        d = re.search(r'<time[^>]*datetime="([^"]+)"', chunk)
        if m and t:
            out.append((m.group(1), d.group(1) if d else "", _text(t.group(1))))
    return out


def _is_code(s):
    return (bool(_CODE_RE.match(s)) and s.lower() not in _STOP
            and bool(re.search(r"\d", s)) and bool(re.search(r"[A-Za-z]", s)))


def extract_all(text):
    """Все коды поста: отдельные строки-коды после строки с «промокод»/«промо» (с цифрой и буквами)."""
    lines = [l.strip() for l in text.splitlines()]
    out = []
    for i, l in enumerate(lines):
        low = l.lower()
        if "промо" not in low and "promo" not in low:
            continue
        # код в той же строке: «Промокод: ABC123»
        m = re.search(r"(?:промокод|промо|promo\s*code|promo)\s*[:\-—]\s*([A-Za-z0-9_-]{4,24})", l, re.I)
        if m and _is_code(m.group(1)):
            out.append(m.group(1))
        for nxt in lines[i + 1:i + 8]:
            if _is_code(nxt):
                out.append(nxt)
        break
    seen, res = set(), []
    for c in out:
        if c.lower() not in seen:
            seen.add(c.lower())
            res.append(c)
    return res


def extract(text):
    """Первый код поста (для совместимости)."""
    a = extract_all(text)
    return a[0] if a else None


def codes(page=None):
    """[{code, post, date, title}] со всех каналов (или с одной страницы page), без повторов (регистр не важен).
    Если код есть в обоих каналах — берётся более ранний пост. Недоступный канал пропускается."""
    if page is not None:
        pages = [page]
    else:
        pages, errs = [], []
        for ch in CHANNELS:
            try:
                pages.append(fetch(f"https://t.me/s/{ch}"))
            except Exception as e:
                errs.append(e)
        if not pages:
            raise errs[0]
    best = {}
    for pg in pages:
        for pid, date, text in posts(pg):
            title = next((l.strip() for l in text.splitlines() if l.strip()), "")
            for c in extract_all(text):
                k = c.lower()
                if k not in best or (date and date < best[k]["date"]):
                    best[k] = {"code": c, "post": pid, "date": date, "title": title[:80]}
    return sorted(best.values(), key=lambda v: v["date"])


def _known(st, code):
    k = code.lower()
    return any(k == c.lower() for c in st["seen"])


def load_state():
    try:
        with open(STATE, encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return {"seen": {}}


def save_state(st):
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)


def new_codes(mark=True):
    """Коды, которых ещё не было в promo_state.json. При mark=True запоминает их."""
    st = load_state()
    fresh = [c for c in codes() if not _known(st, c["code"])]
    if mark and fresh:
        for c in fresh:
            st["seen"][c["code"]] = {"post": c["post"], "date": c["date"], "title": c["title"],
                                     "status": "new",
                                     "found": time.strftime("%Y-%m-%d %H:%M"), "redeemed": {}}
        save_state(st)
    return fresh


FRESH_HOURS = 48          # вводим коды, опубликованные за последние двое суток


def _age_h(date_iso):
    try:
        import datetime
        d = datetime.datetime.fromisoformat(date_iso)
        return (datetime.datetime.now(datetime.timezone.utc) - d).total_seconds() / 3600
    except Exception:
        return 0.0


def sync(log=print, force=False):
    """Прочитать канал (без force — не чаще раза в сутки); свежие коды (≤ FRESH_HOURS) помечаются к вводу.
    -> список новых кодов или None, если канал не читали/недоступен."""
    st = load_state()
    today = time.strftime("%Y-%m-%d")
    if st.get("checked") == today and not force:
        return None
    try:
        items = codes()
    except Exception as e:
        log(f"Промокоды: канал недоступен ({e.__class__.__name__})")
        return None
    added = []
    for c in items:
        if _known(st, c["code"]):
            continue
        fresh = _age_h(c["date"]) <= FRESH_HOURS
        st["seen"][c["code"]] = {"post": c["post"], "date": c["date"], "title": c["title"],
                                 "status": "ok" if fresh else "old",
                                 "found": time.strftime("%Y-%m-%d %H:%M"), "redeemed": {}}
        if fresh:
            added.append(c["code"])
    st["checked"] = today
    save_state(st)
    for c in added:
        log(f"Промокоды: найден новый код {c}")
    if not added:
        log("Промокоды: новых кодов не найдено")
    return added


def active_codes():
    """Коды, которые ещё нужно ввести хоть в одном окне (status ok)."""
    return [c for c, v in load_state()["seen"].items() if v.get("status") == "ok"]


def set_status(code, status):
    """status: "new" (ждёт решения), "ok" (подтверждён — вводить), "no" (пропустить)."""
    st = load_state()
    st["seen"].setdefault(code, {"redeemed": {}})["status"] = status
    save_state(st)


def status(code):
    return load_state()["seen"].get(code, {}).get("status", "new")


def info(code):
    """{code, title, ...} из сохранённого состояния — для перерисовки карточки."""
    v = load_state()["seen"].get(code, {})
    return {"code": code, "title": v.get("title", "Промокод"), "post": v.get("post", "")}


def mark_redeemed(code, inst, result):
    st = load_state()
    st["seen"].setdefault(code, {"redeemed": {}}).setdefault("redeemed", {})[inst] = result
    save_state(st)


def pending_for(inst):
    """Подтверждённые коды, которые ещё не вводились в окне inst."""
    st = load_state()
    return [c for c, v in st["seen"].items()
            if v.get("status") == "ok" and inst not in v.get("redeemed", {})]


# ---------- ввод кода в игре ----------
# аватар -> «Профиль игрока» -> «Настройки» (слева) -> «Выкупить код» -> поле -> текст -> OK.
# Награда приходит на почту — её забирает обычный этап «Награды» (меню ≡ -> Почта).
AVATAR = (45, 42)
SETTINGS_TAB = (100, 362)
REDEEM_BTN = (357, 470)
CODE_FIELD = (470, 263)
KB_OK = (878, 488)                      # «OK» на полосе ввода клавиатуры BlueStacks
DLG_OK = (480, 343)                     # синяя «OK» диалога «Награда за код»
DLG_OK_BOX = (405, 328, 555, 360)       # синяя -> диалог открыт
NOTICE_OK = (480, 345)                  # жёлтая «OK» «Системного уведомления» (лимит / неверный код)
NOTICE_BOX = (395, 325, 565, 365)
OUTSIDE = (150, 470)                    # тап мимо диалога — закрыть
TOP_BACK = (32, 22)


def _cnt(fr, box, pred):
    x1, y1, x2, y2 = box
    return sum(1 for y in range(y1, y2, 2) for x in range(x1, x2, 2) if pred(*fr.rgb(x, y)))


def _gold(r, g, b):
    return r > 190 and g > 120 and b < 100


def _blue(r, g, b):
    return b > 150 and b > r + 50


def redeem(bot):
    """Ввести в окне все подтверждённые и ещё не введённые здесь коды. bot — модуль wor_bot."""
    inst = getattr(bot, "INSTANCE", "default")
    todo = pending_for(inst)
    if not todo:
        return False
    log, tap, grab = bot.log, bot.tap, bot.grab

    def dialog_open():
        fr = grab()
        return fr is not None and _cnt(fr, DLG_OK_BOX, _blue) >= 250

    tap(*AVATAR, "аватар"); time.sleep(3)
    tap(*SETTINGS_TAB, "Профиль: Настройки"); time.sleep(2.5)
    tap(*REDEEM_BTN, "Выкупить код"); time.sleep(2)
    if not dialog_open():
        try:
            if hasattr(bot, "save_shot"):
                bot.save_shot("promo_fail")              # что перекрыло окно — для разбора
        except Exception:
            pass
        log("Промокоды: окно «Награда за код» не открылось — пропуск")
        tap(*TOP_BACK, "назад"); time.sleep(2)
        return False
    got = False
    for code in todo:
        tap(*CODE_FIELD, "поле кода"); time.sleep(1.5)
        bot.shell("input keyevent 123")                 # в конец строки
        bot.shell("input keyevent " + " ".join(["67"] * 30))   # стереть прошлый код
        bot.shell(f"input text {code}"); time.sleep(1)
        tap(*KB_OK, "OK клавиатуры"); time.sleep(1.2)
        tap(*DLG_OK, f"код {code}: OK"); time.sleep(2.5)
        fr = grab()
        if fr is not None and _cnt(fr, NOTICE_BOX, _gold) >= 400:
            log(f"Промокод {code}: уже введён на этом аккаунте или недействителен")
            mark_redeemed(code, inst, "уже был")
            tap(*NOTICE_OK, "закрыть уведомление"); time.sleep(1.5)
        else:
            log(f"Промокод {code}: введён — награда на почте")
            mark_redeemed(code, inst, time.strftime("%d.%m"))
            got = True
            if not dialog_open():                       # окно награды поверх — закрыть и вернуть диалог
                tap(*OUTSIDE, "закрыть окно награды"); time.sleep(1.5)
                if not dialog_open():
                    tap(*REDEEM_BTN, "Выкупить код"); time.sleep(2)
    tap(*OUTSIDE, "закрыть «Награда за код»"); time.sleep(1.5)
    tap(*TOP_BACK, "назад из профиля"); time.sleep(2)
    return got


def status_html(names=None):
    """Последние коды и в каких окнах введены (для кнопки «🎟 Промокоды»)."""
    names = names or {}
    st = load_state()
    items = sorted(st["seen"].items(), key=lambda kv: kv[1].get("date", ""))[-6:]
    if not items:
        return "🎟 Промокодов пока не было"
    out = [f"🎟 <b>Промокоды</b> · канал проверен {st.get('checked', '—')}"]
    for code, v in items:
        red = v.get("redeemed", {})
        where = ", ".join(f"{names.get(i, i)} {r}" for i, r in red.items()) or (
            "старый — не вводится" if v.get("status") == "old" else "ещё не введён")
        out.append(f"<code>{html.escape(code)}</code> · {v.get('date', '')[:10]}\n  {html.escape(where)}")
    return "\n".join(out)


def promo_html(items):
    if not items:
        return "🎟 Новых промокодов нет"
    rows = [f"🎟 <b>{html.escape(c['title'])}</b>\n<code>{html.escape(c['code'])}</code>"
            for c in items]
    return "\n\n".join(rows)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    items = codes() if "--all" in sys.argv else new_codes(mark=True)
    if not items:
        print("новых промокодов нет")
    for c in items:
        print(f"{c['date'][:16]}  {c['code']:<16} {c['post']}  {c['title']}")
