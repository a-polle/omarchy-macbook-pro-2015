"""Exercise the installed script against files and disposable device state."""
import re
import pathlib
import subprocess
import tempfile
import unittest

base = pathlib.Path(__file__).resolve().parents[1]
src = (base / "system/sbin/macbook-select-gpu.sh").read_text()
intel = "0000:00:02.0"
amd = "0000:01:00.0"
first = "[drm] Initialized i915 1.6.0 for " + intel + " on minor 1"
second = "[drm] Initialized radeon 2.51.0 for " + amd + " on minor 0"
on = "0:IGD:+:Pwr:" + intel + "\n1:DIS: :Pwr:" + amd + "\n2:DIS-Audio: :DynOff:0000:01:00.1\n"
off = on.replace("DIS: :Pwr", "DIS: :Off")


class Graphics(unittest.TestCase):
    def f(self, path, value=None):
        f = self.root / path.lstrip("/")
        f.parent.mkdir(parents=True, exist_ok=True)
        if value is not None:
            f.write_text(value)
        return f

    def command(self, command, code):
        self.f("bin/" + command, "#!/usr/bin/bash\n" + code + "\n").chmod(0o755)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = pathlib.Path(temp.name)
        self.f("proc/cmdline", "quiet mem_sleep_default=deep\n")
        self.f("sys/class/dmi/id/product_name", "MacBookPro11,5\n")
        self.f("proc/sys/kernel/tainted", "12288\n")
        for name, driver, vendor, chip, n in (
            (intel, "i915", "0x8086", "0x0d26", "1"),
            (amd, "radeon", "0x1002", "0x6821", "0"),
        ):
            pci = f"sys/bus/pci/devices/{name}"
            drv = self.f(f"sys/bus/pci/drivers/{driver}")
            drv.mkdir()
            self.f(f"{pci}/driver").symlink_to(drv)
            self.f(f"{pci}/vendor", vendor)
            self.f(f"{pci}/device", chip)
            self.f(f"{pci}/boot_vga", n)
            self.f(f"sys/module/{driver}/initstate", "live")
            card = self.f("dev/dri/card" + n, "")
            self.f(f"dev/dri/by-path/pci-{name}-card").symlink_to(card)
            self.f(f"sys/class/drm/card{n}/device").symlink_to(self.root / pci)
        self.f("sys/class/drm/card1-eDP-1/status", "connected")
        self.f("sys/class/drm/card0-eDP-2/status", "disconnected")
        self.f("sys/class/drm/card0-DP-3/status", "disconnected")
        self.f("sys/class/drm/card0-DP-4/status", "disconnected")
        self.f("sys/class/drm/card0-HDMI-A-3/status", "disconnected")
        for output in (self.root/'sys/class/drm').glob('card?-*/status'):
            (output.parent/'enabled').write_text('enabled' if output.read_text()=='connected' else 'disabled')
        self.cmdline = self.f("args", "")
        self.events = self.f("events", "")
        self.f("dmesg", first + "\n" + second + "\n")
        self.switch = self.f("sys/kernel/debug/vgaswitcheroo/switch", on)
        self.f("off", off)
        self.command("dmesg", "cat dmesg")
        self.command("udevadm", 'echo "$*" >> args\nexit 0')
        self.command("systemctl", 'echo inactive')
        self.command("sleep", 'if [[ $1 == 0.1 ]];then echo tick >> events;else echo settle >> samples;fi')
        # Absolute paths in the production file are never overridable at runtime.
        mock = src.replace("PATH=/usr/bin", f"PATH={self.root}/bin:/usr/bin")
        mock = re.sub(r"(?<!\w)/(sys|proc|dev)/", lambda m: str(self.root) + m[0], mock)
        mock = mock.replace("-c $target", "-f $target")
        mock = mock.replace('while IFS= read -r line; do', 'echo read >> events\n  while IFS= read -r line; do')
        mock = mock.replace("printf '%s' OFF > \"$switch\"", 'echo OFF >> events; bash request')
        mock = mock.replace("deadline=$((SECONDS + 5))", "deadline=$((SECONDS + 1))")
        mock = mock.replace("(( SECONDS < deadline ))", '(( $(wc -l < events) < 6 ))')
        self.assertNotIn('> "$switch"', mock)
        self.assertIn('echo OFF >> events', mock)
        self.f('request', 'cp off sys/kernel/debug/vgaswitcheroo/switch\n')
        self.script = self.f("script", mock)

    def invoke(self, expect=0, action="--apply-at-boot", writes=0):
        r = subprocess.run(["bash", self.script, action], cwd=self.root, text=True,
                           capture_output=True, timeout=3, env={"LC_ALL": "C"})
        self.assertEqual(r.returncode, expect, r.stderr + r.stdout)
        self.assertEqual(self.events.read_text().splitlines().count("OFF"), writes)
        return r.stdout + r.stderr

    def test_happy_path(self):
        self.assertIn("confirmed Off", self.invoke(writes=1))
        self.assertIn("--initialized=yes", self.cmdline.read_text())
        self.assertEqual(self.events.read_text().splitlines(), ["read", "OFF", "read"])

    def test_delayed_probe(self):
        self.f("dmesg", first + "\n")
        self.command("sleep", f"[[ $1 == 0.1 ]] || exit 0\necho tick >> events\necho '{second}' >> dmesg")
        self.invoke(writes=1)
        self.assertEqual(self.events.read_text().splitlines(), ["tick", "read", "OFF", "read"])

    def test_missing_module(self):
        self.f("sys/module/radeon/initstate", "coming")
        self.invoke(1)

    def test_nodes_not_ready(self):
        self.command("udevadm", "exit 1")
        self.invoke(1)
        self.assertEqual(self.events.read_text(), "")

    def test_driver_warning(self):
        self.f("dmesg", first + "\n" + second + "\nradeon 0000:01:00.0: [drm] drm_WARN_ON(!dev->mode_config.poll_enabled)\n")
        self.invoke(1)
        self.assertNotIn("read", self.events.read_text())

    def test_no_dmesg(self):
        self.f("dmesg", "")
        self.invoke(1)

    def test_unrelated_device(self):
        self.f("dmesg", first + "\n" + second.replace(amd, "0000:04:00.0"))
        self.invoke(1)

    def test_wrong_model(self):
        self.f("sys/class/dmi/id/product_name", "MacBookAir5,1")
        self.invoke()
        self.assertFalse(self.events.read_text())

    def test_foreign_card(self):
        self.f(f"sys/bus/pci/devices/{amd}/device", "0x0001")
        self.invoke(1)

    def test_already_booted(self):
        self.command("systemctl", "echo active")
        self.invoke()
        self.assertFalse(self.events.read_text())

    def test_rescue(self):
        self.f("proc/cmdline", "quiet mbp_gpu_mode=discrete ro")
        self.invoke()
        self.assertFalse(self.events.read_text())

    def test_panel_disconnected(self):
        self.f("sys/class/drm/card1-eDP-1/status", "disconnected")
        self.invoke()
        self.assertFalse(self.events.read_text())

    def test_external_monitor(self):
        self.f("sys/class/drm/card0-HDMI-A-3/status", "connected")
        self.invoke()
        self.assertFalse(self.events.read_text())

    def test_deferred_connector_scan(self):
        self.f("sys/class/drm/card0-eDP-2/status", "unknown")
        self.command("sleep", "echo disconnected > sys/class/drm/card0-eDP-2/status")
        self.assertIn("sample 3.", self.invoke(writes=1))
        self.assertEqual(self.events.read_text().splitlines(), ["read","OFF","read"])

    def test_monitor_arrives_during_probe(self):
        self.command("sleep","echo connected > sys/class/drm/card0-DP-4/status")
        self.assertIn("connected and disabled", self.invoke())
        self.assertFalse(self.events.read_text())

    def test_missing_output(self):
        self.f("sys/class/drm/card0-DP-4/status").rename(self.root/"hidden")
        self.assertIn("expected four",self.invoke())
        self.assertFalse(self.events.read_text())

    def test_intel_not_driving_panel(self):
        self.f("sys/class/drm/card1-eDP-1/enabled","disabled")
        self.invoke()
        self.assertFalse(self.events.read_text())

    def test_connected_scan_timeout(self):
        self.f("sys/class/drm/card0-DP-3/status","unknown")
        self.assertIn("unknown",self.invoke())
        self.assertEqual(len((self.root/"samples").read_text().splitlines()),10)
        self.assertFalse(self.events.read_text())

    def test_fault_during_detection(self):
        self.command("sleep","echo 12992 > proc/sys/kernel/tainted")
        self.invoke(1)
        self.assertFalse(self.events.read_text())

    def test_driver_warning_during_detection(self):
        self.command("sleep","echo 'radeon drm_WARN_ON' >> dmesg")
        self.invoke(1)
        self.assertFalse(self.events.read_text())

    def test_tainted(self):
        self.f("proc/sys/kernel/tainted", "12992\n")
        self.invoke(1)
        self.assertFalse(self.events.read_text())

    def test_fault_on_write(self):
        self.f('request', "echo 12992 > proc/sys/kernel/tainted\n")
        self.invoke(1, writes=1)
        self.assertEqual(self.events.read_text().splitlines(), ["read", "OFF"])

    def test_check_only(self):
        self.invoke(action="--check")
        self.assertFalse(self.events.read_text())

    def test_already_off(self):
        self.switch.write_text(off)
        self.invoke()

    def test_runtime_pm(self):
        self.switch.write_text(on.replace("DIS: :Pwr", "DIS: :DynPwr"))
        self.invoke()

    def test_wrong_mux(self):
        self.switch.write_text(on.replace("IGD:+", "IGD: ").replace("DIS: ", "DIS:+"))
        self.invoke(1)

    def test_duplicate_row(self):
        self.switch.write_text(on + on)
        self.invoke(1)

    def test_failed_write_once(self):
        self.f("request", "exit 1")
        self.invoke(1, writes=1)

    def test_readback(self):
        self.f("request", "exit 0")
        self.invoke(1, writes=1)


if __name__ == "__main__":
    unittest.main()
