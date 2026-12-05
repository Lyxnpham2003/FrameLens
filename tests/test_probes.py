import unittest

from framelens import probes

LIST = """com.android.systemui.ImageWallpaper#71
Background for 9ea854d SurfaceView[com.garena.game.kgvn/com.garena.game.kgtw.SGameRealActivity](BLAST)#31235
9ea854d SurfaceView[com.garena.game.kgvn/com.garena.game.kgtw.SGameRealActivity](BLAST)#31234
com.garena.game.kgvn/com.garena.game.kgtw.SGameRealActivity#31220
Splash Screen com.garena.game.kgvn#31100
StatusBar#121
"""


def latency_text(period_ns, presents, pending=1):
    lines = [str(period_ns)]
    for p in presents:
        lines.append(f"{p - 5_000_000}\t{p}\t{p - 2_000_000}")
    for _ in range(pending):
        lines.append(f"0\t{probes.INT64_MAX}\t0")
    return "\n".join(lines) + "\n"


class TestProbes(unittest.TestCase):
    def test_top_package(self):
        txt = "  topResumedActivity=ActivityRecord{80425047 u0 com.garena.game.kgvn/com.garena.game.kgtw.SGameRealActivity t269}"
        self.assertEqual(probes.parse_top_package(txt), "com.garena.game.kgvn")
        self.assertIsNone(probes.parse_top_package("nothing here"))

    def test_rank_layers_prefers_surfaceview(self):
        r = probes.rank_layers(LIST, "com.garena.game.kgvn")
        self.assertTrue(r[0].startswith("9ea854d SurfaceView["))
        self.assertFalse(any(n.startswith(("Background for", "Splash Screen")) for n in r))

    def test_parse_latency_skips_pending(self):
        base = 1_000_000_000_000
        pres = [base + i * 16_666_667 for i in range(10)]
        refresh, got = probes.parse_latency(latency_text(16_666_667, pres))
        self.assertEqual(refresh, 16_666_667)
        self.assertEqual(got, pres)
        self.assertEqual(probes.parse_latency(""), (None, []))

    def test_split_multi(self):
        txt = "@@@layer A\n16666667\n1 2 3\n@@@layer B\n8333333\n"
        b = probes.split_multi_latency(txt)
        self.assertEqual(set(b), {"layer A", "layer B"})
        self.assertTrue(b["layer B"].startswith("8333333"))

    def test_tracker_and_stats_60fps_with_hitch(self):
        base = 5_000_000_000_000
        step = 16_666_667
        pres = [base + i * step for i in range(60)]
        pres[30:] = [p + step for p in pres[30:]]  # 1 khung bi tre 1 vsync -> khoang 33ms
        tr = probes.FrameTracker()
        self.assertEqual(tr.feed(pres[:20]), [])          # lan dau chi lay moc
        prev = tr.last_present
        new = tr.feed(pres)                                # doc lai ca bo dem -> chi lay khung moi
        self.assertEqual(new, pres[20:])
        st = probes.frame_stats(new, prev, step)
        self.assertEqual(st["frames"], 40)
        self.assertAlmostEqual(st["fps"], 40 / ((pres[-1] - prev) / 1e9), places=3)
        self.assertEqual(st["stutter"], 1)
        self.assertAlmostEqual(st["ft_max"], 33.33, places=1)
        self.assertEqual(st["jank"], 0)                    # 33ms chua phai "giat lon"

    def test_big_jank(self):
        iv = [16.7] * 10 + [120.0] + [16.7] * 5
        self.assertEqual(probes.count_jank(iv), 1)

    def test_one_percent_low(self):
        iv = [16.67] * 99 + [50.0]
        self.assertGreater(probes.one_percent_low(iv), 20)
        self.assertLess(probes.one_percent_low(iv), 60)

    def test_device_stats(self):
        txt = ("  level: 81\n  temperature: 370\n"
               "/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq 500000\n"
               "/sys/devices/system/cpu/cpu7/cpufreq/scaling_cur_freq 2200000\n"
               "    activeMode={id=2, hwcId=2, resolution=1080x2392, vsyncRate=60.00 Hz, dpi=387.43x387.43}\n")
        d = probes.parse_device_stats(txt)
        self.assertEqual((d["battery"], d["temp_c"], d["cpu_max_mhz"], d["refresh_hz"]), (81, 37.0, 2200, 60))

    def test_timestats_layers(self):
        txt = "layerName = A#1\npackageName = \ntotalFrames = 5410\nlayerName = StatusBar#121\ntotalFrames = 1\n"
        self.assertEqual(probes.parse_timestats_layers(txt), {"A#1": 5410, "StatusBar#121": 1})

    def test_touch(self):
        pl = ('add device 1: /dev/input/event4\n  name:     "uinput-xiaomi"\n'
              'add device 3: /dev/input/event2\n  name:     "focaltech_ts"\n  events:\n'
              '    ABS (0003): ABS_MT_POSITION_X     : value 0, min 0, max 17280\n')
        self.assertEqual(probes.find_touch_device(pl), ("/dev/input/event2", "focaltech_ts"))
        lt = "".join(f"[ {121720.0 + i * 0.0045:.6f}] EV_SYN       SYN_REPORT           00000000\n" for i in range(200))
        r = probes.touch_report_stats(lt)
        self.assertAlmostEqual(r["rate_hz"], 222.2, delta=1)
        self.assertEqual(r["samples"], 199)


if __name__ == "__main__":
    unittest.main()
