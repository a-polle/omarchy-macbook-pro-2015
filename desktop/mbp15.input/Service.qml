import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons as Commons

Item {
  id: root
  property var shell: null
  readonly property var input: Commons.InputMethodState
  readonly property string base: Quickshell.env("OMARCHY_PATH")
  property bool compatible: false
  property bool active: false
  property var latest: null
  property bool failed: false

  // Only take over after the local process delivers a valid first reading.
  function release() {
    if (!active) return
    active = false
    input.restartPending = false
  }

  Process {
    command: ["sha256sum", base + "/default/input-methods/indicator.py",
              base + "/shell/Commons/InputMethodState.qml"]
    running: true
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        const lines = text.trim().split("\n")
        root.compatible = lines.length === 2 &&
          lines[0].startsWith("5ca710dd923e5443ada9ddd50e2a68624be07877b20fe824bfbc87b74e54f97e ") &&
          lines[1].startsWith("c6cefb75dca74bfe2e0e289e4e65ea91b977f5d56f2a844ecb8daa54bd58c429 ")
      }
    }
  }

  Process {
    id: reader
    command: ["/bin/sh", "-c",
              'if test -x "$1" && test -n "$3"; then exec "$1" "$2" "$3"; else exec /usr/bin/python3 "$2"; fi',
              "input-reader", Quickshell.env("HOME") + "/.local/lib/mbp15-input",
              root.base + "/default/input-methods/indicator.py", root.input.resolvedProfilePath]
    running: root.compatible && !root.failed && root.input.shouldRunWatcher
    stdinEnabled: true
    stdout: SplitParser {
      onRead: line => {
        try {
          const snapshot = JSON.parse(line)
          if (!Array.isArray(snapshot.methods)) return
          root.latest = snapshot
          root.active = true
          root.input.restartPending = true
          root.input.state = snapshot
        } catch (error) { root.failed = true }
      }
    }
    onExited: {
      if (root.input.shouldRunWatcher) root.failed = true
      root.release()
    }
  }

  Connections {
    target: root.input
    enabled: root.active
    // The stock reader schedules one restart when stopped and clears its state.
    function onRestartPendingChanged() {
      if (root.active && !root.input.restartPending) root.input.restartPending = true
    }
    function onStateChanged() {
      if (root.active && !root.input.state.methods) root.input.state = root.latest
    }
    function onPendingCycleChanged() {
      const cmd = root.input.pendingCycle
      if (root.active && reader.running && (cmd === "cycle\n" || cmd === "cycle back\n")) {
        root.input.pendingCycle = ""
        reader.write(cmd)
      }
    }
  }
  Component.onDestruction: release()
}
