/* Which company this tab is working in.

   The choice travels with every request as ?co=<key> (none = the main company),
   so two tabs can be open on two companies without mixing. fetch(), window.open()
   and links on this site get it added here; pages don't need to think about it.
   The server decides which companies an account may open. Load in <head>. */
(function(){
  'use strict';
  const MAIN = 'cnc', STORE = 'cnc-company';
  const store = {get(){ try { return sessionStorage.getItem(STORE); } catch(_){ return null; } },
                 set(v){ try { sessionStorage.setItem(STORE, v); } catch(_){} }};
  const key = new URLSearchParams(location.search).get('co') || store.get() || MAIN;
  store.set(key);
  window.addEventListener('pageshow', () => store.set(key));   // page restored by the Back button

  function withCo(url, k = key){
    if(typeof url !== 'string') return url;
    let u; try { u = new URL(url, location.href); } catch(_){ return url; }
    if(u.origin !== location.origin || u.pathname.startsWith('/assets/')) return url;
    if(k === MAIN) u.searchParams.delete('co'); else u.searchParams.set('co', k);
    return u.pathname + u.search + u.hash;
  }
  if(key !== MAIN) history.replaceState(history.state, '', withCo(location.href));

  const rawFetch = window.fetch.bind(window), rawOpen = window.open.bind(window);
  window.fetch = (url, opts) => rawFetch(withCo(url), opts);
  window.open = (url, ...rest) => rawOpen(url ? withCo(url) : url, ...rest);
  const fixLink = e => {
    const a = e.target.closest && e.target.closest('a[href]');
    if(a && (a.getAttribute('href') || '').startsWith('/')) a.setAttribute('href', withCo(a.getAttribute('href')));
  };
  ['pointerdown', 'click', 'contextmenu'].forEach(t => document.addEventListener(t, fixLink, true));

  function go(k){
    store.set(k);
    // Same page, other company: a full load, so nothing of this one stays on screen.
    location.assign(withCo(location.pathname, k));
  }

  function renderSwitch(){
    const slot = document.querySelector('[data-company]');
    if(!slot) return;
    slot.textContent = '';
    const now = Company.current;
    slot.hidden = !now;
    if(!now) return;
    if(Company.list.length < 2){
      const b = document.createElement('b'); b.textContent = now.short_name; slot.append(b);
      return;
    }
    const s = document.createElement('select');
    s.setAttribute('aria-label', 'Company');
    Company.list.forEach(c => s.add(new Option(c.short_name, c.key, false, c.key === key)));
    s.addEventListener('change', () => { const k = s.value; s.value = key; go(k); });
    slot.append(s);
  }

  const Company = window.Company = {
    key, list: [], current: null,
    /* Call before loading a page's data. Moves to a company the account can
       open if it can't open this one. */
    async load(){
      const res = await rawFetch('/api/companies', {credentials:'same-origin'});
      this.list = res.ok ? await res.json() : [];
      this.current = this.list.find(c => c.key === key) || null;
      if(this.list.length && !this.current){ go(this.list[0].key); return new Promise(() => {}); }
      renderSwitch();
      return this.current;
    },
    clear(){ this.list = []; this.current = null; renderSwitch(); },
  };
})();
