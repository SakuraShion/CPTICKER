"""Local WDA client for an already configured, dedicated iPhone test session."""
from dataclasses import dataclass
import http.client
import ipaddress
import json
import re
import time
import xml.etree.ElementTree as ET
from urllib.parse import quote

from cp33 import DAYS, TICKETS

CPP = "com.comicup.cpp"
ENTRY = {"立即购票", "立即预约", "去购票", "马上购票", "预约购票", "购买门票", "去预约", "购票"}
STOP = re.compile("验证码|安全验证|滑块|请完成验证|人机验证|排队中|正在排队|确认订单|"
                  "提交订单|确认支付|立即支付|去支付|收银台|请登录|确认预约|预约成功|支付订单")
EVENT = re.compile(r"(?:COMICUP|CP)33(?!\d)")
ELEMENT = "element-6066-11e4-a52e-4f735466cecf"


class Halt(RuntimeError):
    """Requires manual intervention. Never retry an ambiguous click."""


def validate_host(address):
    try:
        host = ipaddress.IPv4Address(address.strip())
    except ValueError:
        raise Halt("请填入 iPhone 的局域网 IPv4 地址，或使用 127.0.0.1 转发。") from None
    if not any(host in ipaddress.ip_network(net) for net in
               ("127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
        raise Halt("仅连接本机或私人局域网内的 WDA。")
    return str(host)


def norm(label):
    return re.sub(r"\s+", "", label).upper()


def is_day(label, day):
    return bool(re.fullmatch(r"(?:2026[年./-])?12[月./-]" + day[3:5]
                             + r"日?(?:[（(]?(?:星期|周)[六日天][)）]?)?", label))


def is_ticket(label, ticket):
    name = re.sub("[-—–·_]", "", label)
    expected = ticket.removeprefix("单日").replace("-", "")
    return bool(re.fullmatch(r"(?:单日)?" + re.escape(expected)
                             + rf"(?:[¥￥]?{TICKETS[ticket]}(?:\.00?)?元?)?", name))


@dataclass(frozen=True)
class Item:
    text: str
    kind: str
    enabled: bool
    selected: bool

    @property
    def title(self):
        return norm(self.text)


def parse_page(xml):
    try:
        root = ET.fromstring(xml)
    except (ET.ParseError, TypeError):
        raise Halt("未能读取 iPhone 的控件信息。") from None
    items = []
    for n in root.iter():
        if n.get("visible") != "true":
            continue
        kind = n.get("type", n.tag)
        text = n.get("label") or n.get("name") or ""
        if kind in ("XCUIElementTypeAlert", "XCUIElementTypeKeyboard") or STOP.search(norm(text)):
            raise Halt("检测到弹窗、输入、排队或确认流程，请在 iPhone 上接手。")
        if text and kind in ("XCUIElementTypeButton", "XCUIElementTypeStaticText",
                             "XCUIElementTypeCell", "XCUIElementTypeOther", "XCUIElementTypeLink"):
            items.append(Item(text, kind, n.get("enabled") == "true", n.get("selected") == "true"))
    return items


def one(items, matches, title):
    hits = [i for i in items if matches(i.title)]
    if len(hits) > 1:
        raise Halt(f"{title}存在多个同名控件，请手动选择。")
    return hits[0] if hits else None


class WDA:
    def __init__(self, host):
        self.host = validate_host(host)
        self.session = ""

    def request(self, path, data=None):
        con = http.client.HTTPConnection(self.host, 8100, timeout=5)
        try:
            body = None if data is None else json.dumps(data).encode()
            con.request("GET" if data is None else "POST", path, body,
                        {"Content-Type": "application/json"})
            r = con.getresponse()
            if r.status != 200:
                raise Halt("WDA 操作失败，页面可能已变化。请在手机上接手。")
            result = json.loads(r.read())
            if "value" not in result or (isinstance(result["value"], dict) and result["value"].get("error")):
                raise Halt("WDA 未能完成操作，请检查手机。")
            return result
        except (OSError, http.client.HTTPException, ValueError):
            raise Halt("WDA 连接异常，请确认服务已启动、地址正确且 8100 端口可达。") from None
        finally:
            con.close()

    def active(self):
        if self.request("/wda/activeAppInfo")["value"].get("bundleId") != CPP:
            raise Halt("请解锁 iPhone，在前台打开 CPP 的 COMICUP 33 活动详情。")

    def page(self):
        self.active()
        return parse_page(self.request(self.session + "/source?format=xml")["value"])

    def check(self):
        items = self.page()
        if not any(EVENT.search(i.title) for i in items):
            raise Halt("未识别到 CP33 活动标题，请把活动标题和购票入口留在屏幕内。")
        return items

    def start(self):
        self.check()
        response = self.request("/session", {"capabilities": {"alwaysMatch": {}}})
        sid = response.get("sessionId") or response["value"].get("sessionId")
        if not sid:
            raise Halt("未取得 WDA 会话编号。")
        self.session = "/session/" + quote(sid, safe="")

    def element(self, item):
        # Re-find the exact, visible control. No coordinate fallback.
        literal = json.dumps(item.text, ensure_ascii=False)
        predicate = (f"type == '{item.kind}' AND visible == 1 AND "
                     f"(label == {literal} OR (label == '' AND name == {literal}))")
        result = self.request(self.session + "/elements",
                              {"using": "predicate string", "value": predicate})["value"]
        if len(result) != 1:
            raise Halt("控件发生变化或不唯一，已停止。")
        eid = result[0].get(ELEMENT) or result[0].get("ELEMENT")
        if not eid:
            raise Halt("手机没有返回控件编号。")
        return self.session + "/element/" + quote(eid, safe="")

    def selected(self, item):
        return item.selected or self.request(self.element(item) + "/selected")["value"] is True

    def press(self, item, stop, deadline):
        ref = self.element(item)
        self.active()
        if stop.is_set() or time.monotonic() > deadline:
            raise Halt("已停止或等待超时，请在手机上接手。")
        self.request(ref + "/click", {})


def reserve(client, day, ticket, stop, log, stage=lambda text: None):
    stages = [("购票入口", lambda s: s in ENTRY),
              (day, lambda s: is_day(s, day)),
              (ticket, lambda s: is_ticket(s, ticket))]
    for idx, (title, matches) in enumerate(stages):
        stage(("识别购票入口","选择参展日期","选择票档")[idx])
        deadline = time.monotonic() + 6
        for attempt in range(5):
            if stop.is_set() or (attempt and stop.wait(0.35)):
                return
            items = client.check() if idx == 0 else client.page()
            if idx == 2:
                dates = [i for i in items if any(is_day(i.title, d) for d in DAYS)]
                if dates:
                    current = one(dates, lambda s: is_day(s, day), day)
                    if not current or not client.selected(current):
                        continue
            item = one(items, matches, title)
            if not item:
                continue
            if idx and client.selected(item):
                log(f"{title} 已选中。")
                break
            if item.enabled:
                client.press(item, stop, deadline)
                log(f"已发送点击指令 · {title}")
                break
        else:
            raise Halt(f"无法确认或选择「{title}」，请在 iPhone 上手动操作。")
        if stop.wait(0.25):
            return
    log("自动操作结束。请在手机核对日期、票档、张数和实名信息，再手动确认。")
