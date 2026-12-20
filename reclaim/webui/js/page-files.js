/* Large files (table) and duplicates (master-detail). Personal files only go to the Trash. */
R.pages = R.pages || {};

const SIZES = [[1, '1 MB'], [5, '5 MB'], [10, '10 MB'], [50, '50 MB'], [100, '100 MB'], [250, '250 MB'], [500, '500 MB'], [1000, '1 GB'], [5000, '5 GB']];
const sizeLabel = mb => (SIZES.find(([v]) => v === Number(mb)) || [0, mb + ' MB'])[1];

async function trashFlow(paths, total, kind, after) {
  const ok = await R.confirm({ title: `Move ${paths.length} file${paths.length > 1 ? 's' : ''} to Trash?`, danger: true, ok: 'Move to Trash',
    body: `${R.fmt.size(total)} will go to the Trash. You can restore ${paths.length > 1 ? 'them' : 'it'} from the Files app until you empty the Trash.` });
  if (!ok) return;
  const res = await R.rpc('trash', { paths, kind }).catch(e => ({ results: paths.map(p => ({ path: p, ok: false, message: e.message })) }));
  const bad = res.results.filter(r => !r.ok), good = paths.length - bad.length;
  if (bad.length) R.toast(`${bad.length} couldn't be moved: ${bad[0].message}`, 'err');
  if (good) R.toast(`Moved ${good} file${good > 1 ? 's' : ''} to Trash`);
  R.state.history = null; R.state.storage = {};
  after(new Set(res.results.filter(r => r.ok).map(r => r.path)));
}

/* ---- large files ------------------------------------------------------------------------------- */
R.pages.large = {
  type: 'all', old: false, sel: new Set(), sortKey: 'size', desc: true, cur: null,

  render(root, opts = {}) {
    if (opts.focus) this.cur = opts.focus;
    const min = (R.state.large && R.state.large.min_mb) || R.state.settings.large_min_mb || 100;
    root.innerHTML = `<div id="lf" style="flex:1;display:flex;flex-direction:column;min-height:0"></div>`;
    this.min = min;
    if (R.state.large) this.show(); else this.load(min);
  },

  async load(min) {
    this.min = min;
    const body = R.$('#lf');
    body.innerHTML = `<div class="empty"><div class="spin l" style="margin-bottom:14px"></div><p>Looking for files bigger than ${sizeLabel(min)}…</p></div>`;
    try { R.state.large = await R.rpc('large_files', { min_mb: min }); } catch (e) { body.innerHTML = `<div class="empty"><p>${R.esc(e.message)}</p></div>`; return; }
    this.sel = new Set();
    if (R.$('#lf')) this.show();
    R.updateBadges();
  },

  files() {
    const now = R.state.large.now, k = this.sortKey, dir = this.desc ? -1 : 1;
    return R.state.large.files.filter(f => (this.type === 'all' || f.type === this.type) && (!this.old || now - f.last_used > 182 * 86400))
      .sort((a, b) => (k === 'name' ? a.name.localeCompare(b.name) : k === 'dir' ? a.dir.localeCompare(b.dir) : a[k] - b[k]) * dir);
  },

  show() {
    const body = R.$('#lf'), all = R.state.large.files;
    const counts = {};
    all.forEach(f => counts[f.type] = (counts[f.type] || 0) + 1);
    body.innerHTML = `
      <div class="tb">
        <button class="btn sm" id="lf-min">Bigger than ${sizeLabel(R.state.large.min_mb)}${R.icon('chevron', 's')}</button>
        <div class="row" style="gap:6px;flex-wrap:wrap">
          <button class="chip ${this.type === 'all' ? 'on' : ''}" data-t="all">All <span class="t3">${all.length}</span></button>
          ${Object.entries(R.TYPES).filter(([k]) => counts[k]).map(([k, t]) => `<button class="chip ${this.type === k ? 'on' : ''}" data-t="${k}"><i class="dot" style="background:${t.hex}"></i>${t.label} <span class="t3">${counts[k]}</span></button>`).join('')}
        </div>
        <span class="sp"></span>
        <span class="t2 sm">Not opened in 6 months</span><button class="sw ${this.old ? 'on' : ''}" id="lf-old"></button>
        <button class="btn ico sm" id="lf-re" data-tip="Search again">${R.icon('refresh', 's')}</button>
      </div>
      ${all.length ? `<div class="scroll list" id="lf-list" style="padding:0 28px 40px">
        <div style="padding:4px 12px 10px"><div class="panel"><div class="hd"><h3>Size vs. last opened</h3><span class="meta">${all.length} files · ${R.fmt.size(all.reduce((a, f) => a + f.size, 0))}</span></div><div class="bd"><div class="scatter" id="lf-chart"></div></div></div></div>
        <div class="colhd file-row" id="lf-cols"></div><div id="lf-rows"></div></div>`
      : `<div class="empty"><div class="art">${R.icon('large', 'xl')}</div><h2>No large files</h2><p>Nothing bigger than ${sizeLabel(R.state.large.min_mb)} in your home folder.</p></div>`}`;
    R.$('#lf-min', body).onclick = e => R.dropdown(e.currentTarget, SIZES, R.state.large.min_mb, v => this.load(v));
    R.$$('.chip', body).forEach(c => c.onclick = () => { this.type = c.dataset.t; this.show(); });
    R.$('#lf-old', body).onclick = () => { this.old = !this.old; this.show(); };
    R.$('#lf-re', body).onclick = () => this.load(R.state.large.min_mb);
    if (!all.length) return;
    const now = R.state.large.now;
    this.chart = R.charts.scatter(R.$('#lf-chart', body), this.files().map(f => ({ id: f.path, x: Math.max(1, (now - f.last_used) / 86400), y: f.size, color: R.TYPES[f.type].hex, label: f.name })), {
      onClick: p => this.setCur(p.id, true),
      onHover: p => R.$$('#lf-rows .li').forEach(r => r.classList.toggle('cur', !!p ? r.dataset.path === p.id : r.dataset.path === this.cur)),
    });
    const list = R.$('#lf-list', body);
    R.listKeys(list, {
      rows: () => R.$$('#lf-rows .li'), getCur: () => Math.max(0, R.$$('#lf-rows .li').findIndex(r => r.dataset.path === this.cur)),
      setCur: i => this.setCur(R.$$('#lf-rows .li')[i].dataset.path), toggle: i => this.toggle(R.$$('#lf-rows .li')[i].dataset.path),
      open: i => R.showInFiles(R.$$('#lf-rows .li')[i].dataset.path),
    });
    this.rows();
    if (this.cur) setTimeout(() => { const r = R.$(`#lf-rows .li[data-path="${CSS.escape(this.cur)}"]`); r && r.scrollIntoView({ block: 'center' }); }, 30);
  },

  rows() {
    const cols = [['', ''], ['', ''], ['name', 'Name'], ['dir', 'Location'], ['last_used', 'Last opened'], ['size', 'Size']];
    const ch = R.$('#lf-cols');
    const files = this.files(), all = files.length && files.every(f => this.sel.has(f.path));
    ch.innerHTML = cols.map(([k, l], i) => i === 0 ? `<button class="ck ${all ? 'on' : this.sel.size ? 'mixed' : ''}" id="lf-all"></button>` : !k ? '<span></span>'
      : `<button class="${this.sortKey === k ? 'on' : ''} ${k === 'size' ? 'r' : ''}" data-k="${k}" style="${k === 'size' ? 'justify-self:end' : ''}">${l}${this.sortKey === k ? R.icon('chevron', 's').replace('class="i s"', `class="i s" style="transform:rotate(${this.desc ? 0 : 180}deg)"`) : ''}</button>`).join('');
    R.$$('[data-k]', ch).forEach(b => b.onclick = () => { if (this.sortKey === b.dataset.k) this.desc = !this.desc; else { this.sortKey = b.dataset.k; this.desc = b.dataset.k !== 'name' && b.dataset.k !== 'dir'; } this.rows(); });
    R.$('#lf-all', ch).onclick = () => { if (all) files.forEach(f => this.sel.delete(f.path)); else files.forEach(f => this.sel.add(f.path)); this.rows(); };
    const now = R.state.large.now;
    R.$('#lf-rows').innerHTML = files.map(f => `<div class="li file-row ${this.cur === f.path ? 'cur' : ''}" data-path="${R.esc(f.path)}">
      <button class="ck ${this.sel.has(f.path) ? 'on' : ''}" tabindex="-1"></button>${R.ico(f.type, R.TYPES[f.type].hex, 's')}
      <span class="t ell">${R.esc(f.name)}</span><span class="s2 ell">${R.esc(R.fmt.tilde(f.dir))}</span>
      <span class="sm ${now - f.last_used > 182 * 86400 ? '' : 't2'}" style="${now - f.last_used > 182 * 86400 ? 'color:var(--c-review)' : ''}">${R.fmt.ago(f.last_used)}</span>
      <span class="sz">${R.fmt.size(f.size)}</span></div>`).join('') || '<div class="empty" style="padding:30px"><p>No files match these filters.</p></div>';
    R.$$('#lf-rows .li').forEach(r => {
      const p = r.dataset.path;
      r.onmousedown = e => { if (e.button === 0 && !e.target.closest('.ck')) this.setCur(p); };
      R.$('.ck', r).onclick = () => this.toggle(p);
      r.ondblclick = () => R.showInFiles(p);
      r.onmouseenter = () => this.chart && this.chart.highlight(p);
      r.onmouseleave = () => this.chart && this.chart.highlight(null);
      r.oncontextmenu = e => {
        e.preventDefault(); this.setCur(p);
        R.menu({ x: e.clientX, y: e.clientY }, [
          { icon: this.sel.has(p) ? 'x' : 'check', label: this.sel.has(p) ? 'Unselect' : 'Select', sc: 'Space', run: () => this.toggle(p) },
          { icon: 'folderOpen', label: 'Show in Files', sc: 'Enter', run: () => R.showInFiles(p) },
          { icon: 'copy', label: 'Copy path', run: () => R.copy(p) }, '-',
          { icon: 'trash', label: 'Move to Trash…', danger: true, run: () => this.trash([p]) },
        ]);
      };
    });
    R.updateStatus();
  },

  setCur(p, scroll) {
    this.cur = p;
    R.$$('#lf-rows .li').forEach(r => r.classList.toggle('cur', r.dataset.path === p));
    if (scroll) { const r = R.$(`#lf-rows .li[data-path="${CSS.escape(p)}"]`); r && r.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); }
  },
  toggle(p) { this.sel.has(p) ? this.sel.delete(p) : this.sel.add(p); this.rows(); },
  trash(paths) {
    const files = R.state.large.files.filter(f => paths.includes(f.path));
    trashFlow(paths, files.reduce((a, f) => a + f.size, 0), 'large', ok => {
      R.state.large.files = R.state.large.files.filter(f => !ok.has(f.path));
      ok.forEach(p => this.sel.delete(p)); this.show(); R.updateBadges();
    });
  },
  status() {
    if (!R.state.large) return { html: '' };
    const sel = R.state.large.files.filter(f => this.sel.has(f.path)), total = sel.reduce((a, f) => a + f.size, 0);
    return {
      show: sel.length > 0,
      html: `<span class="big">${R.fmt.size(total)}</span><span class="t3 xs">${sel.length} file${sel.length > 1 ? 's' : ''} selected · they go to the Trash</span>`,
      actions: `<button class="btn danger pill" id="sb-go">${R.icon('trash')}Move to Trash</button>`,
      bind: bar => { R.$('#sb-go', bar).onclick = () => this.trash([...this.sel]); },
    };
  },
};

/* ---- duplicates --------------------------------------------------------------------------------- */
R.pages.dupes = {
  sel: new Set(), running: false, cur: 0, mode: 'oldest',

  render(root) {
    root.innerHTML = `<div id="df" style="flex:1;display:flex;flex-direction:column;min-height:0"></div>`;
    if (this.running) this.progress({}); else if (R.state.dupes) this.show(); else this.intro();
  },

  intro() {
    const min = R.state.settings.dup_min_mb ?? 1;
    R.$('#df').innerHTML = `<div class="empty"><div class="art">${R.icon('dupes', 'xl')}</div><h2>Find duplicate files</h2>
      <p>Reclaim compares file contents, not names, across your home folder. Hidden folders, node_modules and other build folders are skipped.</p>
      <div class="row"><button class="btn" id="df-min">Bigger than ${sizeLabel(min)}${R.icon('chevron', 's')}</button><button class="btn primary" id="df-go">${R.icon('search', 's')}Find duplicates</button></div></div>`;
    this.min = min;
    R.$('#df-min').onclick = e => R.dropdown(e.currentTarget, SIZES, this.min, v => { this.min = v; R.$('#df-min').firstChild.textContent = `Bigger than ${sizeLabel(v)}`; });
    R.$('#df-go').onclick = () => this.start(this.min);
  },

  async start(min) {
    if (this.running) return;
    min = min ?? R.state.settings.dup_min_mb ?? 1;
    this.running = true; this.progress({});
    const off = R.on('dup-progress', d => this.progress(d));
    try { R.state.dupes = await R.rpc('duplicates', { min_mb: min }); R.state.dupes.min_mb = min; } catch (e) { R.toast(e.message, 'err'); }
    off(); this.running = false;
    if (R.state.dupes) { this.auto(this.mode); this.cur = 0; }
    if (R.$('#df')) R.state.dupes ? this.show() : this.intro();
    R.updateBadges();
  },

  progress(d) {
    const body = R.$('#df'); if (!body) return;
    if (!R.$('#df-p', body)) {
      body.innerHTML = `<div class="empty" id="df-p"><div class="spin l" style="margin-bottom:14px"></div><h2>Comparing files</h2><p id="df-t">Listing files…</p>
        <div class="pbar" style="width:min(420px,70%)"><i id="df-b" style="width:2%"></i></div><button class="btn flat sm" id="df-c" style="margin-top:14px">Cancel</button></div>`;
      R.$('#df-c', body).onclick = () => R.rpc('cancel_duplicates');
    }
    if (d.phase === 'hashing') { R.$('#df-t').textContent = `Checking ${R.fmt.int(d.done)} of ${R.fmt.int(d.total)} same-size files`; R.$('#df-b').style.width = Math.max(2, d.done / d.total * 100) + '%'; }
    else if (d.files) R.$('#df-t').textContent = `Listing files… ${R.fmt.int(d.files)}`;
  },

  auto(mode) {
    this.mode = mode; this.sel = new Set();
    R.state.dupes.groups.forEach(g => {
      const keep = g.files.reduce((a, f) => (mode === 'newest' ? f.mtime > a.mtime : f.mtime < a.mtime) ? f : a);
      g.files.forEach(f => f !== keep && this.sel.add(f.path));
    });
  },

  show() {
    const d = R.state.dupes, body = R.$('#df');
    if (!d.groups.length) {
      body.innerHTML = `<div class="empty"><div class="art">${R.icon('check', 'xl')}</div><h2>No duplicates</h2><p>Checked ${R.fmt.int(d.files_scanned)} files in ${d.seconds}s. Every file is unique.</p><button class="btn" id="df-again">${R.icon('refresh', 's')}Search again</button></div>`;
      R.$('#df-again').onclick = () => this.start(d.min_mb);
      return;
    }
    body.innerHTML = `<div class="tb">
        <span class="sm t2"><b style="color:var(--t1)">${R.fmt.size(d.wasted)}</b> in extra copies · ${d.groups.length} sets · ${R.fmt.int(d.files_scanned)} files checked</span>
        <span class="sp"></span><span class="t3 sm">Keep</span>
        <div class="seg"><button data-m="oldest" class="${this.mode === 'oldest' ? 'on' : ''}">Oldest copy</button><button data-m="newest" class="${this.mode === 'newest' ? 'on' : ''}">Newest copy</button></div>
        <button class="btn ico sm" id="df-again" data-tip="Search again">${R.icon('refresh', 's')}</button></div>
      <div class="split" style="--detail:min(520px,50%)"><div class="scroll list" id="df-list"></div><aside class="detail" id="df-detail"></aside></div>`;
    R.$$('[data-m]', body).forEach(b => b.onclick = () => { this.auto(b.dataset.m); this.show(); });
    R.$('#df-again', body).onclick = () => this.start(d.min_mb);
    const list = R.$('#df-list', body);
    R.listKeys(list, { rows: () => R.$$('.li', list), getCur: () => this.cur, setCur: i => { this.cur = i; this.drawList(); this.detail(); } });
    this.drawList(); this.detail();
  },

  drawList() {
    const d = R.state.dupes, list = R.$('#df-list');
    list.innerHTML = d.groups.slice(0, 500).map((g, i) => {
      const n = g.files.filter(f => this.sel.has(f.path)).length;
      return `<div class="li ${i === this.cur ? 'cur' : ''}" data-g="${i}" style="grid-template-columns:24px minmax(0,1fr) auto 80px">
        ${R.ico(g.type, R.TYPES[g.type].hex, 's')}<div class="col"><span class="t ell">${R.esc(g.name)}</span><span class="s2">${g.files.length} copies · ${R.fmt.size(g.size)} each</span></div>
        <span class="tag ${n ? 'del' : ''}">${n ? `${n} to Trash` : 'Keeping all'}</span><span class="sz">${R.fmt.size(g.wasted)}</span></div>`;
    }).join('');
    R.$$('.li', list).forEach(r => r.onmousedown = () => { this.cur = +r.dataset.g; R.$$('.li', list).forEach(x => x.classList.toggle('cur', x === r)); this.detail(); });
    R.updateStatus();
  },

  detail() {
    const g = R.state.dupes.groups[this.cur], el = R.$('#df-detail');
    if (!g) { el.innerHTML = ''; return; }
    el.innerHTML = `<div class="dp"><div class="hero">${R.ico(g.type, R.TYPES[g.type].hex, 'l')}<div class="col" style="gap:4px"><h2>${R.esc(g.name)}</h2><span class="t3 sm">${g.files.length} identical copies · ${R.fmt.size(g.size)} each</span></div></div>
      <div class="big">${R.fmt.size(g.wasted)} <span class="t2" style="font-size:13px;font-weight:500;letter-spacing:0">wasted</span></div>
      <div class="sec"><div class="lb">Copies</div>${g.files.map((f, i) => {
        const del = this.sel.has(f.path);
        return `<div class="li" data-f="${i}" style="grid-template-columns:16px minmax(0,1fr) auto;border:1px solid var(--stroke);border-radius:8px;margin-bottom:6px;min-height:52px">
          <button class="ck ${del ? 'on' : ''}" tabindex="-1"></button>
          <div class="col"><span class="ell sm" style="font-weight:550" data-tip="${R.esc(f.path)}">${R.esc(R.fmt.tilde(f.dir))}</span><span class="s2">Modified ${R.fmt.date(f.mtime, { year: 'numeric', month: 'short', day: 'numeric' })}</span></div>
          <span class="tag ${del ? 'del' : 'keep'}">${del ? 'Trash' : 'Keep'}</span></div>`;
      }).join('')}</div>
      <div class="t3 xs" style="margin-top:8px">Tick the copies to remove. At least one copy always stays.</div></div>`;
    R.$$('[data-f]', el).forEach(r => {
      const f = g.files[+r.dataset.f];
      r.onclick = () => {
        if (this.sel.has(f.path)) this.sel.delete(f.path);
        else if (g.files.filter(x => x !== f && !this.sel.has(x.path)).length) this.sel.add(f.path);
        else return R.toast('At least one copy has to stay', 'err');
        this.drawList(); this.detail();
      };
      r.oncontextmenu = e => { e.preventDefault(); R.menu({ x: e.clientX, y: e.clientY }, [{ icon: 'folderOpen', label: 'Show in Files', run: () => R.showInFiles(f.path) }, { icon: 'copy', label: 'Copy path', run: () => R.copy(f.path) }]); };
    });
  },

  status() {
    const d = R.state.dupes;
    if (!d || !d.groups.length) return { html: '' };
    const size = d.groups.reduce((a, g) => a + g.files.filter(f => this.sel.has(f.path)).length * g.size, 0);
    return {
      show: this.sel.size > 0,
      html: `<span class="big">${R.fmt.size(size)}</span><span class="t3 xs">${this.sel.size} extra cop${this.sel.size > 1 ? 'ies' : 'y'} · one copy of every file is kept</span>`,
      actions: `<button class="btn danger pill" id="sb-go">${R.icon('trash')}Move copies to Trash</button>`,
      bind: bar => {
        R.$('#sb-go', bar).onclick = () => trashFlow([...this.sel], size, 'duplicates', ok => {
          d.groups.forEach(g => { g.files = g.files.filter(f => !ok.has(f.path)); });
          d.groups = d.groups.filter(g => g.files.length > 1);
          d.groups.forEach(g => g.wasted = g.size * (g.files.length - 1));
          d.wasted = d.groups.reduce((a, g) => a + g.wasted, 0);
          ok.forEach(p => this.sel.delete(p)); this.cur = 0; this.show(); R.updateBadges();
        });
      },
    };
  },
};

/* ---- the Files page hosts both ---------------------------------------------------------- */
R.pages.files = {
  tab: 'large',
  render(root, opts = {}) {
    if (opts.tab) this.tab = opts.tab;
    const subs = { large: 'Big files in your home folder, and when you last opened them. Anything you remove goes to the Trash.',
      dupes: 'Identical files stored more than once. Keep one copy and send the rest to the Trash.',
      similar: 'Photos that look alike: resized copies, re-saved JPEGs, edits and burst shots.',
      clutter: 'Empty folders, empty files and shortcuts that lead nowhere.' };
    const tabs = [['large', 'Large files', 'large'], ['dupes', 'Duplicates', 'dupes'], ['similar', 'Similar photos', 'similar'], ['clutter', 'Clutter', 'clutter']];
    root.innerHTML = `<div class="ph"><div class="grow"><h1>Files</h1><div class="sub">${subs[this.tab]}</div></div>
      <div class="seg" id="fl-tab">${tabs.map(([t, l, ic]) => `<button data-t="${t}" class="${this.tab === t ? 'on' : ''}">${R.icon(ic, 's')}${l}</button>`).join('')}</div></div>
      <div id="fl-body" style="flex:1;display:flex;flex-direction:column;min-height:0"></div>`;
    R.$$('#fl-tab button', root).forEach(b => b.onclick = () => R.go('files', { tab: b.dataset.t }));
    R.pages[this.tab].render(R.$('#fl-body', root), opts);
  },
  status() { const p = R.pages[this.tab]; return p && p.status ? p.status() : null; },
};
