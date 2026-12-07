"""Отчёт по окнам за сегодня + отправка в Telegram.

Настройка (один раз): создайте бота у @BotFather, напишите ему любое сообщение,
затем впишите в telegram.json:
    {"token": "123456:ABC...", "chat_id": "123456789"}
chat_id можно узнать: python wor_report.py --chat-id   (после того как написали боту)
Проверка: python wor_report.py --test
"""
import datetime
import json
import os
import sys
import urllib.parse
import urllib.request
import sys as _sys
_sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))) if os.path.dirname(os.path.abspath(__file__)) not in _sys.path else None
from wor_day import game_day   # игровые сутки: сброс в 10:00  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = os.path.join(HERE, "telegram.json")
FIGHTS_PER_DAY = 1

TASKS = [("mine", "рудник"), ("dragon_k4", "Кошмар IV"), ("dragon_k3", "Кошмар III"),
         ("guild_quests", "задания гильдии"), ("tide", "прилив"), ("energy", "энергия"),
         ("friends", "друзья"), ("passes", "пропуска"), ("market", "чёрный рынок"), ("shops", "магазины")]


def _load(path):
    try:
        return json.load(open(path, encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}


def missing_for(inst):
    """-> список невыполненного за сегодня для экземпляра Pie64_x."""
    today = game_day()
    t = _load(os.path.join(HERE, f"tasks_state_{inst}.json"))
    t = t if t.get("date") == today else {}
    miss = [title for key, title in TASKS if not t.get(key)]
    r = _load(os.path.join(HERE, f"raid_state_{inst}.json"))
    if r.get("date") != today:
        miss.append("рейд")
    a = _load(os.path.join(HERE, f"arena_state_{inst}.json"))
    fights = a.get("fights", 0) if a.get("date") == today else 0
    try:
        lim = int(json.load(open(os.path.join(HERE, "settings.json"), encoding="utf-8-sig")).get("arena_fights", 1))
    except (OSError, ValueError):
        lim = FIGHTS_PER_DAY
    need = lim if lim > 0 else 1          # 0 = без ограничения: хватит хотя бы одного боя
    if fights < need:
        miss.append(f"арена {fights}/{lim if lim else '∞'}")
    # награды по значкам (почта, гильдия, Оракул, друзья, автосбор), Пантеон, в конце — пропуска и «Задания»
    if _load(os.path.join(HERE, f"pantheon_state_{inst}.json")).get("date") != today:
        miss.append("Пантеон")
    rw = _load(os.path.join(HERE, f"rewards_state_{inst}.json"))
    rw = rw if rw.get("date") == today else {}
    if not rw.get("badges"):
        miss.append("награды по значкам")
    if not rw.get("final"):
        miss.append("задания и пропуска (в конце)")
    return miss


def build_report(instances, results=None):
    """instances: {имя окна: Pie64_x}; results: {имя: 'ok'|'error'|'stopped'} из очереди."""
    results = results or {}
    lines, all_ok = [], True
    for name, inst in instances.items():
        res = results.get(name)
        miss = missing_for(inst)
        if res == "error":
            all_ok = False
            lines.append(f"❌ {name}: ошибка, цикл не пройден" + (f" — нет: {', '.join(miss)}" if miss else ""))
        elif res == "stopped":
            all_ok = False
            lines.append(f"⏹ {name}: остановлен" + (f" — нет: {', '.join(miss)}" if miss else ""))
        elif miss:
            all_ok = False
            lines.append(f"⚠️ {name}: не сделано — {', '.join(miss)}")
        else:
            lines.append(f"✅ {name}: всё сделано")
        got = _load(os.path.join(HERE, f"rewards_state_{inst}.json"))
        if got.get("date") == game_day() and got.get("got"):
            lines.append(f"      🎁 собрано: {', '.join(got['got'])}")
        if got.get("date") == game_day() and got.get("failed"):
            all_ok = False
            lines.append(f"      ⚠️ не вышло: {', '.join(got['failed'])}")
    head = "WoR бот, " + datetime.datetime.now().strftime("%d.%m %H:%M") + (
        ": все окна OK ✅" if all_ok else ": есть недоделки")
    return head + "\n" + "\n".join(lines), all_ok


# ---------- вид для Telegram: таблица «задача × окно» ----------
ROWS = [("Рудник", ("mine",)), ("Гильдия", ("dragon_k4", "dragon_k3", "guild_quests")), ("Прилив", ("tide",)),
        ("Друзья", ("energy", "friends")), ("Пропуска", ("passes",)), ("Рынок", ("market",)),
        ("Магазины", ("shops",))]


def _arena_limit():
    try:
        return int(_load(os.path.join(HERE, "settings.json")).get("arena_fights", 1))
    except (TypeError, ValueError):
        return FIGHTS_PER_DAY


def _day(inst, kind):
    d = _load(os.path.join(HERE, f"{kind}_state_{inst}.json"))
    return d if d.get("date") == game_day() else {}


def table_text(instances):
    """Моноширинная сетка: строки — задачи, столбцы — окна; ✓ сделано, · нет."""
    insts = list(instances.items())
    w = 5
    mark = lambda ok: f"{'✓' if ok else '·':^{w}}"
    lines = [f"{'':<9}" + " ".join(f"{name[:w]:^{w}}" for name, _ in insts)]
    tasks = {inst: _day(inst, "tasks") for _, inst in insts}
    for title, keys in ROWS:
        lines.append(f"{title:<9}" + " ".join(mark(all(tasks[i].get(k) for k in keys)) for _, i in insts))
    lines.append(f"{'Рейд':<9}" + " ".join(mark(bool(_day(i, "raid"))) for _, i in insts))
    try:
        from wor_titans import week_key
        wk = week_key()
        tit = [_load(os.path.join(HERE, f"titans_state_{i}.json")) for _, i in insts]
        lines.append(f"{'Руины':<9}" + " ".join(
            f"{('✓' if t.get('week') == wk and t.get('done') else 'руч' if t.get('week') == wk and t.get('manual') else '·'):^{w}}"
            for t in tit))
    except Exception:
        pass
    try:                                    # «Коды» — только если есть промокоды к вводу
        import wor_promo
        if wor_promo.active_codes():
            lines.append(f"{'Промокод':<9}" + " ".join(mark(not wor_promo.pending_for(i)) for _, i in insts))
    except Exception:
        pass
    lines.append(f"{'Пантеон':<9}" + " ".join(mark(bool(_day(i, "pantheon"))) for _, i in insts))
    rw = {i: _day(i, "rewards") for _, i in insts}
    lines.append(f"{'Награды':<9}" + " ".join(mark(bool(rw[i].get("badges") and rw[i].get("final"))) for _, i in insts))
    lim = _arena_limit()
    lines.append(f"{'Арена':<9}" + " ".join(
        f"{str(_day(i, 'arena').get('fights', 0)) + '/' + (str(lim) if lim else '∞'):^{w}}" for _, i in insts))
    return "\n".join(line.rstrip() for line in lines)


def arena_line(instances):
    """«⚔ Stix 3:1 · Chapalax 1:0» — победы:поражения за игровые сутки (только у кого были бои)."""
    import html
    parts = []
    for name, inst in instances.items():
        a = _day(inst, "arena")
        if a.get("wins") or a.get("losses"):
            parts.append(f"{html.escape(name)} {a.get('wins', 0)}:{a.get('losses', 0)}")
    return ("⚔ " + " · ".join(parts)) if parts else ""


def build_report_html(instances, results=None):
    """Отчёт для Telegram (HTML) -> (текст, всё ли в порядке)."""
    import html
    results = results or {}
    all_ok, tail = True, []
    for name, inst in instances.items():
        n = html.escape(name)
        miss = missing_for(inst)
        res = results.get(name)
        if res == "error":
            all_ok = False
            tail.append(f"❌ <b>{n}</b>: ошибка, цикл не пройден")
        elif res == "stopped":
            all_ok = False
            tail.append(f"⏹ <b>{n}</b>: остановлен")
        if miss:
            all_ok = False
            tail.append(f"⚠️ <b>{n}</b> — нет: {html.escape(', '.join(miss))}")
        failed = _day(inst, "rewards").get("failed")
        if failed:
            all_ok = False
            tail.append(f"⚠️ <b>{n}</b> — не вышло: {html.escape(', '.join(failed))}")
    head = (f"<b>WoR</b> · {datetime.datetime.now().strftime('%d.%m %H:%M')} · " +
            ("все окна OK ✅" if all_ok else "есть недоделки"))
    body = [head, f"<pre>{html.escape(table_text(instances))}</pre>"]
    al = arena_line(instances)
    if al:
        body.append(al)
    body += tail
    return "\n".join(body), all_ok


def got_html(instances):
    """Что собрано за сутки по окнам (кнопка «🎁 Что собрано»)."""
    import html
    out = ["<b>🎁 Собрано за сутки</b>"]
    for name, inst in instances.items():
        got = _day(inst, "rewards").get("got") or []
        out.append(f"\n<b>{html.escape(name)}</b>\n" + (html.escape(" · ".join(got)) if got else "—"))
    return "\n".join(out)


REPORT_KB = {"inline_keyboard": [[{"text": "📜 Лог", "callback_data": "log:30"}]]}


def config():
    c = _load(CFG)
    return c if c.get("token") and c.get("chat_id") else None


def keyboard(window_names):
    """Постоянные кнопки под полем ввода."""
    rows, row = [], []
    for n in window_names:
        row.append({"text": f"▶ {n}"})
        if len(row) == 3:
            rows.append(row); row = []
    if row:
        rows.append(row)
    rows.append([{"text": "▶ Все окна"}, {"text": "⏹ Стоп"}])
    rows.append([{"text": "📊 Статус"}])
    return {"keyboard": rows, "resize_keyboard": True, "is_persistent": True}


def panel_keyboard():
    """Постоянная кнопка под полем ввода (вариант B): открыть панель управления."""
    return {"keyboard": [[{"text": "📋 Панель"}, {"text": "🟢 В сети"}]], "resize_keyboard": True,
            "is_persistent": True}


def send(text, markup=None):
    """-> (ok, сообщение)."""
    c = config()
    if not c:
        return False, "Telegram не настроен: заполните telegram.json (token, chat_id)"
    url = f"https://api.telegram.org/bot{c['token']}/sendMessage"
    fields = {"chat_id": c["chat_id"], "text": text}
    if markup:
        fields["reply_markup"] = json.dumps(markup, ensure_ascii=False)
    data = urllib.parse.urlencode(fields).encode()
    try:
        with urllib.request.urlopen(url, data=data, timeout=20) as r:
            ok = json.load(r).get("ok", False)
        return ok, "отчёт отправлен в Telegram" if ok else "Telegram ответил ошибкой"
    except urllib.error.HTTPError as e:
        try:
            desc = json.load(e).get("description", "")
        except Exception:
            desc = ""
        hint = {401: " — неверный token", 404: " — неверный token (бот не найден)",
                400: " — проверьте chat_id и что вы написали боту /start",
                403: " — бот заблокирован или не может писать в этот чат"}.get(e.code, "")
        return False, f"Telegram: ошибка {e.code} {desc}{hint}"
    except Exception as e:
        return False, f"не удалось отправить в Telegram: {e.__class__.__name__} {e}"


def api(method, fields, timeout=20):
    """Вызов Bot API -> result или None (ошибки молча)."""
    c = config()
    if not c:
        return None
    fields = {k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v)
              for k, v in fields.items()}
    data = urllib.parse.urlencode(fields).encode()
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{c['token']}/{method}", data=data,
                                    timeout=timeout) as r:
            return json.load(r).get("result")
    except Exception:
        return None


def send_msg(text, markup=None, html=False):
    """Сообщение в наш чат -> message_id или None."""
    c = config()
    if not c:
        return None
    f = {"chat_id": c["chat_id"], "text": text}
    if markup:
        f["reply_markup"] = markup
    if html:
        f["parse_mode"] = "HTML"
    r = api("sendMessage", f)
    return r.get("message_id") if isinstance(r, dict) else None


def edit_msg(message_id, text, markup=None, html=False):
    """Заменить текст и кнопки сообщения -> True/False."""
    c = config()
    if not c:
        return False
    f = {"chat_id": c["chat_id"], "message_id": message_id, "text": text}
    if markup:
        f["reply_markup"] = markup
    if html:
        f["parse_mode"] = "HTML"
    return api("editMessageText", f) is not None


def delete_msg(message_id):
    c = config()
    if c:
        api("deleteMessage", {"chat_id": c["chat_id"], "message_id": message_id})


def answer_cb(cb_id, text=""):
    api("answerCallbackQuery", {"callback_query_id": cb_id, "text": text})


def send_file(path, caption=""):
    """Файл (лог) в наш чат -> True/False."""
    import uuid
    c = config()
    if not c or not os.path.exists(path):
        return False
    b = uuid.uuid4().hex
    body = b""
    for k, v in (("chat_id", str(c["chat_id"])), ("caption", caption)):
        body += f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    body += (f'--{b}\r\nContent-Disposition: form-data; name="document"; filename="{os.path.basename(path)}"\r\n'
             "Content-Type: text/plain\r\n\r\n").encode() + open(path, "rb").read() + f"\r\n--{b}--\r\n".encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{c['token']}/sendDocument", body,
                                 {"Content-Type": f"multipart/form-data; boundary={b}"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r).get("ok", False)
    except Exception:
        return False


def get_updates(offset=None, timeout=25):
    """Новые сообщения и нажатия кнопок -> (список (update_id, chat_id, текст, callback), следующий offset).
    callback = {"id", "message_id"} для нажатий inline-кнопок (текст = их data), иначе None."""
    c = config()
    if not c:
        return [], offset
    q = {"timeout": timeout, "allowed_updates": json.dumps(["message", "callback_query"])}
    if offset is not None:
        q["offset"] = offset
    url = f"https://api.telegram.org/bot{c['token']}/getUpdates?" + urllib.parse.urlencode(q)
    try:
        with urllib.request.urlopen(url, timeout=timeout + 10) as r:
            res = json.load(r).get("result", [])
    except Exception:
        return [], offset
    out = []
    for u in res:
        offset = u["update_id"] + 1
        m = u.get("message") or {}
        if m.get("text"):
            out.append((u["update_id"], str(m.get("chat", {}).get("id")), m["text"].strip(), None))
        cq = u.get("callback_query")
        if cq and cq.get("data"):
            msg = cq.get("message") or {}
            out.append((u["update_id"], str(msg.get("chat", {}).get("id")), cq["data"],
                        {"id": cq["id"], "message_id": msg.get("message_id")}))
    return out, offset


def find_chat_id():
    c = _load(CFG)
    if not c.get("token"):
        return "Сначала впишите token в telegram.json"
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{c['token']}/getUpdates", timeout=20) as r:
            upd = json.load(r).get("result", [])
    except Exception as e:
        return f"Ошибка: {e.__class__.__name__}"
    ids = {str(u.get("message", {}).get("chat", {}).get("id")) for u in upd if u.get("message")}
    return ("chat_id: " + ", ".join(sorted(ids))) if ids else "Нет сообщений — напишите боту что-нибудь и повторите"


if __name__ == "__main__":
    if not os.path.exists(CFG):
        json.dump({"token": "", "chat_id": ""}, open(CFG, "w", encoding="utf-8"), indent=1)
    sys.path.insert(0, HERE)
    if "--chat-id" in sys.argv:
        print(find_chat_id())
    else:
        import wor_bot
        inst = {d["name"]: k for k, d in sorted(wor_bot.read_instances().items())}
        text, _ = build_report(inst)
        print(text)
        if "--test" in sys.argv:
            print(send(text)[1])
