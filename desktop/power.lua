do
  local toggle = '"$HOME/.local/bin/mbp15-power-toggle"'
  o.rebind("SUPER + XF86LaunchB", "Cycle power mode", toggle)
  o.rebind("SUPER + F4", "Cycle power mode", toggle)
end
