/* Space: an explorable map of the home folder (treemap or rings) and a folder list. */
R.pages = R.pages || {};

R.pages.space = {
  path: null, mode: 'map',

  render(root) {
    root.innerHTML = `<div class="ph"><div class="grow"><h1>Space</h1><div class="sub">See what fills your home folder. Click any block to look inside.</div></div>
        <div class="seg" id="sp-mode"><button data-m="map" class="${this.mode === 'map' ? 'on' : ''}">Map</button><button data-m="rings" class="${this.mode === 'rings' ? 'on' : ''}">Rings</button></div>
        <button class="btn icon" id="sp-re" data-tip="Measure again">${R.icon('refresh')}</button></div>
      <div class="tb"><button class="btn sm icon" id="sp-up" data-tip="Up one level (Backspace)">${R.icon('chevronR', 's').replace('class="i s"', 'class="i s" style="transform:rotate(180deg)"')}</button><div class="pathbar grow" id="sp-path"></div><span class="t3 sm num" id="sp-meta"></span></div>
      <div class="split" style="--detail:min(400px,36%)"><div style="position:relative;min-height:0;padding:0 16px 30px 40px;display:flex"><div id="sp-viz" style="flex:1;position:relative;min-height:0"></div></div>
        <aside class="detail list" id="sp-list" style="padding-left:8px"></aside></div>`;
    R.$$('#sp-mode button', root).forEach(b => b.onclick = () => { this.mode = b.dataset.m; R.$$('#sp-mode button', root).forEach(x => x.classList.toggle('on', x === b)); this.load(this.path); });
    R.$('#sp-re', root).onclick = () => { delete R.state.storage[this.path || '']; this.load(this.path); };
    root.tabIndex = -1;
    root.addEventListener('keydown', e => { if (e.key === 'Backspace' && this.up) { e.preventDefault(); this.up(); } });
    setTimeout(() => root.focus());
    this.load(this.path);
  },

  async load(path) {
    const key = path || '';
    this.path = path;
    const viz = R.$('#sp-viz'), list = R.$('#sp-list');
    if (!viz) return;
    if (!R.state.storage[key]) {
      viz.innerHTML = `<div class="empty" style="height:100%"><div class="spin l" style="margin-bottom:14px"></div><p>Measuring folders… the first time can take a minute.</p></div>`;
      list.innerHTML = Array.from({ length: 9 }, () => `<div style="padding:8px 12px"><div class="skel" style="height:34px"></div></div>`).join('');
      try { R.state.storage[key] = await R.rpc('storage', path ? { path } : {}); }
      catch (e) { viz.innerHTML = `<div class="empty"><p>${R.esc(e.message)}</p></div>`; list.innerHTML = ''; return; }
      if (this.path !== path || !R.$('#sp-viz')) return;
    }
    this.show(R.state.storage[key]);
  },

  show(tree) {
    const home = tree.home;
    if (tree.path === home) tree.name = 'Home';
    const rel = tree.path === home ? [] : tree.path.slice(home.length + 1).split('/');
    const crumbs = [{ name: 'Home', path: null }, ...rel.map((s, i) => ({ name: s, path: home + '/' + rel.slice(0, i + 1).join('/') }))];
    const pb = R.$('#sp-path');
    pb.innerHTML = crumbs.map((c, i) => `${i ? `<span class="sep">${R.icon('chevronR', 's')}</span>` : ''}<button class="${i === crumbs.length - 1 ? 'on' : ''}" data-i="${i}">${i === 0 ? R.icon('folder', 's') : ''}${R.esc(c.name)}</button>`).join('');
    R.$$('button', pb).forEach(b => b.onclick = () => this.load(crumbs[+b.dataset.i].path));
    this.up = crumbs.length > 1 ? () => this.load(crumbs[crumbs.length - 2].path) : null;
    R.$('#sp-up').disabled = !this.up; R.$('#sp-up').onclick = () => this.up && this.up();
    R.$('#sp-meta').textContent = `${R.fmt.size(tree.size)}${tree.partial ? ' · some folders unreadable' : ''}`;

    const rows = [...tree.children];
    if (tree.files > 0) rows.push({ name: 'Files in this folder', size: tree.files, files_only: true });
    rows.sort((a, b) => b.size - a.size);
    const colorOf = n => n.other || n.files_only ? '#5b6b66' : R.PALETTE[tree.children.indexOf(n) % R.PALETTE.length];
    const viz = R.$('#sp-viz');
    let hl = () => {};
    if (this.mode === 'rings') {
      viz.style.display = 'grid'; viz.style.placeItems = 'center';
      const sb = R.charts.sunburst(viz, tree, { onEnter: n => this.load(n.path), onUp: this.up,
        onHover: n => R.$$('#sp-list .li').forEach(f => f.classList.toggle('cur', !!n && f.dataset.path === n.path)) });
      hl = p => sb.highlight(p);
    } else {
      viz.style.display = 'block'; viz.classList.remove('sun');
      viz.innerHTML = '<div class="treemap" style="position:absolute;inset:0;height:auto"></div>';
      const tm = R.charts.treemap(R.$('.treemap', viz), rows.filter(n => n.size > 0).map(n => ({ id: n.path || n.name, label: n.name, value: n.size, hex: colorOf(n), node: n })), {
        gap: 4,
        onClick: r => r.node.path && !r.node.other && !r.node.files_only && this.load(r.node.path),
        onHover: r => R.$$('#sp-list .li').forEach(f => f.classList.toggle('cur', !!r && (f.dataset.path || f.dataset.name) === r.id)),
      });
      hl = p => tm.highlight(p);
    }

    const max = Math.max(1, ...rows.map(r => r.size));
    const list = R.$('#sp-list');
    list.innerHTML = rows.map((n, i) => `<div class="li dir-row" data-i="${i}" data-path="${R.esc(n.path || '')}" data-name="${R.esc(n.name)}">
        <span style="width:10px;height:10px;border-radius:3px;background:${colorOf(n)};justify-self:center"></span>
        <div class="col"><span class="t ell">${R.esc(n.name)}</span><div class="meter szb"><i style="width:${(n.size / max * 100).toFixed(1)}%;background:${colorOf(n)}"></i></div></div>
        <span class="t3 sm num" style="text-align:right">${R.fmt.pct(n.size, tree.size)}%</span><span class="sz">${R.fmt.size(n.size)}</span></div>`).join('');
    R.$$('.li', list).forEach(f => {
      const n = rows[+f.dataset.i], real = n.path && !n.other && !n.files_only;
      f.onmouseenter = () => hl(n.path || n.name);
      f.onmouseleave = () => hl(null);
      f.onclick = () => real && this.load(n.path);
      f.oncontextmenu = e => {
        e.preventDefault(); if (!real) return;
        R.menu({ x: e.clientX, y: e.clientY }, [
          { icon: 'folder', label: 'Open', run: () => this.load(n.path) },
          { icon: 'folderOpen', label: 'Show in Files', run: () => R.showInFiles(n.path) },
          { icon: 'copy', label: 'Copy path', run: () => R.copy(n.path) }, '-',
          { icon: 'trash', label: 'Move to Trash…', danger: true, run: () => this.trash(n) },
        ]);
      };
    });
  },

  async trash(n) {
    const ok = await R.confirm({ title: `Move “${n.name}” to Trash?`, danger: true, ok: 'Move to Trash',
      body: `${R.fmt.size(n.size)} will go to the Trash. You can restore it from the Files app until you empty the Trash.` });
    if (!ok) return;
    const res = await R.rpc('trash', { paths: [n.path], kind: 'storage' }).catch(e => ({ results: [{ ok: false, message: e.message }] }));
    if (res.results[0].ok) { R.toast(`Moved ${n.name} to Trash`); R.state.storage = {}; R.runScan(true); this.load(this.path); }
    else R.toast(res.results[0].message, 'err');
  },
};
