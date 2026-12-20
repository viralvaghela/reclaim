/* App shell: title bar with tabs, content, floating selection bar, command palette. */
(() => {
  const TABS = [['clean', 'Clean', 'broom'], ['space', 'Space', 'storage'], ['files', 'Files', 'large'], ['apps', 'Apps', 'apps'], ['history', 'History', 'history']];
  let current = 'clean';
  R.pages = R.pages || {};

  /* ---- title bar ----------------------------------------------------------------------- */
  const wcButtons = list => list.map(b => {
    const ic = b === 'minimize' ? 'wmin' : b === 'maximize' ? (R.state.win.maximized ? 'wrestore' : 'wmax') : 'wclose';
    const tip = b === 'minimize' ? 'Minimize' : b === 'maximize' ? (R.state.win.maximized ? 'Restore' : 'Maximize') : 'Close';
    return `<button class="${b}" data-wc="${b}" data-tip="${tip}">${R.icon(ic)}</button>`;
  }).join('');

  function renderTitlebar() {
    const w = R.state.win, info = R.state.info;
    R.$('.titlebar').innerHTML = `
      <div class="l">${w.left.length ? `<div class="wc left">${wcButtons(w.left)}</div>` : ''}<div class="brand">${R.LOGO}<span>Reclaim</span></div></div>
      <nav class="tabs">${TABS.map(([id, l]) => `<button data-tab="${id}" class="${current === id ? 'on' : ''}">${l}<span class="badge" data-badge="${id}" style="display:none"></span></button>`).join('')}</nav>
      <div class="r">${info.sandbox ? '<span class="testbadge" data-tip="Working on test data, not your real files">TEST MODE</span>' : ''}
        <button class="ibtn" id="tb-search" data-tip="Search (Ctrl+K)">${R.icon('search')}</button>
        <button class="ibtn ${current === 'settings' ? 'on' : ''}" id="tb-set" data-tip="Settings (Ctrl+,)">${R.icon('settings')}</button>
        ${w.right.length ? `<div class="wc">${wcButtons(w.right)}</div>` : ''}</div>`;
    R.$$('[data-wc]').forEach(b => b.onclick = () => R.rpc('window', { action: b.dataset.wc }));
    R.$$('[data-tab]').forEach(b => b.onclick = () => R.go(b.dataset.tab));
    R.$('#tb-search').onclick = () => R.palette();
    R.$('#tb-set').onclick = () => R.go('settings');
    R.updateBadges();
    reportDrag();
  }
  function reportDrag() {
    const tb = R.$('.titlebar'); if (!tb) return;
    const r = tb.getBoundingClientRect();
    const nodrag = R.$$('button, .testbadge', tb).map(el => { const b = el.getBoundingClientRect(); return [b.left, b.top, b.width, b.height]; });
    R.rpc('drag_regions', { drag: [r.left, r.top, r.width, r.height], nodrag }).catch(() => {});
  }

  R.updateBadges = () => {
    const set = (id, txt) => { const b = R.$(`[data-badge="${id}"]`); if (b) { b.textContent = txt || ''; b.style.display = txt ? '' : 'none'; } };
    const scan = R.state.scan;
    set('clean', scan && scan.items.length ? R.fmt.size(scan.items.reduce((a, i) => a + i.size, 0), 0) : '');
    set('apps', R.state.apps && R.state.apps.leftovers.length ? String(R.state.apps.leftovers.length) : '');
    R.updateStatus();
  };

  /* ---- floating selection bar (pages may provide status()) --------------------------------- */
  R.updateStatus = () => {
    const content = R.$('.content'); if (!content) return;
    let bar = R.$('.selbar', content);
    const page = R.pages[current];
    const s = page && page.status ? page.status() : null;
    if (!s || !s.show) { bar && bar.classList.remove('on'); return; }
    if (!bar) { bar = R.h('<div class="selbar"></div>'); content.appendChild(bar); requestAnimationFrame(() => bar.classList.add('on')); }
    else bar.classList.add('on');
    bar.innerHTML = `<div class="col grow">${s.html}</div>${s.actions}`;
    s.bind && s.bind(bar);
  };

  /* ---- navigation ------------------------------------------------------------------------- */
  R.go = (id, opts = {}) => {
    if (!R.pages[id]) return;
    current = id;
    R.tip.hide(); R.closeMenus();
    R.$$('[data-tab]').forEach(b => b.classList.toggle('on', b.dataset.tab === id));
    R.$('#tb-set') && R.$('#tb-set').classList.toggle('on', id === 'settings');
    const content = R.$('.content');
    content.innerHTML = '<div class="page"></div>';
    R.pages[id].render(R.$('.page', content), opts);
    R.updateStatus();
  };
  R.current = () => current;
  R.refresh = (opts) => R.go(current, opts);

  /* ---- theme -------------------------------------------------------------------------------- */
  R.applyTheme = () => {
    const s = R.state.settings || {};
    let theme = s.theme || 'dark';
    if (theme === 'system') theme = matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark';
    const root = document.documentElement;
    root.dataset.theme = theme; root.dataset.accent = s.accent || 'mint'; root.dataset.motion = s.reduce_motion ? 'reduced' : 'full';
    R.rpc('set_chrome', { bg: R.css('--bg'), dark: theme !== 'light' }).catch(() => {});
  };

  /* ---- scanning ------------------------------------------------------------------------------- */
  R.runScan = async (quiet = false) => {
    if (R.state.scanning) return;
    R.state.scanning = true; R.state.scanSteps = [];
    if (!quiet) { R.state.scan = null; if (current === 'clean') R.refresh(); }
    const off = R.on('scan-progress', d => {
      R.state.scanSteps.push(d.step);
      R.pages.clean.onScanStep && R.pages.clean.onScanStep(d);
    });
    try {
      const prev = R.state.scan, res = await R.rpc('scan');
      if (prev && R.state.selected.size) {
        const prevIds = new Set(prev.items.map(i => i.id));
        const keep = new Set([...R.state.selected].filter(id => res.items.some(i => i.id === id)));
        res.items.forEach(i => { if (!prevIds.has(i.id) && i.preselect) keep.add(i.id); });
        R.state.selected = keep;
      } else R.state.selected = new Set(res.items.filter(i => i.preselect).map(i => i.id));
      R.state.scan = res; R.state.disks = res.disks; R.state.history = null;
    } catch (e) { R.toast('Scan failed: ' + e.message, 'err'); }
    finally { off(); R.state.scanning = false; }
    if (current === 'clean' && !R.$('.scrim')) R.pages.clean.onScanDone ? R.pages.clean.onScanDone() : R.refresh();
    R.updateBadges();
  };

  /* ---- command palette -------------------------------------------------------------------------- */
  R.palette = () => {
    if (R.$('.palette')) return;
    const scrim = R.h('<div class="scrim" style="background:transparent;-webkit-backdrop-filter:none"></div>');
    const p = R.h(`<div class="palette"><div class="search">${R.icon('search')}<input class="input" placeholder="Search items, files, apps and actions…"></div><div class="res"></div></div>`);
    document.body.append(scrim, p);
    const input = R.$('input', p), res = R.$('.res', p);
    let k = 0, flat = [];
    const close = () => { p.remove(); scrim.remove(); };
    scrim.onmousedown = close;
    const actions = [
      ...TABS.map(([id, l, ic]) => ({ g: 'Go to', label: l, icon: ic, r: `Alt ${TABS.findIndex(t => t[0] === id) + 1}`, run: () => R.go(id) })),
      { g: 'Go to', label: 'Settings', icon: 'settings', r: 'Ctrl ,', run: () => R.go('settings') },
      { g: 'Actions', label: 'Scan again', icon: 'refresh', r: 'Ctrl R', run: () => { R.go('clean'); R.runScan(); } },
      { g: 'Actions', label: 'Clean everything marked safe', icon: 'broom', run: () => { R.go('clean'); R.pages.clean.cleanSafe && R.pages.clean.cleanSafe(); } },
      { g: 'Actions', label: 'Find duplicate files', icon: 'dupes', run: () => { R.go('files', { tab: 'dupes' }); R.pages.dupes.start(); } },
      { g: 'Actions', label: 'Find large files', icon: 'large', run: () => R.go('files', { tab: 'large' }) },
      { g: 'Actions', label: 'Find similar photos', icon: 'similar', run: () => { R.go('files', { tab: 'similar' }); R.state.similar || R.pages.similar.start(); } },
      { g: 'Actions', label: 'Find empty folders and broken shortcuts', icon: 'clutter', run: () => R.go('files', { tab: 'clutter' }) },
      { g: 'Actions', label: 'Startup apps', icon: 'power', run: () => R.go('apps', { tab: 'startup' }) },
      { g: 'Actions', label: 'Clear browsing history…', icon: 'privacy', run: () => R.go('clean', { cat: 'Privacy' }) },
      ...['dark', 'light', 'black', 'system'].map(t => ({ g: 'Appearance', label: `${t[0].toUpperCase() + t.slice(1)} theme`, icon: 'palette', run: async () => { R.state.settings = await R.rpc('set_settings', { values: { theme: t } }); R.applyTheme(); R.refresh(); } })),
    ];
    const draw = () => {
      const q = input.value.trim().toLowerCase();
      const items = (R.state.scan ? R.state.scan.items : []).map(i => ({ g: 'Cleanup items', label: i.title, icon: R.cat(i.category).key, r: R.fmt.size(i.size), hay: (i.title + ' ' + i.where + ' ' + i.category).toLowerCase(), run: () => R.go('clean', { cat: i.category, focus: i.id }) }));
      const files = (R.state.large ? R.state.large.files : []).map(f => ({ g: 'Large files', label: f.name, icon: f.type, r: R.fmt.size(f.size), hay: f.path.toLowerCase(), run: () => R.go('files', { tab: 'large', focus: f.path }) }));
      const apps = (R.state.apps ? R.state.apps.apps : []).map(a => ({ g: 'Apps', label: a.name, icon: 'apps', r: R.fmt.size(a.size + a.data_size), hay: (a.name + ' ' + a.id).toLowerCase(), run: () => { R.pages.apps.kind = 'all'; R.go('apps', { focus: a.id }); } }));
      flat = (q ? [...actions.filter(a => a.label.toLowerCase().includes(q)), ...items.filter(i => i.hay.includes(q)), ...apps.filter(a => a.hay.includes(q)), ...files.filter(f => f.hay.includes(q))] : actions).slice(0, 60);
      k = Math.min(k, Math.max(0, flat.length - 1));
      let lastG = '';
      res.innerHTML = flat.map((a, i) => `${a.g !== lastG ? `<div class="grp">${(lastG = a.g)}</div>` : ''}<div class="it ${i === k ? 'k' : ''}" data-i="${i}">${R.icon(a.icon)}<span class="ell">${R.esc(a.label)}</span>${a.r ? `<span class="r">${R.esc(a.r)}</span>` : ''}</div>`).join('') || '<div class="none">No results</div>';
      R.$$('.it', res).forEach(el => { el.onmousemove = () => { if (k !== +el.dataset.i) { k = +el.dataset.i; draw(); } }; el.onclick = () => { close(); flat[el.dataset.i].run(); }; });
      const ke = R.$('.it.k', res); ke && ke.scrollIntoView({ block: 'nearest' });
    };
    input.oninput = () => { k = 0; draw(); };
    input.onkeydown = e => {
      if (e.key === 'Escape') { e.preventDefault(); close(); }
      else if (e.key === 'ArrowDown') { e.preventDefault(); k = Math.min(flat.length - 1, k + 1); draw(); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); k = Math.max(0, k - 1); draw(); }
      else if (e.key === 'Enter' && flat[k]) { e.preventDefault(); close(); flat[k].run(); }
    };
    draw(); input.focus();
  };

  /* ---- boot --------------------------------------------------------------------------------------- */
  async function boot() {
    try {
      [R.state.info, R.state.settings] = await Promise.all([R.rpc('info'), R.rpc('get_settings')]);
      R.state.win = await R.rpc('window_info').catch(() => R.state.win);
    } catch (e) {
      document.body.innerHTML = `<div class="empty" style="height:100vh"><h2>Reclaim couldn't start</h2><p>${R.esc(e.message)}</p></div>`;
      return;
    }
    R.applyTheme();
    matchMedia('(prefers-color-scheme: light)').addEventListener('change', R.applyTheme);
    document.body.innerHTML = `<div class="win"><header class="titlebar"></header><main class="content"></main></div>`;
    renderTitlebar();
    new ResizeObserver(reportDrag).observe(R.$('.titlebar'));
    R.on('window-state', w => {
      const wasMax = R.state.win.maximized;
      R.state.win = Object.assign(R.state.win, w);
      R.$('.win').classList.toggle('inactive', !w.active);
      if (wasMax !== w.maximized) renderTitlebar();
    });
    R.rpc('disks').then(d => { R.state.disks = d; }).catch(() => {});
    R.go('clean');
    R.runScan();
    R.rpc('apps').then(a => { R.state.apps = a; R.updateBadges(); }).catch(() => {});
    document.addEventListener('keydown', e => {
      if (R.$('.scrim')) return;
      const k = e.key.toLowerCase();
      if (e.ctrlKey && (k === 'k' || k === 'f')) { e.preventDefault(); R.palette(); }
      else if (e.ctrlKey && k === 'r') { e.preventDefault(); R.go('clean'); R.runScan(); }
      else if (e.ctrlKey && k === ',') { e.preventDefault(); R.go('settings'); }
      else if (e.altKey && /^[1-5]$/.test(e.key)) { e.preventDefault(); R.go(TABS[+e.key - 1][0]); }
      else if (e.ctrlKey && k === 'q') { e.preventDefault(); R.rpc('window', { action: 'close' }); }
    });
  }
  document.readyState === 'loading' ? document.addEventListener('DOMContentLoaded', boot) : boot();
})();
