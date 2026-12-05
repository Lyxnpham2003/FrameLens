# FrameLens

App desktop (Windows) có giao diện để **đo FPS, frame time, độ khựng và tần số cảm ứng** của điện thoại Android qua ADB — cắm cáp hoặc qua Wi‑Fi. Không cần root, không cài gì lên điện thoại.

## Tính năng

- **Đo FPS thời gian thực** cho app/game đang mở (tự nhận) hoặc một package cố định.
  - Dữ liệu lấy từ `dumpsys SurfaceFlinger --latency <layer>`: thời điểm từng khung hình thật sự lên màn hình.
  - FPS hiện tại, FPS trung bình, **1% Low**, frame time trung bình / P95.
  - **Khựng nhẹ**: khung lâu hơn 1,5 lần trung vị trong giây đó.
  - **Giật lớn**: khung > 2 lần trung bình 3 khung trước **và** > 83 ms (cách tính kiểu PerfDog).
  - Biểu đồ FPS và frame time lớn nhất mỗi giây (120 giây gần nhất), có vạch tần số màn hình.
  - Kèm **Hz màn hình đang chạy, xung CPU cao nhất, % pin và nhiệt độ pin**.
  - Tự chuyển sang `--timestats` (chỉ FPS) nếu máy không cho đọc `--latency`.
  - **Xuất CSV** từng giây + file `.summary.json` tổng kết.
- **Đo tần số báo cảm ứng**: vẽ vòng tròn trên màn hình vài giây, app tính Hz và vẽ phân bố khoảng cách.
- **ADB qua Wi‑Fi** bằng một nút: bật `adb tcpip` cho máy đang cắm cáp rồi tự kết nối, để rút cáp khi chơi game.

## Yêu cầu

- Windows, **Python 3.10+** (có sẵn Tkinter). Không cần thư viện ngoài.
- `adb.exe` (Android platform-tools). App tự tìm trong PATH, `%LOCALAPPDATA%\Android\Sdk\platform-tools`, `Desktop\platform-tools`… hoặc chọn trong tab **Cài đặt**.
- Điện thoại bật **Gỡ lỗi USB** và đã bấm **Cho phép** máy tính này.

## Chạy

```bat
run_framelens.bat
```

hoặc

```bat
py -m framelens
```

## Cách dùng nhanh

1. Cắm điện thoại → **⟳ Làm mới** → chọn thiết bị.
2. (Khuyên dùng) bấm **Bật ADB Wi‑Fi cho máy này** rồi rút cáp — sạc khi chơi làm máy nóng và sai kết quả.
3. Mở game trên điện thoại → **▶ Bắt đầu đo** → chơi → **■ Dừng** → **💾 Xuất kết quả**.

## Kiểm thử

```bat
py -m unittest discover -s tests -t .
```

## Cấu trúc

```
framelens/
  adb.py      tìm adb, liệt kê thiết bị, chạy lệnh, bật ADB Wi‑Fi
  probes.py   phân tích dữ liệu (--latency, timestats, pin/CPU/Hz, getevent) — không phụ thuộc GUI
  monitor.py  luồng nền đo FPS và đo cảm ứng
  chart.py    biểu đồ vẽ bằng tk.Canvas
  app.py      giao diện Tkinter
tests/        kiểm thử phần phân tích dữ liệu
```

## Ghi chú độ chính xác

- FPS tính theo thời điểm hiển thị thật trên thiết bị (đơn vị ns), không phụ thuộc độ trễ của ADB. Bộ đệm `--latency` chỉ giữ ~127 khung gần nhất nên app đọc ~3 lần/giây; vẫn đủ cho màn tới ~300 Hz.
- Hz màn hình, CPU, pin đọc 3 giây một lần, nên có thể trễ vài giây so với thực tế.
- Nhiệt độ là **nhiệt pin** (từ `dumpsys battery`), không phải nhiệt CPU.
