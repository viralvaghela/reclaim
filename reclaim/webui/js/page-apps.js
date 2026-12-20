/* Apps: uninstall snap and Flatpak apps, and clean up what removed apps left behind. */
R.pages = R.pages || {};

R.pages.apps = {
  sort: 'size', query: '', cur: null, kind: 'all', tab: 'apps',
  KINDS: { snap: 'Snap', flatpak: 'Flatpak', apt: 'apt', appimage: 'AppImage' },

  render(root, opts = {}) {
    if (opts.focus) { this.cur = opts.focus; this.tab = 'apps'; }
    if (opts.tab) this.tab = opts.tab;
    const tabs = `<div class="seg" id="ap-tab"><button data-t="apps" class="${this.tab === 'apps' ? 'on' : ''}">${R.icon('apps', 's')}Installed</button><button data-t="startup" class="${this.tab === 'startup' ? 'on' : ''}">${R.icon('power', 's')}Startup</button></div>`;
    if (this.tab === 'startup') return R.pages.startup.render(root, tabs);
    root.innerHTML = `<div class="ph"><div class="grow"><h1>Apps</h1><div class="sub" id="ap-sub">Your apps, how much space they use, and when you last opened them.</div></div>
      ${tabs}
      <div class="search" style="width:200px">${R.icon('search')}<input class="input" id="ap-q" placeholder="Filter apps" value="${R.esc(this.query)}"></div>
      <button class="btn" id="ap-sort">${R.icon('sort', 's')}<span></span>${R.icon('chevron', 's')}</button>
      <button class="btn icon" id="ap-re" data-tip="Refresh">${R.icon('refresh')}</button></div>
      <div class="tb" id="ap-kinds" style="padding-top:0"></div>
      <div class="scroll list" id="ap-body"></div>`;
    R.$$('#ap-tab button', root).forEach(b => b.onclick = () => R.go('apps', { tab: b.dataset.t }));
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
    const counts = {};
    d.apps.forEach(a => counts[a.kind] = (counts[a.kind] || 0) + 1);
    const kinds = R.$('#ap-kinds');
    kinds.innerHTML = `<div class="kindchips"><button class="chip ${this.kind === 'all' ? 'on' : ''}" data-kind="all">All <span class="t3">${d.apps.length}</span></button>${Object.entries(this.KINDS).filter(([k]) => counts[k]).map(([k, l]) => `<button class="chip ${this.kind === k ? 'on' : ''}" data-kind="${k}">${l} <span class="t3">${counts[k]}</span></button>`).join('')}</div>`;
    R.$$('[data-kind]', kinds).forEach(c => c.onclick = () => { this.kind = c.dataset.kind; this.draw(); });
    const apps = d.apps.filter(a => (this.kind === 'all' || a.kind === this.kind) && (!q || (a.name + ' ' + a.id).toLowerCase().includes(q))).sort({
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
        ${icon(a)}<div class="col"><span class="t ell">${R.esc(a.name)}</span><span class="s2 ell">${a.kind === 'appimage' ? R.esc(R.fmt.tilde(a.path)) : `${R.esc(a.version || '')} · ${this.KINDS[a.kind]}${a.installation === 'user' && a.kind === 'flatpak' ? ' (just you)' : ''}`}</span></div>
        <span class="sm ${a.last_used && Date.now() / 1000 - a.last_used > 90 * 86400 ? '' : 't2'}" style="${a.last_used && Date.now() / 1000 - a.last_used > 90 * 86400 ? 'color:var(--c-review)' : ''}">${age(a.last_used)}</span>
        <div><div class="stack" data-tip="${R.esc(`App ${R.fmt.size(a.size)} · data ${R.fmt.size(a.data_size)}`)}" style="width:${Math.max(8, (a.size + a.data_size) / max * 100)}%"><i style="width:${(a.size / ((a.size + a.data_size) || 1) * 100).toFixed(1)}%;background:var(--accent)"></i><i style="flex:1;background:#c4b5fd"></i></div>
          <span class="t3 xs num">${R.fmt.size(a.size)} · ${R.fmt.size(a.data_size)}</span></div>
        <span class="sz">${R.fmt.size(a.size + a.data_size)}</span>
        ${a.protected ? `<span class="tag dim act" data-tip="${R.esc(a.protected_why)}">${R.icon('lock', 's')}System</span>`
          : `<button class="btn sm danger act" data-un ${d.can_uninstall || a.kind === 'appimage' ? '' : 'data-tip="Test mode: simulated, nothing is removed"'}>${a.kind === 'appimage' ? 'Remove' : 'Uninstall'}</button>`}</div>`).join('')
      || '<div class="empty"><p>No apps match.</p></div>'}
      <div class="t3 xs" style="padding:16px 12px">Snap, Flatpak, apt and AppImage apps with a menu entry. Apps your desktop needs are marked System and can't be removed here. For apt apps, Reclaim refuses if removing one would take any other package with it.${d.can_uninstall ? '' : ' <b>Test mode:</b> these are your real apps, so uninstalling is simulated.'}</div>`;
    R.$$('[data-left]', body).forEach(b => b.onclick = () => this.trashLeftover(b.closest('.li').dataset.path));
    R.$$('.app-row[data-id]', body).forEach(r => {
      const a = d.apps.find(x => x.id === r.dataset.id && x.kind === r.dataset.kind);
      r.onmousedown = () => { this.cur = a.id; R.$$('.app-row').forEach(x => x.classList.toggle('cur', x === r)); };
      const un = R.$('[data-un]', r); un && (un.onclick = () => this.uninstall(a));
      r.oncontextmenu = e => {
        e.preventDefault();
        R.menu({ x: e.clientX, y: e.clientY }, [
          ...(a.data_path ? [{ icon: 'folderOpen', label: 'Show data in Files', run: () => R.showInFiles(a.data_path) }] : []),
          { icon: 'copy', label: `Copy ${{ snap: 'snap name', flatpak: 'app ID', apt: 'package name', appimage: 'path' }[a.kind]}`, run: () => R.copy(a.id) },
          ...(a.kind === 'appimage' ? [{ icon: 'folderOpen', label: 'Show in Files', run: () => R.showInFiles(a.path) }] : []),
          ...(a.protected ? [] : ['-', { icon: 'trash', label: a.kind === 'appimage' ? 'Move to Trash…' : 'Uninstall…', danger: true, run: () => this.uninstall(a) }]),
        ]);
      };
    });
    if (this.cur) { const r = R.$(`.app-row[data-id="${CSS.escape(this.cur)}"]`, body); r && setTimeout(() => r.scrollIntoView({ block: 'center' }), 30); }
  },

  async uninstall(a) {
    const simulate = !R.state.apps.can_uninstall && a.kind !== 'appimage';
    let removeData = false;
    const ok = await new Promise(resolve => {
      const d = R.dialog(`<div class="db"><div class="row" style="gap:14px">${a.icon ? `<img class="appicon" src="${a.icon}" style="width:48px;height:48px">` : ''}<div class="col"><h2>Uninstall ${R.esc(a.name)}?</h2><span class="t3 sm">${this.KINDS[a.kind]} · ${R.fmt.size(a.size)}</span></div></div>
        <div class="tx">${{ snap: 'Snap keeps an automatic snapshot of the app\'s data, so you can restore it with <b>snap restore</b> if you reinstall.',
          flatpak: 'You can reinstall it any time from App Center or Flathub.',
          apt: 'Its system settings are kept, and libraries only it used show up later under Unused packages. Reinstall it any time with apt or App Center.',
          appimage: 'The AppImage file and its menu entry go to the Trash, so you can restore them from Files.' }[a.kind]}</div>
        ${a.data_path && a.kind === 'flatpak' && !simulate ? `<label class="row" style="margin-top:16px;gap:10px" id="ud-row"><button class="ck" id="ud-ck"></button><span>Also move its settings and data (${R.fmt.size(a.data_size)}) to the Trash</span></label>` : ''}
        ${simulate ? '<div class="warnrow" style="margin-top:14px">' + R.icon('info', 's') + '<span><b>Test mode:</b> this is a simulation. Reclaim runs the same safety checks, but nothing is removed and no password is asked.</span></div>'
          : a.kind === 'snap' || a.kind === 'apt' ? '<div class="tx t3 sm" style="margin-top:10px">You\'ll be asked for your password.</div>' : ''}</div>
        <div class="df"><button class="btn" data-r="0">Cancel</button><button class="btn danger" data-r="1">${a.kind === 'appimage' ? 'Move to Trash' : simulate ? 'Simulate uninstall' : 'Uninstall'}</button></div>`, { onClose: () => resolve(false) });
      const ck = R.$('#ud-ck', d.el);
      ck && (R.$('#ud-row', d.el).onclick = () => { removeData = !removeData; ck.classList.toggle('on', removeData); });
      R.$$('[data-r]', d.el).forEach(b => b.onclick = () => { resolve(b.dataset.r === '1'); d.close(); });
    });
    if (!ok) return;
    const row = R.$(`.app-row[data-id="${CSS.escape(a.id)}"][data-kind="${a.kind}"]`);
    row && (row.style.opacity = '.45');
    try {
      const res = await R.rpc('uninstall_app', { kind: a.kind, app_id: a.id, remove_data: removeData });
      R.toast(res.simulated ? `${res.message} (${R.fmt.size(res.freed)} would be freed)` : `${res.message} · ${R.fmt.size(res.freed)} freed`);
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

/* Apps › Startup: what starts when you log in (XDG autostart). Turning a system entry off writes a
   per-user override in ~/.config/autostart; the system file is never changed. */
R.pages.startup = {
  showSystem: false,
  render(root, tabs) {
    root.innerHTML = `<div class="ph"><div class="grow"><h1>Apps</h1><div class="sub" id="st-sub">Apps that start when you log in. Fewer means a faster, lighter start.</div></div>${tabs}
      <button class="btn icon" id="st-re" data-tip="Refresh">${R.icon('refresh')}</button></div>
      <div class="scroll list" id="st-body"></div>`;
    R.$$('#ap-tab button', root).forEach(b => b.onclick = () => R.go('apps', { tab: b.dataset.t }));
    R.$('#st-re', root).onclick = () => this.load();
    R.state.startup ? this.draw() : this.load();
  },
  async load() {
    const body = R.$('#st-body');
    body.innerHTML = Array.from({ length: 5 }, () => `<div style="padding:10px 12px"><div class="skel" style="height:40px"></div></div>`).join('');
    try { R.state.startup = await R.rpc('startup'); } catch (e) { body.innerHTML = `<div class="empty"><p>${R.esc(e.message)}</p></div>`; return; }
    this.draw();
  },
  draw() {
    const body = R.$('#st-body'); if (!body) return;
    const all = R.state.startup.entries, hidden = all.filter(e => e.hidden_entry).length;
    const list = all.filter(e => this.showSystem || !e.hidden_entry);
    const on = all.filter(e => e.enabled && !e.hidden_entry).length;
    R.$('#st-sub').textContent = `${on} app${on === 1 ? '' : 's'} start when you log in. Fewer means a faster, lighter start.`;
    const row = e => `<div class="li" data-file="${R.esc(e.file)}" style="grid-template-columns:36px minmax(0,1fr) 110px 46px">
        ${e.icon ? `<img class="appicon" src="${e.icon}" style="width:32px;height:32px" alt="">` : R.ico('power', e.enabled ? '#6ee7b7' : '#94a3b8', '')}
        <div class="col"><span class="t ell">${R.esc(e.name)}</span><span class="s2 ell" data-tip="${R.esc(e.exec)}">${R.esc(e.comment || e.exec)}</span></div>
        <span>${e.system ? `<span class="tag dim" data-tip="Installed for everyone in /etc/xdg/autostart. Turning it off only affects you.">System</span>` : '<span class="tag keep">Yours</span>'}</span>
        <button class="sw ${e.enabled ? 'on' : ''}" data-sw data-tip="${e.enabled ? 'Starts at login' : 'Off'}"></button></div>`;
    body.innerHTML = (list.length ? list.map(row).join('') : '<div class="empty"><p>Nothing starts at login.</p></div>')
      + `<div class="row" style="padding:16px 12px;gap:10px"><button class="sw ${this.showSystem ? 'on' : ''}" id="st-sys"></button><span class="t2 sm">Show desktop components (${hidden})</span>
         <span class="t3 xs" style="margin-left:auto">Changes apply from your next login.</span></div>`;
    R.$('#st-sys', body).onclick = () => { this.showSystem = !this.showSystem; this.draw(); };
    R.$$('.li[data-file]', body).forEach(r => {
      const e = all.find(x => x.file === r.dataset.file);
      R.$('[data-sw]', r).onclick = () => this.toggle(e);
      r.oncontextmenu = ev => { ev.preventDefault(); R.menu({ x: ev.clientX, y: ev.clientY }, [
        { icon: 'power', label: e.enabled ? 'Don’t start at login' : 'Start at login', run: () => this.toggle(e) },
        { icon: 'copy', label: 'Copy command', run: () => R.copy(e.exec) },
        ...(e.source === 'user' ? ['-', { icon: 'trash', label: 'Remove from startup…', danger: true, run: () => this.remove(e) }] : []),
      ]); };
    });
  },
  async toggle(e) {
    if (e.enabled && e.hidden_entry) {
      const ok = await R.confirm({ title: `Turn off ${e.name}?`, ok: 'Turn off', danger: true, body: 'This is part of your desktop. Turning it off can break features such as notifications, keyring unlocking or input methods. You can turn it back on here.' });
      if (!ok) return;
    }
    try { R.state.startup = await R.rpc('set_startup', { file: e.file, enabled: !e.enabled }); R.toast(`${e.name} ${e.enabled ? 'won’t start' : 'will start'} at login`); }
    catch (err) { R.toast(err.message, 'err'); }
    this.draw();
  },
  async remove(e) {
    const ok = await R.confirm({ title: `Remove ${e.name} from startup?`, ok: 'Remove', danger: true, body: 'Its startup entry goes to the Trash. The app itself stays installed.' });
    if (!ok) return;
    try { R.state.startup = await R.rpc('remove_startup', { file: e.file }); } catch (err) { R.toast(err.message, 'err'); }
    this.draw();
  },
};
