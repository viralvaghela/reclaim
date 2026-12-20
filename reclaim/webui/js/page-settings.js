/* Settings: grouped preference rows. */
R.pages = R.pages || {};

R.pages.settings = {
  render(root) {
    const s = R.state.settings, info = R.state.info;
    const prevScroll = R.$('.scroll', root), keep = prevScroll ? prevScroll.scrollTop : 0;
    const ACC = { mint: '#6ee7b7', lime: '#c4f135', blue: '#7ab4ff', violet: '#b9a4ff', amber: '#fcd34d', rose: '#fda4af' };
    root.innerHTML = `<div class="ph" style="max-width:800px;margin:0 auto;width:100%"><div class="grow"><h1>Settings</h1><div class="sub">Changes are saved as you make them</div></div></div><div class="scroll"><div class="prefs">
      <div class="pg-t">Appearance</div>
      <div class="boxed">
        <div class="pr"><div class="tx"><div class="t">Theme</div></div>
          <div class="seg" id="s-theme">${[['system', 'System'], ['dark', 'Dark'], ['light', 'Light'], ['black', 'Black']].map(([v, l]) => `<button data-v="${v}" class="${s.theme === v ? 'on' : ''}">${l}</button>`).join('')}</div></div>
        <div class="pr"><div class="tx"><div class="t">Accent colour</div></div>
          <div class="swatches">${Object.entries(ACC).map(([k, c]) => `<button data-acc="${k}" class="${s.accent === k ? 'on' : ''}" style="background:${c}" data-tip="${k[0].toUpperCase() + k.slice(1)}"></button>`).join('')}</div></div>
        <div class="pr"><div class="tx"><div class="t">Reduce motion</div><div class="d">Stops animations and the spinning 3D charts</div></div><button class="sw ${s.reduce_motion ? 'on' : ''}" id="s-mo"></button></div>
      </div>

      <div class="pg-t">Cleanup rules</div>
      <div class="boxed">
        <div class="pr"><div class="tx"><div class="t">Pre-select projects untouched for</div><div class="d">Build folders of more recent projects are listed but not ticked</div></div>
          <input type="range" class="rng" id="s-stale" min="7" max="365" value="${s.stale_days}"><b class="num" id="s-stale-v" style="width:62px;text-align:right">${s.stale_days} days</b></div>
        <div class="pr"><div class="tx"><div class="t">Pre-select emulators unused for</div></div>
          <input type="range" class="rng" id="s-avd" min="14" max="730" value="${s.avd_stale_days}"><b class="num" id="s-avd-v" style="width:62px;text-align:right">${s.avd_stale_days} days</b></div>
      </div>

      <div class="pg-t">Excluded folders</div>
      <div class="boxed">
        ${s.excludes.map((p, i) => `<div class="pr">${R.ico('folder', '#94a3b8', 's')}<div class="tx"><div class="t ell">${R.esc(R.fmt.tilde(p))}</div></div><button class="btn ico sm flat" data-rm="${i}" data-tip="Remove">${R.icon('x', 's')}</button></div>`).join('')}
        <div class="pr"><div class="tx"><div class="d">${s.excludes.length ? 'Nothing inside these folders is ever suggested.' : 'Folders you add here are never suggested for cleanup.'}</div></div><button class="btn sm" id="s-add">${R.icon('plus', 's')}Add folder…</button></div>
      </div>

      ${s.ignored.length ? `<div class="pg-t">Hidden items</div><div class="boxed">${s.ignored.map((p, i) => `<div class="pr">${R.ico('eyeOff', '#94a3b8', 's')}<div class="tx"><div class="t ell mono sm">${R.esc(p)}</div></div><button class="btn sm" data-un="${i}">Show again</button></div>`).join('')}</div>` : ''}

      <div class="pg-t">Files</div>
      <div class="boxed">
        <div class="pr"><div class="tx"><div class="t">Large files start at</div></div><button class="btn sm" id="s-large">${s.large_min_mb >= 1000 ? s.large_min_mb / 1000 + ' GB' : s.large_min_mb + ' MB'}${R.icon('chevron', 's')}</button></div>
        <div class="pr"><div class="tx"><div class="t">Ignore duplicates smaller than</div></div><button class="btn sm" id="s-dup">${s.dup_min_mb ? s.dup_min_mb + ' MB' : 'No minimum'}${R.icon('chevron', 's')}</button></div>
      </div>

      <div class="pg-t">Schedule</div>
      <div class="boxed">
        <div class="pr"><div class="tx"><div class="t">Weekly check</div><div class="d">${info.reminder_available ? 'Checks once a week in the background and notifies you. Never deletes anything on its own.' : 'Not available in test mode'}</div></div>
          <button class="sw ${s.reminder ? 'on' : ''}" id="s-rem" ${info.reminder_available ? '' : 'disabled'}></button></div>
        <div class="pr"><div class="tx"><div class="t">Notify when at least</div><div class="d">can be freed safely</div></div><button class="btn sm" id="s-gb">${s.reminder_gb} GB${R.icon('chevron', 's')}</button></div>
        <div class="pr"><div class="tx"><div class="t">Warn me before space runs out</div><div class="d">${info.reminder_available ? 'Checks every hour and notifies you (at most once a day) when your home drive has less free space than this.' : 'Not available in test mode'}</div></div>
          <button class="btn sm" id="s-lowpct" ${info.reminder_available ? '' : 'disabled'}>${s.low_disk_pct}% free${R.icon('chevron', 's')}</button>
          <button class="sw ${s.low_disk_alert ? 'on' : ''}" id="s-low" ${info.reminder_available ? '' : 'disabled'}></button></div>
        <div class="pr"><div class="tx"><div class="t">Clean caches automatically</div><div class="d">${info.reminder_available ? 'During the weekly check, empty caches that rebuild themselves (developer, browser and app caches, never while that browser or app is open). Nothing that needs your password, no project folders, no personal files.' : 'Not available in test mode'}</div></div>
          <button class="sw ${s.auto_clean ? 'on' : ''}" id="s-auto" ${info.reminder_available ? '' : 'disabled'}></button></div>
      </div>

      <div class="pg-t">About</div>
      <div class="boxed">
        <div class="pr">${R.LOGO.replace('class="logo"', 'style="width:36px;height:36px;flex:none"')}<div class="tx"><div class="t">Reclaim ${R.esc(info.version)}</div><div class="d">Made by Viral Vaghela · github.com/viralvaghela/reclaim · Instagram @Viral_Codes</div><div class="d">Open source under the MIT licence · ${R.esc(info.distro)}${info.sandbox ? ' · <span style="color:var(--c-review)">test mode</span>' : ''}</div></div></div>
        <div class="pr"><div class="tx"><div class="t">How Reclaim keeps you safe</div><div class="d" style="line-height:1.55">Files are only removed inside your home folder, never under .ssh, .gnupg or keyrings, never by following a shortcut, and never inside installed apps. Large files, duplicates, similar photos, clutter and installers go to the Trash. Browser data is only touched while that browser is closed, and history is cleared without losing bookmarks. System items go through a helper that can only do a short list of fixed operations and checks each one against the live system first.</div></div></div>
        <div class="pr"><div class="tx"><div class="t">Keyboard shortcuts</div><div class="d">Ctrl K search · Ctrl R scan · Alt 1–5 switch tabs · Ctrl , settings · ↑↓ move · Space mark · Enter details · Ctrl A mark all</div></div></div>
      </div>
      <div style="height:20px"></div></div></div>`;

    const save = async (patch, rerender = true) => {
      try { R.state.settings = await R.rpc('set_settings', { values: patch }); R.applyTheme(); if (rerender) this.render(root); }
      catch (e) { R.toast(e.message, 'err'); }
    };
    const st = root.querySelector('.scroll');
    R.$$('#s-theme button', root).forEach(b => b.onclick = () => save({ theme: b.dataset.v }));
    R.$$('[data-acc]', root).forEach(b => b.onclick = () => save({ accent: b.dataset.acc }));
    R.$('#s-mo', root).onclick = () => save({ reduce_motion: !s.reduce_motion });
    [['s-stale', 'stale_days'], ['s-avd', 'avd_stale_days']].forEach(([id, key]) => {
      const el = R.$('#' + id, root);
      el.oninput = () => R.$('#' + id + '-v', root).textContent = el.value + ' days';
      el.onchange = () => save({ [key]: +el.value }, false).then(() => { R.toast('Saved. Rescanning…'); R.runScan(true); });
    });
    R.$('#s-add', root).onclick = async () => { const p = await R.rpc('pick_folder').catch(() => null); if (p) { await save({ excludes: [...s.excludes, p] }); R.runScan(true); } };
    R.$$('[data-rm]', root).forEach(b => b.onclick = async () => { await save({ excludes: s.excludes.filter((_, i) => i !== +b.dataset.rm) }); R.runScan(true); });
    R.$$('[data-un]', root).forEach(b => b.onclick = async () => { R.state.settings = await R.rpc('unignore', { item_id: s.ignored[+b.dataset.un] }); this.render(root); R.runScan(true); });
    R.$('#s-rem', root).onclick = async () => {
      try { R.state.settings = await R.rpc('set_reminder', { enabled: !s.reminder }); if (!R.state.settings.reminder && R.state.settings.auto_clean) R.state.settings = await R.rpc('set_settings', { values: { auto_clean: false } }); R.toast(R.state.settings.reminder ? 'Weekly check is on' : 'Weekly check is off'); } catch (e) { R.toast(e.message, 'err'); }
      this.render(root);
    };
    R.$('#s-low', root).onclick = async () => {
      try { R.state.settings = await R.rpc('set_low_disk_alert', { enabled: !s.low_disk_alert }); R.toast(R.state.settings.low_disk_alert ? 'You\'ll be warned before space runs out' : 'Low-space warning is off'); }
      catch (e) { R.toast(e.message, 'err'); }
      this.render(root);
    };
    R.$('#s-lowpct', root).onclick = e => R.dropdown(e.currentTarget, [5, 10, 15, 20].map(v => [v, v + '% free']), s.low_disk_pct, v => save({ low_disk_pct: v }));
    R.$('#s-auto', root).onclick = async () => {
      try {
        if (!s.auto_clean && !s.reminder) R.state.settings = await R.rpc('set_reminder', { enabled: true });
        R.state.settings = await R.rpc('set_settings', { values: { auto_clean: !s.auto_clean } });
        R.toast(R.state.settings.auto_clean ? 'Caches will be cleaned automatically each week' : 'Automatic cleaning is off');
      } catch (e) { R.toast(e.message, 'err'); }
      this.render(root);
    };
    R.$('#s-large', root).onclick = e => R.dropdown(e.currentTarget, [[50, '50 MB'], [100, '100 MB'], [250, '250 MB'], [500, '500 MB'], [1000, '1 GB']], s.large_min_mb, v => { R.state.large = null; save({ large_min_mb: v }); });
    R.$('#s-dup', root).onclick = e => R.dropdown(e.currentTarget, [[0, 'No minimum'], [1, '1 MB'], [5, '5 MB'], [10, '10 MB'], [50, '50 MB']], s.dup_min_mb, v => save({ dup_min_mb: v }));
    R.$('#s-gb', root).onclick = e => R.dropdown(e.currentTarget, [1, 2, 5, 10, 20, 50].map(v => [v, v + ' GB']), s.reminder_gb, v => save({ reminder_gb: v }));
    st.scrollTop = keep;
  },
};
