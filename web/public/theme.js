// Applies the theme the person picked (the theme toggle saves it) before the first paint, so a
// dark-theme visitor never sees a flash of light. Without a saved choice the page follows the
// device setting through CSS. A classic script, not a module: modules run after the first paint.
try {
  var theme = localStorage.getItem('glassbowl-theme')
  if (theme === 'light' || theme === 'dark') document.documentElement.dataset.theme = theme
} catch {
  // Storage blocked (a privacy setting): follow the device.
}
