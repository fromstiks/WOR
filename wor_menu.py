"""Меню запуска бота Watcher of Realms (вызывается из start_wor.bat)."""
import datetime
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BOT = os.path.join(HERE, "wor_bot.py")
ADB = r"C:\Program Files\BlueStacks_nxt\HD-Adb.exe"
CHAPALAX, STIX = "Pie64_1", "Pie64"
RESTART_DELAY = 15

ITEMS = [
    ("1", "Chapalax — полный цикл (реклама, арена, рейд, макрос F12)", ["--instance", CHAPALAX], True),
    ("2", "Stix     — полный цикл", ["--instance", STIX], True),
    ("3", "Оба экземпляра сразу (два окна)", None, None),
    ("", "", None, None),
    ("4", "Только закрывать рекламу (Chapalax, игра уже открыта)",
     ["--instance", CHAPALAX, "--no-launch", "--no-macro", "--no-arena", "--no-raid"], True),
    ("5", "Только арена   (Chapalax, игра на главном экране)", ["--instance", CHAPALAX, "--arena-only"], False),
    ("6", "Только рейд    (Chapalax, игра на главном экране)", ["--instance", CHAPALAX, "--raid-only"], False),
    ("7", "Проверка рейда без траты энергии (жмёт «Отмена»)",
     ["--instance", CHAPALAX, "--raid-only", "--raid-check"], False),
    ("", "", None, None),
    ("8", "Открыть сегодняшний лог", None, None),
    ("9", "Скриншот экрана (Chapalax) в папку shots", ["--instance", CHAPALAX, "--snap"], False),
    ("0", "Выход", None, None),
]


def title(t):
    os.system(f"title {t}")


def checks():
    ok = True
    if not os.path.exists(ADB):
        print(f"[ОШИБКА] Не найден {ADB} — установлен ли BlueStacks 5?"); ok = False
    if not os.path.exists(BOT):
        print("[ОШИБКА] wor_bot.py не найден рядом с меню."); ok = False
    return ok


def run_bot(args, loop):
    """Запуск wor_bot.py; при loop — перезапуск, если бот упал с ошибкой."""
    cmd = [sys.executable, "-I", "-X", "utf8", BOT] + args
    print("\n Запуск: wor_bot.py " + " ".join(args))
    print(" Остановить: Ctrl+C.  Лог: logs\\wor_ГГГГММДД.log\n", flush=True)
    while True:
        try:
            rc = subprocess.call(cmd)
        except KeyboardInterrupt:
            rc = 0
        if not loop or rc == 0:
            return rc
        print(f"\n [!] Бот завершился с ошибкой (код {rc}). Перезапуск через {RESTART_DELAY} с... "
              "(закройте окно, чтобы не перезапускать)")
        try:
            time.sleep(RESTART_DELAY)
        except KeyboardInterrupt:
            return rc


def both():
    flags = subprocess.CREATE_NEW_CONSOLE
    for name, inst in (("Chapalax", CHAPALAX), ("Stix", STIX)):
        subprocess.Popen([sys.executable, "-I", "-X", "utf8", os.path.abspath(__file__), "--run", inst],
                         creationflags=flags, cwd=HERE)
        print(f" Запущено окно: {name}")
        time.sleep(5)


def open_log():
    p = os.path.join(HERE, "logs", datetime.date.today().strftime("wor_%Y%m%d.log"))
    if os.path.exists(p):
        os.startfile(p)
    else:
        print(" Сегодняшнего лога ещё нет."); input(" Enter — назад в меню...")


def menu():
    while True:
        os.system("cls")
        title("Watcher of Realms бот")
        print("\n   ==========  Watcher of Realms — бот  ==========\n")
        for key, text, _, _ in ITEMS:
            print(f"    {key}  {text}" if key else "")
        print()
        try:
            k = input("   Выберите пункт и нажмите Enter: ").strip()
        except (KeyboardInterrupt, EOFError):
            return
        item = next((i for i in ITEMS if i[0] and i[0] == k), None)
        if not item:
            continue
        if k == "0":
            return
        if k == "3":
            both(); time.sleep(2); return
        if k == "8":
            open_log(); continue
        title(f"WoR — {item[1].split('—')[0].strip()}")
        run_bot(item[2], item[3])
        try:
            input("\n Готово. Enter — назад в меню...")
        except (KeyboardInterrupt, EOFError):
            return


def main():
    if not checks():
        input(" Enter — выход..."); return
    if len(sys.argv) >= 3 and sys.argv[1] == "--run":       # окно одного экземпляра (из пункта 3)
        inst = sys.argv[2]
        title(f"WoR {inst}")
        run_bot(["--instance", inst], True)
        input("\n Бот остановлен. Enter — закрыть окно...")
        return
    if len(sys.argv) > 1:                                    # параметры напрямую в wor_bot.py
        rc = run_bot(sys.argv[1:], False)
        sys.exit(rc)
    menu()


if __name__ == "__main__":
    main()
