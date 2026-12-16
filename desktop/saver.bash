if [[ -n ${WAYLAND_DISPLAY:-} && -x $HOME/.local/lib/mbp15-launch-screensaver ]]; then
  hash -p "$HOME/.local/lib/mbp15-launch-screensaver" omarchy-launch-screensaver
fi
