"""Build the nine components. Simulate privileged paths and the desktop inside a disposable home."""
import importlib.util
from pathlib import Path
import subprocess
import tempfile

base=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("kit",base/"setup.py")
kit=importlib.util.module_from_spec(spec)
spec.loader.exec_module(kit)
calls=[]


def local(*cmd):
    if cmd[0] in ("sudo","omarchy-shell") or (cmd[0]=="omarchy" and cmd[2]!="validate"):
        calls.append(cmd)
        return
    assert cmd[0] in ("nice","luac","bash","omarchy","rustc","gcc")
    subprocess.run(cmd,check=True)


with tempfile.TemporaryDirectory(prefix="build-pro-") as tmp:
    temp=Path(tmp)
    kit.home=temp/"user"
    kit.config=kit.home/".config"
    kit.state=kit.home/"receipts"
    kit.state.mkdir(parents=True)
    kit.run=local
    kit.rescan=lambda: None
    for path,_ in kit.hooks.values():
        f=kit.home/path
        f.parent.mkdir(parents=True,exist_ok=True)
        f.write_text("\n")
    for name in kit.components:
        files=kit.prepare(name,temp)
        private={}
        for dest,src in files.items():
            if not dest.is_relative_to(kit.home):
                assert str(dest) in kit.system_files[name]
                dest=kit.home/"system"/dest.relative_to("/")
            assert src.is_file() and not src.is_symlink()
            private[dest]=src
        kit.deploy(name,private)
        kit.verify_undo(name)
    assert len(list(kit.state.glob("*.before")))==4
    assert not any("start" in cmd or "--now" in cmd for cmd in calls)
    for name in reversed(kit.components):
        kit.undo(name)
    for path,_ in kit.hooks.values():
        assert (kit.home/path).read_text()=="\n"
    print("All nine builds, receipts and removals passed in the temporary home.")
