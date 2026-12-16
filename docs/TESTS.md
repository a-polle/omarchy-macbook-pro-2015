# Verification and limits

Measurements taken on one MacBookPro11,5 running Omarchy 4.6.1 on 16–17 December 2026, Japan time. The public bundle uses the deployed components with portable plugin names and standard desktop authorization. A clean install on a second Mac has not been tested.

## Reproduce the software checks

On a development host with Omarchy 4.6.1, recent Rust, GCC, Python 3, pkg-config, Lua and Node.js, use the following from the checkout. The first build may download locked dependencies.

```bash
tests/run.sh
python3 -IB tests/rehearse.py
```

The suite includes 29 graphics cases, 19 power and Bluetooth cases, eight installer and integration cases, one Rust brightness test over 1,024 levels, nine Rust status tests and 14 renderer tests. The rehearsal builds all nine modules and exercises receipts, hook insertion, verification and undo in a temporary home. It redirects privileged files into that home and simulates service and desktop activation.

## Measurements

| Check | Result |
|---|---|
| Boot selector | Intel initialized at 9.886 s, Radeon at 10.699 s. A late connector settled before the second valid sample at 11.128 s. Power-off confirmed at 11.957 s. |
| GPU during use | 157 PCI samples over 13 minutes all showed D3hot, with no CPU thermal throttling. One successful boot with this selector. |
| Quiet AC desktop | 60 s, brightness 10/1023, battery full at the 80% cutoff, 3.044 W mean Intel package, CPU 37°C median and 38°C p95. |
| Battery | At brightness 20/1023, one quiet minute averaged 9.19 W from battery current and voltage. A 65 s local browser run averaged 21.47 W. The replacement battery gauge has limited precision. |
| Profiles | Two runs per profile on AC, reversing order. Auto used 17.962 W versus Performance at 19.605 W mean package power across the same short scenes, a difference of 8.38%. |
| Screensaver | Eight paired comparisons of four seeded effects reduced mean package power from 13.201 W to 9.520 W. |
| Native indicator | Eight launches each. Median time to first reading fell from 122.805 to 10.201 ms. Proportional memory fell from 18,374 to 1,582 KiB. CPU time over 65 s fell from 89.441 to 54.385 ms. The comparison used the existing Python cache on this Mac. |
| Monitor | Two 600-interval physical checks each had 10 intervals above 25 ms. The last run had a 16.676 ms worst per-run p95. |
| Video | Intel and software output matched for five 240-frame runs. A browser on a private desktop dropped 18/507 enlarged video frames on battery and 22/506 on AC. Video beside scrolling dropped 0/505 and 0/507. |
| Wi-Fi | A rate-limited 32 MiB transfer passed SHA-256. All 150 router probes returned, p95 18.7 ms. The receive-drop counter rose by 64. This was a 2.4 GHz test. |
| Storage | Extended drive test completed without an error. The legacy SMART self-test log had a checksum warning. The extended log confirmed the fresh result. All five Btrfs device error counters were zero. |

Package measurements exclude several laptop components and cannot be added together to predict runtime. The enlarged video issue persisted with temporary 300 and 400 MHz Intel minima. The original 200 MHz minimum was restored. No GPU driver patch or extra power allowance was needed.

## Check your own installation

- Verify brightness down from 1% reaches 0 and brightness up restores 1%. Use `cat /sys/class/backlight/gmux_backlight/actual_brightness`. Check the lower end of the Display slider separately.
- Confirm the power menu shows Auto, then verify the live profile after unplugging and reconnecting the charger. Keep the keyboard, display and network in ordinary use.
- Check `systemctl --failed` and `systemctl --user --failed`. Confirm both fans respond, audio playback works and the keyboard shortcut changes input once per press.
- Check the kernel log and selector result after each boot or kernel update. Do not force power-off with an active external display.
- Suspend and resume, external display routing, camera use, physical key feel and audible quality require hands-on checks. No forced suspend, battery drain or thermal stress run was performed.
