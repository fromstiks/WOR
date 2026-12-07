"""Игровые сутки Watcher of Realms: ежедневный сброс заданий в 10:00 (по времени компьютера).

game_day() — «дата» текущих игровых суток: с 10:00 до 09:59 следующего дня это один и тот же день.
Все отметки «сделано сегодня» бота (задачи, рейд, арена) сверяются с ней.
"""
import datetime

RESET_HOUR = 10


def game_day(now=None):
    now = now or datetime.datetime.now()
    return (now - datetime.timedelta(hours=RESET_HOUR)).date().isoformat()


def next_reset(now=None):
    now = now or datetime.datetime.now()
    r = now.replace(hour=RESET_HOUR, minute=0, second=0, microsecond=0)
    return r if r > now else r + datetime.timedelta(days=1)
