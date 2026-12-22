"""COMICUP 33 第二波预约。时间取自活动图，使用电脑时钟，按 UTC+8 解释。"""
from datetime import datetime, timedelta, timezone
from math import ceil
from threading import Event
import time

BEIJING = timezone(timedelta(hours=8))
SALE = "2026-12-23 18:00:00"
FORMAT = "%Y-%m-%d %H:%M:%S"
DAYS = ("12月26日", "12月27日")
TICKETS = {
    "单日普通票": 108,
    "单日VIP票": 188,
    "单日VIP票-周边套票": 296,
    "单日普通票-周边套票A": 156,
    "单日普通票-周边套票B": 186,
}


def sale_timestamp(value):
    try:
        return datetime.strptime(value.strip(), FORMAT).replace(tzinfo=BEIJING).timestamp()
    except ValueError:
        raise ValueError("请输入北京时间，格式为 2026-12-23 18:00:00") from None


def countdown(seconds):
    minutes, seconds = divmod(max(0, ceil(seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def wait_until(target: float, stop: Event, alert, clock=time.time):
    """使用绝对时刻，允许取消。电脑休眠或校时导致严重迟到时不补点。"""
    limits = [60, 10, 3]
    while not stop.is_set():
        left = target - clock()
        if left <= 0:
            if left < -2:
                raise RuntimeError("电脑时钟已超过目标 2 秒，请在手机上手动操作。")
            return not stop.is_set()
        if limits and left <= limits[0]:
            alert(ceil(left))
            limits = [n for n in limits if n < ceil(left)]
        stop.wait(min(0.5, left / 2) if left > 0.05 else left)
    return False
