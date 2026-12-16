"""Run complete scripts against a fake two-core MacBook and switched AC supply."""
import os
import re
import subprocess as sp
import tempfile
import unittest
from pathlib import Path

base = Path(__file__).resolve().parents[1]
policy = "/usr/local/sbin/mbp-power"
toggle = "/usr/local/sbin/mbp15-power-mode"
panel = "/home/tester/.local/bin/mbp15-profiles-list"
mode = "/etc/mbp-power.mode"
run = "/run/mbp15-power-mode"
adp = "/sys/class/power_supply/ADP1/online"
cpu = "/sys/devices/system/cpu"
gpu = "/sys/class/drm/card2"
base_pkg = "/sys/class/powercap/intel-rapl:0/constraint_"
pl1 = base_pkg+"0_power_limit_uw"
pl2 = base_pkg+"1_power_limit_uw"
nt = cpu+"/intel_pstate/no_turbo"
wb = "/proc/sys/vm/dirty_writeback_centisecs"


class TestFiles(unittest.TestCase):
    def f(self, name, data=None):
        f = self.root / name.lstrip("/")
        if data is not None:
            f.parent.mkdir(exist_ok=True, parents=True)
            f.write_text(str(data) + "\n")
        return f

    def value(self, name):
        return self.f(name).read_text().strip()

    def install(self, script):
        raw = (base / ("bin" if script == panel else "system/sbin") / Path(script).name).read_text()
        # No fixture arguments are present in the root-owned programs.
        raw = re.sub(r"(?<!\w)/(sys|proc|run|etc|usr/local)/", lambda m: str(self.root) + m[0], raw)
        raw = raw.replace("PATH=/usr/bin", f"PATH={self.root}/bin:/usr/bin")
        raw = raw.replace("(( EUID == 0 ))", "true")
        self.assertNotRegex(raw, r"(?<![a-zA-Z0-9_])/(sys/class|proc/sys|run/mbp|etc/mbp|usr/local)/")
        self.f(script, raw).chmod(0o755)

    def cmd(self, script, *args, expect=0):
        res = sp.run([self.f(script), *args], cwd=self.root, capture_output=True, text=True, timeout=5,
                     env={"PATH": "/usr/bin", "LC_ALL": "C"})
        self.assertEqual(res.returncode, expect, res.stdout + res.stderr)
        return res.stdout.rstrip()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.f("/sys/class/dmi/id/product_name", "MacBookPro11,5")
        self.f("run").mkdir()


class Power(TestFiles):
    def setUp(self):
        super().setUp()
        for name in (policy, toggle, panel):
            self.install(name)
        for n, v in {mode: "performance", adp: 1, pl1: 25000000, pl2: 30000000,
                     base_pkg+"0_name": "long_term", base_pkg+"1_name": "short_term",
                     base_pkg+"0_time_window_us": 7995392,
                     nt: 0, wb: 1500, gpu+"/device/vendor": "0x8086", gpu+"/device/device": "0x0d26",
                     gpu+"/gt_RP0_freq_mhz": 1300, gpu+"/gt_max_freq_mhz": 1300,
                     gpu+"/gt_boost_freq_mhz": 1300, "/sys/class/drm/card0/device/vendor": "0x1002",
                     "/sys/class/drm/card0/gt_RP0_freq_mhz": 1200,
                     "/sys/class/drm/card0/gt_max_freq_mhz": 333}.items():
            self.f(n, v)
        for i in (0,1):
            for k, v in {"scaling_driver":"intel_cpufreq", "scaling_governor":"performance",
                         "scaling_available_governors":"performance powersave schedutil",
                         "scaling_max_freq":1600000, "cpuinfo_max_freq":4000000}.items():
                self.f(f"{cpu}/cpu{i}/cpufreq/{k}", v)
            self.f(f"{cpu}/cpu{i}/power/energy_perf_bias", 0)

    def assertProfile(self, name, actual, a, b, g, t, epb):
        self.assertEqual(self.value(mode), name)
        self.assertEqual(self.value(run), actual)
        self.assertEqual((int(self.value(pl1)), int(self.value(pl2))), (a*1000000, b*1000000))
        self.assertEqual(self.value(wb), str(t))
        self.assertEqual(self.value(nt), "0")
        self.assertEqual(self.value(gpu+"/gt_boost_freq_mhz"), str(g))
        self.assertEqual(self.value(gpu+"/gt_max_freq_mhz"), str(g))
        self.assertEqual(self.value("/sys/class/drm/card0/gt_max_freq_mhz"), "333")
        for i in (0,1):
            self.assertEqual(self.value(f"{cpu}/cpu{i}/cpufreq/scaling_governor"), "schedutil")
            self.assertEqual(self.value(f"{cpu}/cpu{i}/power/energy_perf_bias"), str(epb))
        self.assertEqual(self.cmd(toggle, "status"), actual)
        selected = [line for line in self.cmd(panel).splitlines() if line.endswith("\t1")]
        self.assertEqual(selected, [("power-saver" if name=="saver" else name) + "\t1"])

    def test_auto_ac_battery_ac(self):
        self.cmd(policy,"auto")
        self.assertProfile("auto","balanced",20,25,1300,2000,6)
        self.f(adp,0)
        self.cmd(policy)
        self.assertProfile("auto","power-saver",15,25,1000,3000,15)
        self.f(adp,1)
        self.cmd(policy)
        self.assertProfile("auto","balanced",20,25,1300,2000,6)

    def test_full_cycle(self):
        for expect in ("power-saver","balanced","performance"):
            self.assertEqual(self.cmd(toggle, "toggle"),expect)
        self.assertProfile("performance","performance",25,30,1300,1500,0)
        self.assertEqual(self.cmd(toggle,"auto"),"balanced")

    def test_pinned_off_ac(self):
        self.f(adp,0)
        self.cmd(policy)
        self.assertProfile("performance","performance",25,30,1300,1500,0)
        self.cmd(toggle,"set","bal")
        self.assertProfile("balanced","balanced",20,25,1300,2000,6)

    def test_no_ac_info(self):
        self.f(adp).unlink()
        self.cmd(policy,"auto")
        self.assertProfile("auto","power-saver",15,25,1000,3000,15)

    def test_plan_and_status_do_not_write(self):
        before={p:p.stat().st_mtime_ns for p in self.root.rglob("*")}
        self.assertIn("mode=auto effective=balanced", self.cmd(policy,"--plan","auto"))
        self.assertIn("effective=performance",self.cmd(policy,"status"))
        self.cmd(panel)
        self.assertEqual(before,{p:p.stat().st_mtime_ns for p in self.root.rglob("*")})

    def test_limits_all_paths(self):
        for ac in (0,1):
            self.f(adp,ac)
            for name in ("balanced","auto","performance","saver"):
                self.cmd(policy,name)
                self.assertLessEqual(int(self.value(pl1)),25000000)
                self.assertLessEqual(int(self.value(pl2)),30000000)

    def test_idempotent(self):
        self.cmd(policy,"auto")
        before={p:p.stat().st_mtime_ns for p in self.root.rglob("*") if p.is_file() and p.suffix!=".lock"}
        self.cmd(policy,"auto")
        self.assertEqual(before,{p:p.stat().st_mtime_ns for p in before})

    def test_wrong_driver(self):
        self.f(cpu+"/cpu0/cpufreq/scaling_driver","intel_pstate")
        self.cmd(policy,"auto",expect=1)
        self.assertEqual(self.value(mode),"performance")
        self.assertEqual(self.value(pl1),"25000000")

    def test_unknown_setting(self):
        self.cmd(policy,"boost",expect=2)
        self.assertEqual(self.value(mode),"performance")
        self.f(mode,"overclock")
        self.cmd(policy,expect=1)
        self.assertEqual(self.value(pl1),"25000000")

    def test_wrong_rapl(self):
        self.f(base_pkg+"1_name","other")
        self.cmd(policy,"saver",expect=1)
        self.assertEqual(self.value(mode),"performance")

    def test_no_intel(self):
        self.f(gpu+"/device/vendor","0x1002")
        self.cmd(policy,"auto",expect=1)
        self.assertEqual(self.value(mode),"performance")

    def test_no_governor(self):
        self.f(cpu+"/cpu1/cpufreq/scaling_available_governors","powersave")
        self.cmd(policy,"auto",expect=1)
        self.assertEqual(self.value(pl1),"25000000")

    def test_wrong_model(self):
        self.f("/sys/class/dmi/id/product_name","MacBookAir5,1")
        self.cmd(policy,"saver",expect=1)
        self.assertEqual(self.value(pl1),"25000000")


class Bluetooth(TestFiles):
    helper="/usr/local/sbin/mbp15-bt-recover"
    port="/sys/bus/usb/devices/1-0:1.0/usb1-port8/disable"

    def setUp(self):
        super().setUp()
        self.install(self.helper)
        self.f("/sys/bus/usb/devices/1-8/idVendor","05ac")
        self.f("/sys/bus/usb/devices/1-8/idProduct","8290")
        self.f(self.port,0)
        self.f("events","")
        self.mock("systemctl","exit 0")
        self.mock("sleep",'echo "$1" >> events')
        self.mock("bluetoothctl",'echo Controller ok')
        script=self.f(self.helper)
        script.write_text(script.read_text().replace("SECONDS + 8", "SECONDS + 0"))

    def mock(self, name, code):
        self.f("bin/"+name, "#!/usr/bin/bash\n"+code).chmod(0o755)

    def test_present(self):
        before=self.f(self.port).stat().st_mtime_ns
        self.cmd(self.helper)
        self.assertFalse(self.value("events"))
        self.assertEqual(self.f(self.port).stat().st_mtime_ns,before)

    def test_recovered(self):
        self.mock("bluetoothctl","if grep -q 3 events; then echo Controller ok; fi")
        self.assertIn("recovered",self.cmd(self.helper))
        self.assertEqual(self.value("events"),"3")
        self.assertEqual(self.value(self.port),"0")

    def test_disabled_service(self):
        self.mock("bluetoothctl","exit 1")
        self.mock("systemctl","exit 3")
        self.cmd(self.helper,expect=1)
        self.assertFalse(self.value("events"))

    def test_wrong_device(self):
        self.f("/sys/bus/usb/devices/1-8/idProduct","0001")
        self.mock("bluetoothctl","exit 1")
        self.cmd(self.helper,expect=1)
        self.assertFalse(self.value("events"))

    def test_unrecovered(self):
        self.mock("bluetoothctl","exit 1")
        self.cmd(self.helper,expect=1)
        self.assertEqual(self.value("events"),"3")
        self.assertEqual(self.value(self.port),"0")

    def test_failure_reenables_port(self):
        self.mock("bluetoothctl","exit 1")
        self.mock("sleep","exit 1")
        self.cmd(self.helper,expect=1)
        self.assertEqual(self.value(self.port),"0")


if __name__ == "__main__":
    unittest.main()
