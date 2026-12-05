"""Luong nen do FPS: doc --latency cua layer app moi ~0.35s, gom thanh mau moi 1 giay."""
from __future__ import annotations

import queue
import threading
import time

from . import probes
from .adb import Adb, AdbError


def _q(s: str) -> str:
    """Bao chuoi bang nhay don cho shell tren dien thoai."""
    return "'" + s.replace("'", "'\\''") + "'"


class FpsMonitor(threading.Thread):
    POLL_S = 0.35
    SAMPLE_S = 1.0
    STATS_S = 3.0
    RELAYER_S = 4.0

    def __init__(self, adb: Adb, serial: str, out: queue.Queue, package: str | None = None):
        super().__init__(daemon=True)
        self.adb, self.serial, self.out = adb, serial, out
        self.fixed_package = package          # None = tu nhan app dang mo
        self.stop_evt = threading.Event()
        self.package = None
        self.layer = None
        self.tracker = probes.FrameTracker()
        self.mode = "latency"                 # hoac "timestats" (du phong)
        self.ts_prev: dict[str, int] = {}

    # ------------------------------------------------------------ tien ich
    def emit(self, kind: str, **data):
        data["t"] = time.time()
        self.out.put((kind, data))

    def sh(self, script: str, timeout: float = 15) -> str:
        return self.adb.shell(self.serial, script, timeout=timeout)

    def stop(self):
        self.stop_evt.set()

    # ------------------------------------------------------------ chon app / layer
    def current_package(self) -> str | None:
        if self.fixed_package:
            return self.fixed_package
        txt = self.sh("dumpsys activity activities | grep -m3 -E 'topResumedActivity|mResumedActivity'")
        return probes.parse_top_package(txt)

    def pick_layer(self, package: str) -> str | None:
        cands = probes.rank_layers(self.sh("dumpsys SurfaceFlinger --list"), package)[:5]
        if not cands:
            return None
        script = "; ".join(f"echo {_q('@@@' + c)}; dumpsys SurfaceFlinger --latency {_q(c)}" for c in cands)
        blocks = probes.split_multi_latency(self.sh(script))
        best, best_n = None, -1
        for c in cands:
            _, pres = probes.parse_latency(blocks.get(c, ""))
            recent = [p for p in pres if pres and p > pres[-1] - 1_000_000_000]
            if len(recent) > best_n:
                best, best_n = c, len(recent)
        return best if best_n > 0 else cands[0]

    # ------------------------------------------------------------ vong lap chinh
    def run(self):
        try:
            self.loop()
        except AdbError as e:
            self.emit("error", msg=str(e))
        except Exception as e:  # khong de luong chet im lang
            self.emit("error", msg=f"{type(e).__name__}: {e}")
        finally:
            if self.mode == "timestats":
                try:
                    self.sh("dumpsys SurfaceFlinger --timestats -disable")
                except AdbError:
                    pass
            self.emit("stopped")

    def loop(self):
        last_sample = last_stats = last_relayer = 0.0
        window: list[int] = []
        window_prev_last: int | None = None
        refresh_ns = None
        empty_polls = 0
        while not self.stop_evt.is_set():
            now = time.time()
            if now - last_relayer > self.RELAYER_S or self.layer is None:
                last_relayer = now
                pkg = self.current_package()
                if pkg and (pkg != self.package or self.layer is None):
                    self.package = pkg
                    self.layer = self.pick_layer(pkg)
                    self.tracker.reset()
                    window, window_prev_last = [], None
                    self.emit("target", package=pkg, layer=self.layer)
            if now - last_stats > self.STATS_S:
                last_stats = now
                self.emit("stats", **probes.parse_device_stats(self.sh(probes.STATS_SCRIPT)))

            if self.mode == "latency" and self.layer:
                refresh_ns, pres = probes.parse_latency(
                    self.sh(f"dumpsys SurfaceFlinger --latency {_q(self.layer)}"))
                empty_polls = 0 if pres else empty_polls + 1
                if empty_polls > 25:  # ~9s khong doc duoc gi -> chuyen sang timestats
                    self.mode = "timestats"
                    self.sh("dumpsys SurfaceFlinger --timestats -enable -clear")
                    self.emit("info", msg="--latency không có dữ liệu, chuyển sang chế độ timestats (chỉ đo FPS)")
                if window_prev_last is None and self.tracker.last_present is not None:
                    window_prev_last = self.tracker.last_present
                window += self.tracker.feed(pres)
                if window_prev_last is None:
                    window_prev_last = self.tracker.last_present

            if now - last_sample >= self.SAMPLE_S:
                last_sample = now
                if self.mode == "latency":
                    st = probes.frame_stats(window, window_prev_last, refresh_ns)
                    if window:
                        window_prev_last = window[-1]
                    window = []
                    self.emit("sample", **st)
                else:
                    self.timestats_sample()
            self.stop_evt.wait(self.POLL_S)

    def timestats_sample(self):
        cur = probes.parse_timestats_layers(self.sh("dumpsys SurfaceFlinger --timestats -dump"))
        mine = {k: v for k, v in cur.items() if self.package and self.package in k}
        fps = 0.0
        if self.ts_prev:
            deltas = [v - self.ts_prev.get(k, v) for k, v in mine.items()]
            fps = float(max(deltas)) if deltas else 0.0
        self.ts_prev = mine
        self.emit("sample", frames=int(fps), intervals=[], fps=fps / self.SAMPLE_S, ft_avg=None, ft_p95=None,
                  ft_max=None, stutter=0, jank=0, vsync_ms=None)


class TouchTest(threading.Thread):
    """Ghi su kien cam ung trong N giay va tinh tan so bao."""

    def __init__(self, adb: Adb, serial: str, seconds: int, out: queue.Queue):
        super().__init__(daemon=True)
        self.adb, self.serial, self.seconds, self.out = adb, serial, seconds, out

    def run(self):
        try:
            dev, name = probes.find_touch_device(self.adb.shell(self.serial, "getevent -pl 2>/dev/null"))
            if not dev:
                raise AdbError("Không tìm thấy màn hình cảm ứng (getevent)")
            self.out.put(("touch_started", {"dev": dev, "name": name, "seconds": self.seconds}))
            raw = self.adb.shell(self.serial, f"timeout {self.seconds} getevent -lt {dev}", timeout=self.seconds + 15)
            res = probes.touch_report_stats(raw)
            res.update(dev=dev, name=name)
            self.out.put(("touch_result", res))
        except AdbError as e:
            self.out.put(("touch_error", {"msg": str(e)}))
