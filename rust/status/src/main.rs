//! Lightweight hardware status watcher for Omarchy bar widgets.
//!
//! `omarchy-hw-status --watch [secs]` runs as a single resident process and
//! emits one JSON line per interval with `mode`, `fan`, `cpu`, and `mem`
//! readings, avoiding periodic shell or Python forks.
//! `omarchy-hw-status mode|fan|cpu|mem|disk|batt` prints one JSON object.

use std::fs;
use std::io::{self, Write};
use std::path::Path;
use std::process::Command;
use std::thread::sleep;
use std::time::{Duration, SystemTime};

#[derive(Debug, Clone, PartialEq, Eq)]
struct Reading {
    text: String,
    tooltip: String,
    class: &'static str,
}

impl Reading {
    fn new(text: String, tooltip: String, class: &'static str) -> Self {
        Self {
            text,
            tooltip,
            class,
        }
    }

    fn json(&self) -> String {
        format!(
            "{{\"text\": {}, \"tooltip\": {}, \"class\": {}}}",
            quote(&self.text),
            quote(&self.tooltip),
            quote(self.class)
        )
    }
}

fn quote(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + 2);
    out.push('"');
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

fn read(path: &str) -> Option<String> {
    fs::read_to_string(path).ok().map(|s| s.trim().to_string())
}

fn read_int(path: &str) -> Option<i64> {
    read(path)?.parse().ok()
}

/// Round halves to the nearest even integer (matching Python's round()).
fn round_even(x: f64) -> i64 {
    let r = x.round();
    if (x - x.trunc()).abs() == 0.5 && (r as i64) % 2 != 0 {
        (r - x.signum()) as i64
    } else {
        r as i64
    }
}

fn dir_entries(dir: &str) -> Vec<String> {
    let mut v: Vec<String> = fs::read_dir(dir)
        .map(|it| {
            it.filter_map(|e| e.ok())
                .map(|e| e.path().to_string_lossy().into_owned())
                .collect()
        })
        .unwrap_or_default();
    v.sort();
    v
}

// --- power mode ------------------------------------------------------------

fn ac_online() -> bool {
    for entry in dir_entries("/sys/class/power_supply") {
        let name = Path::new(&entry)
            .file_name()
            .and_then(|s| s.to_str())
            .unwrap_or("");
        if (name.starts_with("ADP") || name.starts_with("AC"))
            && read(&format!("{entry}/online")).as_deref() == Some("1")
        {
            return true;
        }
    }
    false
}

fn parse_ppd_state_ini(raw: &str) -> Option<String> {
    let mut in_state = false;
    for line in raw.lines() {
        let line = line.trim();
        if line.starts_with('[') && line.ends_with(']') {
            in_state = line == "[State]";
            continue;
        }
        if in_state {
            if let Some(val) = line.strip_prefix("Profile=") {
                let val = val.trim();
                if !val.is_empty() {
                    return Some(val.to_string());
                }
            }
        }
    }
    None
}

fn read_ppd_profile() -> Option<String> {
    if let Some(raw) = read("/var/lib/power-profiles-daemon/state.ini") {
        if let Some(profile) = parse_ppd_state_ini(&raw) {
            return Some(profile);
        }
    }
    if let Some(profile) = read("/sys/firmware/acpi/platform_profile") {
        if !profile.is_empty() {
            return Some(profile);
        }
    }
    Command::new("powerprofilesctl")
        .arg("get")
        .output()
        .ok()
        .filter(|o| o.status.success())
        .map(|o| String::from_utf8_lossy(&o.stdout).trim().to_string())
        .filter(|s| !s.is_empty())
}

// The Pro has a dedicated profile controller. Read the limits it actually
// applied, including during a charger transition, without launching a helper.
fn pro_mode(sustained: i64, burst: i64) -> Option<&'static str> {
    match (sustained, burst) {
        (15_000_000, 25_000_000) => Some("saver"),
        (20_000_000, 25_000_000) => Some("balanced"),
        (25_000_000, 30_000_000) => Some("performance"),
        _ => None,
    }
}

fn mode_from_file(path: &str, helper_cmd: &str) -> Reading {
    const RAPL: &str = "/sys/class/powercap/intel-rapl:0";
    let pinned = read(path).unwrap_or_else(|| "auto".into());
    let pl1 = read_int(&format!("{RAPL}/constraint_0_power_limit_uw"));
    let pl2 = read_int(&format!("{RAPL}/constraint_1_power_limit_uw"));
    let nt = read("/sys/devices/system/cpu/intel_pstate/no_turbo");
    let (Some(pl1), Some(pl2), Some(nt)) = (pl1, pl2, nt) else {
        return Reading::new(
            "PWR ?".into(),
            format!("{helper_cmd} not available"),
            "unknown",
        );
    };
    let eff = if helper_cmd == "mbp-power" {
        let Some(active) = pro_mode(pl1, pl2) else {
            return Reading::new(
                "PWR ?".into(),
                format!("Unrecognized limits {pl1} / {pl2} µW ({pinned})"),
                "unknown",
            );
        };
        active
    } else if pinned == "auto" {
        if ac_online() {
            "performance"
        } else {
            "saver"
        }
    } else {
        pinned.as_str()
    };
    let turbo = if nt == "0" { "on" } else { "off" };
    let (tag, class) = match eff {
        "saver" | "power-saver" => ("Saver", "saver"),
        "balanced" => ("Balanced", "balanced"),
        _ => ("Performance", "performance"),
    };
    let how = if pinned == "auto" {
        "auto".into()
    } else if pinned == eff {
        "pinned".into()
    } else {
        format!("requested {pinned}")
    };
    let tip = format!(
        "Power mode: {eff} ({how})\n{} W sustained, {} W burst, turbo {turbo}\nClick to cycle Saver \u{2192} Balanced \u{2192} Performance\n`{helper_cmd} auto` follows the charger",
        pl1 / 1_000_000,
        pl2 / 1_000_000
    );
    Reading::new(tag.into(), tip, class)
}

fn mode() -> Reading {
    // Support custom RAPL power-mode files first, then power-profiles-daemon.
    if let Ok(custom) = std::env::var("OMARCHY_POWER_MODE_FILE") {
        if Path::new(&custom).exists() {
            return mode_from_file(&custom, "power-mode");
        }
    }
    if Path::new("/etc/mba-power.mode").exists() {
        return mode_from_file("/etc/mba-power.mode", "mba-power");
    }
    if Path::new("/etc/mbp-power.mode").exists() {
        return mode_from_file("/etc/mbp-power.mode", "mbp-power");
    }

    let Some(eff) = read_ppd_profile() else {
        return Reading::new(
            "PWR ?".into(),
            "power-profiles-daemon not available".into(),
            "unknown",
        );
    };
    let (tag, class) = match eff.as_str() {
        "power-saver" | "low-power" => ("Saver", "saver"),
        "balanced" => ("Balanced", "balanced"),
        _ => ("Performance", "performance"),
    };
    let cap = match read_int("/sys/class/powercap/intel-rapl:0/constraint_0_power_limit_uw") {
        Some(pl1) if pl1 > 0 => format!("\nPL1 {} W (cpu-perf-cap)", pl1 / 1_000_000),
        _ => String::new(),
    };
    let tip = format!(
        "Power profile: {eff}{cap}\nClick to cycle Saver \u{2192} Balanced \u{2192} Performance"
    );
    Reading::new(tag.into(), tip, class)
}

// --- fan and temperature ---------------------------------------------------

fn fresh_ec_fan(path: &str) -> String {
    let Ok(meta) = fs::metadata(path) else {
        return "unavailable".to_string();
    };
    let fresh = meta
        .modified()
        .ok()
        .and_then(|mtime| {
            let now = SystemTime::now();
            now.duration_since(mtime)
                .or_else(|_| mtime.duration_since(now))
                .ok()
        })
        .is_some_and(|age| age.as_secs() <= 15);
    if !fresh {
        return "unavailable".to_string();
    }
    match read_int(path) {
        Some(v) if (0..=20_000).contains(&v) => format!("{v} rpm"),
        _ => "unavailable".to_string(),
    }
}

fn read_hwmon_fans(hwmon_dir: &str) -> Vec<i64> {
    let mut vals = Vec::new();
    for entry in dir_entries(hwmon_dir) {
        let name = Path::new(&entry)
            .file_name()
            .and_then(|s| s.to_str())
            .unwrap_or("");
        if name.starts_with("fan") && name.ends_with("_input") {
            if let Some(v) = read_int(&entry) {
                vals.push(v);
            }
        }
    }
    vals
}

fn fan() -> Reading {
    let mut temp: Option<i64> = None;
    let mut apple_fans: Vec<i64> = Vec::new();
    let has_ec = Path::new("/run/huawei-fan").is_dir();
    let mut generic_dirs = Vec::new();

    for dev in dir_entries("/sys/class/hwmon") {
        match read(&format!("{dev}/name")).as_deref() {
            Some("coretemp" | "k10temp" | "zenpower") => {
                if temp.is_none() {
                    if let Some(v) = read_int(&format!("{dev}/temp1_input")) {
                        temp = Some(round_even(v as f64 / 1000.0));
                    }
                }
            }
            Some("applesmc") if !has_ec => {
                apple_fans.extend(read_hwmon_fans(&dev));
            }
            _ if !has_ec => generic_dirs.push(dev),
            _ => {}
        }
    }

    let text = temp.map_or("--".to_string(), |t| format!("{t}\u{00B0}C"));
    let class = match temp {
        Some(t) if t >= 85 => "hot",
        Some(t) if t >= 75 => "warm",
        _ => "",
    };
    let temp_str = temp.map_or("--".to_string(), |t| t.to_string());

    let fan_line = if has_ec {
        format!(
            "fan1 {}, fan2 {}",
            fresh_ec_fan("/run/huawei-fan/fan1_input"),
            fresh_ec_fan("/run/huawei-fan/fan2_input")
        )
    } else if !apple_fans.is_empty() {
        let joined: Vec<String> = apple_fans.iter().map(|v| v.to_string()).collect();
        format!("Fan {} rpm", joined.join(" / "))
    } else if let Some(generic_fans) = generic_dirs
        .iter()
        .map(|d| read_hwmon_fans(d))
        .find(|fans| !fans.is_empty())
    {
        let joined: Vec<String> = generic_fans.iter().map(|v| v.to_string()).collect();
        format!("Fan {} rpm", joined.join(" / "))
    } else {
        "Fan -- rpm".to_string()
    };

    Reading::new(
        text,
        format!("CPU package {temp_str} \u{00B0}C\n{fan_line}"),
        class,
    )
}

// --- memory ----------------------------------------------------------------

fn parse_meminfo(raw: &str) -> (i64, i64, i64, i64) {
    let mut total = 0i64;
    let mut avail = 0i64;
    let mut swap_total = 0i64;
    let mut swap_free = 0i64;
    for line in raw.lines() {
        let Some((k, rest)) = line.split_once(':') else {
            continue;
        };
        let Some(val) = rest.split_whitespace().next().and_then(|s| s.parse().ok()) else {
            continue;
        };
        match k {
            "MemTotal" => total = val,
            "MemAvailable" => avail = val,
            "SwapTotal" => swap_total = val,
            "SwapFree" => swap_free = val,
            _ => {}
        }
    }
    (total, avail, swap_total, swap_free)
}

fn mem() -> Reading {
    let raw = read("/proc/meminfo").unwrap_or_default();
    let (total, avail, swap_total, swap_free) = parse_meminfo(&raw);
    let used = (total - avail) as f64 / 1_048_576.0;
    let total_gib = total as f64 / 1_048_576.0;
    let swap = (swap_total - swap_free).max(0) as f64 / 1_048_576.0;
    let pct = if total > 0 {
        round_even(100.0 * (total - avail) as f64 / total as f64)
    } else {
        0
    };
    let class = if pct >= 90 {
        "hot"
    } else if pct >= 75 {
        "warm"
    } else {
        ""
    };
    Reading::new(
        format!("{used:.1}/{total_gib:.1} GB"),
        format!("RAM used {used:.1} of {total_gib:.1} GiB ({pct}%)\nswap used {swap:.1} GiB"),
        class,
    )
}

// --- cpu -------------------------------------------------------------------

fn cpu_snap() -> (u64, u64) {
    use std::io::Read;
    let mut buf = [0u8; 512];
    let Ok(n) = fs::File::open("/proc/stat").and_then(|mut f| f.read(&mut buf)) else {
        return (0, 0);
    };
    cpu_counters(std::str::from_utf8(&buf[..n]).unwrap_or_default())
}

fn cpu_counters(stat: &str) -> (u64, u64) {
    let mut fields = stat
        .lines()
        .next()
        .unwrap_or_default()
        .split_ascii_whitespace();
    if fields.next() != Some("cpu") {
        return (0, 0);
    }
    // guest and guest_nice are already included in user and nice.
    let mut ticks = [0u64; 8];
    for (slot, raw) in ticks.iter_mut().zip(fields) {
        let Ok(value) = raw.parse::<u64>() else {
            return (0, 0);
        };
        *slot = value;
    }
    (ticks.iter().sum(), ticks[3] + ticks[4])
}

fn cpu(prev: (u64, u64), now: (u64, u64)) -> Reading {
    let dt = now.0.saturating_sub(prev.0);
    let di = now.1.saturating_sub(prev.1);
    let pct = if prev.0 > 0 && dt > 0 {
        round_even(100.0 * (1.0 - di.min(dt) as f64 / dt as f64))
    } else {
        0
    };
    let mut freqs = Vec::new();
    for entry in dir_entries("/sys/devices/system/cpu") {
        let name = Path::new(&entry)
            .file_name()
            .and_then(|s| s.to_str())
            .unwrap_or("");
        if name.starts_with("cpu")
            && name.len() > 3
            && name[3..].bytes().all(|b| b.is_ascii_digit())
        {
            if let Some(khz) = read_int(&format!("{entry}/cpufreq/scaling_cur_freq")) {
                freqs.push(khz as f64);
            }
        }
    }
    let ghz = if freqs.is_empty() {
        0.0
    } else {
        freqs.iter().sum::<f64>() / freqs.len() as f64 / 1e6
    };
    let loadavg = read("/proc/loadavg").unwrap_or_else(|| "0 0 0".into());
    let load: Vec<&str> = loadavg.split_whitespace().take(3).collect();
    let class = if pct >= 90 {
        "hot"
    } else if pct >= 70 {
        "warm"
    } else {
        ""
    };
    Reading::new(
        format!("{pct}%"),
        format!(
            "CPU {ghz:.2} GHz average, {pct}% used\nload {} on {} threads",
            load.join(" "),
            freqs.len()
        ),
        class,
    )
}

// --- disk ------------------------------------------------------------------

fn disk() -> Reading {
    let mut st: libc::statvfs = unsafe { std::mem::zeroed() };
    let ok = unsafe { libc::statvfs(c"/".as_ptr(), &mut st) } == 0;
    if !ok {
        return Reading::new("--".into(), "Storage not readable".into(), "");
    }
    let frsize = st.f_frsize as f64;
    let total = st.f_blocks as f64 * frsize;
    let free = st.f_bavail as f64 * frsize;
    let used = (st.f_blocks.saturating_sub(st.f_bfree)) as f64 * frsize;
    let pct = if total > 0.0 {
        round_even(100.0 * used / total)
    } else {
        0
    };
    let gib = 1_073_741_824.0;
    let class = if pct >= 90 {
        "hot"
    } else if pct >= 80 {
        "warm"
    } else {
        ""
    };
    Reading::new(
        format!("{pct}%"),
        format!(
            "Storage used {} of {} GiB ({pct}%)\n{} GiB free on /",
            round_even(used / gib),
            round_even(total / gib),
            round_even(free / gib)
        ),
        class,
    )
}

// --- battery ---------------------------------------------------------------

fn find_battery_dir() -> Option<String> {
    for entry in dir_entries("/sys/class/power_supply") {
        let name = Path::new(&entry)
            .file_name()
            .and_then(|s| s.to_str())
            .unwrap_or("");
        if name.starts_with("BAT") {
            return Some(entry);
        }
    }
    None
}

fn batt() -> Reading {
    let Some(base) = find_battery_dir() else {
        return Reading::new("--".into(), "No battery found".into(), "");
    };
    let status = read(&format!("{base}/status")).unwrap_or_else(|| "Unknown".into());
    let Some(cap) = read_int(&format!("{base}/capacity")).filter(|c| *c >= 0) else {
        return Reading::new("--".into(), "No battery found".into(), "");
    };
    battery_reading(
        &status,
        cap,
        read_int(&format!("{base}/current_now")),
        read_int(&format!("{base}/charge_now")),
        read_int(&format!("{base}/charge_full")),
        read_int(&format!("{base}/charge_control_end_threshold")),
        read("/sys/class/dmi/id/product_name").as_deref() == Some("MacBookPro11,5"),
    )
}

fn battery_reading(
    status: &str,
    raw: i64,
    current: Option<i64>,
    now: Option<i64>,
    full: Option<i64>,
    limit: Option<i64>,
    pro: bool,
) -> Reading {
    let cur = current.and_then(i64::checked_abs).filter(|v| *v > 0);
    let now = now.filter(|v| *v >= 0);
    let full = full.filter(|v| *v > 0);
    let limit = limit.filter(|v| (1..100).contains(v));
    // On this Mac the SBS driver reads register 0x0e, which uses design
    // capacity. Use the current full charge as the denominator, as UPower does.
    let cap = match (pro, now, full) {
        (true, Some(n), Some(f)) => round_even(100.0 * n as f64 / f as f64),
        _ => raw,
    }
    .clamp(0, 100);
    let mut eta = String::new();
    if let (Some(c), Some(now)) = (cur, now) {
        if status == "Discharging" {
            eta = format!("{:.1} h left", now as f64 / c as f64);
        } else if status == "Charging" {
            if let Some(full) = full {
                let target = limit.unwrap_or(100);
                let remaining = full as f64 * (target as f64 / 100.0) - now as f64;
                if remaining > 0.0 && cap < target {
                    let minutes = (60.0 * remaining / c as f64).ceil() as i64;
                    eta = format!("about {minutes} min to {target}% at the current rate");
                }
            }
        }
    }
    let icon = if status == "Charging" {
        '\u{F0084}'
    } else if cap <= 15 {
        '\u{F0083}'
    } else {
        '\u{F0079}'
    };
    let mut tip = format!("Battery {cap}% ({})", status.to_lowercase());
    if !eta.is_empty() {
        tip.push_str(&format!(", {eta}"));
    }
    if let Some(lim) = limit {
        tip.push_str(&format!("\nCharge limit {lim}%"));
    }
    if pro && now.is_some() && full.is_some() && raw.abs_diff(cap) >= 2 {
        tip.push_str(&format!("\nKernel gauge {raw}%"));
    }
    let class = if cap <= 15 && status == "Discharging" {
        "hot"
    } else {
        ""
    };
    Reading::new(format!("{icon} {cap}%"), tip, class)
}

// --- main ------------------------------------------------------------------

fn watch(secs: u64) -> io::Result<()> {
    let out = io::stdout();
    let mut prev = cpu_snap();
    sleep(Duration::from_millis(250));
    loop {
        let now = cpu_snap();
        let line = format!(
            "{{\"mode\": {}, \"fan\": {}, \"cpu\": {}, \"mem\": {}}}\n",
            mode().json(),
            fan().json(),
            cpu(prev, now).json(),
            mem().json()
        );
        prev = now;
        let mut lock = out.lock();
        lock.write_all(line.as_bytes())?;
        lock.flush()?;
        drop(lock);
        sleep(Duration::from_secs(secs));
    }
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let arg = args.first().map(String::as_str).unwrap_or("");
    let reading = match arg {
        "--watch" => {
            let secs = args
                .get(1)
                .and_then(|s| s.parse().ok())
                .filter(|s| *s > 0)
                .unwrap_or(5);
            let _ = watch(secs);
            return;
        }
        "mode" => mode(),
        "fan" => fan(),
        "mem" => mem(),
        "cpu" => {
            let a = cpu_snap();
            sleep(Duration::from_millis(250));
            cpu(a, cpu_snap())
        }
        "disk" => disk(),
        "batt" => batt(),
        _ => Reading::new(
            "?".into(),
            "usage: mode|fan|mem|cpu|disk|batt, or --watch [secs]".into(),
            "",
        ),
    };
    println!("{}", reading.json());
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn pro_shows_relative_capacity_and_time_to_the_limit() {
        let r = battery_reading(
            "Charging",
            83,
            Some(2_900_000),
            Some(7_384_000),
            Some(9_927_000),
            Some(80),
            true,
        );
        assert!(r.text.ends_with("74%"));
        assert!(r.tooltip.contains("12 min to 80%"));
        assert!(r.tooltip.contains("Kernel gauge 83%"));
        assert!(!r.tooltip.contains("full"));
    }

    #[test]
    fn charge_limit_avoids_bogus_estimates() {
        for n in [7_940_000, 7_948_000, 10_000_000] {
            let r = battery_reading(
                "Charging",
                90,
                Some(20_000),
                Some(n),
                Some(9_927_000),
                Some(80),
                true,
            );
            assert!(!r.tooltip.contains("min to"));
        }
    }

    #[test]
    fn fallback_gauges_and_discharge() {
        let missing = battery_reading("Charging", 30, Some(0), Some(1000), Some(0), None, true);
        assert!(missing.text.ends_with("30%"));
        assert!(!missing.tooltip.contains("min to"));
        let other = battery_reading(
            "Discharging",
            16,
            Some(-500),
            Some(1000),
            Some(10000),
            None,
            false,
        );
        assert!(other.text.ends_with("16%"));
        let low = battery_reading(
            "Discharging",
            16,
            Some(-500),
            Some(1000),
            Some(10000),
            None,
            true,
        );
        assert!(low.text.ends_with("10%"));
        assert_eq!(low.class, "hot");
        assert!(low.tooltip.contains("2.0 h left"));
    }

    #[test]
    fn pro_reads_effective_power_limits() {
        assert_eq!(pro_mode(20_000_000, 25_000_000), Some("balanced"));
        assert_eq!(pro_mode(15_000_000, 25_000_000), Some("saver"));
        assert_eq!(pro_mode(25_000_000, 30_000_000), Some("performance"));
        assert_eq!(pro_mode(20_000_000, 30_000_000), None);
        assert_eq!(pro_mode(0, 0), None);
    }

    #[test]
    fn parses_ppd_state_ini() {
        let ini = "[State]\nbattery_aware=false\nProfile=balanced\n\n[Actions]\nProfile=wrong\n";
        assert_eq!(parse_ppd_state_ini(ini).as_deref(), Some("balanced"));
    }

    #[test]
    fn parses_meminfo_fields() {
        let raw = "MemTotal:       16384000 kB\nMemFree:         1000000 kB\nMemAvailable:    8192000 kB\nSwapTotal:       4194304 kB\nSwapFree:        3145728 kB\n";
        assert_eq!(parse_meminfo(raw), (16384000, 8192000, 4194304, 3145728));
    }

    #[test]
    fn json_escapes_quotes_and_newlines() {
        let r = Reading::new("45°C".into(), "line1\n\"quoted\"".into(), "warm");
        assert_eq!(
            r.json(),
            "{\"text\": \"45°C\", \"tooltip\": \"line1\\n\\\"quoted\\\"\", \"class\": \"warm\"}"
        );
    }

    #[test]
    fn round_even_matches_python() {
        assert_eq!(round_even(2.5), 2);
        assert_eq!(round_even(3.5), 4);
        assert_eq!(round_even(49.4), 49);
    }
}

#[cfg(test)]
mod counter_tests {
    use super::cpu_counters;

    #[test]
    fn counts_guest_time_once() {
        assert_eq!(
            cpu_counters("cpu 100 50 25 200 15 2 5 3 14 7\ncpu0 8 9"),
            (400, 215)
        );
        assert_eq!(cpu_counters("cpu 20 10 10 60"), (100, 60));
        assert_eq!(cpu_counters("cpu0 50 50 70 70"), (0, 0));
        assert_eq!(cpu_counters("cpu 1 x 9 8"), (0, 0));
    }
}
