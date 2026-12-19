/* Apps: uninstall snap and Flatpak apps, and clean up what removed apps left behind. */
R.pages = R.pages || {};

R.pages.apps = {
  sort: 'size', query: '', cur: null,

  render(root, opts = {}) {
    if (opts.focus) this.cur = opts.focus;
    root.innerHTML = `<div class="ph"><div class="grow"><h1>Apps</h1><div class="sub" id="ap-sub">Your apps, how much space they use, and when you last opened them.</div></div>
      <div class="search" style="width:240px">${R.icon('search')}<input class="input" id="ap-q" placeholder="Filter apps" value="${R.esc(this.query)}"></div>
      <button class="btn" id="ap-sort">${R.icon('sort', 's')}<span></span>${R.icon('chevron', 's')}</button>
      <button class="btn icon" id="ap-re" data-tip="Refresh">${R.icon('refresh')}</button></div>
      <div class="scroll list" id="ap-body"></div>`;
    R.$('#ap-q', root).oninput = e => { this.query = e.target.value; this.draw(); };
    R.$('#ap-sort', root).onclick = e => R.dropdown(e.currentTarget, [['size', 'Largest first'], ['name', 'Name'], ['used', 'Least recently used']], this.sort, v => { this.sort = v; this.draw(); });
    R.$('#ap-re', root).onclick = () => this.load();
    if (R.state.apps) this.draw(); else this.load();
  },

  async load() {
    const body = R.$('#ap-body');
    body.innerHTML = Array.from({ length: 6 }, () => `<div style="padding:10px 12px"><div class="skel" style="height:44px"></div></div>`).join('');
    try { R.state.apps = await R.rpc('apps'); } catch (e) { body.innerHTML = `<div class="empty"><p>${R.esc(e.message)}</p></div>`; return; }
    if (R.$('#ap-body')) this.draw();
    R.updateBadges();
  },

  draw() {
    const d = R.state.apps, body = R.$('#ap-body'); if (!body) return;
    R.$('#ap-sort span').textContent = { size: 'Largest first', name: 'Name', used: 'Least recently used' }[this.sort];
    const q = this.query.trim().toLowerCase();
    const apps = d.apps.filter(a => !q || (a.name + ' ' + a.id).toLowerCase().includes(q)).sort({
      size: (a, b) => (b.size + b.data_size) - (a.size + a.data_size), name: (a, b) => a.name.localeCompare(b.name),
      used: (a, b) => (a.last_used || 0) - (b.last_used || 0) }[this.sort]);
    const total = d.apps.reduce((a, x) => a + x.size + x.data_size, 0), max = Math.max(1, ...apps.map(a => a.size + a.data_size));
    R.$('#ap-sub').textContent = `${d.apps.length} apps using ${R.fmt.size(total)}, including their data.`;
    const left = d.leftovers, leftTotal = left.reduce((a, l) => a + l.size, 0);
    const icon = a => a.icon ? `<img class="appicon" src="${a.icon}" alt="">` : `<div class="appicon noimg">${R.icon('apps')}</div>`;
    const age = ts => ts ? R.fmt.ago(ts) : '—';
    body.innerHTML = `
      ${left.length ? `<div class="panel" style="margin-bottom:18px"><div class="hd"><h3>Left behind by removed apps</h3><span class="meta">${R.fmt.size(leftTotal)}</span></div>
        <div class="bd" style="padding-top:4px">${left.map(l => `<div class="li" style="grid-template-columns:32px minmax(0,1fr) 120px 90px auto" data-path="${R.esc(l.path)}">
          ${R.ico('folder', '#fdba74', '')}<div class="col"><span class="t ell">${R.esc(l.id)}</span><span class="s2 ell">${R.esc(R.fmt.tilde(l.path))} · ${l.kind} app no longer installed</span></div>
          <span class="t3 sm">${l.last_used ? 'used ' + R.fmt.ago(l.last_used) : ''}</span><span class="sz">${R.fmt.size(l.size)}</span>
          <button class="btn sm" data-left>${R.icon('trash', 's')}Move to Trash</button></div>`).join('')}</div></div>` : ''}
      <div class="colhd app-row" style="grid-template-columns:40px minmax(0,1fr) 140px 150px 96px 112px"><span></span><span>App</span><span>Last used</span><span>App · data</span><span style="text-align:right">Total</span><span></span></div>
      ${apps.map(a => `<div class="li app-row ${this.cur === a.id ? 'cur' : ''}" data-id="${R.esc(a.id)}" data-kind="${a.kind}" style="grid-template-columns:40px minmax(0,1fr) 140px 150px 96px 112px">
        ${icon(a)}<div class="col"><span class="t ell">${R.esc(a.name)}</span><span class="s2 ell">${R.esc(a.version || '')} · ${a.kind === 'snap' ? 'Snap' : 'Flatpak'}${a.installation === 'user' ? ' (just you)' : ''}</span></div>
        <span class="sm ${a.last_used && Date.now() / 1000 - a.last_used > 90 * 86400 ? '' : 't2'}" style="${a.last_used && Date.now() / 1000 - a.last_used > 90 * 86400 ? 'color:var(--c-review)' : ''}">${age(a.last_used)}</span>
        <div><div class="stack" data-tip="${R.esc(`App ${R.fmt.size(a.size)} · data ${R.fmt.size(a.data_size)}`)}" style="width:${Math.max(8, (a.size + a.data_size) / max * 100)}%"><i style="width:${(a.size / ((a.size + a.data_size) || 1) * 100).toFixed(1)}%;background:var(--accent)"></i><i style="flex:1;background:#c4b5fd"></i></div>
          <span class="t3 xs num">${R.fmt.size(a.size)} · ${R.fmt.size(a.data_size)}</span></div>
        <span class="sz">${R.fmt.size(a.size + a.data_size)}</span>
        <button class="btn sm danger act" data-un ${d.can_uninstall ? '' : 'disabled data-tip="Disabled in test mode"'}>Uninstall</button></div>`).join('')
      || '<div class="empty"><p>No apps match.</p></div>'}
      <div class="t3 xs" style="padding:16px 12px">Only snap and Flatpak apps are listed. Apps installed with apt are managed by Ubuntu's App Center.</div>`;
    R.$$('[data-left]', body).forEach(b => b.onclick = () => this.trashLeftover(b.closest('.li').dataset.path));
    R.$$('.app-row[data-id]', body).forEach(r => {
      const a = d.apps.find(x => x.id === r.dataset.id && x.kind === r.dataset.kind);
      r.onmousedown = () => { this.cur = a.id; R.$$('.app-row').forEach(x => x.classList.toggle('cur', x === r)); };
      R.$('[data-un]', r).onclick = () => this.uninstall(a);
      r.oncontextmenu = e => {
        e.preventDefault();
        R.menu({ x: e.clientX, y: e.clientY }, [
          ...(a.data_path ? [{ icon: 'folderOpen', label: 'Show data in Files', run: () => R.showInFiles(a.data_path) }] : []),
          { icon: 'copy', label: `Copy ${a.kind === 'snap' ? 'snap name' : 'app ID'}`, run: () => R.copy(a.id) },
          '-', { icon: 'trash', label: 'Uninstall…', danger: true, run: () => this.uninstall(a) },
        ]);
      };
    });
    if (this.cur) { const r = R.$(`.app-row[data-id="${CSS.escape(this.cur)}"]`, body); r && setTimeout(() => r.scrollIntoView({ block: 'center' }), 30); }
  },

  async uninstall(a) {
    if (!R.state.apps.can_uninstall) return R.toast('Uninstalling is disabled in test mode', 'err');
    let removeData = false;
    const ok = await new Promise(resolve => {
      const d = R.dialog(`<div class="db"><div class="row" style="gap:14px">${a.icon ? `<img class="appicon" src="${a.icon}" style="width:48px;height:48px">` : ''}<div class="col"><h2>Uninstall ${R.esc(a.name)}?</h2><span class="t3 sm">${a.kind === 'snap' ? 'Snap' : 'Flatpak'} · ${R.fmt.size(a.size)}</span></div></div>
        <div class="tx">${a.kind === 'snap' ? 'Snap keeps an automatic snapshot of the app\'s data, so you can restore it with <b>snap restore</b> if you reinstall.' : 'You can reinstall it any time from App Center or Flathub.'}${a.kind === 'snap' ? '' : ''}</div>
        ${a.data_path && a.kind === 'flatpak' ? `<label class="row" style="margin-top:16px;gap:10px" id="ud-row"><button class="ck" id="ud-ck"></button><span>Also move its settings and data (${R.fmt.size(a.data_size)}) to the Trash</span></label>` : ''}
        ${a.kind === 'snap' ? '<div class="tx t3 sm" style="margin-top:10px">You\'ll be asked for your password.</div>' : ''}</div>
        <div class="df"><button class="btn" data-r="0">Cancel</button><button class="btn danger" data-r="1">Uninstall</button></div>`, { onClose: () => resolve(false) });
      const ck = R.$('#ud-ck', d.el);
      ck && (R.$('#ud-row', d.el).onclick = () => { removeData = !removeData; ck.classList.toggle('on', removeData); });
      R.$$('[data-r]', d.el).forEach(b => b.onclick = () => { const v = b.dataset.r === '1'; d.close(); resolve(v); });
    });
    if (!ok) return;
    const row = R.$(`.app-row[data-id="${CSS.escape(a.id)}"]`);
    row && (row.style.opacity = '.45');
    try {
      const res = await R.rpc('uninstall_app', { kind: a.kind, app_id: a.id, remove_data: removeData });
      R.toast(`${res.message} · ${R.fmt.size(res.freed)} freed`);
      R.state.history = null;
      this.load();
    } catch (e) { row && (row.style.opacity = ''); R.toast(e.message, 'err'); }
  },

  async trashLeftover(path) {
    const l = R.state.apps.leftovers.find(x => x.path === path);
    const ok = await R.confirm({ title: `Move ${l.id}'s leftovers to Trash?`, danger: true, ok: 'Move to Trash',
      body: `${R.fmt.size(l.size)} of settings and data from an app that's no longer installed. You can restore it from the Trash.` });
    if (!ok) return;
    try {
      const res = await R.rpc('remove_leftovers', { paths: [path] });
      const r = res.results[0];
      if (r.ok) { R.toast(`Moved to Trash · ${R.fmt.size(l.size)}`); R.state.apps.leftovers = R.state.apps.leftovers.filter(x => x.path !== path); this.draw(); R.updateBadges(); }
      else R.toast(r.message, 'err');
    } catch (e) { R.toast(e.message, 'err'); }
  },
};
