/* Clean: the planet, the category strip, and each category's treemap + list. */
R.pages = R.pages || {};

R.pages.clean = {
  view: 'home',            // 'home' or a category name
  phase: 'ready',          // ready | cleaning | done
  open: new Set(), cur: null,

  render(root, opts = {}) {
    if (opts.cat) { this.view = opts.cat; this.cur = opts.focus || null; if (opts.focus) this.open.add(opts.focus); }
    else if (!opts.keep) this.view = this.phase === 'done' ? 'home' : this.view;
    root.innerHTML = `<div class="home" id="cl-home"><canvas class="planet" id="cl-planet"></canvas><div class="legend-float" id="cl-lf"></div><div id="cl-stage"></div></div><div class="tiles" id="cl-tiles"></div>`;
    const lf = R.$('#cl-lf', root);
    this.planet = new R.Planet(R.$('#cl-planet', root), {
      onHover: (key, e) => {
        R.$$('.tile', root).forEach(t => t.classList.toggle('hov', t.dataset.key === key));
        if (!key || !e) { lf.classList.remove('on'); return; }
        const cat = this.catByKey(key); if (!cat) return;
        const its = this.items(cat), sel = its.filter(i => R.state.selected.has(i.id)).reduce((a, i) => a + i.size, 0);
        lf.innerHTML = `<b>${R.esc(cat)}</b><div class="t2 num">${R.fmt.size(its.reduce((a, i) => a + i.size, 0))} · ${R.fmt.size(sel)} selected</div>`;
        const r = R.$('#cl-home').getBoundingClientRect();
        lf.style.left = (e.clientX - r.left + 16) + 'px'; lf.style.top = (e.clientY - r.top + 16) + 'px';
        lf.classList.add('on');
      },
      onClick: key => { const cat = this.catByKey(key); cat && this.openCat(cat); },
    });
    if (!R.state.scan) this.planet.setProgress(Math.min(.97, R.state.scanSteps.length / this.stepList().length));
    else this.feedPlanet();
    this.draw();
  },

  /* ---- data helpers ---------------------------------------------------------------- */
  items(cat) { return R.state.scan ? R.state.scan.items.filter(i => i.category === cat) : []; },
  cats() {
    if (!R.state.scan) return [];
    const order = Object.keys(R.CATS), present = [...new Set(R.state.scan.items.map(i => i.category))];
    return present.sort((a, b) => order.indexOf(a) - order.indexOf(b));
  },
  catByKey(key) { return Object.keys(R.CATS).find(c => R.CATS[c].key === key); },
  selectedItems() { return R.state.scan ? R.state.scan.items.filter(i => R.state.selected.has(i.id)) : []; },
  stepList() { return R.state.info.scan_steps || ['caches', 'projects', 'android', 'personal']; },
  feedPlanet() {
    if (!this.planet) return;
    this.planet.setProgress(1);
    this.planet.setData(this.cats().map(c => {
      const its = this.items(c);
      return { key: R.CATS[c].key, hex: R.CATS[c].hex, size: its.reduce((a, i) => a + i.size, 0), selected: its.some(i => R.state.selected.has(i.id)) };
    }));
  },
  syncPlanetSelection() {
    if (!this.planet) return;
    const sel = {};
    this.cats().forEach(c => { sel[R.CATS[c].key] = this.items(c).some(i => R.state.selected.has(i.id)); });
    this.planet.setSelected(sel);
  },

  /* ---- drawing ------------------------------------------------------------------------ */
  draw() {
    this.drawTiles();
    const stage = R.$('#cl-stage'), canvas = R.$('#cl-planet');
    if (this.view !== 'home' && R.state.scan && this.items(this.view).length) {
      canvas.style.opacity = '0'; canvas.style.pointerEvents = 'none';
      this.drawCategory(stage);
    } else {
      this.view = 'home';
      canvas.style.opacity = '1'; canvas.style.pointerEvents = '';
      canvas.style.transition = 'opacity .4s';
      this.drawHero(stage);
    }
  },

  drawHero(stage) {
    const scan = R.state.scan, k = n => { const p = R.fmt.parts(n); return `${p.v}<small>${p.u}</small>`; };
    const disk = scan ? (scan.disks.find(d => d.has_home) || scan.disks[0]) : (R.state.disks || [])[0];
    const health = d => !d || !d.health ? '' : d.health.ok
      ? ` <span class="t3" data-tip="${R.esc(`Drive health: no problems reported${d.health.hours ? ` · ${R.fmt.int(d.health.hours)} hours powered on` : ''}`)}">· <span style="color:var(--c-safe)">Healthy</span>${d.health.temp_c ? ` · ${d.health.temp_c}°C` : ''}</span>`
      : ` <span style="color:var(--c-danger)" data-tip="${R.esc(d.health.warnings.join(', ') || 'The drive reports a problem')}">· ${R.icon('warn', 's')} Drive problem: back up your files</span>`;
    const growth = g => !g || !g.items.length ? '' : `<div class="t3 sm" style="margin-top:14px">Since ${R.fmt.date(g.since)}: ${g.items.map(([c, v]) => `<b style="color:${R.cat(c).hex}">${R.esc(c)}</b> +${R.fmt.size(v)}`).join(' · ')}</div>`;
    const driveChip = d => d ? `<div class="drive">${R.icon('drive')}<span><b style="color:var(--t1)">${R.fmt.size(d.free)}</b> free on ${R.esc(d.label)}${health(d)}</span>
      <div class="meter"><i style="width:${((d.total - d.free) / d.total * 100).toFixed(1)}%;background:var(--t3)"></i></div></div>` : '';
    let html;
    if (!scan) {
      const steps = this.stepList(), done = new Set(R.state.scanSteps);
      html = `<div class="eyebrow"><span class="spin"></span>Scanning your system</div>
        <div class="big" id="cl-big">${Math.round(done.size / steps.length * 100)}<small>%</small></div>
        <div class="lead">Looking for old app versions, unused packages, caches and forgotten build folders.</div>
        <div class="steps">${steps.map(s => `<span class="${done.has(s) ? 'done' : ''}" data-step="${s}">${s === 'residual' ? 'leftovers' : s.replace(/_/g, ' ')}</span>`).join('')}</div>`;
    } else if (this.phase === 'cleaning') {
      html = `<div class="eyebrow"><span class="spin"></span>Cleaning up</div><div class="big" id="cl-big">${k(this.remaining)}</div>
        <div class="lead" id="cl-lead">Removing ${this.cleaningCount} items…</div>`;
    } else if (this.phase === 'done') {
      const r = this.result;
      html = `<div class="eyebrow">${R.icon('check', 's')}${r.failed ? `Done, with ${r.failed} problem${r.failed > 1 ? 's' : ''}` : 'All done'}</div>
        <div class="big" id="cl-big" style="color:var(--accent)">${k(r.freed)}</div>
        <div class="lead">freed${disk ? `. <b>${R.esc(disk.label)}</b> now has <b>${R.fmt.size(disk.free)}</b> free` : ''}.${r.failed ? ` ${r.failed} item${r.failed > 1 ? 's' : ''} couldn't be removed.` : ''}</div>
        <div class="cta"><button class="btn primary xl" id="cl-ok">Done</button>${r.freed ? `<button class="btn xl pill" id="cl-share">${R.icon('external')}Share card</button>` : ''}${r.failed ? '<button class="btn xl pill" id="cl-why">See problems</button>' : ''}</div>`;
    } else if (!scan.items.length) {
      html = `<div class="eyebrow">${R.icon('check', 's')}All clean</div><div class="big">0<small>B</small></div>
        <div class="lead">Nothing worth removing right now. Check back in a few weeks, or turn on the weekly check in Settings.</div>
        <div class="cta"><button class="btn xl pill" id="cl-rescan">${R.icon('refresh')}Scan again</button></div>${driveChip(disk)}`;
    } else {
      const total = scan.items.reduce((a, i) => a + i.size, 0), sel = this.selectedItems(), selSize = sel.reduce((a, i) => a + i.size, 0);
      html = `<div class="eyebrow">Ready to clean</div><div class="big" id="cl-big">${k(selSize)}</div>
        <div class="lead">Selected out of <b>${R.fmt.size(total)}</b> found. Open a category below, or touch the planet, to choose what goes.</div>
        <div class="cta"><button class="btn primary xl" id="cl-go" ${sel.length ? '' : 'disabled'}>${R.icon('broom')}Clean ${R.fmt.size(selSize)}</button>
          <button class="btn xl pill" id="cl-rescan">Scan again</button></div>${driveChip(disk)}${growth(scan.growth)}`;
    }
    stage.innerHTML = `<div class="phero">${html}</div>`;
    const on = (id, fn) => { const b = R.$('#' + id, stage); b && (b.onclick = fn); };
    on('cl-go', () => this.confirmClean());
    on('cl-rescan', () => R.runScan());
    on('cl-ok', () => { this.phase = 'ready'; this.draw(); });
    on('cl-why', () => this.showProblems());
    on('cl-share', () => R.shareCard(this.result).catch(e => R.toast(e.message, 'err')));
  },

  drawTiles() {
    const el = R.$('#cl-tiles'); if (!el) return;
    if (!R.state.scan) {
      el.innerHTML = Object.entries(R.CATS).map(([c, m]) => `<div class="tile empty-tile"><div class="ti" style="color:${m.hex}">${R.icon(m.key)}<span style="color:var(--t2)">${R.esc(c.split(' ')[0] === 'Old' ? 'App versions' : c)}</span></div><div class="tv"><div class="skel" style="height:10px;width:50px;margin-top:4px"></div></div></div>`).join('');
      return;
    }
    el.innerHTML = this.cats().map(c => {
      const m = R.CATS[c], its = this.items(c), total = its.reduce((a, i) => a + i.size, 0);
      const sel = its.filter(i => R.state.selected.has(i.id)).reduce((a, i) => a + i.size, 0);
      return `<button class="tile ${this.view === c ? 'on' : ''}" data-cat="${R.esc(c)}" data-key="${m.key}">
        <div class="ti"><span style="color:${m.hex};display:grid">${R.icon(m.key)}</span><span class="ell">${R.esc(c)}</span></div>
        <div class="tv">${R.fmt.size(total)}${sel && sel < total ? ` <span class="t3">· ${R.fmt.size(sel)} selected</span>` : ''}</div>
        <div class="meter"><i style="width:${total ? (sel / total * 100).toFixed(1) : 0}%;background:${m.hex}"></i></div></button>`;
    }).join('');
    R.$$('.tile', el).forEach(t => {
      t.onclick = () => this.view === t.dataset.cat ? this.closeCat() : this.openCat(t.dataset.cat);
      t.onmouseenter = () => this.planet && this.planet.setHover(t.dataset.key);
      t.onmouseleave = () => this.planet && this.planet.setHover(null);
    });
  },

  openCat(cat) { if (this.phase !== 'ready') return; this.view = cat; this.cur = null; R.tip.hide(); this.draw(); },
  closeCat() { this.view = 'home'; this.draw(); },

  /* ---- category view ------------------------------------------------------------------ */
  drawCategory(stage) {
    const cat = this.view, m = R.CATS[cat] || R.cat(cat), its = this.items(cat).sort((a, b) => b.size - a.size);
    stage.innerHTML = `<div class="catview" style="position:absolute;inset:0">
      <aside class="catside">
        <button class="btn ghost sm back" id="cv-back">${R.icon('chevronR', 's').replace('class="i s"', 'class="i s" style="transform:rotate(180deg)"')}Overview</button>
        ${R.ico(m.key, m.hex, 'l')}
        <h2>${R.esc(cat)}</h2><div class="desc">${R.esc(m.desc || '')}</div>
        <div class="stat"><div><div class="v" id="cv-found">${R.fmt.size(its.reduce((a, i) => a + i.size, 0))}</div><div class="k">found in ${its.length} item${its.length > 1 ? 's' : ''}</div></div>
          <div><div class="v" id="cv-sel" style="color:var(--accent)"></div><div class="k" id="cv-seln"></div></div></div>
        <div class="row" style="margin-top:18px"><button class="btn sm" id="cv-all">Select all</button><button class="btn sm ghost" id="cv-none">Select none</button></div>
        <span class="sp"></span>
        <button class="btn primary xl" id="cv-clean" style="margin-top:24px;width:100%"></button>
      </aside>
      <section class="catmain"><div class="treemap" id="cv-tm"></div>
        <div class="scroll list" id="cv-list" style="padding:12px 0 24px"></div></section></div>`;
    R.$('#cv-back', stage).onclick = () => this.closeCat();
    R.$('#cv-all', stage).onclick = () => { its.forEach(i => R.state.selected.add(i.id)); this.refreshCat(); };
    R.$('#cv-none', stage).onclick = () => { its.forEach(i => R.state.selected.delete(i.id)); this.refreshCat(); };
    R.$('#cv-clean', stage).onclick = () => this.confirmClean(its.filter(i => R.state.selected.has(i.id)));
    const list = R.$('#cv-list', stage);
    R.listKeys(list, {
      rows: () => R.$$('.li', list), getCur: () => Math.max(0, R.$$('.li', list).findIndex(r => r.dataset.id === this.cur)),
      setCur: i => this.setCur(R.$$('.li', list)[i].dataset.id), toggle: i => this.toggle(R.$$('.li', list)[i].dataset.id),
      open: i => this.expand(R.$$('.li', list)[i].dataset.id),
    });
    list.addEventListener('keydown', e => { if (e.ctrlKey && e.key.toLowerCase() === 'a') { e.preventDefault(); its.forEach(i => R.state.selected.add(i.id)); this.refreshCat(); } });
    this.refreshCat();
    if (this.cur) setTimeout(() => { const r = R.$(`#cv-list .li[data-id="${CSS.escape(this.cur)}"]`); r && r.scrollIntoView({ block: 'center' }); }, 50);
  },

  refreshCat() {
    const cat = this.view, m = R.CATS[cat] || R.cat(cat), its = this.items(cat).sort((a, b) => b.size - a.size);
    const sel = its.filter(i => R.state.selected.has(i.id)), selSize = sel.reduce((a, i) => a + i.size, 0);
    R.$('#cv-sel').textContent = R.fmt.size(selSize);
    R.$('#cv-seln').textContent = `selected in ${sel.length} item${sel.length === 1 ? '' : 's'}`;
    const cb = R.$('#cv-clean');
    cb.innerHTML = `${R.icon('broom')}Clean ${R.fmt.size(selSize)}`; cb.disabled = !sel.length;
    const tmEl = R.$('#cv-tm');
    this.tm = R.charts.treemap(tmEl, its.map(i => ({ id: i.id, label: i.title.replace(/^node_modules in |^Rust build output in |^Python environment /, ''), value: i.size, hex: m.hex, off: !R.state.selected.has(i.id) })), {
      onClick: r => this.toggle(r.id),
      onHover: r => R.$$('#cv-list .li').forEach(x => x.classList.toggle('cur', r ? x.dataset.id === r.id : x.dataset.id === this.cur)),
    });
    const list = R.$('#cv-list'), st = list.scrollTop;
    list.innerHTML = its.map(i => {
      const open = this.open.has(i.id);
      return `<div class="li ${this.cur === i.id ? 'cur' : ''}" data-id="${R.esc(i.id)}" style="grid-template-columns:18px minmax(0,1fr) auto 88px">
        <button class="ck ${R.state.selected.has(i.id) ? 'on' : ''}" tabindex="-1"></button>
        <div class="col"><span class="t ell">${R.esc(i.title)}</span><span class="s2 ell">${R.esc(i.where || i.why)}</span></div>
        <div class="row" style="gap:5px">${i.blocked ? `<span class="tag warn" data-tip="${R.esc(i.blocked)}">${R.icon('warn', 's')}App open</span>` : ''}${i.warning ? `<span class="tag warn" data-tip="${R.esc(i.warning)}">${R.icon('warn', 's')}</span>` : ''}${i.safety === 'review' ? '<span class="tag review">Review</span>' : '<span class="tag safe">Safe</span>'}${i.needs_root ? `<span class="tag lock" data-tip="Needs your password">${R.icon('lock', 's')}</span>` : ''}</div>
        <div class="sz">${R.fmt.size(i.size)}</div>
        ${open ? `<div style="grid-column:2/-1;padding:4px 0 8px" class="dp">
          ${i.blocked || i.warning ? `<div class="sec" style="margin-top:6px"><div class="tx" style="color:#fdba74">${R.esc(i.blocked || i.warning)}</div></div>` : ''}
          <div class="sec" style="margin-top:6px"><div class="lb">What it is</div><div class="tx">${R.esc(i.why)}</div></div>
          <div class="sec"><div class="lb">If you need it again</div><div class="tx">${R.esc(i.restore)}</div></div>
          ${i.action.paths[0] ? `<div class="sec"><div class="lb">Location</div>${i.action.paths.map(p => `<div class="path" data-tip="${R.esc(p)}">${R.esc(R.fmt.tilde(p))}</div>`).join('')}</div>` : ''}
          ${i.contents.length ? `<div class="sec"><div class="lb">Includes ${i.contents.length}</div><div class="pk">${i.contents.slice(0, 200).map(x => `<span>${R.esc(x)}</span>`).join('')}</div></div>` : ''}
          <div class="acts">${i.action.paths[0] ? `<button class="btn sm" data-act="open">${R.icon('folderOpen', 's')}Show in Files</button>` : ''}<button class="btn sm ghost" data-act="hide">${R.icon('eyeOff', 's')}Never show this</button></div>
        </div>` : ''}</div>`;
    }).join('');
    list.scrollTop = st;
    R.$$('.li', list).forEach(r => {
      const id = r.dataset.id, item = its.find(i => i.id === id);
      r.onmousedown = e => { if (e.button === 0 && !e.target.closest('button, .dp')) this.setCur(id); };
      r.onclick = e => { if (e.target.closest('.ck')) this.toggle(id); else if (!e.target.closest('.dp, button')) this.expand(id); };
      r.onmouseenter = () => this.tm && this.tm.highlight(id);
      r.onmouseleave = () => this.tm && this.tm.highlight(null);
      R.$$('[data-act]', r).forEach(b => b.onclick = () => b.dataset.act === 'open' ? R.showInFiles(item.action.paths[0]) : this.hide(id));
      r.oncontextmenu = e => {
        e.preventDefault(); this.setCur(id);
        R.menu({ x: e.clientX, y: e.clientY }, [
          { icon: R.state.selected.has(id) ? 'x' : 'check', label: R.state.selected.has(id) ? 'Don’t clean' : 'Mark for cleanup', sc: 'Space', run: () => this.toggle(id) },
          { icon: 'info', label: this.open.has(id) ? 'Hide details' : 'Details', sc: 'Enter', run: () => this.expand(id) },
          ...(item.action.paths[0] ? [{ icon: 'folderOpen', label: 'Show in Files', run: () => R.showInFiles(item.action.paths[0]) }, { icon: 'copy', label: 'Copy path', run: () => R.copy(item.action.paths[0]) }] : []),
          '-', { icon: 'eyeOff', label: 'Never show this item', run: () => this.hide(id) },
        ]);
      };
    });
    this.drawTiles(); this.syncPlanetSelection(); R.updateBadges();
  },
  setCur(id) { this.cur = id; R.$$('#cv-list .li').forEach(r => r.classList.toggle('cur', r.dataset.id === id)); },
  toggle(id) { const s = R.state.selected; s.has(id) ? s.delete(id) : s.add(id); this.cur = id; this.refreshCat(); },
  expand(id) { this.open.has(id) ? this.open.delete(id) : this.open.add(id); this.cur = id; this.refreshCat(); },
  async hide(id) {
    R.state.settings = await R.rpc('ignore', { item_id: id });
    R.state.scan.items = R.state.scan.items.filter(i => i.id !== id); R.state.selected.delete(id);
    R.toast('Hidden. You can bring it back in Settings.');
    this.items(this.view).length ? this.refreshCat() : this.closeCat();
    this.feedPlanet();
  },

  /* ---- scan hooks ------------------------------------------------------------------------- */
  onScanStep() {
    const steps = this.stepList(), done = new Set(R.state.scanSteps);
    R.$$('[data-step]').forEach(s => s.classList.toggle('done', done.has(s.dataset.step)));
    const big = R.$('#cl-big'); if (big && !R.state.scan) big.innerHTML = `${Math.round(done.size / steps.length * 100)}<small>%</small>`;
    this.planet && this.planet.setProgress(Math.min(.97, done.size / steps.length));
  },
  onScanDone() {
    if (!R.$('#cl-home')) return;
    if (this.phase === 'done') { this.drawTiles(); return this.feedPlanet(); }
    this.feedPlanet(); this.draw();
  },
  cleanSafe() {
    if (!R.state.scan) return;
    R.state.selected = new Set(R.state.scan.items.filter(i => i.preselect).map(i => i.id));
    this.syncPlanetSelection(); this.confirmClean();
  },

  /* ---- cleaning ---------------------------------------------------------------------------- */
  async confirmClean(its) {
    its = its || this.selectedItems();
    if (!its.length) return;
    const total = its.reduce((a, i) => a + i.size, 0), byCat = {};
    its.forEach(i => byCat[i.category] = (byCat[i.category] || 0) + i.size);
    const root = its.filter(i => i.needs_root).length;
    const warns = [...its.filter(i => i.warning).map(i => i.warning), ...its.filter(i => i.blocked).map(i => `${i.title}: ${i.blocked} It will be skipped.`)];
    const ok = await R.confirm({
      title: `Clean ${R.fmt.size(total)}?`, ok: 'Clean up',
      body: `${its.length} item${its.length > 1 ? 's' : ''} will be removed.${root ? ` ${root} ${root > 1 ? 'are system items' : 'is a system item'}, so you'll be asked for your password once.` : ''}`,
      extra: Object.entries(byCat).map(([c, v]) => `<div class="sumrow"><span class="row"><i style="width:8px;height:8px;border-radius:50%;background:${R.cat(c).hex}"></i>${R.esc(c)}</span><b class="num">${R.fmt.size(v)}</b></div>`).join('')
        + warns.map(w => `<div class="warnrow">${R.icon('warn', 's')}<span>${R.esc(w)}</span></div>`).join(''),
    });
    if (ok) this.run(its);
  },

  async run(its) {
    this.view = 'home'; this.phase = 'cleaning';
    this.remaining = its.reduce((a, i) => a + i.size, 0); this.cleaningCount = its.length;
    this.draw();
    // planet: pull in the share of each category being cleaned
    const frac = {};
    this.cats().forEach(c => {
      const all = this.items(c).reduce((a, i) => a + i.size, 0), part = its.filter(i => i.category === c).reduce((a, i) => a + i.size, 0);
      if (part) frac[R.CATS[c].key] = Math.min(1, part / (all || 1));
    });
    const planetDone = Promise.race([new Promise(res => this.planet ? this.planet.clean(frac, res) : res()), new Promise(res => setTimeout(res, 4000))]);
    let n = 0;
    const off = R.on('clean-progress', p => {
      n++;
      const it = its.find(i => i.id === p.id);
      if (p.ok && it) { this.remaining = Math.max(0, this.remaining - it.size); }
      const big = R.$('#cl-big'); if (big) { const q = R.fmt.parts(this.remaining); big.innerHTML = `${q.v}<small>${q.u}</small>`; }
      const lead = R.$('#cl-lead'); if (lead) lead.textContent = `${n} of ${its.length} done${it ? ` · ${it.title}` : ''}`;
    });
    let res;
    try { res = await R.rpc('clean', { ids: its.map(i => i.id) }); } catch (e) { res = { freed: 0, outcomes: [], error: e.message }; }
    off();
    await planetDone;
    const failed = (res.outcomes || []).filter(o => !o.ok);
    const cats = {};
    (res.outcomes || []).filter(o => o.ok).forEach(o => { const it = its.find(i => i.id === o.id); if (it) cats[it.category] = (cats[it.category] || 0) + it.size; });
    this.result = { cats, freed: res.freed, failed: failed.length + (res.error ? 1 : 0), problems: res.error ? [{ title: 'Cleanup', message: res.error }] : failed };
    // refresh numbers in the background before showing the result
    try { R.state.disks = await R.rpc('disks'); if (R.state.scan) R.state.scan.disks = R.state.disks; } catch (e) { /* keep old numbers */ }
    this.phase = 'done';
    R.state.history = null;
    if (R.$('#cl-home') && R.current() === 'clean') this.draw();
    R.runScan(true);
  },

  showProblems() {
    const d = R.dialog(`<div class="db"><h2>Some items weren't removed</h2><div style="margin-top:10px">${this.result.problems.map(o => `<div class="sumrow" style="height:auto;padding:8px 0;align-items:flex-start;gap:16px"><span class="b">${R.esc(o.title)}</span><span class="t2 sm" style="text-align:right">${R.esc(o.message)}</span></div>`).join('')}</div></div><div class="df"><button class="btn primary" id="pp-ok">OK</button></div>`);
    R.$('#pp-ok', d.el).onclick = () => d.close();
  },
};
