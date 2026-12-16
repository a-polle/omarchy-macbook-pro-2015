-- Built-in display only. Ctrl plus the same keys still controls the keyboard.
do
  local function key(chord, label, action)
    o.rebind(chord, label, '"$HOME/.local/bin/mbp15-brightness" ' .. action, { locked = true, repeating = true })
  end
  key("XF86MonBrightnessDown", "Brightness down to zero", "down")
  key("XF86MonBrightnessUp", "Brightness up from zero", "up")
  key("ALT + XF86MonBrightnessDown", "Brightness down precisely", "fine-down")
  key("ALT + XF86MonBrightnessUp", "Brightness up precisely", "fine-up")
  key("SHIFT + XF86MonBrightnessDown", "Backlight off", "off")
  key("SHIFT + XF86MonBrightnessUp", "Brightness maximum", "max")
end
