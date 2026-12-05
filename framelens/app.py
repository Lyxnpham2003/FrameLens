"""Giao dien FrameLens (Tkinter)."""
from __future__ import annotations

import csv
import json
import os
import queue
import statistics
import threading
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import __version__, probes
from .adb import Adb, AdbError, find_adb
from .chart import BarChart, LineChart
from .monitor import FpsMonitor, TouchTest

THEME = {
    "bg": "#131418", "panel": "#1c1d23", "panel2": "#24252c", "text": "#ececf0", "muted": "#8b8c96",
    "grid": "#2a2b33", "ref": "#5b5d6a", "accent": "#c8ff00", "accent2": "#22d1dc", "warn": "#ffb020",
    "bad": "#ff5470",
}
CONFIG_PATH = Path(os.environ.get("APPDATA", Path.home())) / "FrameLens" / "config.json"


def load_config() -> dict:
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_config(cfg: dict):
    try:
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


class Tile(tk.Frame):
    """O so lieu: nhan nho + gia tri lon."""

    def __init__(self, master, label: str, big: bool = False):
        super().__init__(master, bg=THEME["panel2"], padx=12, pady=5)
        tk.Label(self, text=label, bg=THEME["panel2"], fg=THEME["muted"], font=("Segoe UI", 9)).pack(anchor="w")
        self.var = tk.StringVar(value="—")
        self.lbl = tk.Label(self, textvariable=self.var, bg=THEME["panel2"], fg=THEME["text"],
                            font=("Segoe UI Semibold", 26 if big else 14))
        self.lbl.pack(anchor="w")

    def set(self, text: str, color: str | None = None):
        self.var.set(text)
        self.lbl.configure(fg=color or THEME["text"])


class FrameLensApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"FrameLens {__version__} — đo FPS Android qua ADB")
        self.geometry("1180x760")
        self.minsize(980, 640)
        self.configure(bg=THEME["bg"])
        self.cfg = load_config()
        self.q: queue.Queue = queue.Queue()
        self.adb: Adb | None = None
        self.monitor: FpsMonitor | None = None
        self.session: list[dict] = []
        self.all_intervals: list[float] = []
        self.target = {"package": None, "layer": None}
        self.last_stats: dict = {}
        self._style()
        self._build()
        self.init_adb(self.cfg.get("adb_path"))
        self._pump_id = self.after(100, self.pump)
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    # ------------------------------------------------------------ giao dien
    def _style(self):
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure(".", background=THEME["bg"], foreground=THEME["text"], fieldbackground=THEME["panel2"],
                    bordercolor=THEME["grid"], lightcolor=THEME["panel2"], darkcolor=THEME["panel2"],
                    font=("Segoe UI", 10))
        s.configure("TNotebook", background=THEME["bg"], borderwidth=0)
        s.configure("TNotebook.Tab", background=THEME["panel"], foreground=THEME["muted"], padding=(16, 6))
        s.map("TNotebook.Tab", background=[("selected", THEME["panel2"])], foreground=[("selected", THEME["accent"])])
        s.configure("TButton", background=THEME["panel2"], foreground=THEME["text"], padding=(10, 5), borderwidth=0)
        s.map("TButton", background=[("active", "#30313a"), ("disabled", THEME["panel"])],
              foreground=[("disabled", THEME["muted"])])
        s.configure("Accent.TButton", background=THEME["accent"], foreground="#111")
        s.map("Accent.TButton", background=[("active", "#b6e800"), ("disabled", THEME["panel"])])
        s.configure("Stop.TButton", background=THEME["bad"], foreground="#111")
        s.map("Stop.TButton", background=[("active", "#ff3a5c"), ("disabled", THEME["panel"])])
        s.configure("TCombobox", arrowcolor=THEME["text"], background=THEME["panel2"], foreground=THEME["text"])
        s.map("TCombobox", fieldbackground=[("readonly", THEME["panel2"]), ("disabled", THEME["panel"])],
              foreground=[("readonly", THEME["text"]), ("disabled", THEME["muted"])],
              selectbackground=[("readonly", THEME["panel2"])], selectforeground=[("readonly", THEME["accent"])])
        s.configure("TEntry", insertcolor=THEME["text"])
        s.configure("TRadiobutton", background=THEME["panel"], foreground=THEME["text"])
        s.map("TRadiobutton", background=[("active", THEME["panel"])])
        s.configure("TSpinbox", arrowcolor=THEME["text"])
        self.option_add("*TCombobox*Listbox.background", THEME["panel2"])
        self.option_add("*TCombobox*Listbox.foreground", THEME["text"])

    def _build(self):
        # --- thanh tren
        top = tk.Frame(self, bg=THEME["bg"], padx=16, pady=10)
        top.pack(fill="x")
        tk.Label(top, text="FRAMELENS", bg=THEME["bg"], fg=THEME["accent"],
                 font=("Segoe UI Black", 18, "italic")).pack(side="left")
        tk.Label(top, text="  đo FPS & độ mượt Android qua ADB", bg=THEME["bg"], fg=THEME["muted"],
                 font=("Segoe UI", 10)).pack(side="left", pady=(6, 0))

        bar = tk.Frame(self, bg=THEME["panel"], padx=12, pady=8)
        bar.pack(fill="x", padx=16)
        tk.Label(bar, text="Thiết bị", bg=THEME["panel"], fg=THEME["muted"]).pack(side="left")
        self.dev_var = tk.StringVar()
        self.dev_combo = ttk.Combobox(bar, textvariable=self.dev_var, state="readonly", width=46)
        self.dev_combo.pack(side="left", padx=8)
        ttk.Button(bar, text="⟳ Làm mới", command=self.refresh_devices).pack(side="left")
        ttk.Button(bar, text="Bật ADB Wi‑Fi cho máy này", command=self.enable_wifi).pack(side="right")
        ttk.Button(bar, text="Kết nối", command=self.connect_wifi).pack(side="right", padx=(6, 12))
        self.wifi_var = tk.StringVar(value=self.cfg.get("last_wifi", ""))
        ttk.Entry(bar, textvariable=self.wifi_var, width=20).pack(side="right")
        tk.Label(bar, text="ADB Wi‑Fi (ip:port)", bg=THEME["panel"], fg=THEME["muted"]).pack(side="right", padx=6)

        self.status = tk.StringVar(value="Sẵn sàng")
        tk.Label(self, textvariable=self.status, bg=THEME["panel"], fg=THEME["muted"], anchor="w",
                 padx=12, pady=4).pack(fill="x", side="bottom")

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=16, pady=10)
        self.tab_fps = tk.Frame(nb, bg=THEME["bg"])
        self.tab_touch = tk.Frame(nb, bg=THEME["bg"])
        self.tab_set = tk.Frame(nb, bg=THEME["bg"])
        nb.add(self.tab_fps, text="Đo FPS")
        nb.add(self.tab_touch, text="Cảm ứng")
        nb.add(self.tab_set, text="Cài đặt")
        self._build_fps()
        self._build_touch()
        self._build_settings()


    def _build_fps(self):
        left = tk.Frame(self.tab_fps, bg=THEME["panel"], padx=14, pady=12, width=330)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        tk.Label(left, text="App cần đo", bg=THEME["panel"], fg=THEME["muted"]).pack(anchor="w")
        self.auto_var = tk.BooleanVar(value=True)
        ttk.Radiobutton(left, text="Tự nhận app đang mở", variable=self.auto_var, value=True,
                        command=self._toggle_pkg).pack(anchor="w", pady=(4, 0))
        ttk.Radiobutton(left, text="Chọn package cố định:", variable=self.auto_var, value=False,
                        command=self._toggle_pkg).pack(anchor="w")
        self.pkg_var = tk.StringVar(value=self.cfg.get("last_package", ""))
        self.pkg_entry = ttk.Combobox(left, textvariable=self.pkg_var, width=36)
        self.pkg_entry.pack(anchor="w", pady=4, fill="x")
        ttk.Button(left, text="Lấy danh sách app", command=self.load_packages).pack(anchor="w")
        self._toggle_pkg()

        self.target_var = tk.StringVar(value="Đang đo: —")
        tk.Label(left, textvariable=self.target_var, bg=THEME["panel"], fg=THEME["accent2"], justify="left",
                 wraplength=300, font=("Segoe UI", 9)).pack(anchor="w", pady=(10, 6))

        btns = tk.Frame(left, bg=THEME["panel"])
        btns.pack(fill="x", pady=4)
        self.btn_start = ttk.Button(btns, text="▶  Bắt đầu đo", style="Accent.TButton", command=self.start)
        self.btn_start.pack(side="left", fill="x", expand=True)
        self.btn_stop = ttk.Button(btns, text="■  Dừng", style="Stop.TButton", command=self.stop, state="disabled")
        self.btn_stop.pack(side="left", fill="x", expand=True, padx=(6, 0))
        self.btn_export = ttk.Button(left, text="💾  Xuất kết quả (CSV)", command=self.export, state="disabled")
        self.btn_export.pack(fill="x", pady=(6, 0))

        tiles = tk.Frame(left, bg=THEME["panel"])
        tiles.pack(fill="both", expand=True, pady=(12, 0))
        tiles.columnconfigure((0, 1), weight=1, uniform="t")
        self.t_fps = Tile(tiles, "FPS hiện tại", big=True)
        self.t_fps.grid(row=0, column=0, columnspan=2, sticky="nsew", pady=3)
        spec = [("t_avg", "FPS trung bình"), ("t_low", "1% Low"), ("t_ft", "Frame time TB / P95"),
                ("t_stut", "Khựng nhẹ"), ("t_jank", "Giật lớn")]
        for i, (attr, label) in enumerate(spec):
            t = Tile(tiles, label)
            t.grid(row=1 + i // 2, column=i % 2, sticky="nsew", padx=(0, 3) if i % 2 == 0 else (3, 0), pady=3)
            setattr(self, attr, t)

        right = tk.Frame(self.tab_fps, bg=THEME["bg"])
        right.pack(side="left", fill="both", expand=True, padx=(10, 0))
        strip = tk.Frame(right, bg=THEME["bg"])
        strip.pack(fill="x", pady=(0, 10))
        for i, (attr, label) in enumerate([("t_hz", "Màn hình"), ("t_cpu", "CPU max"), ("t_temp", "Pin / nhiệt")]):
            t = Tile(strip, label)
            t.pack(side="left", fill="x", expand=True, padx=(0 if i == 0 else 6, 0))
            setattr(self, attr, t)
        self.ch_fps = LineChart(right, "FPS", "fps", THEME["accent"], THEME, y_floor_max=60)
        self.ch_fps.pack(fill="both", expand=True)
        self.ch_ft = LineChart(right, "Frame time lớn nhất mỗi giây", "ms", THEME["accent2"], THEME,
                               y_floor_max=40, refs=[(16.7, "16.7 ms (60)"), (33.3, "33.3 ms (30)")])
        self.ch_ft.pack(fill="both", expand=True, pady=(10, 0))

    def _build_touch(self):
        f = tk.Frame(self.tab_touch, bg=THEME["panel"], padx=16, pady=14)
        f.pack(fill="x")
        tk.Label(f, text="Đo tần số báo cảm ứng: bấm Bắt đầu rồi đặt ngón tay lên màn hình và vẽ vòng tròn "
                         "liên tục (không nhấc tay) cho tới khi hết giờ.", bg=THEME["panel"], fg=THEME["text"],
                 wraplength=900, justify="left").pack(anchor="w")
        row = tk.Frame(f, bg=THEME["panel"])
        row.pack(anchor="w", pady=10)
        tk.Label(row, text="Thời gian (giây)", bg=THEME["panel"], fg=THEME["muted"]).pack(side="left")
        self.touch_secs = tk.IntVar(value=10)
        ttk.Spinbox(row, from_=5, to=60, textvariable=self.touch_secs, width=5).pack(side="left", padx=8)
        self.btn_touch = ttk.Button(row, text="▶  Bắt đầu đo cảm ứng", style="Accent.TButton", command=self.touch_start)
        self.btn_touch.pack(side="left", padx=8)
        self.touch_info = tk.StringVar(value="")
        tk.Label(f, textvariable=self.touch_info, bg=THEME["panel"], fg=THEME["accent2"]).pack(anchor="w")

        tiles = tk.Frame(self.tab_touch, bg=THEME["bg"])
        tiles.pack(fill="x", pady=10)
        self.tt_rate = Tile(tiles, "Tần số báo cảm ứng", big=True)
        self.tt_avg = Tile(tiles, "Khoảng cách TB / P95")
        self.tt_n = Tile(tiles, "Số điểm chạm ghi được")
        for i, t in enumerate((self.tt_rate, self.tt_avg, self.tt_n)):
            t.pack(side="left", fill="both", expand=True, padx=(0 if i == 0 else 6, 0))
        self.ch_touch = BarChart(self.tab_touch, "Phân bố khoảng cách giữa các lần báo cảm ứng", THEME["accent"], THEME)
        self.ch_touch.pack(fill="both", expand=True)

    def _build_settings(self):
        f = tk.Frame(self.tab_set, bg=THEME["panel"], padx=16, pady=14)
        f.pack(fill="x")
        tk.Label(f, text="Đường dẫn adb.exe", bg=THEME["panel"], fg=THEME["muted"]).grid(row=0, column=0, sticky="w")
        self.adb_var = tk.StringVar()
        ttk.Entry(f, textvariable=self.adb_var, width=80).grid(row=1, column=0, sticky="we", pady=4)
        ttk.Button(f, text="Chọn…", command=self.browse_adb).grid(row=1, column=1, padx=6)
        ttk.Button(f, text="Tự tìm", command=lambda: self.init_adb(None)).grid(row=1, column=2)
        ttk.Button(f, text="Áp dụng", style="Accent.TButton",
                   command=lambda: self.init_adb(self.adb_var.get())).grid(row=1, column=3, padx=6)
        f.columnconfigure(0, weight=1)
        info = (
            "Cách đo:\n"
            "• FPS và frame time lấy từ `dumpsys SurfaceFlinger --latency <layer>`: thời điểm từng khung hình "
            "thật sự lên màn hình. Không cần root, không cài gì lên điện thoại.\n"
            "• Khựng nhẹ: khung lâu hơn 1,5 lần trung vị trong giây đó. Giật lớn: khung > 2 lần TB 3 khung trước "
            "và > 83 ms (cách tính kiểu PerfDog).\n"
            "• 1% Low = 1000 / phân vị 99 của frame time cả phiên.\n"
            "• Nếu máy không cho đọc --latency, app tự chuyển sang timestats (chỉ có FPS).\n"
            "• Đo qua ADB Wi‑Fi để rút cáp khi chơi: sạc khi chơi làm máy nóng và sai kết quả.\n\n"
            f"Cấu hình lưu tại: {CONFIG_PATH}"
        )
        tk.Label(self.tab_set, text=info, bg=THEME["bg"], fg=THEME["muted"], justify="left", wraplength=1000,
                 padx=16, pady=14).pack(anchor="w")

    def _toggle_pkg(self):
        self.pkg_entry.configure(state="disabled" if self.auto_var.get() else "normal")

    # ------------------------------------------------------------ ADB & thiet bi
    def init_adb(self, path):
        found = find_adb(path or None)
        if not found:
            self.adb = None
            self.adb_var.set(path or "")
            self.set_status("Không tìm thấy adb.exe — vào tab Cài đặt để chọn đường dẫn", bad=True)
            return
        self.adb = Adb(found)
        self.adb_var.set(found)
        self.cfg["adb_path"] = found
        save_config(self.cfg)
        self.refresh_devices()

    def browse_adb(self):
        p = filedialog.askopenfilename(title="Chọn adb.exe", filetypes=[("adb", "adb.exe"), ("Tất cả", "*.*")])
        if p:
            self.init_adb(p)

    def background(self, fn, done=None, err_prefix="Lỗi"):
        def work():
            try:
                res = fn()
                if done:
                    self.q.put(("call", {"fn": done, "arg": res}))
            except AdbError as e:
                self.q.put(("status", {"msg": f"{err_prefix}: {e}", "bad": True}))
        threading.Thread(target=work, daemon=True).start()

    def refresh_devices(self):
        if not self.adb:
            return
        self.set_status("Đang tìm thiết bị…")
        self.background(self.adb.devices, self._devices_loaded, "Không liệt kê được thiết bị")

    def _devices_loaded(self, devs):
        self.devices = devs
        labels = [f"{d['model'] or d['device'] or '?'}  ·  {d['serial']}  ·  {d['state']}" for d in devs]
        self.dev_combo["values"] = labels
        last = self.cfg.get("last_serial")
        idx = next((i for i, d in enumerate(devs) if d["serial"] == last and d["state"] == "device"), None)
        if idx is None:
            idx = next((i for i, d in enumerate(devs) if d["state"] == "device"), 0 if devs else None)
        if idx is not None:
            self.dev_combo.current(idx)
        bad = [d for d in devs if d["state"] == "unauthorized"]
        if not devs:
            self.set_status("Chưa có thiết bị. Cắm cáp và bật Gỡ lỗi USB, rồi bấm Làm mới.", bad=True)
        elif bad:
            self.set_status("Có máy báo 'unauthorized': bấm Cho phép gỡ lỗi USB trên điện thoại rồi Làm mới.", bad=True)
        else:
            self.set_status(f"Tìm thấy {len(devs)} thiết bị")

    def serial(self) -> str | None:
        i = self.dev_combo.current()
        if i is None or i < 0 or i >= len(getattr(self, "devices", [])):
            return None
        d = self.devices[i]
        if d["state"] != "device":
            messagebox.showwarning("FrameLens", f"Thiết bị đang ở trạng thái '{d['state']}'.")
            return None
        return d["serial"]

    def connect_wifi(self):
        hp = self.wifi_var.get().strip()
        if not hp or not self.adb:
            return
        if ":" not in hp:
            hp += ":5555"
        self.cfg["last_wifi"] = hp
        save_config(self.cfg)
        self.set_status(f"Đang kết nối {hp}…")
        self.background(lambda: self.adb.connect(hp), lambda r: (self.set_status(r), self.refresh_devices()))

    def enable_wifi(self):
        s = self.serial()
        if not s or not self.adb:
            return
        self.set_status("Đang bật ADB qua Wi‑Fi…")

        def done(hp):
            self.wifi_var.set(hp)
            self.cfg["last_wifi"] = hp
            self.cfg["last_serial"] = hp
            save_config(self.cfg)
            self.set_status(f"Đã kết nối qua Wi‑Fi: {hp}. Có thể rút cáp.")
            self.refresh_devices()
        self.background(lambda: self.adb.enable_wifi(s), done, "Không bật được ADB Wi‑Fi")

    def load_packages(self):
        s = self.serial()
        if not s:
            return
        self.background(lambda: self.adb.shell(s, "pm list packages -3"),
                        lambda out: self.pkg_entry.configure(values=sorted(
                            l.split(":", 1)[1].strip() for l in out.splitlines() if l.startswith("package:"))))

    # ------------------------------------------------------------ do FPS
    def start(self):
        s = self.serial()
        if not s or not self.adb:
            return
        pkg = None if self.auto_var.get() else (self.pkg_var.get().strip() or None)
        self.cfg.update(last_serial=s, last_package=self.pkg_var.get().strip())
        save_config(self.cfg)
        self.session, self.all_intervals = [], []
        self.ch_fps.clear()
        self.ch_ft.clear()
        for t in (self.t_fps, self.t_avg, self.t_low, self.t_ft, self.t_stut, self.t_jank):
            t.set("—")
        self.monitor = FpsMonitor(self.adb, s, self.q, pkg)
        self.monitor.start()
        self.btn_start.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        self.btn_export.configure(state="disabled")
        self.set_status("Đang đo… mở game/app trên điện thoại")

    def stop(self):
        if self.monitor:
            self.monitor.stop()
        self.btn_stop.configure(state="disabled")

    def on_sample(self, d):
        sample = {"time": datetime.fromtimestamp(d["t"]).strftime("%H:%M:%S"), "package": self.target["package"],
                  "fps": round(d["fps"], 2), "frames": d["frames"],
                  "ft_avg_ms": round(d["ft_avg"], 2) if d["ft_avg"] else "",
                  "ft_p95_ms": round(d["ft_p95"], 2) if d["ft_p95"] else "",
                  "ft_max_ms": round(d["ft_max"], 2) if d["ft_max"] else "",
                  "stutter": d["stutter"], "jank": d["jank"],
                  "refresh_hz": self.last_stats.get("refresh_hz") or "", "cpu_max_mhz": self.last_stats.get("cpu_max_mhz") or "",
                  "battery_temp_c": self.last_stats.get("temp_c") or "", "battery_pct": self.last_stats.get("battery") or ""}
        self.session.append(sample)
        self.all_intervals += d["intervals"]
        fps = d["fps"]
        hz = self.last_stats.get("refresh_hz")
        color = THEME["accent"] if fps >= 55 or (hz and fps >= hz * 0.9) else (THEME["warn"] if fps >= 30 else THEME["bad"])
        self.t_fps.set(f"{fps:.0f}", color if fps > 0 else THEME["muted"])
        played = [x["fps"] for x in self.session if x["fps"] > 0]
        if played:
            self.t_avg.set(f"{statistics.fmean(played):.1f}")
        low = probes.one_percent_low(self.all_intervals)
        if low:
            self.t_low.set(f"{low:.1f}")
        if self.all_intervals:
            self.t_ft.set(f"{statistics.fmean(self.all_intervals):.1f} / {probes.percentile(self.all_intervals, 95):.1f} ms")
        stut = sum(x["stutter"] for x in self.session)
        jank = sum(x["jank"] for x in self.session)
        self.t_stut.set(str(stut), THEME["warn"] if stut else None)
        self.t_jank.set(str(jank), THEME["bad"] if jank else None)
        self.ch_fps.push(fps)
        self.ch_ft.push(d["ft_max"])
        self.btn_export.configure(state="normal")

    def on_stats(self, d):
        self.last_stats = d
        hz = d.get("refresh_hz")
        self.t_hz.set(f"{hz} Hz" if hz else "—")
        if hz:
            self.ch_fps.set_refs([(hz, f"{hz} Hz màn hình")])
        self.t_cpu.set(f"{d['cpu_max_mhz']} MHz" if d.get("cpu_max_mhz") else "—")
        parts = []
        if d.get("battery") is not None:
            parts.append(f"{d['battery']}%")
        if d.get("temp_c") is not None:
            parts.append(f"{d['temp_c']:.1f}°C")
        self.t_temp.set(" / ".join(parts) or "—", THEME["bad"] if (d.get("temp_c") or 0) >= 42 else None)

    def export(self):
        if not self.session:
            return
        pkg = (self.target.get("package") or "app").replace(".", "_")
        default = f"framelens_{pkg}_{datetime.now():%Y%m%d_%H%M%S}.csv"
        path = filedialog.asksaveasfilename(defaultextension=".csv", initialfile=default,
                                            filetypes=[("CSV", "*.csv")])
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(self.session[0].keys()))
            w.writeheader()
            w.writerows(self.session)
        played = [x["fps"] for x in self.session if x["fps"] > 0]
        summary = {
            "package": self.target.get("package"), "layer": self.target.get("layer"),
            "seconds": len(self.session), "fps_avg": round(statistics.fmean(played), 2) if played else None,
            "fps_1pct_low": round(probes.one_percent_low(self.all_intervals) or 0, 2),
            "frametime_avg_ms": round(statistics.fmean(self.all_intervals), 2) if self.all_intervals else None,
            "frametime_p95_ms": round(probes.percentile(self.all_intervals, 95) or 0, 2),
            "stutter_total": sum(x["stutter"] for x in self.session),
            "jank_total": sum(x["jank"] for x in self.session),
        }
        Path(path).with_suffix(".summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False),
                                                         encoding="utf-8")
        self.set_status(f"Đã lưu {path} (+ file .summary.json)")

    # ------------------------------------------------------------ cam ung
    def touch_start(self):
        s = self.serial()
        if not s or not self.adb:
            return
        self.btn_touch.configure(state="disabled")
        self.touch_info.set("Đang chuẩn bị…")
        TouchTest(self.adb, s, int(self.touch_secs.get()), self.q).start()

    def _touch_countdown(self, left):
        if left <= 0 or str(self.btn_touch["state"]) != "disabled":
            return
        self.touch_info.set(f"✋ Vẽ vòng tròn liên tục trên màn hình… còn {left} giây")
        self.after(1000, self._touch_countdown, left - 1)

    # ------------------------------------------------------------ hang doi su kien
    def pump(self):
        try:
            while True:
                kind, d = self.q.get_nowait()
                if kind == "sample":
                    self.on_sample(d)
                elif kind == "stats":
                    self.on_stats(d)
                elif kind == "target":
                    self.target = {"package": d["package"], "layer": d["layer"]}
                    layer = d["layer"] or "(chưa thấy layer — app có đang hiển thị không?)"
                    self.target_var.set(f"Đang đo: {d['package']}\nLayer: {layer}")
                elif kind in ("info", "status"):
                    self.set_status(d["msg"], bad=d.get("bad", False))
                elif kind == "error":
                    self.set_status(f"Lỗi khi đo: {d['msg']}", bad=True)
                elif kind == "stopped":
                    self.btn_start.configure(state="normal")
                    self.btn_stop.configure(state="disabled")
                    self.monitor = None
                    if self.session:
                        self.set_status(f"Đã dừng — {len(self.session)} giây dữ liệu. Bấm Xuất kết quả để lưu.")
                elif kind == "call":
                    d["fn"](d["arg"])
                elif kind == "touch_started":
                    self._touch_countdown(d["seconds"])
                elif kind == "touch_result":
                    self.btn_touch.configure(state="normal")
                    self.touch_info.set(f"Xong — thiết bị cảm ứng: {d.get('name') or d.get('dev')}")
                    if d["rate_hz"]:
                        self.tt_rate.set(f"{d['rate_hz']:.0f} Hz", THEME["accent"])
                        self.tt_avg.set(f"{d['avg_ms']:.2f} / {d['p95_ms']:.2f} ms")
                    else:
                        self.tt_rate.set("—")
                        self.touch_info.set("Không ghi được điểm chạm nào — bạn đã chạm màn hình chưa?")
                    self.tt_n.set(str(d["samples"]))
                    self.ch_touch.set(d["hist"])
                elif kind == "touch_error":
                    self.btn_touch.configure(state="normal")
                    self.touch_info.set(f"Lỗi: {d['msg']}")
        except queue.Empty:
            pass
        self._pump_id = self.after(100, self.pump)

    def set_status(self, msg: str, bad: bool = False):
        self.status.set(("⚠ " if bad else "") + msg)

    def on_close(self):
        try:
            self.after_cancel(self._pump_id)
        except (ValueError, tk.TclError):
            pass
        if self.monitor:
            self.monitor.stop()
            self.monitor.join(timeout=3)
        self.destroy()


def main():
    try:  # chu net tren man hinh DPI cao
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    FrameLensApp().mainloop()
