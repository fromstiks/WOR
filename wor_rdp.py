"""Удалённый рабочий стол: пока сеанс не на мониторе компьютера (RDP или отключённый сеанс),
BlueStacks не получает видеокарту и не запускается. Вернуть сеанс на монитор может только администратор,
поэтому это делает задача планировщика TASK (ставится один раз: rdp_task_install.ps1).
ВНИМАНИЕ: после возврата компьютер остаётся разблокированным."""
import ctypes
import subprocess
import time

TASK = "WoR RDP to console"
NO_WINDOW = 0x08000000


def on_console():
    """True — наш сеанс выведен на монитор компьютера."""
    k = ctypes.windll.kernel32
    sid = ctypes.c_ulong()
    if not k.ProcessIdToSessionId(k.GetCurrentProcessId(), ctypes.byref(sid)):
        raise ctypes.WinError()
    k.WTSGetActiveConsoleSessionId.restype = ctypes.c_ulong
    return k.WTSGetActiveConsoleSessionId() == sid.value


def _schtasks(*args):
    return subprocess.run(["schtasks", *args], capture_output=True, encoding="cp866", errors="replace",
                          creationflags=NO_WINDOW, timeout=30)


def task_installed():
    return _schtasks("/Query", "/TN", TASK).returncode == 0


def to_console(timeout=20):
    """-> (получилось, сообщение для пользователя)."""
    if on_console():
        return True, "Сеанс уже на мониторе компьютера — отключать нечего."
    if not task_installed():
        return False, ("Задача для отключения не установлена. Один раз запустите на компьютере "
                       "rdp_task_install.ps1 из папки бота.")
    r = _schtasks("/Run", "/TN", TASK)
    if r.returncode != 0:
        return False, "Не удалось запустить задачу отключения: " + (r.stderr or r.stdout).strip()
    end = time.time() + timeout
    while time.time() < end:
        time.sleep(1)
        if on_console():
            return True, ("RDP отключён, сеанс снова на мониторе — эмулятор можно запускать. "
                          "Компьютер сейчас разблокирован.")
    return False, "Задача запущена, но сеанс на монитор не вернулся."
