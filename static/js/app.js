// ---- UI light/dark theme ----------------------------------------------------
document.getElementById('ui-theme-toggle')?.addEventListener('click', () => {
  const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
  document.documentElement.dataset.theme = next;
  localStorage.setItem('rd-ui-theme', next);
  const md = localStorage.getItem('rd-md-theme');
  if (!md || md.startsWith('github-')) { localStorage.removeItem('rd-md-theme'); applyMdTheme(next === 'dark' ? 'github-dark' : 'github-light'); }
});

// ---- Loading overlay for slow actions (GitHub fetch, Claude calls) -----------
function showLoading(text) {
  const el = document.getElementById('loading');
  document.getElementById('loading-text').textContent = text || 'Working…';
  el.hidden = false;
}
document.querySelectorAll('form[data-loading]').forEach(f =>
  f.addEventListener('submit', () => showLoading(f.dataset.loading)));
document.querySelectorAll('a[data-loading]').forEach(a =>
  a.addEventListener('click', e => { if (!e.ctrlKey && !e.metaKey) showLoading(a.dataset.loading); }));
window.addEventListener('pageshow', () => { document.getElementById('loading').hidden = true; });

// ---- Tabs (remember active tab in ?tab=) ------------------------------------------
const params = new URLSearchParams(location.search);
document.querySelectorAll('[data-tabs]').forEach(group => {
  const tabs = group.querySelectorAll('[data-tab]');
  const activate = id => {
    tabs.forEach(t => t.classList.toggle('active', t.dataset.tab === id));
    tabs.forEach(t => document.getElementById(t.dataset.tab)?.classList.toggle('active', t.dataset.tab === id));
    document.querySelectorAll('.keep-tab').forEach(i => i.value = id.replace('tab-', ''));
  };
  tabs.forEach(t => t.addEventListener('click', () => {
    activate(t.dataset.tab);
    const u = new URL(location); u.searchParams.set('tab', t.dataset.tab.replace('tab-', '')); history.replaceState(null, '', u);
  }));
  const wanted = params.get('tab');
  if (wanted && document.getElementById('tab-' + wanted)) activate('tab-' + wanted);
});

// ---- README preview themes ------------------------------------------------------------
function applyMdTheme(theme) {
  document.querySelectorAll('.md-preview').forEach(el => {
    el.className = el.className.replace(/\bmd-theme-\S+/g, '').trim() + ' md-theme-' + theme;
  });
  document.querySelectorAll('[data-md-theme]').forEach(b => b.classList.toggle('active', b.dataset.mdTheme === theme));
}
document.querySelectorAll('[data-md-theme]').forEach(b => b.addEventListener('click', () => applyMdTheme(b.dataset.mdTheme)));
// Default: match the app's light/dark mode, like GitHub. A picked theme is remembered.
const uiDefault = () => document.documentElement.dataset.theme === 'dark' ? 'github-dark' : 'github-light';
document.querySelectorAll('[data-md-theme]').forEach(b => b.addEventListener('click', () =>
  localStorage.setItem('rd-md-theme', b.dataset.mdTheme)));
applyMdTheme(localStorage.getItem('rd-md-theme') || uiDefault());

// ---- Side by side / single layout ---------------------------------------------------
document.querySelectorAll('[data-layout-toggle] button').forEach(b => b.addEventListener('click', () => {
  b.parentElement.querySelectorAll('button').forEach(x => x.classList.toggle('selected', x === b));
  document.querySelector('[data-layout-target]')?.classList.toggle('single', b.dataset.layout === 'single');
}));

// ---- Copy markdown ------------------------------------------------------------------
document.getElementById('copy-md')?.addEventListener('click', async e => {
  const label = e.currentTarget.querySelector('span');  // read before await: currentTarget is cleared after
  await navigator.clipboard.writeText(document.getElementById('current-md').textContent);
  label.textContent = 'Copied!'; setTimeout(() => label.textContent = 'Copy Markdown', 1500);
});

// ---- Suggestion chips fill the change request box ------------------------------
document.querySelectorAll('.suggestion').forEach(c => c.addEventListener('click', () => {
  const ta = document.getElementById('change-request');
  ta.value = ta.value.trim() ? ta.value.trim() + '. ' + c.textContent : c.textContent;
  ta.focus();
}));

// ---- Repo list filters ------------------------------------------------------------------
const grid = document.getElementById('repo-grid');
if (grid) {
  const q = document.getElementById('repo-filter'), lang = document.getElementById('lang-filter'),
        forks = document.getElementById('hide-forks');
  const run = () => {
    let shown = 0;
    grid.querySelectorAll('.repo-list-item').forEach(c => {
      const ok = c.dataset.name.includes(q.value.toLowerCase()) && (!lang.value || c.dataset.lang === lang.value)
        && !(forks.checked && c.dataset.fork === '1');
      c.hidden = !ok; if (ok) shown++;
    });
    document.getElementById('no-match').hidden = shown > 0;
  };
  [q, lang, forks].forEach(el => el.addEventListener('input', run));
  run();
}

// ---- GitHub-style diffstat squares ---------------------------------------------
document.querySelectorAll('.diffstat-bar').forEach(bar => {
  const a = +bar.dataset.add, d = +bar.dataset.del, total = a + d;
  const na = total ? Math.round(a / total * 5) : 0, nd = total ? Math.min(5 - na, Math.round(d / total * 5)) : 0;
  bar.innerHTML = '<i class="a"></i>'.repeat(na) + '<i class="d"></i>'.repeat(nd) + '<i></i>'.repeat(5 - na - nd);
});
