# Omarchy on the 15-inch Retina MacBook Pro, Mid 2015

A post-install kit for **MacBookPro11,5**, the dual-GPU model with Intel Iris Pro 5200 and AMD Radeon R9 M370X. Keep the Retina desktop and animations, dim the screen all the way to black, and choose which hardware services to enable.

The 2015 MacBookPro11,4 and 13-inch models have different hardware. The installer checks the model, both PCI IDs and the gmux backlight. There is no override. Start with a working [Omarchy](https://omarchy.org/) installation. No disk partitioning, firmware writes or login security changes are involved.

## Start here

In an Omarchy terminal on the Mac, use your regular account. Review the source and run the read-only audit.

```bash
git clone https://github.com/a-polle/omarchy-macbook-pro-2015.git
cd omarchy-macbook-pro-2015
./setup.sh --check
```

The reference machine ran Omarchy 4.6.1, Hyprland 0.57.2 and Linux 7.3.6-17-omarchy. Start with a snapshot and the charger connected. Install missing tools through Omarchy. Keep your current Rust toolchain if it already provides recent stable Rust and Cargo.

```bash
omarchy pkg add base-devel rust lua brightnessctl json-c glib2 wayland libxkbcommon
./setup.sh --recommended
```

The build uses locked Rust dependencies and one build job at a time. Run inside the Omarchy desktop with Lua configuration, the stock screensaver, Bash login file and Fcitx. The kit refuses to replace existing helpers. For a smaller install, supply a list of components instead. For example, `./setup.sh --install brightness display` installs only the brightness changes.

| Component | Recommended | What changes |
|---|---|---|
| `brightness` | Yes | Rust display keys reach raw 0. Alt changes by 1%. Shift selects zero or maximum. Ctrl still controls keyboard lighting. |
| `display` | Yes | A local Display panel accepts 0% on eDP and keeps the external display minimum at 1%. |
| `retina` | Yes | Single-pass blur and direct scanout mode 2. |
| `input` | Yes | Native C indicator for one Fcitx group with two methods. Other configurations fall back to the packaged reader. |
| `saver` | Yes | Rust renderer with 30 Hz idle presentation, 120 Hz simulation and packaged fallback. Desktop refresh is unchanged. |
| `power` | Optional | Automatic Balanced on AC, Saver on battery, and manual profiles. Requires TLP and cooling services. |
| `widgets` | Optional | Rust hardware status, power panel and Super+F4. Requires `power`. |
| `bluetooth` | Optional | One targeted USB recovery attempt if BlueZ cannot find the built-in controller. |
| `radeon` | Optional | Guarded boot-only power-down when Intel already owns the panel. Read [graphics recovery](docs/HARDWARE.md#graphics) first. |

**At zero brightness**, press brightness up for 1% or Shift + brightness up for maximum. In a terminal in the active desktop session, `brightnessctl -d gmux_backlight set 10%` also restores light.

## Match the reference machine

Read the [hardware guide](docs/HARDWARE.md). Confirm both fans work, TLP is configured and power-profiles-daemon is absent or masked. The kit leaves those choices to you. Widget actions use a desktop authorization prompt.

```bash
./setup.sh --install power widgets bluetooth
```

Only if the Mac already boots on Intel with the `radeon` driver and greetd, and you have no external display requirement, add `./setup.sh --install radeon`. The installer never operates the running graphics switch.

Save work and reboot when ready. Services are enabled for the next boot. Check the components you installed. Power and Bluetooth can be inactive after a successful run.

```bash
./setup.sh --check
systemctl show mbp-power mbp15-bt-recover macbook-select-gpu -p Id -p Result
/usr/local/sbin/mbp-power status
cat /sys/bus/pci/devices/0000:01:00.0/power_state
hyprctl configerrors
```

## Undo

Use the same checkout. Name only installed components. Remove widgets with power.

```bash
./setup.sh --undo radeon
./setup.sh --undo power widgets bluetooth
./setup.sh --undo brightness display retina input saver
```

Receipts and original hook files live under `~/.local/state/omarchy/macbookpro11-5/`. Undo removes marked blocks, preserves unrelated edits, checks file hashes, restores the built-in panels and disables selected units. It keeps manual power preferences. Reboot to clear live hardware state. After an interrupted install, inspect `--check` and undo the affected component before retrying.

## Evidence and licenses

See [measurements, tests and limitations](docs/TESTS.md). The kit excludes personal accounts, credentials, private logs, automatic camera or Thunderbolt changes and boot parameters. The hardware guide covers the differences.

[MIT license](LICENSE) · [Omarchy license](LICENSE.omarchy) · [Upstream renderer](https://github.com/omacom/omarchy-screensaver/tree/v1.3.1) · [Renderer license](rust/screensaver/LICENSE) · [ttfx license](rust/screensaver/LICENSE.ttfx) · [ttfx notice](rust/screensaver/NOTICE.ttfx)
