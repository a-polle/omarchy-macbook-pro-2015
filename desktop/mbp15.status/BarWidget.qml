import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Ui

BarWidget {
  id: root
  moduleName: "mbp15.status"
  implicitWidth: row.implicitWidth
  implicitHeight: row.implicitHeight

  readonly property string helper: Quickshell.env("HOME") + "/.local/bin/omarchy-hw-status"
  readonly property string toggle: Quickshell.env("HOME") + "/.local/bin/mbp15-power-toggle"
  property var modeInfo: ({ text: "PWR", tooltip: "", cls: "" })
  property var fanInfo: ({ text: "--", tooltip: "", cls: "" })
  property var memInfo: ({ text: "--", tooltip: "", cls: "" })
  property var cpuInfo: ({ text: "--", tooltip: "", cls: "" })

  function parse(o) {
    if (!o) return { text: "?", tooltip: "", cls: "" }
    return { text: String(o.text || ""), tooltip: String(o.tooltip || ""), cls: String(o["class"] || "") }
  }

  function shortMode(t) {
    const m = { "Performance": "Perf", "Balanced": "Bal", "Saver": "Save", "Power Saver": "Save", "Power saver": "Save" }
    return m[t] || t
  }
  function shortMem(t) {
    const i = t.indexOf("/")
    return i > 0 ? t.slice(0, i) + "G" : t
  }

  property bool quickRestart: false

  function refresh() {
    quickRestart = true
    if (watcher.running) watcher.running = false
    else respawn.restart()
  }

  function take(line) {
    let o
    try { o = JSON.parse(line) } catch (e) { return }
    root.modeInfo = root.parse(o.mode)
    root.fanInfo = root.parse(o.fan)
    root.cpuInfo = root.parse(o.cpu)
    root.memInfo = root.parse(o.mem)
  }

  Process {
    id: watcher
    command: [root.helper, "--watch", "5"]
    running: true
    stdout: SplitParser { onRead: function(line) { root.take(line) } }
    onRunningChanged: if (!running) {
      respawn.interval = root.quickRestart ? 50 : 2000
      respawn.restart()
    }
  }

  Timer {
    id: respawn
    onTriggered: {
      root.quickRestart = false
      watcher.running = true
    }
  }

  Row {
    id: row
    spacing: Style.space(2)

    WidgetButton {
      bar: root.bar
      text: "󰓅 " + root.shortMode(root.modeInfo.text)
      tooltipText: root.modeInfo.tooltip
      onPressed: function(mouseButton) {
        root.bar.run("'" + root.toggle + "'")
        refreshSoon.restart()
      }
    }
    WidgetButton {
      bar: root.bar
      active: root.fanInfo.cls === "hot"
      text: "\u{F050F} " + root.fanInfo.text
      tooltipText: root.fanInfo.tooltip
    }
    WidgetButton {
      bar: root.bar
      active: root.cpuInfo.cls === "hot"
      text: "\u{F0EE0} " + root.cpuInfo.text
      tooltipText: root.cpuInfo.tooltip
    }
    WidgetButton {
      bar: root.bar
      active: root.memInfo.cls === "hot"
      text: "󰍛 " + root.shortMem(root.memInfo.text)
      tooltipText: root.memInfo.tooltip
    }
  }

  Timer { id: refreshSoon; interval: 800; onTriggered: root.refresh() }
}
