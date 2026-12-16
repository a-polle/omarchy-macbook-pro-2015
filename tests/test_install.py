"""Exercise installer guards, scripts and rollback in temporary directories."""
import importlib.util
from pathlib import Path
import subprocess as sp
import tempfile
import unittest

base = Path(__file__).resolve().parents[1]


class Setup(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("kit",base/"setup.py")
        self.k = k = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(k)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        k.home = self.tmp/"home"
        k.config = k.home/".config"
        k.sysfs = self.tmp/"sys"
        k.state = k.home/"state"
        k.state.mkdir(parents=True)
        for target,_ in k.hooks.values():
            f = k.home/target
            f.parent.mkdir(parents=True,exist_ok=True)
            f.write_text("\n")
        self.events = []
        def safe(*cmd):
            if cmd[0] in ("sudo","omarchy-shell","omarchy"):
                self.events.append(cmd)
                return
            self.assertIn(cmd[0],("luac","bash"))
            sp.run(cmd,check=True)
        k.run=safe
        k.rescan=lambda: None

    def fake_model(self):
        for node,value in [("class/dmi/id/product_name","MacBookPro11,5"),
                            ("class/backlight/gmux_backlight/brightness","10"),
                            ("bus/pci/devices/0000:00:02.0/vendor","0x8086"),
                            ("bus/pci/devices/0000:00:02.0/device","0x0d26"),
                            ("bus/pci/devices/0000:01:00.0/vendor","0x1002"),
                            ("bus/pci/devices/0000:01:00.0/device","0x6821")]:
            f=self.k.sysfs/node
            f.parent.mkdir(parents=True,exist_ok=True)
            f.write_text(value+"\n")

    def test_wrong_model(self):
        self.fake_model()
        (self.k.sysfs/"class/dmi/id/product_name").write_text("MacBookPro11,4")
        with self.assertRaises(ValueError):
            self.k.machine()

    def test_wrong_gpu(self):
        self.fake_model()
        self.k.machine()
        (self.k.sysfs/"bus/pci/devices/0000:01:00.0/device").write_text("0x1111")
        with self.assertRaises(ValueError):
            self.k.machine()

    def test_preserves_personal_edits(self):
        k=self.k
        for name in k.hooks:
            k.deploy(name,{})
        file=k.config/"hypr/bindings.lua"
        with file.open("a") as out:
            out.write("-- retained\n")
        for name in reversed(k.hooks):
            k.undo(name)
        self.assertEqual(file.read_text(),"\n-- retained\n")
        self.assertEqual((k.home/".bash_profile").read_text(),"\n")

    def test_edited_file(self):
        k=self.k
        dest=k.home/".local/bin/helper"
        k.deploy("brightness",{dest:base/"bin/mbp15-profiles-list"})
        dest.write_text("user edit")
        with self.assertRaises(ValueError):
            k.undo("brightness")
        self.assertEqual(dest.read_text(),"user edit")

    def test_existing_file(self):
        k=self.k
        dest=k.home/".bash_profile"
        with self.assertRaises(ValueError):
            k.deploy("input",{dest:base/"desktop/input.c"})
        self.assertEqual(dest.read_text(),"\n")

    def test_component_round_trip(self):
        k=self.k
        for name in k.components:
            files = {k.home/("test-"+name):base/"LICENSE"}
            k.deploy(name,files)
            self.assertEqual(k.verify_undo(name)["service"],name in k.units)
            k.undo(name)
            self.assertFalse(next(iter(files)).exists())
        self.assertTrue(any("enable" in cmd for cmd in self.events))
        self.assertFalse(any("start" in cmd or "--now" in cmd for cmd in self.events))

    def test_custom_panel(self):
        k=self.k
        p=Path("/usr/share/omarchy/shell/plugins/panels/monitor")
        if not p.exists():
            self.skipTest("Omarchy monitor plugin not installed")
        files=k.prepare("display",self.tmp)
        self.assertEqual(len(files),3)
        folder=self.tmp/"mbp15.monitor"
        self.assertIn("Math.max(minimum, root.currentBrightness)",(folder/"Panel.qml").read_text())
        self.assertIn("Model.clampBrightness(value, name)",(folder/"Panel.qml").read_text())
        sp.run(["node","-e", """
const m = require(process.argv[1]), assert = require("node:assert/strict")
for (let i=-2;i<=102;i++){
    assert.equal(m.clampBrightness(i,"eDP-1"),Math.max(0,Math.min(100,i)))
    assert.equal(m.clampBrightness(i,"DP-1"),Math.max(1,Math.min(100,i)))
}
assert.equal(m.clampBrightness(NaN,"eDP-1"),1)
""", folder/"Model.js"],check=True)

    def test_native_fallback(self):
        k=self.k
        fixture=self.tmp/"probe"
        fixture.write_text("print('fallback')\n")
        native=self.tmp/"reader"
        flags=sp.check_output(["pkg-config","--cflags","--libs","gio-2.0","json-c"],text=True).split()
        sp.run(["gcc","-Wall","-Wextra","-Werror",base/"desktop/input.c","-o",native,*flags],check=True)
        self.assertEqual(sp.check_output([native,fixture,""],text=True).strip(),"fallback")
