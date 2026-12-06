// RepoDoc front-end. Plain JS, no build step. Loaded with `defer`, so the DOM is ready.
(() => {
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
  const small = () => matchMedia('(max-width: 768px)').matches;
  const store = {
    get: k => { try { return localStorage.getItem(k); } catch { return null; } },
    set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode */ } },
    del: k => { try { localStorage.removeItem(k); } catch { /* private mode */ } },
  };

  // ---- README preview themes -------------------------------------------------------
  const uiDefaultMd = () => (document.documentElement.dataset.theme === 'dark' ? 'github-dark' : 'github-light');
  function applyMdTheme(theme) {
    $$('.md-preview').forEach(el => {
      el.className = el.className.replace(/\bmd-theme-\S+/g, '').trim() + ' md-theme-' + theme;
    });
    $$('[data-md-theme]').forEach(b => {
      const on = b.dataset.mdTheme === theme;
      b.classList.toggle('active', on);
      b.setAttribute('aria-pressed', on);
    });
  }
  $$('[data-md-theme]').forEach(b => b.addEventListener('click', () => {
    store.set('rd-md-theme', b.dataset.mdTheme);
    applyMdTheme(b.dataset.mdTheme);
  }));
  applyMdTheme(store.get('rd-md-theme') || uiDefaultMd());

  // ---- App light/dark theme ----------------------------------------------------------
  $('#ui-theme-toggle')?.addEventListener('click', () => {
    const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
    document.documentElement.dataset.theme = next;
    store.set('rd-ui-theme', next);
    const md = store.get('rd-md-theme');
    if (!md || md.startsWith('github-')) { store.del('rd-md-theme'); applyMdTheme(uiDefaultMd()); }
  });

  // ---- Loading overlay, double-submit guard ------------------------------------------
  const HINTS = ['Reading the repository…', 'Working out how the project runs…', 'Asking the AI writer…',
                 'Writing your README…', 'Checking links and badges…', 'Almost there. Long READMEs take a bit longer.'];
  let timer = null;
  function showLoading(text) {
    const el = $('#loading');
    if (!el) return;
    $('#loading-text').innerHTML = '<b></b>';
    $('#loading-text b').textContent = text || 'Working…';
    const started = Date.now();
    const secs = $('#loading-seconds'), step = $('#loading-step');
    el.hidden = false;
    clearInterval(timer);
    timer = setInterval(() => {
      const s = Math.round((Date.now() - started) / 1000);
      secs.textContent = s;
      if (s >= 4) step.textContent = HINTS[Math.min(HINTS.length - 1, Math.floor((s - 4) / 12))];
    }, 1000);
  }
  function resetLoading() {
    clearInterval(timer);
    const el = $('#loading');
    if (el) el.hidden = true;
    $$('form[data-busy]').forEach(f => {
      delete f.dataset.busy;
      $$('button[type=submit], button:not([type])', f).forEach(b => { if (b.dataset.wasEnabled) { b.disabled = false; delete b.dataset.wasEnabled; } });
    });
  }
  $$('form').forEach(form => form.addEventListener('submit', e => {
    if (form.dataset.confirm && !confirm(form.dataset.confirm)) { e.preventDefault(); return; }
    if (form.dataset.busy) { e.preventDefault(); return; }   // already submitting: ignore double clicks
    if (form.method.toLowerCase() !== 'post') return;
    form.dataset.busy = '1';
    // Disable after the submit event so the clicked button's name/value is still sent.
    setTimeout(() => $$('button[type=submit], button:not([type])', form).forEach(b => {
      if (!b.disabled) { b.dataset.wasEnabled = '1'; b.disabled = true; }
    }), 0);
    if (form.dataset.loading) showLoading(form.dataset.loading);
  }));
  $$('a[data-loading]').forEach(a => a.addEventListener('click', e => {
    if (!e.ctrlKey && !e.metaKey && !e.shiftKey && e.button === 0) showLoading(a.dataset.loading);
  }));
  window.addEventListener('pageshow', resetLoading);   // back/forward cache

  // ---- Flash messages ----------------------------------------------------------------
  $$('.flash[data-autohide]').forEach(f => setTimeout(() => {
    f.classList.add('hiding');
    setTimeout(() => f.remove(), 350);
  }, 6000));

  // ---- Account menu: close on outside click / Escape --------------------------------
  const menu = $('.user-menu');
  if (menu) {
    document.addEventListener('click', e => { if (menu.open && !menu.contains(e.target)) menu.open = false; });
    document.addEventListener('keydown', e => {
      if (e.key === 'Escape' && menu.open) { menu.open = false; $('summary', menu).focus(); }
    });
  }

  // ---- Tabs (keyboard accessible; remembers the tab in ?tab=) ------------------------
  const params = new URLSearchParams(location.search);
  $$('[data-tabs]').forEach(group => {
    const tabs = $$('[data-tab]', group);
    const activate = (id, focus) => {
      tabs.forEach(t => {
        const on = t.dataset.tab === id;
        t.classList.toggle('active', on);
        t.setAttribute('aria-selected', on);
        t.tabIndex = on ? 0 : -1;
        document.getElementById(t.dataset.tab)?.classList.toggle('active', on);
        if (on && focus) t.focus();
        if (on) t.scrollIntoView({ block: 'nearest', inline: 'nearest' });
      });
      $$('.keep-tab').forEach(i => { i.value = id.replace('tab-', ''); });
    };
    tabs.forEach((t, i) => {
      t.addEventListener('click', () => {
        activate(t.dataset.tab);
        const u = new URL(location); u.searchParams.set('tab', t.dataset.tab.replace('tab-', ''));
        history.replaceState(null, '', u);
      });
      t.addEventListener('keydown', e => {
        const d = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0;
        if (d) { e.preventDefault(); tabs[(i + d + tabs.length) % tabs.length].click(); tabs[(i + d + tabs.length) % tabs.length].focus(); }
      });
    });
    const wanted = params.get('tab');
    activate(wanted && document.getElementById('tab-' + wanted) ? 'tab-' + wanted : tabs[0].dataset.tab);
  });

  // ---- Toggle groups (layout / diff mode), with a mobile-friendly default ------------
  function toggleGroup(groupSel, attr, key, apply, mobileDefault) {
    const group = $(groupSel);
    if (!group) return;
    const buttons = $$('button', group);
    const set = (value, remember) => {
      buttons.forEach(b => { const on = b.dataset[attr] === value; b.classList.toggle('selected', on); b.setAttribute('aria-pressed', on); });
      apply(value);
      if (remember) store.set(key, value);
    };
    buttons.forEach(b => b.addEventListener('click', () => set(b.dataset[attr], true)));
    const saved = store.get(key);
    if (saved) set(saved);
    else if (small()) set(mobileDefault);
  }
  toggleGroup('[data-layout-toggle]', 'layout', 'rd-layout',
    v => $('[data-layout-target]')?.classList.toggle('single', v === 'single'), 'single');
  toggleGroup('[data-diff-toggle]', 'diff', 'rd-diff',
    v => $$('[data-diff-view]').forEach(t => { t.hidden = t.dataset.diffView !== v; }), 'unified');

  // ---- Copy markdown -------------------------------------------------------------------
  $('#copy-md')?.addEventListener('click', async e => {
    const label = e.currentTarget.querySelector('span');   // read before await
    try {
      await navigator.clipboard.writeText($('#current-md').textContent);
      label.textContent = 'Copied!';
    } catch {
      label.textContent = 'Copy failed';
    }
    setTimeout(() => { label.textContent = 'Copy Markdown'; }, 1600);
  });

  // ---- Suggestion chips fill the change request box --------------------------------
  $$('.suggestion').forEach(c => c.addEventListener('click', () => {
    const ta = $('#change-request');
    ta.value = ta.value.trim() ? ta.value.trim().replace(/[.]?$/, '. ') + c.textContent : c.textContent;
    ta.focus();
  }));

  // ---- Repository list filters ---------------------------------------------------------
  const grid = $('#repo-grid');
  if (grid) {
    const q = $('#repo-filter'), lang = $('#lang-filter'), forks = $('#hide-forks'), count = $('#repo-count');
    const run = () => {
      let shown = 0;
      $$('.repo-list-item', grid).forEach(c => {
        const ok = c.dataset.name.includes(q.value.trim().toLowerCase()) && (!lang.value || c.dataset.lang === lang.value)
          && !(forks.checked && c.dataset.fork === '1');
        c.hidden = !ok; if (ok) shown++;
      });
      $('#no-match').hidden = shown > 0;
      if (count) count.textContent = shown;
    };
    [q, lang, forks].forEach(el => el.addEventListener('input', run));
    run();
  }

  // ---- GitHub-style diffstat squares ---------------------------------------------------
  $$('.diffstat-bar').forEach(bar => {
    const a = +bar.dataset.add, d = +bar.dataset.del, total = a + d;
    const na = total ? Math.round(a / total * 5) : 0, nd = total ? Math.min(5 - na, Math.round(d / total * 5)) : 0;
    bar.innerHTML = '<i class="a"></i>'.repeat(na) + '<i class="d"></i>'.repeat(nd) + '<i></i>'.repeat(5 - na - nd);
  });
})();
