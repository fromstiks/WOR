"""Уведомление в Telegram «компьютер включился» — запускается заданием Windows «WoR Bot — включение ПК»
при старте системы (ещё ДО входа в Windows, от имени SYSTEM), поэтому приходит и после отключения света.

Ждёт интернет (до 30 мин), шлёт одно сообщение и выходит. Если предыдущее выключение было аварийным
(событие 6008 в журнале System) — пишет, во сколько компьютер выключился.
Ручная проверка: python wor_boot_notify.py --test
"""
import ctypes
import datetime
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import wor_report  # noqa: E402

NO_WINDOW = 0x08000000
NET_WAIT_SEC = 30 * 60


def boot_time():
    ms = ctypes.windll.kernel32.GetTickCount64()
    return datetime.datetime.now() - datetime.timedelta(milliseconds=ms)


def unexpected_shutdown(since):
    """-> текст «22.11 18:46», если после загрузки since записано событие 6008 (аварийное выключение)."""
    try:
        out = subprocess.run(["wevtutil", "qe", "System", "/q:*[System[(EventID=6008)]]", "/c:1", "/rd:true",
                              "/f:text"], capture_output=True, timeout=30, creationflags=NO_WINDOW)
        text = out.stdout.decode("cp1251", "replace")               # wevtutil пишет в кодировке ANSI
    except Exception:
        return None
    m = re.search(r"Date: (\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)", text)  # время записи события — в UTC
    if not m:
        return None
    when = (datetime.datetime.strptime(m.group(1), "%Y-%m-%dT%H:%M:%S")
            .replace(tzinfo=datetime.timezone.utc).astimezone().replace(tzinfo=None))
    if when < since - datetime.timedelta(minutes=2):
        return None                                                  # событие от прошлой загрузки
    # в тексте: «… завершение работы системы в 18:46:15 на ?22.?11.?2026 …» (перед числами бывают невидимые знаки)
    t = re.search(r"(\d{1,2}:\d\d):\d\d\D{1,8}?(\d{1,2})\D{1,3}(\d{1,2})\D{1,3}(\d{4})", text)
    return f"{int(t.group(2)):02d}.{int(t.group(3)):02d} {t.group(1)}" if t else "время неизвестно"


def message(test=False):
    boot = boot_time()
    lines = [("🧪 Проверка. " if test else "") + f"💡 Компьютер включился в {boot:%H:%M} ({boot:%d.%m})"]
    off = unexpected_shutdown(boot)
    if off:
        lines.append(f"⚡ Перед этим выключился аварийно в {off} — похоже, пропадал свет")
    lines.append("Программа бота запустится после входа в Windows — тогда придёт «🟢 Программа запущена» "
                 "(если стоит галочка) и сработает кнопка «🟢 В сети».")
    return "\n".join(lines)


def main():
    test = "--test" in sys.argv
    text = message(test)
    t_end = time.time() + NET_WAIT_SEC
    while True:
        ok, info = wor_report.send(text)
        if ok or time.time() > t_end:
            break
        time.sleep(30)                                               # интернет после включения появляется не сразу
    print(text if ok else f"не отправлено: {info}")


if __name__ == "__main__":
    main()
