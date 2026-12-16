"""Build a user clone from the tested Omarchy panel, retaining the IPC target."""
from pathlib import Path
import hashlib
import json
import sys

base = Path("/usr/share/omarchy/shell/plugins/panels/monitor")
def checked(file, digest):
    raw = (base / file).read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise SystemExit("Review the updated Omarchy monitor plugin before cloning " + file)
    return raw.decode()

def build(dest):
    text = checked("Panel.qml","f7eb5f385b2f1fc98dd69330b561096421b4590fe80463108fdf4f3253d7da32")
    model = checked("Model.js","6f008f7580d597ba3dff75206f0f5f4d69d64dffcbc00cd75281387523942b94")
    config = json.loads(checked("manifest.json","d79086c49ae4a4bf377421f0d48cb4149b2a86974dae253e2ad8bf8abd0538fa"))
    config.update(id="mbp15.monitor",name="MacBook Display",omarchy={"clonedFrom":"omarchy.monitor"})
    config["barWidget"]["displayName"] = config["name"]
    before, slider = text.split("id: brightnessSlider")
    slider = slider.replace("minimum: 1\n","minimum: root.current && /^eDP-/.test(root.current.name) ? 0 : 1\n",1)
    slider = slider.replace("value: Math.max(1, root.currentBrightness)", "value: Math.max(minimum, root.currentBrightness)",1)
    text = (before + "id: brightnessSlider" + slider).replace("Model.clampBrightness(value)", "Model.clampBrightness(value, name)")
    model = model.replace("function clampBrightness(value)", "function clampBrightness(value, name)",1)
    model = model.replace("return Math.max(1, Math.min(100, Math.round(n)))",
                          "return Math.max(/^eDP-/.test(name) ? 0 : 1, Math.min(100, Math.round(n)))",1)
    dest.mkdir()
    (dest/"Panel.qml").write_text(text)
    (dest/"Model.js").write_text(model)
    (dest/"manifest.json").write_text(json.dumps(config,indent=2)+"\n")

if __name__=="__main__":
    build(Path(sys.argv[1]))
