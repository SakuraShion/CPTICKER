"""Reusable local plans. Stored settings never schedule an action by themselves."""
import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile

from cp33 import DAYS, TICKETS, sale_timestamp
from iphone import validate_host

VOICE, AUTO, REMIND = "语音控制 · 点击入口", "WDA · 自动选票", "仅提醒"
DEFAULT_PATH = Path(os.getenv("LOCALAPPDATA") or Path.home()) / "CP33Assistant" / "plans.json"


@dataclass(frozen=True)
class Plan:
    when: str
    day: str
    ticket: str
    count: int
    mode: str
    host: str = ""

    def __post_init__(self):
        if not all(type(x) is str for x in (self.when,self.day,self.ticket,self.mode,self.host)):
            raise ValueError("配置字段格式错误。")
        sale_timestamp(self.when)
        if self.day not in DAYS or self.ticket not in TICKETS:
            raise ValueError("请先选择参展日期和票档。")
        if type(self.count) is not int or not 1 <= self.count <= (2 if "VIP" in self.ticket else 4):
            raise ValueError("张数超过该票档的限购数量。")
        if self.mode not in (VOICE, AUTO, REMIND):
            raise ValueError("请选择执行方式。")
        if self.mode == AUTO:
            validate_host(self.host)
        elif self.host:
            raise ValueError("只有 WDA 方案需要填写 IP。")

    @property
    def key(self):
        return self.day, self.ticket

    @property
    def total(self):
        return TICKETS[self.ticket] * self.count


def load_plans(path):
    if not path.exists():
        return []
    try:
        if path.stat().st_size > 64000:
            raise ValueError
        entries = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(entries,list):
            raise ValueError
        plans = [Plan(**item) for item in entries]
        if len({p.key for p in plans}) != len(plans):
            raise ValueError
        return plans
    except (ValueError, TypeError, RuntimeError) as exc:
        raise ValueError("方案文件格式异常。已保留原文件，请检查 plans.json。") from exc


def store_plans(path, plans):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    try:
        with tmp:
            json.dump([asdict(p) for p in plans], tmp, ensure_ascii=False, indent=2)
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
