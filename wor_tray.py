"""Трей, одна копия программы и автозапуск Windows для окна WoR Bot."""
import os
import socket
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
SINGLE_PORT = 47823            # локальный порт «уже запущено» (только 127.0.0.1)
STARTUP_LNK = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup",
                           "WoR Bot.lnk")


def _user_site():
    """Пакеты из папки пользователя (pip --user) видны и в режиме python -I."""
    try:
        import site
        p = site.getusersitepackages()
        if p and p not in sys.path and os.path.isdir(p):
            sys.path.append(p)
    except Exception:
        pass


# ---------------- одна копия ----------------
def claim_single(on_show):
    """True — мы первая копия (слушаем «покажись»). False — копия уже есть: попросили её показаться."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", SINGLE_PORT))
    except OSError:
        s.close()
        try:
            with socket.create_connection(("127.0.0.1", SINGLE_PORT), timeout=2) as c:
                c.sendall(b"show")
            return False
        except OSError:
            return True       # порт занят чем-то посторонним, нашей копии нет — работаем без «одной копии»
    s.listen(2)

    def loop():
        while True:
            try:
                c, _ = s.accept()
                with c:
                    if c.recv(16).startswith(b"show"):
                        on_show()
            except OSError:
                break
    threading.Thread(target=loop, daemon=True).start()
    return True


# ---------------- трей ----------------
class Tray:
    def __init__(self, title, on_open, on_run, on_stop, on_exit, labels):
        _user_site()
        import pystray
        from PIL import Image
        img = Image.open(os.path.join(HERE, "wor.png")).convert("RGBA").resize((64, 64))
        self.icon = pystray.Icon("wor_bot", img, title, menu=pystray.Menu(
            pystray.MenuItem(labels["open"], lambda *_: on_open(), default=True),
            pystray.MenuItem(labels["run"], lambda *_: on_run()),
            pystray.MenuItem(labels["stop"], lambda *_: on_stop()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(labels["exit"], lambda *_: on_exit()),
        ))
        threading.Thread(target=self.icon.run, daemon=True).start()

    def notify(self, text):
        try:
            self.icon.notify(text, "WoR Bot")
        except Exception:
            pass

    def stop(self):
        try:
            self.icon.stop()
        except Exception:
            pass


# ---------------- автозапуск ----------------
TASK_NAME = "WoR Bot"


def _ps(cmd):
    import subprocess
    return subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True,
                          encoding="utf-8", errors="replace", creationflags=0x08000000)


def autostart_enabled():
    r = _ps(f"if (Get-ScheduledTask -TaskName '{TASK_NAME}' -ErrorAction SilentlyContinue) {{ 'yes' }}")
    return "yes" in r.stdout or os.path.exists(STARTUP_LNK)


def set_autostart(on):
    """Автозапуск через Планировщик заданий: при входе в Windows, через 30 с, WoR Bot.exe --tray.
    (Ярлык в папке «Автозагрузка» ненадёжен — Windows его иногда не запускает; старый ярлык убираем.)"""
    try:
        os.remove(STARTUP_LNK)
    except OSError:
        pass
    if not on:
        _ps(f"Unregister-ScheduledTask -TaskName '{TASK_NAME}' -Confirm:$false -ErrorAction SilentlyContinue")
        return True
    exe = os.path.join(HERE, "WoR Bot.exe")
    r = _ps(f"$a = New-ScheduledTaskAction -Execute '{exe}' -Argument '--tray' -WorkingDirectory '{HERE}'; "
            "$t = New-ScheduledTaskTrigger -AtLogOn -User \"$env:USERDOMAIN\\$env:USERNAME\"; $t.Delay = 'PT30S'; "
            "$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries "
            "-ExecutionTimeLimit ([TimeSpan]::Zero); "
            f"Register-ScheduledTask -TaskName '{TASK_NAME}' -Action $a -Trigger $t -Settings $s "
            "-Description 'WoR Bot: окно бота в трее при входе в Windows' -Force -ErrorAction Stop | Out-Null; 'ok'")
    return "ok" in r.stdout
