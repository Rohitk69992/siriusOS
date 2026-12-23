(function () {
  try {
    var saved = localStorage.getItem('siriusos.theme');
    var resolved =
      saved === 'light'
        ? 'light'
        : saved === 'system' && window.matchMedia && window.matchMedia('(prefers-color-scheme: light)').matches
          ? 'light'
          : 'dark';
    var root = document.documentElement;
    root.classList.remove('dark', 'light');
    root.classList.add(resolved);
    root.setAttribute('data-theme', resolved);
    var vm = localStorage.getItem('siriusos.visual_mode');
    if (vm === 'focus' || vm === 'celestial' || vm === 'immersive') {
      root.setAttribute('data-visual-mode', vm);
    }
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute('content', resolved === 'light' ? '#EFF2F8' : '#080A10');
  } catch (e) {}
})();
