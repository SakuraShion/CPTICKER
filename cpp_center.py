"""Windows CP33 ticket list, explicit presale handoff and restock reminders."""
from datetime import datetime
from pathlib import Path
from queue import SimpleQueue
from threading import Thread
import os
import sys
import time
import tkinter as tk
from tkinter import ttk, messagebox
import webbrowser

import inventory as feed
from cp33 import BEIJING, TICKETS, sale_timestamp, SALE


def launcher():
    base=Path(sys.executable if getattr(sys,"frozen",False) else __file__).resolve().parent
    for root in (base,base.parent,base.parent.parent):
        cmd=root/"start_cpp_v3.cmd"
        if cmd.is_file() and (root/"CP33-CPP-Helper/repos/RanaRun/webui_server.py").is_file():
            return cmd
    raise feed.FeedError("未找到配套服务，请从项目目录启动，或按说明准备 CPP 服务。")


class Center:
    def __init__(self,owner):
        self.app=owner
        self.win=w=tk.Toplevel(owner.root)
        w.title("CP33  ·  CPP 票务中心")
        w.configure(bg="#f1f4f8")
        w.protocol("WM_DELETE_WINDOW",self.close)
        self.mail=SimpleQueue()
        self.refresh_id=None
        self.inflight=False
        self.watch=None
        self.items={}
        self.stamp=0
        self.running=None
        self.demo=False
        self.message=tk.StringVar(value="先启动 CPP 服务，在网页中登录。已有登录环境可直接刷新。")
        self.status=tk.StringVar(value="未连接")
        head=tk.Frame(w,bg="#12283c",padx=16,pady=12)
        head.pack(fill="x")
        tk.Label(head,text="COMICUP 33    /    票务中心",bg="#12283c",fg="#ffce72",
                 font=("Microsoft YaHei UI",13,"bold")).pack(side="left")
        tk.Label(head,textvariable=self.status,bg="#12283c",fg="white").pack(side="right")
        row=ttk.Frame(w,padding=10)
        row.pack(fill="x")
        ttk.Button(row,text="启动 CPP 服务",command=self.launch).pack(side="left")
        ttk.Button(row,text="打开登录页",command=lambda:self.request("open")).pack(side="left",padx=5)
        ttk.Button(row,text="刷新环境",command=lambda:self.request("profiles")).pack(side="left")
        self.profile=ttk.Combobox(row,width=24,state="readonly")
        self.profile.pack(side="left",padx=7)
        self.profile.bind("<<ComboboxSelected>>",lambda _:self.clear())
        ttk.Button(row,text="查询票档",command=lambda:self.request("tickets")).pack(side="left")
        ttk.Button(row,text="离线示例",command=self.example).pack(side="right",padx=(10,0))
        cols=("id","date","name","price","left","time")
        self.table=ttk.Treeview(w,columns=cols,show="headings",height=11,selectmode="browse")
        for k,title,width in zip(cols,("票种 ID","场次","票档","单价","余量","开售时间 · 北京"),(80,125,248,76,72,196)):
            self.table.heading(k,text=title)
            self.table.column(k,width=width,anchor="w" if k=="name" else "center")
        self.table.tag_configure("available",foreground="#00695d")
        self.table.tag_configure("demo",foreground="#805400")
        self.table.pack(fill="both",expand=True,padx=12)
        ttk.Scrollbar(w,orient="horizontal",command=self.table.xview).pack(fill="x",padx=12)
        self.table.bind("<<TreeviewSelect>>",self.on_select)
        line=tk.Frame(w,bg="white",padx=12,pady=9)
        line.pack(fill="x")
        tk.Label(line,text="计划张数",bg="white").pack(side="left")
        self.qty=ttk.Combobox(line,values=("1","2","3","4"),width=4,state="readonly")
        self.qty.set(owner.count.get())
        self.qty.pack(side="left",padx=6)
        ttk.Button(line,text="填入主窗口",command=self.apply).pack(side="left")
        ttk.Button(line,text="预填电脑预售页",command=self.handoff).pack(side="left",padx=6)
        ttk.Button(line,text="余票提醒 · 30 秒",command=self.monitor).pack(side="left")
        ttk.Button(line,text="停止提醒",command=self.stop).pack(side="left",padx=6)
        ttk.Button(line,text="进程管理",command=lambda:self.request("process")).pack(side="right")
        tk.Label(w,textvariable=self.message,bg="#e4f3ee",fg="#164f46",anchor="w",padx=14,pady=9,
                 wraplength=800,justify="left").pack(fill="x")
        tk.Label(w,text="仅监测所选票种。关闭此窗口只停止余票提醒，网页中的购票任务须在进程管理中停止。",
                 anchor="w",padx=12,pady=7,bg="#f1f4f8",fg="#486277").pack(fill="x")
        self.job=w.after(100,self.poll)

    def launch(self):
        try:
            path=launcher()
            if messagebox.askokcancel("启动本机服务","启动本地 RanaRun 网页服务？登录由第三方项目处理，登录状态会保存在本机项目目录中。请勿分享该目录。",parent=self.win):
                os.startfile(str(path))
                self.message.set("服务窗口出现后点「打开登录页」。如已启动，请勿重复打开。")
        except (OSError,feed.FeedError):
            self.message.set("未找到启动器或无法启动。请查看 v3 说明，准备独立的 CPP 服务。")

    def clear(self):
        self.stop()
        self.items={}
        self.stamp=0
        self.demo=False
        self.table.delete(*self.table.get_children())
        self.status.set("等待查询")

    def stop(self):
        self.watch=None
        self.qty.configure(state="readonly")
        if self.refresh_id is not None:
            self.win.after_cancel(self.refresh_id)
            self.refresh_id=None
        self.message.set("余票提醒未运行。")

    def close(self):
        self.stop()
        self.win.after_cancel(self.job)
        self.win.destroy()

    def notify(self,text):
        self.stop()
        self.message.set(text)
        self.app.write(text,True)
        self.win.lift()

    def request(self,kind):
        if self.inflight:
            return
        profile=self.profile.get()
        if kind in ("tickets","watch") and not profile:
            self.message.set("先刷新并选择一个已登录的环境。")
            return
        if kind in ("profiles","tickets"):
            self.clear()
        if kind=="watch":
            self.refresh_id=None
        self.inflight=True
        self.profile.configure(state="disabled")
        self.message.set("正在从本机 CPP 服务读取数据…")
        def work():
            try:
                n=feed.summary()
                data=(feed.profiles() if kind=="profiles" else
                      feed.fetch(profile) if kind in ("watch","tickets") else None)
                self.mail.put((kind,n,data,None))
            except feed.FeedError as exc:
                self.mail.put((kind,None,None,str(exc)))
            except Exception:
                self.mail.put((kind,None,None,"读取异常，请检查本机 CPP 服务。"))
        Thread(target=work,daemon=True).start()

    def poll(self):
        if not self.mail.empty():
            kind,n,data,err=self.mail.get()
            self.inflight=False
            self.profile.configure(state="readonly")
            if err:
                self.clear()
                self.status.set("连接或查询失败")
                self.notify(err)
            else:
                self.running=n
                if kind in ("open","process"):
                    self.message.set("已请求打开网页。完成登录后请刷新环境。")
                    webbrowser.open(feed.ORIGIN+("/#process" if kind=="process" else "/"))
                elif kind=="profiles":
                    self.profile.configure(values=data)
                    self.profile.set(data[0] if len(data)==1 else "")
                    self.message.set(f"共 {len(data)} 个带登录记录的环境。请选择后查询。" if data else "未发现登录记录，请先打开登录页。")
                else:
                    self.render(data,time.time())
                if not self.demo:
                    time_label=datetime.fromtimestamp(self.stamp,BEIJING).strftime("%H:%M:%S") if self.stamp else "尚未读取票档"
                    self.status.set(f"活动 {feed.EVENT_ID}　·　运行中 {n}　·　{time_label}")
        self.job=self.win.after(100,self.poll)

    def render(self,rows,stamp):
        previous=self.items
        then=self.stamp
        self.stamp=stamp
        self.items=rows
        chosen=self.table.selection()
        self.table.delete(*self.table.get_children())
        for key,t in rows.items():
            price=f"¥{t.cents/100:g}" if t.cents else "未知"
            tag="demo" if self.demo else "available" if t.available(1,stamp) else "normal"
            self.table.insert("","end",iid=key,values=(key,t.show or t.day or "待核对",
                              t.name,price,t.left if t.left is not None else "未知",t.start),tags=(tag,))
        if chosen and chosen[0] in rows:
            self.table.selection_set(chosen[0])
        self.message.set("请选择一行。余量为上次查询快照，是否可购以 CPP 为准。")
        if self.watch:
            key,n=self.watch
            if key not in rows:
                self.notify("监测票种已不在列表中，请重新核对。")
                return
            try:
                if feed.compare(previous[key],rows[key],n,stamp,then):
                    self.notify(f"票种 {key} 当前显示 {rows[key].left} 张，已达到计划数量，请在 CPP 核对。")
                    return
            except feed.FeedError as e:
                self.notify(str(e))
                return
            self.schedule()

    def example(self):
        if self.inflight:
            return
        self.clear()
        self.demo=True
        self.profile.set("")
        self.status.set("离线示例 · 非实时库存")
        rows=[]
        for d in (26,27):
            for i,(name,price) in enumerate(TICKETS.items()):
                rows.append(dict(id=d*100+i,name=name,square=f"12月{d}日",price=price*100,
                                 remainder=None,sell_start_time=int(sale_timestamp(SALE)*1000)))
        self.render(feed.parse_tickets(rows),time.time())
        self.message.set("离线示例使用模拟编号，不连接任何平台，不能预填或监测。")

    def on_select(self,_):
        if self.watch and self.table.selection()!=(self.watch[0],):
            self.stop()

    def selected(self):
        keys=self.table.selection()
        if self.inflight or not keys or keys[0] not in self.items:
            self.message.set("请在查询完成后选中票种。")
            return None
        if self.demo:
            self.message.set("示例不可执行，请先查询真实票档。")
            return None
        if time.time()-self.stamp>120 or time.time()<self.stamp:
            self.message.set("快照已过期，请重新查询。")
            return None
        t=self.items[keys[0]]
        if not t.for_count(int(self.qty.get())):
            self.message.set("计划张数超出票种限购数量。")
            return None
        return t

    def apply(self):
        t=self.selected()
        if not t:
            return
        if self.app.busy or not t.day or not t.tier:
            self.message.set("主窗口忙碌或无法唯一匹配场次、名称和价格，请手动核对。")
            return
        if not t.ms or t.ms<=time.time()*1000:
            self.message.set("无有效的未来开售时间，不覆盖当前设置。")
            return
        if not messagebox.askokcancel("核对方案",f"{t.day}  {t.tier} × {self.qty.get()}\n北京时间 {t.start}\n仅填写主窗口，不启动任务。",parent=self.win):
            return
        self.app.day.set(t.day)
        self.app.ticket.current(list(TICKETS).index(t.tier))
        self.app.count.set(self.qty.get())
        self.app.when.set(t.start)
        self.app.total()
        self.app.status.set("尚未启动")
        self.app.write(f"已从票种 {t.id} 填入计划，请核对开售轮次。")
        self.message.set("已填入主窗口，尚未启动定时。")

    def handoff(self):
        t=self.selected()
        if not t:
            return
        if self.running or self.app.busy:
            self.message.set("已有任务在运行。请先核对进程管理和主窗口。")
            return
        try:
            url=t.handoff(self.profile.get(),int(self.qty.get()))
        except feed.FeedError as e:
            self.message.set(str(e))
            return
        self.stop()
        webbrowser.open(url)
        self.message.set("请在网页核对场次、选购票人。预填不会自动创建订单。")

    def monitor(self):
        t=self.selected()
        if not t:
            return
        self.stop()
        n=int(self.qty.get())
        if not t.ms:
            self.message.set("开售时间未知，请先在 CPP 确认。")
            return
        if t.available(n,time.time()):
            self.notify(f"票种 {t.id} 的最近快照已有 {t.left} 张，请在 CPP 核对。")
            return
        self.watch=(t.id,n)
        self.qty.configure(state="disabled")
        self.schedule()

    def schedule(self):
        self.message.set(f"正在监测票种 {self.watch[0]}，目标 {self.watch[1]} 张，30 秒后刷新。")
        def again():
            self.refresh_id=None
            if self.watch:
                if self.inflight:
                    self.schedule()
                else:
                    self.request("watch")
        self.refresh_id=self.win.after(30000,again)
