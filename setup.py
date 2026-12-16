#!/usr/bin/python3
"""Install selected MacBookPro11,5 components from a local checkout."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess as sp
import sys
import tempfile
import time

root = Path(__file__).resolve().parent
home = Path.home()
config = home / ".config"
state = home / ".local/state/omarchy/macbookpro11-5"
sysfs = Path("/sys")
recommended = ("brightness", "display", "retina", "input", "saver")
components = recommended + ("power", "widgets", "bluetooth", "radeon")
addons = {"input": ("input",), "display": ("monitor",), "widgets": ("power", "status")}
units = {"power": "mbp-power", "bluetooth": "mbp15-bt-recover", "radeon": "macbook-select-gpu"}
hooks = {
    "brightness": (".config/hypr/bindings.lua", "bindings.lua"),
    "retina": (".config/hypr/hyprland.lua", "retina.lua"),
    "widgets": (".config/hypr/bindings.lua", "power.lua"),
    "saver": (".bash_profile", "saver.bash"),
}
system_files = {
    "power": {"/usr/local/sbin/mbp-power": "sbin/mbp-power",
              "/usr/local/sbin/mbp15-power-mode": "sbin/mbp15-power-mode",
              "/etc/udev/rules.d/90-mbp-power.rules": "90-mbp-power.rules",
              "/etc/tlp.d/01-macbook.conf": "01-macbook.conf",
              "/etc/tlp.d/90-mbp-power.conf": "90-mbp-power.conf",
              "/etc/sysctl.d/90-mbp-expiry.conf": "90-mbp-expiry.conf"},
    "bluetooth": {"/usr/local/sbin/mbp15-bt-recover": "sbin/mbp15-bt-recover",
                  "/etc/udev/rules.d/50-bluetooth-apple.rules": "50-bluetooth-apple.rules"},
    "radeon": {"/usr/local/sbin/macbook-select-gpu.sh": "sbin/macbook-select-gpu.sh"},
}
for key, unit in units.items():
    system_files[key][f"/etc/systemd/system/{unit}.service"] = f"services/{unit}.service"


def run(*cmd):
    sp.run(cmd, check=True)


def query(*cmd):
    return sp.run(cmd, stdout=sp.PIPE, stderr=sp.DEVNULL, text=True).stdout.strip()


def read(path):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return ""


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def machine():
    require(read(sysfs/"class/dmi/id/product_name") == "MacBookPro11,5",
            "Requires MacBookPro11,5. No model override is available.")
    for address, vendor, chip in [("00:02.0", "8086", "0d26"), ("01:00.0", "1002", "6821")]:
        path = sysfs/"bus/pci/devices"/("0000:" + address)
        require(read(path/"vendor") == "0x"+vendor and read(path/"device") == "0x"+chip,
                "Unexpected PCI device at "+address)
    require((sysfs/"class/backlight/gmux_backlight/brightness").is_file(), "Missing gmux backlight")


def audit():
    machine()
    print("MacBookPro11,5 with Intel Iris Pro 5200, Radeon R9 M370X and gmux")
    print("Kernel", os.uname().release)
    for f in ["bus/pci/devices/0000:01:00.0/power_state","class/backlight/gmux_backlight/actual_brightness",
              "class/power_supply/ADP1/online", "class/power_supply/BAT0/charge_control_end_threshold",
              "devices/system/cpu/cpu0/thermal_throttle/package_throttle_count"]:
        print(f, read(sysfs/f) or "unavailable")
    for name in ["thermald","mbpfan","tlp","power-profiles-daemon",*units.values()]:
        print(name, query("systemctl","is-active",name+".service") or "unknown")
    for name in components:
        if (state/name).is_file():
            print("Installed",name)
    for cmd in ["omarchy","brightnessctl","rustc","cargo","gcc","pkg-config","fcitx5"]:
        print(cmd,shutil.which(cmd) or "missing")


def validate(names):
    machine()
    require(os.geteuid()!=0, "Run from the desktop as your normal user.")
    require(shutil.which("omarchy") and (config/"hypr/hyprland.lua").is_file(), "Requires Omarchy with Lua bindings.")
    require(not Path("/var/lib/pacman/db.lck").exists(), "Package manager is busy.")
    if "power" in names:
        for name in ("mbpfan","thermald","tlp"):
            require(query("systemctl","is-active",name+".service")=="active" and
                    query("systemctl","is-enabled",name+".service")=="enabled", "Enable and verify "+name+" first.")
        for name in ("power-profiles-daemon","tuned","auto-cpufreq"):
            require(query("systemctl","is-active",name+".service")!="active" and
                    query("systemctl","is-enabled",name+".service") not in ("enabled","enabled-runtime"),
                    "Resolve competing power manager first: "+name)
        require(query("systemctl","is-enabled","power-profiles-daemon.service") in ("masked","not-found",""),
                "Use TLP with power-profiles-daemon absent or masked.")
        require(read(sysfs/"devices/system/cpu/cpu0/cpufreq/scaling_driver")=="intel_cpufreq",
                "Requires passive Intel P-state")
        require(not Path("/etc/mbp-power.mode").exists(), "Existing profile detected")
    if "widgets" in names:
        require("power" in names or (state/"power").exists(), "Install power with widgets.")
        require(shutil.which("pkexec"), "Widgets require pkexec for interactive authorization.")
    if "input" in names:
        require(shutil.which("fcitx5"), "Install Fcitx first or omit input.")
        check = Path("/usr/share/omarchy/default/input-methods/indicator.py")
        require(digest(Path("/usr/share/omarchy/shell/Commons/InputMethodState.qml"))=="c6cefb75dca74bfe2e0e289e4e65ea91b977f5d56f2a844ecb8daa54bd58c429", "Input shell API changed. Omit input until reviewed.")
        require(check.is_file() and digest(check)=="5ca710dd923e5443ada9ddd50e2a68624be07877b20fe824bfbc87b74e54f97e",
                "Input API changed. Omit input until reviewed.")
    if "brightness" in names or "display" in names:
        require(shutil.which("brightnessctl"),"Install brightnessctl first.")
    if "saver" in names:
        require(Path("/usr/lib/omarchy-screensaver/omarchy-screensaver").is_file(), "Missing stock saver.")
    if "radeon" in names:
        require(read(sysfs/"bus/pci/devices/0000:00:02.0/boot_vga")=="1", "Intel must already own the display.")
        require((Path("/etc/systemd/system/display-manager.service").resolve().name=="greetd.service"),
                "Requires greetd as display manager.")
        require((sysfs/"bus/pci/devices/0000:01:00.0/driver").resolve().name=="radeon",
                "Requires the radeon driver.")
    for name in names:
        require(not (state/name).exists(), "Already installed: "+name)
        if name in units:
            require(not query("systemctl","show","-p","FragmentPath","--value",units[name]+".service"),
                    "Existing system service: "+units[name])
        if name in hooks:
            f=home/hooks[name][0]
            require(f.is_file() and not f.is_symlink() and marker(name) not in f.read_text(),
                    "Expected a regular unmodified hook target: "+str(f))
        for plugin in addons.get(name,()):
            require(not (config/"omarchy/plugins"/("mbp15."+plugin)).exists(),"Existing plugin: "+plugin)
    if any(n in addons for n in names):
        require(query("omarchy-shell","shell","ping")=="ok","Run inside the Omarchy desktop.")


def digest(f):
    return hashlib.sha256(f.read_bytes()).hexdigest()


def marker(name):
    return ("#" if name=="saver" else "--")+" MacBookPro11,5 "+name


def block(name):
    label=marker(name)
    return "\n"+label+" begin\n"+(root/"desktop"/hooks[name][1]).read_text().rstrip()+"\n"+label+" end\n"


def edit(f,text):
    require(f.is_file() and not f.is_symlink(), "Unexpected hook file")
    with tempfile.NamedTemporaryFile("w", dir=f.parent,delete=False) as tmp:
        tmp.write(text)
    path=Path(tmp.name)
    path.chmod(f.stat().st_mode & 0o777)
    run("luac","-p",path) if f.suffix==".lua" else run("bash","-n",path)
    os.replace(path,f)


def prepare(name, tmp):
    files={}
    for dest,source in system_files.get(name,{}).items():
        files[Path(dest)] = root/"system"/source
    if name=="brightness":
        run("rustc","-C","opt-level=s","-C","strip=symbols",root/"desktop/brightness.rs","-o",tmp/"light")
        files[home/".local/bin/mbp15-brightness"]=tmp/"light"
    if name=="input":
        flags=sp.check_output(["pkg-config","--cflags","--libs","gio-2.0","json-c"],text=True).split()
        run("gcc","-O2","-std=c17","-Wall","-Wextra","-fstack-protector-strong","-D_FORTIFY_SOURCE=3",
            "-Wl,-z,relro,-z,now","-o",tmp/"input",root/"desktop/input.c",*flags)
        files[home/".local/lib/mbp15-input"]=tmp/"input"
    if name=="display":
        runpy.run_path(str(root/"desktop/panel.py"))["build"](tmp/"mbp15.monitor")
    if name in ("saver","widgets"):
        package="screensaver" if name=="saver" else "status"
        crate=root/"rust"/package
        run("nice","-n","12","cargo","build","--locked","--release","-j","1",
            "--target-dir",tmp/"target","--manifest-path",crate/"Cargo.toml")
        release=tmp/"target/release"
        if name=="saver":
            lib=home/".local/lib/mbp15-screensaver-1.3.1"
            files[lib/"omarchy-screensaver"]=release/"omarchy-launch-screensaver"
            for f in ("LICENSE","LICENSE.ttfx","NOTICE.ttfx"):
                files[lib/f]=crate/f
            files[home/".local/lib/mbp15-launch-screensaver"]=root/"bin/mbp15-launch-screensaver"
        else:
            files[home/".local/bin/omarchy-hw-status"]=release/"omarchy-hw-status"
            for helper in ("mbp15-power-toggle","mbp15-profile-set","mbp15-profiles-list"):
                files[home/".local/bin"/helper]=root/"bin"/helper
    for plugin in addons.get(name,()):
        folder=(tmp if plugin=="monitor" else root/"desktop")/("mbp15."+plugin)
        run("omarchy","plugin","validate",folder)
        for f in folder.iterdir():
            files[config/"omarchy/plugins"/folder.name/f.name]=f
    return files

def rescan():
    run("omarchy-shell","shell","rescanPlugins")
    time.sleep(.6)


def plugin(action, ident):
    run("omarchy","plugin",action,ident)


def deploy(name, files):
    # Create only new files. Only marked text is added to existing personal files.
    record = state/name
    manifest = {"files":{}, "hook":"", "plugins":[], "service":False}
    def save():
        partial=state/(name+".tmp")
        partial.write_text(json.dumps(manifest,indent=2))
        partial.replace(record)
    save()
    for dest,src in files.items():
        require(not dest.exists() and not dest.is_symlink(),"Already exists: "+str(dest))
        mode="755" if os.access(src,os.X_OK) else "644"
        if dest.is_relative_to(home):
            dest.parent.mkdir(parents=True,exist_ok=True)
            with dest.open("xb") as new:
                new.write(src.read_bytes())
            dest.chmod(int(mode,8))
        else:
            require(str(dest) in system_files[name], "Unexpected system file")
            run("sudo","install","-D","-m",mode,src,dest)
        manifest["files"][str(dest)]=digest(src)
        save()
        require(digest(dest)==digest(src), "Verification failed: "+str(dest))
    if name in hooks:
        f=home/hooks[name][0]
        backup=state/(name+".before")
        shutil.copy2(f,backup)
        manifest["hook"]=block(name)
        save()
        require(backup.read_bytes()==f.read_bytes(),"Concurrent edit detected")
        edit(f,backup.read_text()+block(name))
    if name in units:
        run("sudo","systemctl","daemon-reload")
        manifest["service"]=True
        save()
        run("sudo","systemctl","enable",units[name]+".service")
    if name in addons:
        rescan()
        for p in addons[name]:
            manifest["plugins"].append(p)
            save()
            plugin("enable","mbp15."+p)
    print("Installed",name)


def verify_undo(name):
    data=json.loads((state/name).read_text())
    for raw,sha in data["files"].items():
        f=Path(raw)
        require(".." not in f.parts and (f.is_relative_to(home) or raw in system_files.get(name,{})),
                "Unknown path in receipt")
        require(f.is_file() and not f.is_symlink() and digest(f)==sha,"Edited file, review before undo: "+raw)
    if data["hook"]:
        txt=(home/hooks[name][0]).read_text()
        require(txt.count(data["hook"])==1 or txt==(state/(name+".before")).read_text(),
                "The marked block was edited. Review before undo.")
    require(set(data["plugins"])<=set(addons.get(name,())), "Unknown plugin in receipt")
    return data


def undo(name):
    data=verify_undo(name)
    for p in reversed(data["plugins"]):
        if p in ("monitor","power"):
            plugin("enable","omarchy."+p)
        else:
            plugin("disable","mbp15."+p)
    if data["service"]:
        run("sudo","systemctl","disable",units[name]+".service")
    if data["hook"]:
        f=home/hooks[name][0]
        edit(f,f.read_text().replace(data["hook"],"",1))
    folders=set()
    for raw in data["files"]:
        f=Path(raw)
        if f.is_relative_to(home):
            f.unlink()
            if f.parent.parent==config/"omarchy/plugins":
                folders.add(f.parent)
        else:
            require(raw in system_files[name],"Unknown system path")
            run("sudo","unlink",f)
    for d in folders:
        if not any(d.iterdir()):
            d.rmdir()
    if name in addons:
        rescan()
    if name in units:
        run("sudo","systemctl","daemon-reload")
    (state/name).replace(state/(name+".removed-"+str(time.time_ns())))
    print("Removed",name)


def install(names):
    validate(names)
    with tempfile.TemporaryDirectory(prefix="mbp11-5-") as t:
        plans={}
        for name in names:
            plans[name]=prepare(name,Path(t))
            for dest,src in plans[name].items():
                require(src.is_file() and not src.is_symlink(),"Missing source file "+str(src))
                require(not dest.exists() and not dest.is_symlink(),"Refusing to replace "+str(dest))
        if any(n in units for n in names):
            run("sudo","-v")
        state.mkdir(parents=True,mode=0o700,exist_ok=True)
        for name in names:
            try:
                deploy(name,plans[name])
            except (Exception,KeyboardInterrupt):
                print("Interrupted during",name,". Check the receipt and run ./setup.sh --undo",name,
                      file=sys.stderr)
                raise


def main():
    parser=argparse.ArgumentParser(description=__doc__,epilog="Components: "+", ".join(components))
    choose=parser.add_mutually_exclusive_group()
    choose.add_argument("--check",action="store_true",help="Read-only audit (default)")
    choose.add_argument("--recommended",action="store_true",help=", ".join(recommended))
    choose.add_argument("--install",nargs="+",choices=components,metavar="NAME")
    choose.add_argument("--undo",nargs="+",choices=components,metavar="NAME")
    args=parser.parse_args()
    if args.undo:
        require(os.geteuid()!=0,"Use your normal account.")
        if "power" in args.undo:
            require(not (state/"widgets").exists() or "widgets" in args.undo, "Undo widgets with power.")
        for n in args.undo:
            verify_undo(n)
        for n in reversed(components):
            if n in args.undo:
                undo(n)
    elif args.install or args.recommended:
        install(recommended if args.recommended else [n for n in components if n in args.install])
    else:
        audit()
        return
    print("Save your work and reboot when ready. No live GPU switch was requested.")


if __name__=="__main__":
    try:
        main()
    except (ValueError,OSError,sp.CalledProcessError) as error:
        sys.exit(str(error))
