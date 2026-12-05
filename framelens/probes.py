"""Phan tich du lieu tu thiet bi (khong phu thuoc GUI, de kiem thu)."""
from __future__ import annotations

import re
import statistics

INT64_MAX = 9223372036854775807


# ---------------------------------------------------------------- app & layer
def parse_top_package(text: str) -> str | None:
    """Tu `dumpsys activity activities` lay package cua activity dang o tien canh."""
    for key in ("topResumedActivity", "mResumedActivity", "ResumedActivity"):
        m = re.search(key + r"[=:][^\n]*?\su\d+\s+([\w.]+)/", text)
        if m:
            return m.group(1)
    return None


_BAD_LAYER = ("Background for", "Bounds for", "Splash Screen", "Starting ", "Letterbox", "Dim Layer",
              "ActivityRecordInputSink", "InputMethod")


def rank_layers(list_text: str, package: str) -> list[str]:
    """Chon cac layer cua app tu `dumpsys SurfaceFlinger --list`, uu tien SurfaceView (game) va BLAST."""
    scored = []
    for raw in list_text.splitlines():
        name = raw.strip()
        if not name or package not in name or any(b in name for b in _BAD_LAYER):
            continue
        score = 0
        if "SurfaceView" in name:
            score += 4
        if "(BLAST)" in name:
            score += 2
        if "/" in name:
            score += 1
        if name.startswith(package) or f" {package}/" in name:
            score += 1
        scored.append((score, name))
    scored.sort(key=lambda s: -s[0])
    seen, out = set(), []
    for _, n in scored:
        if n not in seen:
            seen.add(n)
            out.append(n)
    return out


# ---------------------------------------------------------------- --latency
def parse_latency(text: str) -> tuple[int | None, list[int]]:
    """`dumpsys SurfaceFlinger --latency <layer>`: dong 1 = chu ky vsync (ns), sau do moi dong 3 so
    (desired present, actual present, frame ready). Tra ve (refresh_ns, danh sach actual present hop le)."""
    lines = [l.split() for l in text.strip().splitlines() if l.strip()]
    if not lines or not lines[0] or not lines[0][0].isdigit():
        return None, []
    refresh = int(lines[0][0])
    presents = []
    for parts in lines[1:]:
        if len(parts) < 3 or not all(p.isdigit() for p in parts[:3]):
            continue
        actual = int(parts[1])
        if actual <= 0 or actual >= INT64_MAX:
            continue
        presents.append(actual)
    presents.sort()
    return refresh, presents


def split_multi_latency(text: str, marker: str = "@@@") -> dict[str, str]:
    """Tach ket qua cua nhieu lenh --latency noi tiep nhau, moi khoi bat dau bang dong '@@@<ten layer>'."""
    blocks, cur, buf = {}, None, []
    for line in text.splitlines():
        if line.startswith(marker):
            if cur is not None:
                blocks[cur] = "\n".join(buf)
            cur, buf = line[len(marker):].strip(), []
        else:
            buf.append(line)
    if cur is not None:
        blocks[cur] = "\n".join(buf)
    return blocks


class FrameTracker:
    """Gom cac moc 'actual present' moi qua nhieu lan doc (bo dem chi giu ~127 khung gan nhat)."""

    def __init__(self):
        self.last_present: int | None = None

    def reset(self):
        self.last_present = None

    def feed(self, presents: list[int]) -> list[int]:
        if self.last_present is None:
            new = []  # lan dau: chi lay moc cuoi lam diem goc
        else:
            new = [p for p in presents if p > self.last_present]
        if presents:
            self.last_present = max(self.last_present or 0, presents[-1])
        return new


def frame_stats(presents: list[int], prev_last: int | None, refresh_ns: int | None) -> dict:
    """Thong ke cho mot cua so: fps, thoi gian khung (ms), khung kho (stutter), giat lon (jank)."""
    seq = ([prev_last] if prev_last else []) + presents
    intervals = [(b - a) / 1e6 for a, b in zip(seq, seq[1:]) if b > a]
    res = {"frames": len(presents), "intervals": intervals, "fps": 0.0, "ft_avg": None, "ft_p95": None,
           "ft_max": None, "stutter": 0, "jank": 0,
           "vsync_ms": (refresh_ns / 1e6) if refresh_ns else None}
    if not intervals:
        return res
    span_s = (seq[-1] - seq[0]) / 1e9
    res["fps"] = len(intervals) / span_s if span_s > 0 else 0.0
    res["ft_avg"] = statistics.fmean(intervals)
    res["ft_p95"] = percentile(intervals, 95)
    res["ft_max"] = max(intervals)
    med = statistics.median(intervals)
    res["stutter"] = sum(1 for x in intervals if x > med * 1.5 + 1)
    res["jank"] = count_jank(intervals)
    return res


def count_jank(intervals: list[float]) -> int:
    """Giat lon kieu PerfDog: khung > 2 lan TB 3 khung truoc va > 83.33 ms."""
    n = 0
    for i, ft in enumerate(intervals):
        prev = intervals[max(0, i - 3):i]
        if prev and ft > 2 * statistics.fmean(prev) and ft > 83.33:
            n += 1
    return n


def percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    k = (len(s) - 1) * p / 100
    f = int(k)
    c = min(f + 1, len(s) - 1)
    return s[f] + (s[c] - s[f]) * (k - f)


def one_percent_low(intervals: list[float]) -> float | None:
    """FPS 1% low = 1000 / phan vi 99 cua thoi gian khung."""
    p99 = percentile(intervals, 99)
    return 1000.0 / p99 if p99 else None


# ---------------------------------------------------------------- timestats (du phong)
def parse_timestats_layers(text: str) -> dict[str, int]:
    """`dumpsys SurfaceFlinger --timestats -dump`: {layerName: totalFrames}."""
    out, cur = {}, None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("layerName = "):
            cur = line[len("layerName = "):]
        elif cur and line.startswith("totalFrames = "):
            try:
                out[cur] = int(line.split("=")[1])
            except ValueError:
                pass
            cur = None
    return out


# ---------------------------------------------------------------- trang thai thiet bi
def parse_device_stats(text: str) -> dict:
    res = {"battery": None, "temp_c": None, "cpu_max_mhz": None, "cpu_freqs": {}, "refresh_hz": None}
    m = re.search(r"^\s*level:\s*(\d+)", text, re.M)
    if m:
        res["battery"] = int(m.group(1))
    m = re.search(r"^\s*temperature:\s*(\d+)", text, re.M)
    if m:
        res["temp_c"] = int(m.group(1)) / 10
    for cpu, f in re.findall(r"cpu(\d+)/cpufreq/scaling_cur_freq (\d+)", text):
        res["cpu_freqs"][int(cpu)] = int(f) // 1000
    if res["cpu_freqs"]:
        res["cpu_max_mhz"] = max(res["cpu_freqs"].values())
    m = (re.search(r"vsyncRate=([\d.]+)", text) or re.search(r"refresh-rate\s*:\s*([\d.]+)", text)
         or re.search(r"\bfps=([\d.]+)", text))
    if m:
        res["refresh_hz"] = round(float(m.group(1)))
    return res


STATS_SCRIPT = (
    "dumpsys battery | grep -m2 -E 'level|temperature'; "
    "for f in /sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq; do echo \"$f $(cat $f 2>/dev/null)\"; done; "
    "dumpsys SurfaceFlinger | grep -m1 -E 'activeMode=|refresh-rate'"
)


# ---------------------------------------------------------------- cam ung
def find_touch_device(getevent_pl: str) -> tuple[str | None, str | None]:
    """Tu `getevent -pl` tim thiet bi co ABS_MT_POSITION_X (man hinh cam ung)."""
    dev = name = None
    for block in re.split(r"(?=^add device )", getevent_pl, flags=re.M):
        m = re.match(r"add device \d+: (\S+)", block)
        if m and "ABS_MT_POSITION_X" in block:
            dev = m.group(1)
            n = re.search(r'name:\s*"([^"]*)"', block)
            name = n.group(1) if n else None
            break
    return dev, name


def touch_report_stats(getevent_lt: str) -> dict:
    """Tu `getevent -lt <dev>`: tan so bao cam ung dua tren khoang cach giua cac SYN_REPORT khi dang cham."""
    ts = [float(m.group(1)) for m in re.finditer(r"\[\s*([\d.]+)\]\s+EV_SYN\s+SYN_REPORT", getevent_lt)]
    iv = [(b - a) * 1000 for a, b in zip(ts, ts[1:])]
    active = [x for x in iv if 0 < x < 50]  # bo khoang nghi khi nhac tay
    res = {"reports": len(ts), "samples": len(active), "rate_hz": None, "avg_ms": None, "p95_ms": None,
           "hist": {}}
    if active:
        avg = statistics.fmean(active)
        res.update(rate_hz=1000 / avg, avg_ms=avg, p95_ms=percentile(active, 95))
        for x in active:
            b = int(round(x))
            res["hist"][b] = res["hist"].get(b, 0) + 1
    return res
