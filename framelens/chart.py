"""Bieu do duong / cot don gian ve bang tk.Canvas (khong can matplotlib)."""
from __future__ import annotations

import tkinter as tk


class LineChart(tk.Canvas):
    def __init__(self, master, title: str, unit: str, color: str, theme: dict, y_min: float = 0,
                 y_floor_max: float = 10, refs: list[tuple[float, str]] | None = None, window: int = 120, **kw):
        super().__init__(master, bg=theme["panel"], highlightthickness=0, **kw)
        self.title, self.unit, self.color, self.th = title, unit, color, theme
        self.y_min, self.y_floor_max = y_min, y_floor_max
        self.refs = refs or []
        self.window = window
        self.data: list[float | None] = []
        self.bind("<Configure>", lambda e: self.redraw())

    def set_refs(self, refs):
        self.refs = refs
        self.redraw()

    def push(self, v: float | None):
        self.data.append(v)
        if len(self.data) > self.window:
            self.data = self.data[-self.window:]
        self.redraw()

    def clear(self):
        self.data = []
        self.redraw()

    def redraw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 50 or h < 50:
            return
        th = self.th
        L, R, T, B = 46, 12, 30, 22
        vals = [v for v in self.data if v is not None]
        top = max([self.y_floor_max] + vals + [r[0] for r in self.refs]) * 1.12
        top = max(top, self.y_min + 1)
        self.create_text(L, 14, anchor="w", text=self.title, fill=th["text"], font=("Segoe UI Semibold", 10))
        if vals:
            self.create_text(w - R, 14, anchor="e", text=f"{vals[-1]:.1f} {self.unit}", fill=self.color,
                             font=("Segoe UI Semibold", 10))

        def y_of(v):
            return T + (h - T - B) * (1 - (v - self.y_min) / (top - self.y_min))

        # luoi
        steps = 4
        for i in range(steps + 1):
            v = self.y_min + (top - self.y_min) * i / steps
            y = y_of(v)
            self.create_line(L, y, w - R, y, fill=th["grid"])
            self.create_text(L - 6, y, anchor="e", text=f"{v:.0f}", fill=th["muted"], font=("Segoe UI", 8))
        # duong tham chieu
        for rv, label in self.refs:
            y = y_of(rv)
            self.create_line(L, y, w - R, y, fill=th["ref"], dash=(4, 3))
            self.create_text(w - R - 2, y - 7, anchor="e", text=label, fill=th["ref"], font=("Segoe UI", 8))
        # du lieu
        n = self.window
        dx = (w - L - R) / max(n - 1, 1)
        x0 = w - R - (len(self.data) - 1) * dx
        pts = []
        for i, v in enumerate(self.data):
            if v is None:
                if len(pts) >= 4:
                    self.create_line(*pts, fill=self.color, width=2, smooth=False)
                pts = []
                continue
            pts += [x0 + i * dx, y_of(v)]
        if len(pts) >= 4:
            self.create_line(*pts, fill=self.color, width=2)
        elif len(pts) == 2:
            self.create_oval(pts[0] - 2, pts[1] - 2, pts[0] + 2, pts[1] + 2, fill=self.color, outline="")
        self.create_text(L, h - 8, anchor="w", text=f"{n} giây gần nhất", fill=th["muted"], font=("Segoe UI", 8))


class BarChart(tk.Canvas):
    """Bieu do cot cho phan bo (vd: khoang cach bao cam ung theo ms)."""

    def __init__(self, master, title: str, color: str, theme: dict, **kw):
        super().__init__(master, bg=theme["panel"], highlightthickness=0, **kw)
        self.title, self.color, self.th = title, color, theme
        self.hist: dict[int, int] = {}
        self.bind("<Configure>", lambda e: self.redraw())

    def set(self, hist: dict[int, int]):
        self.hist = dict(hist)
        self.redraw()

    def redraw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 50 or h < 50:
            return
        th = self.th
        L, R, T, B = 40, 12, 30, 26
        self.create_text(L, 14, anchor="w", text=self.title, fill=th["text"], font=("Segoe UI Semibold", 10))
        if not self.hist:
            self.create_text(w / 2, h / 2, text="Chưa có dữ liệu", fill=th["muted"], font=("Segoe UI", 10))
            return
        keys = list(range(min(self.hist), min(max(self.hist), min(self.hist) + 40) + 1))
        top = max(self.hist.values())
        bw = (w - L - R) / len(keys)
        for i, k in enumerate(keys):
            c = self.hist.get(k, 0)
            x = L + i * bw
            y = T + (h - T - B) * (1 - c / top)
            if c:
                self.create_rectangle(x + 1, y, x + bw - 1, h - B, fill=self.color, outline="")
            if len(keys) <= 20 or i % 2 == 0:
                self.create_text(x + bw / 2, h - B + 10, text=str(k), fill=th["muted"], font=("Segoe UI", 8))
        self.create_text(w - R, h - 6, anchor="e", text="ms", fill=th["muted"], font=("Segoe UI", 8))
