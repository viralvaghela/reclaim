/* Files › Similar images (perceptual hashes, previews) and Files › Clutter (empty folders,
   empty files, broken shortcuts). Everything removed here goes to the Trash. */
R.pages = R.pages || {};
R.state.thumbs = R.state.thumbs || {};

const SIM_LEVELS = [['high', 'Nearly identical'], ['medium', 'Similar'], ['low', 'Loosely similar']];
const simLabel = v => (SIM_LEVELS.find(([k]) => k === v) || SIM_LEVELS[1])[1];

async function trashPaths(paths, total, kind, noun) {
  const ok = await R.confirm({ title: `Move ${paths.length} ${noun}${paths.length > 1 ? 's' : ''} to Trash?`, danger: true, ok: 'Move to Trash',
    body: `${total ? R.fmt.size(total) + ' will go' : 'They go'} to the Trash. You can restore ${paths.length > 1 ? 'them' : 'it'} from the Files app until you empty the Trash.` });
  if (!ok) return null;
  const res = await R.rpc('trash', { paths, kind }).catch(e => ({ results: paths.map(p => ({ path: p, ok: false, message: e.message })) }));
  const bad = res.results.filter(r => !r.ok), good = paths.length - bad.length;
  if (bad.length) R.toast(`${bad.length} couldn't be moved: ${bad[0].message}`, 'err');
  if (good) R.toast(`Moved ${good} ${noun}${good > 1 ? 's' : ''} to Trash`);
  R.state.history = null; R.state.storage = {};
  return new Set(res.results.filter(r => r.ok).map(r => r.path));
}

/* ---- similar images ------------------------------------------------------------------------ */
R.pages.similar = {
  sel: new Set(), running: false, cur: 0, keep: 'res', level: 'medium',

  render(root) {
    root.innerHTML = `<div id="si" style="flex:1;display:flex;flex-direction:column;min-height:0"></div>`;
    if (this.running) this.progress({}); else if (R.state.similar) this.show(); else this.intro();
  },

  intro() {
    R.$('#si').innerHTML = `<div class="empty"><div class="art">${R.icon('similar', 'xl')}</div><h2>Find similar photos</h2>
      <p>Reclaim looks at what pictures show, not their bytes, so it finds resized copies, re-saved JPEGs, edits and burst shots. Previews let you choose what goes.</p>
      <div class="row"><button class="btn" id="si-lvl">${simLabel(this.level)}${R.icon('chevron', 's')}</button><button class="btn primary" id="si-go">${R.icon('search', 's')}Find similar photos</button></div></div>`;
    R.$('#si-lvl').onclick = e => R.dropdown(e.currentTarget, SIM_LEVELS, this.level, v => { this.level = v; this.intro(); });
    R.$('#si-go').onclick = () => this.start();
  },

  async start() {
    if (this.running) return;
    this.running = true; this.progress({});
    const off = R.on('sim-progress', d => this.progress(d));
    try { R.state.similar = await R.rpc('similar_images', { similarity: this.level }); } catch (e) { R.toast(e.message, 'err'); }
    off(); this.running = false;
    if (R.state.similar) { this.auto(this.keep); this.cur = 0; }
    if (R.$('#si')) R.state.similar ? this.show() : this.intro();
  },

  progress(d) {
    const body = R.$('#si'); if (!body) return;
    if (!R.$('#si-p', body)) {
      body.innerHTML = `<div class="empty" id="si-p"><div class="spin l" style="margin-bottom:14px"></div><h2>Looking at your photos</h2><p id="si-t">Listing pictures…</p>
        <div class="pbar" style="width:min(420px,70%)"><i id="si-b" style="width:2%"></i></div><button class="btn flat sm" id="si-c" style="margin-top:14px">Cancel</button></div>`;
      R.$('#si-c', body).onclick = () => R.rpc('cancel_similar');
    }
    if (d.phase === 'hashing') { R.$('#si-t').textContent = `Reading ${R.fmt.int(d.done)} of ${R.fmt.int(d.total)} new pictures`; R.$('#si-b').style.width = Math.max(2, d.done / d.total * 100) + '%'; }
    else if (d.files) R.$('#si-t').textContent = `Listing pictures… ${R.fmt.int(d.files)}`;
  },

  /* keep one per set: highest resolution, largest file, or oldest */
  auto(mode) {
    this.keep = mode; this.sel = new Set();
    const score = { res: f => f.w * f.h * 1e12 + f.size, size: f => f.size, old: f => -f.mtime }[mode];
    R.state.similar.groups.forEach(g => {
      const keep = g.files.reduce((a, f) => score(f) > score(a) ? f : a);
      g.files.forEach(f => f !== keep && this.sel.add(f.path));
    });
  },

  async thumbs(paths) {
    const need = paths.filter(p => !(p in R.state.thumbs));
    if (need.length) Object.assign(R.state.thumbs, await R.rpc('thumbnails', { paths: need, size: 360 }).catch(() => ({})));
  },

  show() {
    const d = R.state.similar, body = R.$('#si');
    if (!d.groups.length) {
      body.innerHTML = `<div class="empty"><div class="art">${R.icon('check', 'xl')}</div><h2>No similar photos</h2><p>Compared ${R.fmt.int(d.files_scanned)} pictures in ${d.seconds}s at “${simLabel(d.similarity)}”.</p>
        <div class="row"><button class="btn" id="si-lvl">${simLabel(this.level)}${R.icon('chevron', 's')}</button><button class="btn" id="si-again">${R.icon('refresh', 's')}Search again</button></div></div>`;
      R.$('#si-lvl').onclick = e => R.dropdown(e.currentTarget, SIM_LEVELS, this.level, v => { this.level = v; this.start(); });
      R.$('#si-again').onclick = () => this.start();
      return;
    }
    body.innerHTML = `<div class="tb">
        <span class="sm t2"><b style="color:var(--t1)">${d.groups.length} sets</b> of look-alike photos · ${R.fmt.int(d.files_scanned)} pictures compared</span>
        <span class="sp"></span><span class="t3 sm">Keep</span>
        <div class="seg"><button data-k="res" class="${this.keep === 'res' ? 'on' : ''}">Best quality</button><button data-k="size" class="${this.keep === 'size' ? 'on' : ''}">Largest file</button><button data-k="old" class="${this.keep === 'old' ? 'on' : ''}">Oldest</button></div>
        <button class="btn sm" id="si-lvl">${simLabel(d.similarity)}${R.icon('chevron', 's')}</button>
        <button class="btn ico sm" id="si-again" data-tip="Search again">${R.icon('refresh', 's')}</button></div>
      <div class="split" style="--detail:min(640px,58%)"><div class="scroll list" id="si-list"></div><aside class="detail" id="si-detail"></aside></div>`;
    R.$$('[data-k]', body).forEach(b => b.onclick = () => { this.auto(b.dataset.k); this.show(); });
    R.$('#si-lvl', body).onclick = e => R.dropdown(e.currentTarget, SIM_LEVELS, this.level, v => { this.level = v; this.start(); });
    R.$('#si-again', body).onclick = () => this.start();
    const list = R.$('#si-list', body);
    R.listKeys(list, { rows: () => R.$$('.li', list), getCur: () => this.cur, setCur: i => { this.cur = i; this.drawList(); this.detail(); } });
    this.drawList(); this.detail();
    this.thumbs(d.groups.slice(0, 40).map(g => g.files[0].path)).then(() => R.$('#si-list') && this.drawList());
  },

  drawList() {
    const d = R.state.similar, list = R.$('#si-list'); if (!list) return;
    list.innerHTML = d.groups.slice(0, 400).map((g, i) => {
      const n = g.files.filter(f => this.sel.has(f.path)).length, t = R.state.thumbs[g.files[0].path];
      const freed = g.files.filter(f => this.sel.has(f.path)).reduce((a, f) => a + f.size, 0);
      return `<div class="li ${i === this.cur ? 'cur' : ''}" data-g="${i}" style="grid-template-columns:44px minmax(0,1fr) auto 76px">
        ${t ? `<img src="${t}" style="width:44px;height:34px;object-fit:cover;border-radius:6px" alt="">` : `<div style="width:44px;height:34px;border-radius:6px;background:var(--s2)"></div>`}
        <div class="col"><span class="t ell">${R.esc(g.files[0].name)}</span><span class="s2 ell">${g.files.length} look-alikes · ${R.esc(R.fmt.tilde(g.files[0].dir))}</span></div>
        <span class="tag ${n ? 'del' : ''}">${n ? `${n} to Trash` : 'Keeping all'}</span><span class="sz">${R.fmt.size(freed)}</span></div>`;
    }).join('');
    R.$$('.li', list).forEach(r => r.onmousedown = () => { this.cur = +r.dataset.g; R.$$('.li', list).forEach(x => x.classList.toggle('cur', x === r)); this.detail(); });
    R.updateStatus();
  },

  async detail() {
    const g = R.state.similar.groups[this.cur], el = R.$('#si-detail');
    if (!el) return;
    if (!g) { el.innerHTML = ''; return; }
    const draw = () => {
      el.innerHTML = `<div class="dp"><div class="hero">${R.ico('similar', '#6ee7b7', 'l')}<div class="col" style="gap:4px"><h2>${g.files.length} look-alike photos</h2><span class="t3 sm">Tick the ones to remove. One always stays.</span></div></div>
        <div class="simgrid" style="margin-top:16px">${g.files.map((f, i) => {
          const del = this.sel.has(f.path), t = R.state.thumbs[f.path];
          return `<div class="simcard ${del ? 'del' : ''}" data-f="${i}">
            <div class="ph2">${t ? `<img src="${t}" alt="">` : '<div class="spin"></div>'}</div>
            <span class="tag ${del ? 'del' : 'keep'} badge2">${del ? 'Trash' : 'Keep'}</span><button class="ck ${del ? 'on' : ''}" tabindex="-1"></button>
            <div class="meta"><span class="ell sm" style="font-weight:600" data-tip="${R.esc(f.path)}">${R.esc(f.name)}</span>
              <span class="s2 xs t3">${f.w} × ${f.h} · ${R.fmt.size(f.size)} · ${R.fmt.date(f.mtime, { year: 'numeric', month: 'short', day: 'numeric' })}</span>
              <span class="xs t3 ell">${R.esc(R.fmt.tilde(f.dir))}</span></div></div>`;
        }).join('')}</div></div>`;
      R.$$('[data-f]', el).forEach(c => {
        const f = g.files[+c.dataset.f];
        c.onclick = () => {
          if (this.sel.has(f.path)) this.sel.delete(f.path);
          else if (g.files.filter(x => x !== f && !this.sel.has(x.path)).length) this.sel.add(f.path);
          else return R.toast('At least one photo has to stay', 'err');
          this.drawList(); draw();
        };
        c.ondblclick = () => R.showInFiles(f.path);
        c.oncontextmenu = e => { e.preventDefault(); R.menu({ x: e.clientX, y: e.clientY }, [{ icon: 'folderOpen', label: 'Show in Files', run: () => R.showInFiles(f.path) }, { icon: 'copy', label: 'Copy path', run: () => R.copy(f.path) }]); };
      });
    };
    draw();
    const need = g.files.map(f => f.path).filter(p => !(p in R.state.thumbs));
    if (need.length) { await this.thumbs(need); if (R.state.similar.groups[this.cur] === g) draw(); }
  },

  status() {
    const d = R.state.similar;
    if (!d || !d.groups.length) return { html: '' };
    const files = d.groups.flatMap(g => g.files).filter(f => this.sel.has(f.path)), size = files.reduce((a, f) => a + f.size, 0);
    return {
      show: files.length > 0,
      html: `<span class="big">${R.fmt.size(size)}</span><span class="t3 xs">${files.length} photo${files.length > 1 ? 's' : ''} · the best one of every set is kept</span>`,
      actions: `<button class="btn danger pill" id="sb-go">${R.icon('trash')}Move to Trash</button>`,
      bind: bar => {
        R.$('#sb-go', bar).onclick = async () => {
          const ok = await trashPaths(files.map(f => f.path), size, 'similar', 'photo'); if (!ok) return;
          d.groups.forEach(g => { g.files = g.files.filter(f => !ok.has(f.path)); });
          d.groups = d.groups.filter(g => g.files.length > 1);
          ok.forEach(p => this.sel.delete(p)); this.cur = 0; this.show();
        };
      },
    };
  },
};

/* ---- clutter ------------------------------------------------------------------------------------ */
R.pages.clutter = {
  kind: 'empty_dirs', sel: new Set(), loading: false,
  KINDS: { empty_dirs: ['Empty folders', 'clutter'], empty_files: ['Empty files', 'file0'], broken_links: ['Broken shortcuts', 'link'] },

  render(root) {
    root.innerHTML = `<div id="cu" style="flex:1;display:flex;flex-direction:column;min-height:0"></div>`;
    if (R.state.clutter) this.show(); else this.load();
  },

  async load() {
    const body = R.$('#cu');
    body.innerHTML = `<div class="empty"><div class="spin l" style="margin-bottom:14px"></div><p>Looking for empty folders, empty files and broken shortcuts…</p></div>`;
    try { R.state.clutter = await R.rpc('clutter'); } catch (e) { body.innerHTML = `<div class="empty"><p>${R.esc(e.message)}</p></div>`; return; }
    this.sel = new Set();
    if (!R.state.clutter[this.kind].length) this.kind = Object.keys(this.KINDS).find(k => R.state.clutter[k].length) || 'empty_dirs';
    if (R.$('#cu')) this.show();
  },

  show() {
    const c = R.state.clutter, body = R.$('#cu'), rows = c[this.kind];
    body.innerHTML = `<div class="tb">
        <div class="seg">${Object.entries(this.KINDS).map(([k, [l, ic]]) => `<button data-k="${k}" class="${this.kind === k ? 'on' : ''}">${R.icon(ic, 's')}${l}<span class="n">${c[k].length}</span></button>`).join('')}</div>
        <span class="sp"></span>
        ${rows.length ? `<button class="btn sm" id="cu-all">${rows.every(r => this.sel.has(r.path)) ? 'Select none' : 'Select all'}</button>` : ''}
        <button class="btn ico sm" id="cu-re" data-tip="Look again">${R.icon('refresh', 's')}</button></div>
      ${rows.length ? `<div class="scroll list" id="cu-list" style="padding:0 28px 40px">
        <div class="t3 xs" style="padding:2px 12px 10px">${{ empty_dirs: 'Folders with nothing inside (or only other empty folders). Folders in your home folder itself, Templates, and anything inside code projects are left alone.',
          empty_files: 'Zero-byte files, often from failed downloads or apps that crashed. Files inside code projects and marker files like __init__.py are left alone.',
          broken_links: 'Shortcuts (symbolic links) that point to something that no longer exists.' }[this.kind]} This is tidying: it frees very little space.</div>
        ${rows.map(r => `<div class="li" data-path="${R.esc(r.path)}" style="grid-template-columns:18px 28px minmax(0,1fr) minmax(0,.8fr) 110px">
          <button class="ck ${this.sel.has(r.path) ? 'on' : ''}" tabindex="-1"></button>${R.ico(this.KINDS[this.kind][1], '#94a3b8', 's')}
          <div class="col"><span class="t ell">${R.esc(r.name)}</span><span class="s2 ell">${R.esc(R.fmt.tilde(r.dir))}</span></div>
          <span class="sm t3 ell" ${r.target ? `data-tip="${R.esc(r.target)}"` : ''}>${this.kind === 'broken_links' ? '→ ' + R.esc(r.target) : this.kind === 'empty_dirs' && r.nested ? `${r.nested} empty folder${r.nested > 1 ? 's' : ''} inside` : ''}</span>
          <span class="sm t2">${r.mtime ? R.fmt.ago(r.mtime) : ''}</span></div>`).join('')}</div>`
      : `<div class="empty"><div class="art">${R.icon('check', 'xl')}</div><h2>No ${this.KINDS[this.kind][0].toLowerCase()}</h2><p>Checked in ${c.seconds}s.</p></div>`}`;
    R.$$('[data-k]', body).forEach(b => b.onclick = () => { this.kind = b.dataset.k; this.show(); });
    R.$('#cu-re', body).onclick = () => this.load();
    const all = R.$('#cu-all', body);
    all && (all.onclick = () => { const on = rows.every(r => this.sel.has(r.path)); rows.forEach(r => on ? this.sel.delete(r.path) : this.sel.add(r.path)); this.show(); });
    R.$$('#cu-list .li', body).forEach(r => {
      const p = r.dataset.path;
      r.onclick = () => { this.sel.has(p) ? this.sel.delete(p) : this.sel.add(p); this.show(); };
      r.ondblclick = () => R.showInFiles(this.kind === 'broken_links' ? p.slice(0, p.lastIndexOf('/')) : p);
      r.oncontextmenu = e => { e.preventDefault(); R.menu({ x: e.clientX, y: e.clientY }, [
        { icon: 'folderOpen', label: 'Show in Files', run: () => R.showInFiles(p) }, { icon: 'copy', label: 'Copy path', run: () => R.copy(p) }, '-',
        { icon: 'trash', label: 'Move to Trash…', danger: true, run: () => this.trash([p]) }]); };
    });
    R.updateStatus();
  },

  async trash(paths) {
    const ok = await trashPaths(paths, 0, 'clutter', { empty_dirs: 'folder', empty_files: 'file', broken_links: 'shortcut' }[this.kind]);
    if (!ok) return;
    Object.keys(this.KINDS).forEach(k => { R.state.clutter[k] = R.state.clutter[k].filter(r => !ok.has(r.path)); });
    ok.forEach(p => this.sel.delete(p)); this.show();
  },

  status() {
    const c = R.state.clutter; if (!c) return { html: '' };
    const n = c[this.kind].filter(r => this.sel.has(r.path)).length;
    return {
      show: n > 0, html: `<span class="big">${n}</span><span class="t3 xs">${this.KINDS[this.kind][0].toLowerCase()} selected · they go to the Trash</span>`,
      actions: `<button class="btn danger pill" id="sb-go">${R.icon('trash')}Move to Trash</button>`,
      bind: bar => { R.$('#sb-go', bar).onclick = () => this.trash(c[this.kind].filter(r => this.sel.has(r.path)).map(r => r.path)); },
    };
  },
};
