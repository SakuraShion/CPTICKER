"""Public CPP event catalogue. No account data or ticket/order requests."""
from datetime import datetime, timedelta, timezone
from http.client import HTTPException, HTTPSConnection
import json
from threading import Lock
import time
from urllib.parse import urlencode

from flask import Blueprint, jsonify, request

catalog = Blueprint("cp_events", __name__, static_folder="static",
                    static_url_path="/cp-events")
PATH = "/allcpp/event/eventMainListV2.do"
PAGE_SIZE = 250
MAX_BYTES = 8 * 1024 * 1024
BEIJING = timezone(timedelta(hours=8))
_cache = {}
_lock = Lock()
_blocked_until = 0.0


class Busy(Exception):
    pass


def normalize(raw):
    identity = str(raw.get("id", ""))
    if not identity.isascii() or not identity.isdigit() or not 0 < int(identity) < 10**10:
        raise ValueError("invalid event")
    when = raw.get("enterTime") or raw.get("startTime")
    date = ""
    if type(when) in (str, int) and str(when).isdigit() and 10**12 <= int(when) < 10**13:
        date = datetime.fromtimestamp(int(when) / 1000, BEIJING).strftime("%Y-%m-%d")
    return {
        "id": identity,
        "name": str(raw.get("name") or raw.get("eventName") or "未命名活动")[:180],
        "city": str(raw.get("cityName") or raw.get("city") or
                    ("线上" if raw.get("isOnline") else ""))[:50],
        "date": date,
        "ended": raw.get("ended") is True,
    }


def fetch_page(page):
    query = urlencode(dict(city="", isWannaGo=0, keyword="", pageNo=page,
                           pageSize=PAGE_SIZE, sort=1))
    conn = HTTPSConnection("www.allcpp.cn", timeout=25)
    try:
        conn.request("GET", PATH + "?" + query)
        response = conn.getresponse()
        if response.status in (403, 429):
            raise Busy()
        if response.status != 200:
            raise ValueError("events unavailable")
        body = response.read(MAX_BYTES + 1)
        if len(body) > MAX_BYTES:
            raise ValueError("page too large")
        envelope = json.loads(body)
    finally:
        conn.close()
    if not isinstance(envelope, dict) or envelope.get("isSuccess") is not True:
        raise ValueError("unexpected response")
    result = envelope.get("result")
    if not isinstance(result, dict) or not isinstance(result.get("list"), list):
        raise ValueError("missing list")
    total = str(result.get("total", ""))
    if not total.isascii() or not total.isdigit():
        raise ValueError("missing total")
    rows = result["list"]
    if any(not isinstance(r, dict) for r in rows):
        raise ValueError("bad event")
    return dict(events=[normalize(r) for r in rows], total=int(total), page=page)


def cached_page(page):
    global _blocked_until
    with _lock:
        now = time.monotonic()
        if page in _cache and now - _cache[page][0] < 180:
            return _cache[page][1]
        if now < _blocked_until:
            raise Busy()
        try:
            data = fetch_page(page)
        except Busy:
            _blocked_until = time.monotonic() + 60
            raise
        if page == 1:
            _cache.clear()
        _cache[page] = (time.monotonic(), data)
        return data


@catalog.get("/api/ticket/events")
def events():
    value = request.args.get("page", "1")
    if not value.isascii() or not value.isdigit() or len(value) > 3 or not 1 <= int(value) <= 500:
        return jsonify(success=False, error="活动页码无效"), 400
    try:
        return jsonify(success=True, data=cached_page(int(value)))
    except Busy:
        return jsonify(success=False, error="平台限流，请稍后重试"), 429
    except (OSError, HTTPException, ValueError, TypeError, OverflowError):
        return jsonify(success=False, error="活动列表暂时无法读取，请稍后重试"), 502
