#!/usr/bin/bash
# Keep the firmware-selected Intel display on MacBookPro11,5.
# The switch can appear before the Radeon display driver finishes probing.
set -u
PATH=/usr/bin
intel=0000:00:02.0
amd=0000:01:00.0
switch=/sys/kernel/debug/vgaswitcheroo/switch

skip() { printf 'Unchanged. %s\n' "$*"; exit 0; }
fail() { printf 'GPU power could not be verified. %s\n' "$*" >&2; exit 1; }

healthy() {
  local taint
  # A kernel fault can strand the switch mutex. Even reading it can hang.
  read -r taint < /proc/sys/kernel/tainted && [[ $taint =~ ^[0-9]+$ ]] && (( !(taint & 128) ))
}

card_for() {
  local id=$1 driver=$2 vendor=$3 device=$4 path target
  path=/sys/bus/pci/devices/$id
  [[ $(<"$path/vendor") == "$vendor" && $(<"$path/device") == "$device" ]] || return 1
  [[ $(readlink -e "$path/driver") == "/sys/bus/pci/drivers/$driver" ]] || return 1
  [[ $(<"/sys/module/$driver/initstate") == live ]] || return 1
  target=$(readlink -e "/dev/dri/by-path/pci-$id-card") || return 1
  [[ $target =~ ^/dev/dri/card[0-9]+$ && -c $target ]] || return 1
  [[ $(readlink -e "/sys/class/drm/${target##*/}/device") == "$(readlink -e "$path")" ]] || return 1
  printf '%s\n' "${target##*/}"
}

ready() {
  local lines
  igd=$(card_for "$intel" i915 0x8086 0x0d26) || return 1
  dis=$(card_for "$amd" radeon 0x1002 0x6821) || return 1
  lines=$(dmesg --kernel --notime --color=never | grep -E '\[drm\] Initialized (radeon|i915) |radeon.*drm_WARN_ON') || return 1
  [[ $lines != *drm_WARN_ON* &&
     $lines == *"Initialized i915 "*" for $intel on minor ${igd#card}"* &&
     $lines == *"Initialized radeon "*" for $amd on minor ${dis#card}"* &&
     -w $switch && -r $switch ]]
}

display_ok() {
  local f panel=0 count=0 status enabled
  reason='Unexpected firmware display selection.'
  [[ $(<"/sys/bus/pci/devices/$intel/boot_vga") == 1 &&
     $(<"/sys/bus/pci/devices/$amd/boot_vga") == 0 ]] || return 1
  reason='Intel panel is not connected and enabled yet.'
  for f in /sys/class/drm/"$igd"-eDP-*/status; do
    if [[ -r $f && $(<"$f") == connected && $(<"${f%/*}/enabled") == enabled ]]; then panel=1; fi
  done
  (( panel )) || return 1
  for f in /sys/class/drm/"$dis"-*/status; do
    reason="Waiting for $f."
    [[ -r $f && -r ${f%/*}/enabled ]] || return 1
    status=$(<"$f")
    enabled=$(<"${f%/*}/enabled")
    reason="$f is $status and $enabled."
    [[ $status == disconnected && $enabled == disabled ]] || return 1
    count=$((count + 1))
  done
  # This model exposes eDP, two DisplayPort outputs and HDMI on the Radeon.
  reason="Found $count Radeon outputs, expected four."
  (( count == 4 ))
}

wait_for_display() {
  local i stable=0
  for ((i=0; i<=10; i++)); do
    healthy || fail 'Kernel fault while waiting for display detection.'
    if display_ok; then
      if (( stable )); then
        printf 'Intel panel and four inactive Radeon outputs confirmed at sample %d.\n' "$((i+1))"
        return 0
      fi
      stable=1
      reason='Waiting for a second matching display sample.'
    else
      stable=0
      if (( i == 0 )); then printf 'Display detection pending. %s\n' "$reason"; fi
    fi
    if (( i < 10 )); then sleep 0.2 || return 1; fi
  done
  return 1
}

gpu_state() {
  local line state='' selected=0
  healthy || return 1
  while IFS= read -r line; do
    case "$line" in
      *":IGD:+:Pwr:$intel") selected=$((selected + 1)) ;;
      *":DIS: :"*":$amd")
        [[ -z $state ]] || return 1
        state=${line%:"$amd"}
        state=${state##*:} ;;
    esac
  done < "$switch" || return 1
  [[ $selected == 1 && -n $state ]] || return 1
  printf '%s\n' "$state"
}

power_off() { printf '%s' OFF > "$switch"; }

case "${1:---check}" in
  --check|--apply-at-boot) ;;
  *) printf 'Usage: %s [--check|--apply-at-boot]\n' "$0" >&2; exit 2 ;;
esac
[[ $(</sys/class/dmi/id/product_name) == 'MacBookPro11,5' ]] || skip 'Unexpected model.'
[[ " $(</proc/cmdline) " != *" mbp_gpu_mode=discrete "* ]] || skip 'Rescue boot requested.'
healthy || fail 'The kernel already reported a fault. Leave the switch alone.'
udevadm wait --timeout=4 --initialized=yes "/dev/dri/by-path/pci-$intel-card" \
  "/dev/dri/by-path/pci-$amd-card" || fail 'Graphics device nodes unavailable.'
deadline=$((SECONDS + 5))
until ready; do
  (( SECONDS < deadline )) || fail 'Driver initialization was not confirmed.'
  sleep 0.1
done
printf 'Both drivers initialized. Intel %s and Radeon %s.\n' "$igd" "$dis"
# The asynchronous connector probe may finish after the DRM initialization log.
wait_for_display || skip "$reason"
ready && healthy || fail 'Driver readiness changed during display detection.'
[[ ${1:---check} == --apply-at-boot ]] || skip 'Preflight only.'
# This job precedes the login manager. Never switch during a running desktop.
login=$(systemctl show greetd.service -p ActiveState --value) || fail 'Cannot confirm login state.'
[[ $login == inactive ]] || skip 'The login manager has already started.'
state=$(gpu_state) || fail 'Unexpected graphics switch state.'
case "$state" in
  Off|DynOff) skip 'Radeon already off.' ;;
  Pwr) ;;
  *) skip "Radeon power is $state." ;;
esac
if ! healthy || ! display_ok; then fail 'State changed during startup.'; fi
power_off || fail 'Radeon power-down request failed.'
state=$(gpu_state) || fail 'Could not read back the final state.'
[[ $state == Off || $state == DynOff ]] || fail "Radeon still reports $state."
printf 'Intel panel retained. Radeon confirmed %s.\n' "$state"
