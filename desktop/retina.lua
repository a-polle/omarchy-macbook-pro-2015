-- Keep native scale, animations and the theme. Reduce full-screen copies and blur cost.
hl.config({
  render = { direct_scanout = 2 },
  decoration = {
    blur = {
      enabled = true, size = 3, passes = 1, new_optimizations = true,
      xray = false, noise = 0.0, vibrancy = 0.0, vibrancy_darkness = 0.0, popups = false,
    },
  },
})
