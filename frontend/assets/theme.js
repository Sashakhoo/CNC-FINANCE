/* Appearance (light by default, remembered per browser) and the sidebar
   drawer on small screens. Load in <head> so the theme is set before paint. */
(function(){
  'use strict';
  const KEY = 'cnc-theme', root = document.documentElement;
  const read = () => { try { return localStorage.getItem(KEY) === 'dark' ? 'dark' : 'light'; } catch(_){ return 'light'; } };
  function apply(t){
    root.dataset.theme = t;
    const m = document.querySelector('meta[name="theme-color"]'); if(m) m.content = t === 'dark' ? '#061D15' : '#10372A';
    document.querySelectorAll('[data-theme-toggle]').forEach(b => { b.textContent = t === 'dark' ? 'Light mode' : 'Dark mode'; });
  }
  apply(read());
  window.addEventListener('storage', e => { if(e.key === KEY) apply(read()); });
  document.addEventListener('DOMContentLoaded', () => {
    apply(read());
    const btn = document.querySelector('[data-nav-toggle]');
    const nav = open => { root.classList.toggle('nav-open', open); if(btn) btn.setAttribute('aria-expanded', open); };
    document.addEventListener('click', e => {
      if(e.target.closest('[data-theme-toggle]')){
        const t = root.dataset.theme === 'dark' ? 'light' : 'dark';
        try { localStorage.setItem(KEY, t); } catch(_){}
        apply(t);
      } else if(e.target.closest('[data-nav-toggle]')) nav(!root.classList.contains('nav-open'));
      else if(e.target.closest('.nav-scrim, .nav-pill')) nav(false);
    });
    document.addEventListener('keydown', e => {
      if(e.key === 'Escape' && root.classList.contains('nav-open')){ nav(false); if(btn) btn.focus(); }
      const pill = e.target.closest && e.target.closest('div.nav-pill, div.subtab');
      if(pill && (e.key === 'Enter' || e.key === ' ')){ e.preventDefault(); pill.click(); }
    });
    document.querySelectorAll('div.nav-pill, div.subtab').forEach(p => { p.tabIndex = 0; p.setAttribute('role', 'button'); });
  });
})();
