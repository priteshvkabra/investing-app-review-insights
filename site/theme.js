// Runs before the page paints, so a saved Light or Dark choice never flashes the wrong theme.
try {
  var saved = localStorage.getItem('theme');
  if (saved === 'light' || saved === 'dark') document.documentElement.dataset.theme = saved;
} catch (e) { }
