"""Read-only CP33 stock adapter. Do not read login files or order details."""
from dataclasses import dataclass
from datetime import datetime
import http.client
import json
import re
import time
from urllib.parse import urlencode
from cp33 import BEIJING, DAYS, FORMAT, TICKETS

ORIGIN = "http://127.0.0.1:5000"
EVENT_ID = "7454"
PROFILE = re.compile(r"environment_[a-zA-Z0-9_-]{1,100}\.json")


class FeedError(RuntimeError):
    pass


def number(value):
    if type(value) in (int,str) and re.fullmatch("[0-9]{1,13}",str(value)):
        return int(value)
    return None


def sale_ms(raw):
    ms = number(raw)
    if ms and 10**12 <= ms < 10**13:
        return ms
    return None


def day_of(name):
    normalized = name.upper().replace(" ","")
    found = []
    for i,day in enumerate(DAYS,1):
        if re.search(rf"(?<!\d)12[./月-]{day[3:5]}(?!\d)|(?:DAY|D){i}(?!\d)|第{'一二'[i-1]}天",normalized):
            found.append(day)
    return found[0] if len(found)==1 else ""


@dataclass(frozen=True)
class Ticket:
    id: str
    name: str
    show: str
    cents: int | None
    left: int | None
    ms: int | None
    limit: int | None

    @property
    def start(self):
        return datetime.fromtimestamp(self.ms/1000,BEIJING).strftime(FORMAT) if self.ms else "未知"

    @property
    def day(self):
        return day_of(self.show+" "+self.name)

    @property
    def tier(self):
        text = (self.name + self.show).upper()
        labels = [t for t,p in TICKETS.items() if p*100==self.cents]
        if len(labels)!=1:
            return ""
        t=labels[0]
        if ("VIP" in t) != ("VIP" in text) or ("普通" in t and "普通" not in text):
            return ""
        if ("周边" in text or "套票" in text) != ("套票" in t):
            return ""
        if t.endswith(("A","B")) and not re.search(r"(?:套票|周边)[\s\-（(]*"+t[-1],text):
            return ""
        return t

    def for_count(self,n):
        return type(n) is int and 1<=n<=min(self.limit or 4,2 if "VIP" in self.name.upper() else 4)

    def available(self,n,now):
        return (self.for_count(n) and self.left is not None and self.left>=n
                and self.ms is not None and self.ms <= now*1000)

    def handoff(self,profile,n):
        if not PROFILE.fullmatch(profile) or not self.for_count(n):
            raise FeedError("请核对环境及计划张数。")
        if not self.ms or self.ms<=time.time()*1000 or not self.cents:
            raise FeedError("缺少未来开售时间或价格，无法预填预售。请核对实际轮次。")
        return ORIGIN+"/#"+urlencode(dict(cp33=EVENT_ID,profile=profile,ticket=self.id,
                                           count=n,price=self.cents,start=self.ms))


def parse_tickets(raw):
    if not isinstance(raw,list) or not raw:
        raise FeedError("未返回票种，可能未开放、登录已失效或接口受限。")
    out={}
    for t in raw:
        if not isinstance(t,dict) or not number(t.get("id")) or not isinstance(t.get("name"),str):
            raise FeedError("票档格式异常，请在 CPP 核对。")
        key=str(t["id"])
        if key in out or not t["name"].strip():
            raise FeedError("票档重复或缺少名称，已停止。")
        out[key]=Ticket(key,t["name"].strip()[:140],str(t.get("square") or "")[:90],
                        number(t.get("price")),number(t.get("remainder")),
                        sale_ms(t.get("sell_start_time")),number(t.get("purchase_limit")))
    return out


def local_get(path,**params):
    con=http.client.HTTPConnection("127.0.0.1",5000,timeout=15)
    try:
        con.request("GET",path+("?"+urlencode(params) if params else ""))
        r=con.getresponse()
        if r.status in (403,429):
            raise FeedError("请求受限，已停止自动刷新，请稍后在 CPP 核对。")
        if r.status!=200:
            raise FeedError("本机 CPP 服务未成功返回数据，请检查服务版本和登录状态。")
        body=r.read(1_048_577)
        if len(body)>1_048_576:
            raise FeedError("票务数据异常，已停止。")
        data=json.loads(body)
        if not isinstance(data,dict):
            raise ValueError
        return data
    except (OSError,ValueError,http.client.HTTPException):
        raise FeedError("连接失败。请先启动配套的 CPP 服务，再刷新环境。") from None
    finally:
        con.close()


def summary():
    d=local_get("/api/cp33/summary")
    if d.get("bridge")!="cp33-v3" or number(d.get("running")) is None:
        raise FeedError("本机 5000 端口不是配套的 v3 服务。")
    return int(d["running"])


def profiles():
    data=local_get("/api/env/list")
    if data.get("success") is not True or not isinstance(data.get("data"),list):
        raise FeedError("无法读取环境列表。")
    return [e["file"] for e in data["data"] if isinstance(e,dict) and e.get("has_login") is True
            and isinstance(e.get("file"),str) and PROFILE.fullmatch(e["file"])]


def fetch(profile):
    if not PROFILE.fullmatch(profile):
        raise FeedError("请先选已登录的环境。")
    data=local_get("/api/process/event_tickets",event_id=EVENT_ID,env_file=profile)
    if data.get("success") is not True or not isinstance(data.get("data"),dict):
        raise FeedError("查询未成功，已停止。")
    return parse_tickets(data["data"].get("tickets"))


def compare(before,after,n,now,then):
    """Report only transitions. An absent or failed snapshot never means zero."""
    if before.id!=after.id or (before.name,before.show,before.cents)!=(after.name,after.show,after.cents):
        raise FeedError("票种信息或价格发生变化，请重新选择并核对。")
    if before.ms!=after.ms:
        raise FeedError(f"开售时间已从 {before.start} 变为 {after.start}。请重新核对定时。")
    return after.available(n,now) and not before.available(n,then)
