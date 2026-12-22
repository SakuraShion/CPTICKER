"""COMICUP 33 · Windows helper for iPhone."""
from datetime import datetime
import os
from pathlib import Path
from queue import SimpleQueue
from threading import Event, Thread
import time
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import sys
import winsound

from cp33 import BEIJING, DAYS, TICKETS, SALE, sale_timestamp, countdown, wait_until
from iphone import WDA, ENTRY, reserve, Halt
from cpp_center import Center

from plans import Plan, load_plans, store_plans, DEFAULT_PATH, VOICE, AUTO, REMIND
WAV = Path(__file__).with_name("entry.wav")
TITLES = [f"{name}    ¥{price}" for name, price in TICKETS.items()]


def play():
    try:
        winsound.PlaySound(str(WAV), winsound.SND_FILENAME | winsound.SND_NODEFAULT)
    except RuntimeError:
        raise Halt("口令播放失败，请检查电脑扬声器并手动点击。") from None


def run_job(action, mode, target, day, ticket, address, stop, log, stage=lambda text: None):
    if stop.is_set():
        return
    if action == "test":
        play()
        log("已播放「漫展入场」。请在 iPhone 上确认识别结果。")
        return
    if action == "check":
        items = WDA(address).check()
        hits = [i for i in items if i.title in ENTRY]
        log(f"已识别 CPP 和 CP33。当前可见入口 {len(hits)} 个。"
            + ("开售时会重新检测。" if len(hits) != 1 else f"按钮为「{hits[0].text}」。"))
        return
    if target <= time.time():
        raise Halt("已过设定时间，请在手机上手动操作。")
    if action == "demo":
        mode = REMIND
    elif mode == AUTO:
        stage("连接 iPhone")
        client = WDA(address)
        client.start()
        log("已连接专用 WDA 会话。请保持活动详情在前台。")
    elif mode == VOICE and not WAV.is_file():
        raise Halt("缺少 entry.wav，请完整解压文件。")
    if target <= time.time():
        raise Halt("已过设定时间，请在手机上手动操作。")
    stage("演练中" if action == "demo" else "等待开售")
    log("演练期间不会播放口令或连接手机。" if action == "demo" else "已开始计时。请保持电脑唤醒。")
    if not wait_until(target, stop, lambda n: log(f"还剩 {n} 秒，请保持 iPhone 已解锁。")):
        return
    if mode == REMIND:
        log("演练结束，没有操作手机。" if action == "demo" else "时间到！现在请在 CPP 里购票。", True)
    elif mode == VOICE:
        if not stop.is_set():
            stage("播放口令")
            play()
            log("已播放口令，请立即查看 iPhone。若未响应请手动点入口，再选日期和票档。")
    else:
        reserve(client, day, ticket, stop, log, stage)


class App:
    def __init__(self, root, plan_path=DEFAULT_PATH):
        self.root = root
        self.plan_path = plan_path
        self.plans = []
        root.title("CP33  |  预约助手 v3 · Windows / iPhone")
        self.center = None
        root.configure(bg="#f1f4f8")
        root.resizable(False, False)
        self.stop = Event()
        self.mail = SimpleQueue()
        self.busy = False
        self.target = None
        self.mode = tk.StringVar(value=VOICE)
        self.when = tk.StringVar(value=SALE)
        self.host = tk.StringVar(value="127.0.0.1")
        self.count = tk.StringVar(value="1")
        root.option_add("*Font", ("Microsoft YaHei UI", 10))
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TCombobox", padding=5)
        style.configure("TEntry", padding=5)
        head = tk.Frame(root, bg="#12283c", padx=22, pady=12)
        head.pack(fill="x")
        tk.Label(head, text="COMICUP 33    /    第二波预约", bg="#12283c", fg="#ffce72",
                 font=("Microsoft YaHei UI", 13, "bold")).grid(row=0, column=0, sticky="w")
        self.clock = tk.Label(head, bg="#12283c", fg="#d3e5ef")
        self.clock.grid(row=1, column=0, sticky="w")
        head.columnconfigure(0, weight=1)
        self.timer = tk.Label(head, font=("Consolas", 28, "bold"), bg="#12283c", fg="white")
        self.timer.grid(row=0, column=2, rowspan=2)
        self.status = tk.StringVar(value="尚未启动")
        tk.Label(head, textvariable=self.status, fg="#86e3cf", bg="#12283c",
                 font=("Microsoft YaHei UI", 11, "bold")).grid(row=0, column=1, rowspan=2, padx=22)
        panes = tk.Frame(root, bg="#f1f4f8")
        panes.pack(fill="both",expand=True)
        left = tk.Frame(panes, bg="#f1f4f8")
        left.pack(side="left",fill="both",expand=True)
        box = tk.Frame(left, padx=22, pady=12, bg="white")
        box.pack(fill="x")
        def label(text, row, col):
            tk.Label(box, text=text, bg="white", fg="#486277").grid(row=row, column=col, sticky="w", pady=3)
        label("预约开始  ·  北京时间", 0, 0)
        label("参展日期", 0, 1)
        label("计划张数", 0, 2)
        self.date = ttk.Entry(box, textvariable=self.when, width=25)
        self.date.grid(row=1, column=0, sticky="w", padx=(0, 16))
        self.day = ttk.Combobox(box, values=DAYS, state="readonly", width=14)
        self.day.grid(row=1, column=1, padx=(0, 16), sticky="w")
        self.qty = ttk.Combobox(box, textvariable=self.count, values=("1","2","3","4"),
                                state="readonly", width=9)
        self.qty.grid(row=1, column=2, sticky="ew")
        label("票档", 2, 0)
        self.ticket = ttk.Combobox(box, values=TITLES, state="readonly")
        self.ticket.grid(row=3, column=0, columnspan=2, sticky="ew", padx=(0,16))
        self.price = tk.Label(box, bg="white", fg="#006757", font=("Microsoft YaHei UI", 12, "bold"))
        self.price.grid(row=3, column=2, sticky="w")
        self.ticket.bind("<<ComboboxSelected>>", self.total)
        self.qty.bind("<<ComboboxSelected>>", self.total)
        label("执行方式", 4, 0)
        self.method = ttk.Combobox(box, textvariable=self.mode, values=[VOICE,AUTO,REMIND], state="readonly", width=25)
        self.method.grid(row=5, column=0, sticky="w")
        self.method.bind("<<ComboboxSelected>>", self.change)
        self.address = ttk.Entry(box, textvariable=self.host, width=15)
        self.address.grid(row=5, column=1, sticky="w")
        self.check = ttk.Button(box, command=self.probe)
        self.check.grid(row=5, column=2, sticky="ew")
        self.note = tk.Label(box, bg="#edf6f6", fg="#175b56", padx=10, pady=7,
                             wraplength=450, justify="left", anchor="w", width=1)
        self.note.grid(row=6, column=0, columnspan=3, pady=(12,0), sticky="ew")
        self.note.bind("<Configure>", lambda event: self.note.configure(wraplength=max(100,event.width-26)))
        body = tk.Frame(left, padx=22, pady=12, bg="#f1f4f8")
        body.pack(fill="x")
        self.start = tk.Button(body, text="开始定时", fg="white", bg="#00695d",
                               relief="flat", padx=20, pady=6, command=lambda:self.launch("start"))
        self.start.pack(side="left")
        self.demo = ttk.Button(body, text="5 秒演练", command=lambda:self.launch("demo"))
        self.demo.pack(side="left", padx=10)
        ttk.Button(body,text="CPP 票务中心",command=self.open_center).pack(side="left")
        self.cancel = ttk.Button(body, text="停止  Esc", command=self.cancel_job, state="disabled")
        self.cancel.pack(side="right")
        side = tk.Frame(panes,bg="#e7edf3",padx=15,pady=12)
        side.pack(side="right",fill="both")
        tk.Label(side,text="已保存的方案",bg="#e7edf3",fg="#12283c",
                 font=("Microsoft YaHei UI",11,"bold")).pack(anchor="w")
        tk.Label(side,text="双击载入，手动开始定时",bg="#e7edf3",fg="#486277").pack(anchor="w",pady=(2,8))
        self.listbox = tk.Listbox(side, width=30,height=10,relief="flat",bd=0,
                                  selectbackground="#00695d",activestyle="none",exportselection=False)
        self.listbox.pack(fill="both",expand=True)
        self.listbox.bind("<Double-1>",self.restore)
        self.listbox.bind("<Return>",self.restore)
        tools = tk.Frame(side,bg="#e7edf3")
        tools.pack(fill="x",pady=(10,0))
        self.save = ttk.Button(tools,text="保存当前",width=9,command=self.persist)
        self.load = ttk.Button(tools,text="载入",width=6,command=self.restore)
        self.remove = ttk.Button(tools,text="删除",width=6,command=self.discard)
        for button in (self.save, self.load, self.remove):
            button.pack(side="left",expand=True,fill="x")
        tk.Label(side,text="每个日期和票档保留一个方案。\n同一时间只执行一个方案。",justify="left",
                 bg="#e7edf3",fg="#486277").pack(anchor="w",pady=(10,0))
        logbar = tk.Frame(root,bg="#f1f4f8",padx=22,pady=6)
        logbar.pack(fill="x")
        tk.Label(logbar,text="运行日志",bg="#f1f4f8",fg="#12283c",
                 font=("Microsoft YaHei UI",11,"bold")).pack(side="left")
        ttk.Button(logbar,text="导出日志",command=self.export).pack(side="right")
        self.history = tk.Text(root, bg="#f1f4f8", fg="#294258", borderwidth=0, height=6,
                               wrap="char", width=1, state="disabled")
        self.history.pack(fill="x", padx=22, pady=(0,12))
        self.controls = [self.date, self.day, self.qty, self.ticket, self.method, self.address,
                         self.check, self.start, self.demo,self.save,self.load,self.remove,self.listbox]
        self.change()
        try:
            self.plans = load_plans(plan_path)
            self.refresh()
        except (OSError,ValueError):
            self.write("未能读取本地方案，已保留原文件。仍可手动选择票档。")
        self.write("先选日期和票档。张数用于估算总价，实际数量须在 CPP 内设置。")
        root.bind("<Escape>", lambda _:self.cancel_job())
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.tick()

    def open_center(self):
        if self.center is None or not self.center.win.winfo_exists():
            self.center = Center(self)
        self.center.win.deiconify()
        self.center.win.lift()

    def current(self):
        ticket = list(TICKETS)[self.ticket.current()] if self.ticket.current() >= 0 else ""
        return Plan(self.when.get().strip(),self.day.get(),ticket,int(self.count.get()),
                    self.mode.get(),self.host.get().strip() if self.mode.get()==AUTO else "")

    def refresh(self):
        self.listbox.delete(0,"end")
        for p in self.plans:
            self.listbox.insert("end",f"{p.day}   ¥{TICKETS[p.ticket]} × {p.count}   {p.mode.split(' ')[0]}")

    def commit(self, updated):
        try:
            if load_plans(self.plan_path) != self.plans:
                raise ValueError("方案已在其他窗口更改，请重新打开助手。")
            store_plans(self.plan_path,updated)
        except (OSError,ValueError) as e:
            self.write(str(e) if isinstance(e, ValueError) else "保存失败，请检查本地目录权限。")
            return False
        self.plans = updated
        self.refresh()
        return True

    def persist(self):
        if self.busy:
            return
        try:
            plan = self.current()
        except (ValueError,Halt) as e:
            self.write(str(e))
            return
        rest = [p for p in self.plans if p.key != plan.key]
        if len(rest) != len(self.plans) and not messagebox.askyesno("更新方案","替换相同日期与票档的已保存方案？"):
            return
        if self.commit([plan]+rest):
            self.listbox.selection_set(0)
            self.write(f"已保存 {plan.day} · {plan.ticket} × {plan.count}，预计 ¥{plan.total}。")

    def restore(self,*_):
        if self.busy or not self.listbox.curselection():
            return
        p = self.plans[self.listbox.curselection()[0]]
        self.day.set(p.day)
        self.ticket.current(list(TICKETS).index(p.ticket))
        self.count.set(str(p.count))
        self.mode.set(p.mode)
        self.when.set(p.when)
        self.host.set(p.host or "127.0.0.1")
        self.change()
        self.total()
        self.status.set("尚未启动")
        self.write(f"已载入 {p.day} · {p.ticket}，请核对开售时间后开始定时。")

    def discard(self):
        if self.busy or not self.listbox.curselection():
            return
        p = self.plans[self.listbox.curselection()[0]]
        if messagebox.askyesno("删除方案", f"删除 {p.day} · {p.ticket} 的本地方案？"):
            if self.commit([q for q in self.plans if q!=p]):
                self.write("已删除所选方案，当前表单保持不变。")

    def export(self):
        name = filedialog.asksaveasfilename(defaultextension=".txt", initialfile="CP33-log.txt",
                                            filetypes=[("文本日志","*.txt")])
        if name:
            try:
                Path(name).write_text(self.history.get("1.0","end-1c"),encoding="utf-8-sig")
                self.write("已导出运行日志。")
            except OSError:
                self.write("无法写入该位置，请更换目录。")

    def total(self, *_):
        if self.ticket.current() < 0:
            return
        ticket = list(TICKETS)[self.ticket.current()]
        limit = 2 if "VIP" in ticket else 4
        self.qty.configure(values=[str(i) for i in range(1,limit+1)])
        if int(self.count.get()) > limit:
            self.count.set("1")
        self.price.configure(text=f"¥{TICKETS[ticket]*int(self.count.get())}")

    def change(self, *_):
        mode = self.mode.get()
        self.address.configure(state="normal" if mode == AUTO else "disabled")
        self.check.configure(text="检测页面" if mode == AUTO else "试听口令",
                             state="disabled" if mode == REMIND else "normal")
        self.note.configure(text={
            VOICE:"电脑到点播放一次「漫展入场」。先在 iPhone 语音控制中创建仅限 CPP 的同名手势。日期、票档和张数由你手选。",
            AUTO:"填入已运行 WDA 的 iPhone 局域网 IP 或本机转发地址，端口 8100。脚本依次尝试点击入口、日期和票档，张数与下单由你操作。",
            REMIND:"开售时电脑响铃并显示提醒。不会连接 iPhone 或播放语音口令。"
        }[mode])

    def probe(self):
        if self.mode.get() == AUTO:
            self.launch("check")
        elif messagebox.askokcancel("试听会触发语音控制", "请先退出 CPP 或关闭手机语音控制。确认播放一次「漫展入场」？"):
            self.launch("test")

    def write(self, text, beep=False):
        self.history.configure(state="normal")
        self.history.insert("end", datetime.now(BEIJING).strftime("%H:%M:%S  ")+text+"\n")
        self.history.see("end")
        self.history.configure(state="disabled")
        if beep:
            self.root.lift()
            self.root.bell()

    def toggle(self, busy):
        self.busy = busy
        for c in self.controls:
            c.configure(state="disabled" if busy else ("readonly" if isinstance(c,ttk.Combobox) else "normal"))
        self.cancel.configure(state="normal" if busy else "disabled")
        if not busy:
            self.target = None
            self.change()

    def launch(self, action):
        if self.busy:
            return
        mode = self.mode.get()
        ticket = list(TICKETS)[self.ticket.current()] if self.ticket.current() >= 0 else ""
        day = self.day.get()
        target = None
        if action == "start":
            if not day or not ticket:
                messagebox.showwarning("请选择", "请先选参展日期和票档。")
                return
            try:
                target = sale_timestamp(self.when.get())
                if target <= time.time():
                    raise ValueError("设定时间已过，请核对北京时间。")
            except ValueError as e:
                messagebox.showwarning("检查时间", str(e))
                return
            if mode != REMIND:
                confirm = ("将播放一次语音口令。请确保手势只点购票入口，开售前保持页面不动。"
                           if mode == VOICE else "将新建专用 WDA 会话，替换现有会话，并尝试点击入口、日期和票档。")
                if not messagebox.askokcancel("确认开始定时", f"{self.when.get()} 北京时间\n{day} · {ticket} · 计划 {self.count.get()} 张\n\n{confirm}\n张数、实名、提交和支付请手动完成。"):
                    return
            self.write(f"{day} · {ticket} × {self.count.get()} · {mode}")
        elif action == "demo":
            target = time.time()+5
        self.target = target
        self.stop.clear()
        self.toggle(True)
        self.status.set({"demo":"演练中","start":"准备中","test":"试听中","check":"检测中"}[action])
        args = (action, mode, target, day, ticket, self.host.get(), self.stop)
        def worker():
            result = {"demo":"演练完成","start":"请在手机上接手","test":"试听结束","check":"检测结束"}[action]
            try:
                run_job(*args, lambda msg, beep=False: self.mail.put((msg,beep)), self.mail.put)
            except Exception as e:
                result = "已停止 · 请检查日志"
                msg = str(e) if isinstance(e, (Halt,RuntimeError)) else "操作异常，请检查手机并手动接手。"
                self.mail.put((msg,True))
            finally:
                self.mail.put("已取消" if self.stop.is_set() else result)
                self.mail.put(None)
        Thread(target=worker, daemon=True).start()

    def cancel_job(self):
        if self.busy:
            self.stop.set()
            self.write("已请求停止，已发出的口令或点击无法撤回。")

    def close(self):
        self.stop.set()
        self.root.destroy()

    def tick(self):
        while not self.mail.empty():
            msg = self.mail.get()
            if msg is None:
                self.toggle(False)
            elif isinstance(msg,str):
                self.status.set(msg)
            else:
                self.write(*msg)
        self.clock.configure(text=datetime.now(BEIJING).strftime("北京时间   %m-%d   %H:%M:%S"))
        try:
            self.timer.configure(text=countdown((self.target or sale_timestamp(self.when.get())) - time.time()))
        except ValueError:
            self.timer.configure(text="--:--:--")
        self.root.after(90, self.tick)


if __name__ == "__main__":
    if getattr(sys, "frozen", False):
        # Tcl on Windows may not resolve abbreviated profile paths in TEMP.
        base = Path(sys._MEIPASS).resolve()
        os.environ["TCL_LIBRARY"] = (base / "_tcl_data").as_posix()
        os.environ["TK_LIBRARY"] = (base / "_tk_data").as_posix()
    window = tk.Tk()
    if "--self-test" in sys.argv:
        import tempfile
        window.withdraw()
        with tempfile.TemporaryDirectory() as tmp:
            app = App(window,Path(tmp)/"plans.json")
            app.center = Center(app)
            app.center.win.withdraw()
            app.center.example()
            rows = len(app.center.items)
            app.center.close()
            app.day.current(0)
            app.ticket.current(0)
            app.persist()
            app.ticket.current(1)
            app.restore()
            app.launch("demo")
            window.after(5800,window.quit)
            window.mainloop()
            ok = (rows==10 and WAV.is_file() and WAV.read_bytes()[:4]==b"RIFF" and not app.busy
                  and app.status.get()=="演练完成" and app.ticket.current()==0
                  and load_plans(app.plan_path)==[app.current()])
            window.destroy()
            sys.exit(0 if ok else 1)
    else:
        App(window)
        window.mainloop()
