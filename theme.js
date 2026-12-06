(() => {
  const key = 'signalscope-theme';
  const root = document.documentElement;
  const preference = localStorage.getItem(key) || 'system';
  const media = window.matchMedia('(prefers-color-scheme: dark)');

  const darkThemes = new Set(['dark', 'midnight', 'forest', 'high-contrast']);
  const themeColors = {
    system: media.matches ? '#101512' : '#f6f5f1',
    light: '#f6f5f1',
    dark: '#101512',
    midnight: '#0c1424',
    forest: '#0b1714',
    rose: '#fff6f3',
    'high-contrast': '#000000'
  };

  function applyTheme(value) {
    const resolved = value === 'system' ? (media.matches ? 'dark' : 'light') : darkThemes.has(value) ? 'dark' : 'light';
    root.dataset.theme = resolved;
    root.dataset.palette = value === 'system' ? resolved : value;
    root.dataset.themePreference = value;
    root.style.colorScheme = resolved;
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = value === 'system' ? (media.matches ? themeColors.dark : themeColors.light) : (themeColors[value] || themeColors[resolved]);
    const select = document.getElementById('theme-select');
    if (select && select.value !== value) select.value = value;
  }

  applyTheme(preference);
  document.addEventListener('DOMContentLoaded', () => {
    const select = document.getElementById('theme-select');
    if (select) {
      select.value = preference;
      select.addEventListener('change', () => {
        localStorage.setItem(key, select.value);
        applyTheme(select.value);
      });
    }
    media.addEventListener?.('change', () => {
      if ((localStorage.getItem(key) || 'system') === 'system') applyTheme('system');
    });
  }, { once: true });
})();
