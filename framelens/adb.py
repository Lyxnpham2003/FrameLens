"""Lop bao quanh adb.exe: tim adb, liet ke thiet bi, chay lenh shell."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


class AdbError(RuntimeError):
    pass


def find_adb(preferred: str | None = None) -> str | None:
    """Tim adb theo thu tu: duong dan nguoi dung chon, bien moi truong, PATH, cac thu muc thuong gap."""
    candidates = []
    if preferred:
        candidates.append(preferred)
    if os.environ.get("FRAMELENS_ADB"):
        candidates.append(os.environ["FRAMELENS_ADB"])
    which = shutil.which("adb")
    if which:
        candidates.append(which)
    home = Path.home()
    local = Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local"))
    candidates += [
        str(local / "Android" / "Sdk" / "platform-tools" / "adb.exe"),
        str(home / "Desktop" / "platform-tools" / "adb.exe"),
        str(home / "platform-tools" / "adb.exe"),
        "C:/platform-tools/adb.exe",
    ]
    for c in candidates:
        if c and Path(c).is_file():
            return str(Path(c))
    return None


class Adb:
    def __init__(self, path: str):
        self.path = path

    def run(self, *args: str, serial: str | None = None, timeout: float = 20, check: bool = True) -> str:
        cmd = [self.path]
        if serial:
            cmd += ["-s", serial]
        cmd += list(args)
        try:
            p = subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=CREATE_NO_WINDOW)
        except FileNotFoundError as e:
            raise AdbError(f"Không tìm thấy adb: {self.path}") from e
        except subprocess.TimeoutExpired as e:
            raise AdbError(f"adb quá thời gian chờ ({timeout}s): {' '.join(args)[:80]}") from e
        out = p.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n")
        err = p.stderr.decode("utf-8", errors="replace").strip()
        if check and p.returncode != 0:
            raise AdbError(err or out.strip() or f"adb lỗi (mã {p.returncode})")
        return out

    def shell(self, serial: str, script: str, timeout: float = 20) -> str:
        return self.run("shell", script, serial=serial, timeout=timeout)

    def devices(self) -> list[dict]:
        out = self.run("devices", "-l", timeout=10)
        devs = []
        for line in out.splitlines()[1:]:
            line = line.strip()
            if not line or line.startswith("*"):
                continue
            parts = line.split()
            serial, state = parts[0], parts[1] if len(parts) > 1 else "?"
            info = dict(p.split(":", 1) for p in parts[2:] if ":" in p)
            devs.append({"serial": serial, "state": state, "model": info.get("model", "").replace("_", " "),
                         "device": info.get("device", "")})
        return devs

    def connect(self, hostport: str) -> str:
        return self.run("connect", hostport, timeout=15, check=False).strip()

    def enable_wifi(self, serial: str, port: int = 5555) -> str:
        """Bat ADB qua Wi-Fi cho thiet bi dang cam cap, tra ve ip:port da ket noi."""
        ipout = self.shell(serial, "ip -f inet addr show wlan0")
        m = re.search(r"inet (\d+\.\d+\.\d+\.\d+)", ipout)
        if not m:
            raise AdbError("Điện thoại chưa kết nối Wi‑Fi (không có IP wlan0)")
        ip = m.group(1)
        self.run("tcpip", str(port), serial=serial, timeout=15, check=False)
        import time
        time.sleep(2.5)
        res = self.connect(f"{ip}:{port}")
        if "connected" not in res:
            raise AdbError(res or "Kết nối Wi‑Fi thất bại")
        return f"{ip}:{port}"
