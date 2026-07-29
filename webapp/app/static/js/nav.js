(function () {
  const toggle = document.getElementById('nav-toggle');
  const drawer = document.getElementById('nav-drawer');
  if (!toggle || !drawer) return;
  toggle.addEventListener('click', () => drawer.classList.toggle('open'));
  document.addEventListener('click', (e) => {
    if (window.innerWidth > 900) return;
    if (!drawer.classList.contains('open')) return;
    if (drawer.contains(e.target) || e.target === toggle) return;
    drawer.classList.remove('open');
  });
})();
