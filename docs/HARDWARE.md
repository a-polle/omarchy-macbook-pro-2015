# Hardware notes

## Identify the machine

The test unit was a Mid 2015 MacBookPro11,5 with an i7-4980HQ, 16 GiB RAM, Apple SM1024 SATA SSD and 2880 × 1800 eDP panel at 59.99 Hz, scale 2. Check `cat /sys/class/dmi/id/product_name`. Replaced hardware, different SSDs, remapped keyboards and nonstandard boot configurations warrant a separate review. The kit leaves disk layout, encryption, boot loader and keyring intact.

## Cooling and power

The test machine uses `mbpfan` 2.5.0, `thermald` 2.5.13 and `tlp` 1.11.0. Install missing software through Omarchy. Check existing system services before adding another power manager. The reference machine has `power-profiles-daemon` masked, TLP enabled and both cooling services enabled. The installer checks the services and passive `intel_cpufreq` driver. It does not set up fans, mask competing services or make sudo passwordless.

```bash
systemctl is-active mbpfan thermald tlp power-profiles-daemon
systemctl is-enabled mbpfan thermald tlp power-profiles-daemon
cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_driver
grep -H . /sys/class/hwmon/hwmon*/fan*_input
```

Observed fan ranges were 2160–6156 and 2000–5700 rpm in the reference configuration. Confirm both fans respond on your own hardware. The system previously shut down unexpectedly during a higher-power experiment. No stress test is part of this kit. Do not increase the limits to chase benchmarks.

| Profile | Sustained | Burst | Intel GPU ceiling | Energy bias | Writeback |
|---|---:|---:|---:|---:|---:|
| Saver, automatic on battery | 15 W | 25 W | 1000 MHz | 15 | 30 s |
| Balanced, automatic on AC | 20 W | 25 W | 1300 MHz | 6 | 20 s |
| Performance, manual | 25 W | 30 W | 1300 MHz | 0 | 15 s |

The helper keeps `schedutil` and turbo available. Manual choices persist. Run `sudo /usr/local/sbin/mbp-power auto` to follow the charger again. Read the [TLP profile](../system/01-macbook.conf) before installation, especially `sda`, USB exclusions, Wi-Fi and runtime power. The [ownership override](../system/90-mbp-power.conf) leaves energy bias and writeback to the helper. The local test machine also used PCIe powersupersave and disabled the NMI watchdog. Neither setting is imposed by the kit.

The reference machine stopped charging at 80%. The replacement battery reported a full capacity greater than its original design figure. Its absolute gauge showed 89% at the actual configured cutoff. The Rust reader uses charge now divided by reported full charge when available. No battery health or runtime guarantee follows from those figures. The kit leaves the existing charge threshold unchanged.

## Graphics

The internal display runs on Intel `8086:0d26`. Radeon `1002:6821` is at `0000:01:00.0`. Intel was already selected by firmware. The reference boot included `i915.enable_fbc=1 i915.enable_psr=0 intel_iommu=sp_off mem_sleep_default=deep amdgpu.si_support=0 radeon.si_support=1 radeon.uvd=0 radeon.vce=0`. This is a record of one configuration. The installer does not write EFI variables or boot flags.

The optional selector waits for both drivers and two matching connector samples. It requires the Intel panel enabled, all four Radeon outputs disconnected and disabled, and greetd inactive. It requests power-down once. A kernel fault or incomplete display information blocks the request. Use the [kernel graphics switch documentation](https://docs.kernel.org/gpu/vga-switcheroo.html) for background.

**Recovery**. If graphics startup fails, add `mbp_gpu_mode=discrete` to the kernel command line for one boot in the boot menu. That flag bypasses this selector and leaves firmware selection unchanged. Once logged in, use `./setup.sh --undo radeon` and reboot. For a running system inspect `journalctl -b -u macbook-select-gpu` and PCI `power_state`. Avoid opening the debug switch after a kernel fault. Reads previously blocked in the kernel.

Leave `radeon` out if HDMI, Thunderbolt video or a dock is needed. The reference machine has no external monitor. The external paths were not tested. Do not put colon-containing PCI by-path names in `AQ_DRM_DEVICES`.

## Other devices

- **Bluetooth.** Apple USB `05ac:8290` occasionally failed initialization. The service waits for BlueZ and only cycles the matching internal USB port if no controller appears. It skips recovery if a controller already exists. Recovery runs in the background.
- **Wi-Fi.** BCM43602 worked with the in-kernel `brcmfmac` driver and Broadcom firmware. The original machine used `brcmfmac feature_disable=0x82000` and 2.4 GHz because 5 GHz was unreliable there. No Wi-Fi channel, module parameter or board calibration is applied. Keep the correct calibration for this model.
- **Video.** The tested decoder was Intel i965 from `libva-intel-driver`. The browser reported VA-API for H.264. Check with `vainfo`. Browser flags are left alone.
- **Thunderbolt and camera.** A pre-existing local service forced these devices into D3. Four boots showed an inaccessible downstream bridge and three a controller timeout. On two shutdowns the bridge still reported D3 after a wake request. The public install excludes those direct PCI register writes. Avoid assuming a working external port from the upstream bridge state.
- **Input.** The reference unit used natural scrolling, F3 for screenshots, Launchpad for the screensaver, Eject for lock and right Command for Ctrl+Space. These are personal bindings. The kit changes display brightness and, if widgets are installed, the profile shortcut. Test with your keyboard layout before mapping additional keys.
- **Desktop.** The test system used an optional 1920 × 1200 wallpaper loop paused behind windows and a still on battery. A static background avoids the extra video workload. The idle timeout was 15 minutes. The kit keeps the existing theme, lock, idle timeout, login and sleep preferences.
