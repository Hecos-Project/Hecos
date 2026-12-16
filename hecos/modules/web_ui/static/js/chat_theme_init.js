// Chat Initial Theme Hydration (extracted from chat.html)
(function () {
  window.setTheme = function (theme, manual) {
    document.body.classList.remove('theme-cyberpunk', 'theme-turquoise', 'theme-pirate', 'theme-elegant', 'theme-light', 'theme-rose', 'theme-solarpunk', 'theme-corporate', 'theme-native');
    if (theme && theme !== 'default') {
      document.body.classList.add('theme-' + theme);
    }
    if (manual) localStorage.setItem('hecos-ui-theme', theme);
  };

  var autoTheme = localStorage.getItem('hecos-ui-auto-theme') === 'true';
  var savedTheme = localStorage.getItem('hecos-ui-theme') || 'cyberpunk';

  function applyAutoTheme() {
    window.setTheme('native', false);
  }

  if (autoTheme) {
    applyAutoTheme();
  } else {
    window.setTheme(savedTheme, false);
  }

  // Explicit listener in case we want to support non-CSS themes for Auto in the future,
  // though currently 'native' handles transitions purely in CSS.
  window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', function (e) {
    if (localStorage.getItem('hecos-ui-auto-theme') === 'true') {
      applyAutoTheme();
    }
  });

})();
