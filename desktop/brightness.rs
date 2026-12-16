//! gmux brightness keys for MacBookPro11,5. External outputs stay with Omarchy.
use std::{env, fs, io, path::PathBuf, process::Command};

const SYS: &str = "/sys/class/backlight/gmux_backlight";

fn level(raw: u32, max: u32) -> u32 {
    (raw * 100 + max / 2) / max
}

fn target(action: &str, current: u32) -> Option<u32> {
    Some(match action {
        "up" => (current + if current < 5 { 1 } else { 5 }).min(100),
        "down" => current.saturating_sub(if current <= 5 { 1 } else { 5 }),
        "fine-up" => (current + 1).min(100),
        "fine-down" => current.saturating_sub(1),
        "off" => 0,
        "max" => 100,
        _ => return None,
    })
}

fn read(name: &str) -> io::Result<u32> {
    fs::read_to_string(format!("{SYS}/{name}"))?
        .trim()
        .parse()
        .map_err(|_| io::Error::other("Invalid backlight reading"))
}

fn main() -> io::Result<()> {
    let action = env::args().nth(1).unwrap_or_default();
    let stock = match action.as_str() {
        "up" => "+5%",
        "down" => "5%-",
        "fine-up" => "+1%",
        "fine-down" => "1%-",
        "off" => "1%",
        "max" => "100%",
        _ => {
            return Err(io::Error::other(
                "Expected up, down, fine-up, fine-down, off or max",
            ))
        }
    };
    let focused = Command::new("omarchy-hyprland-monitor-focused").output()?;
    if !focused.status.success() || !focused.stdout.starts_with(b"eDP-") {
        return Command::new("omarchy-brightness-display")
            .arg(stock)
            .status()?
            .success()
            .then_some(())
            .ok_or_else(|| io::Error::other("Display selection failed"));
    }
    if fs::read_to_string("/sys/class/dmi/id/product_name")?.trim() != "MacBookPro11,5" {
        return Err(io::Error::other("Unexpected model"));
    }
    let dir = env::var_os("XDG_RUNTIME_DIR")
        .ok_or_else(|| io::Error::other("Missing runtime directory"))?;
    let lock = fs::File::options()
        .create(true)
        .truncate(false)
        .write(true)
        .open(PathBuf::from(dir).join("omarchy-brightness-display.lock"))?;
    match lock.try_lock() {
        Err(fs::TryLockError::WouldBlock) => return Ok(()),
        Err(fs::TryLockError::Error(e)) => return Err(e),
        Ok(()) => {}
    }
    let max = read("max_brightness")?;
    let raw = read("brightness")?;
    if !(100..=65535).contains(&max) || raw > max {
        return Err(io::Error::other("Backlight range changed"));
    }
    let next = target(&action, level(raw, max)).unwrap();
    let value = (next * max + 50) / 100;
    if raw != value
        && !Command::new("/usr/bin/brightnessctl")
            .args(["-q", "-d", "gmux_backlight", "set", &value.to_string()])
            .status()?
            .success()
    {
        return Err(io::Error::other("Backlight write failed"));
    }
    let actual = level(read("brightness")?, max);
    drop(lock);
    if env::args().nth(2).as_deref() != Some("--quiet") {
        let _ = Command::new("omarchy-osd")
            .args(["-i", "brightness", "-p", &actual.to_string()])
            .status();
    }
    Ok(())
}

#[test]
fn all_gmux_levels() {
    for raw in 0..=1023 {
        let p = level(raw, 1023);
        for op in ["up", "down", "fine-up", "fine-down", "off", "max"] {
            let n = target(op, p).unwrap();
            assert!(n <= 100);
            assert_eq!(level((n * 1023 + 50) / 100, 1023), n);
        }
    }
    assert_eq!(target("down", 1), Some(0));
    assert_eq!(target("down", 0), Some(0));
    assert_eq!(target("up", 0), Some(1));
    assert_eq!(target("fine-up", 0), Some(1));
    assert_eq!(target("up", 5), Some(10));
    assert_eq!(target("down", 5), Some(4));
    assert_eq!(target("down", 6), Some(1));
    assert_eq!(target("bad", 1), None);
}
