/* History. */
R.pages = R.pages || {};
R.loadHistory = async () => {
  if (!R.state.history) R.state.history = await R.rpc('history').catch(() => ({ snapshots: [], cleanups: [] }));
  return R.state.history;
};

R.pages.history = {
  range: 90,
  async render(root) {
    root.innerHTML = `<div class="ph"><div class="grow"><h1>History</h1><div class="sub">How your free space changes over time, and everything Reclaim has cleaned.</div></div>
      <div class="seg" id="hi-r">${[[30, '30 days'], [90, '90 days'], [0, 'All time']].map(([v, l]) => `<button data-r="${v}" class="${this.range === v ? 'on' : ''}">${l}</button>`).join('')}</div></div>
      <div class="scroll" id="hi"><div class="grid g4">${'<div class="panel skel" style="height:104px"></div>'.repeat(4)}</div></div>`;
    R.$$('#hi-r button', root).forEach(b => b.onclick = () => { this.range = +b.dataset.r; this.render(root); });
    const h = await R.loadHistory();
    if (R.$('#hi')) this.show(h);
  },
  show(h) {
    const body = R.$('#hi'), cut = this.range ? Date.now() / 1000 - this.range * 86400 : 0;
    const cl = h.cleanups.filter(c => c.t >= cut), snaps = h.snapshots.filter(s => s.t >= cut);
    const freed = cl.reduce((a, c) => a + c.freed, 0), last = h.snapshots[h.snapshots.length - 1], first = snaps[0];
    const delta = last && first ? last.free - first.free : 0;
    const K = { cleanup: ['broom', 'Cleanup', '#c4f135'], large: ['large', 'Large files', '#f472b6'], duplicates: ['dupes', 'Duplicates', '#60a5fa'], storage: ['storage', 'Storage', '#a78bfa'], trash: ['trash', 'Trash', '#94a3b8'], apps: ['apps', 'Apps', '#7dd3fc'], similar: ['similar', 'Similar photos', '#6ee7b7'], clutter: ['clutter', 'Clutter', '#cbd5e1'], auto: ['sparkle', 'Automatic clean', '#5eead4'] };
    const k = n => { const p = R.fmt.parts(n); return `${p.v}<small>${p.u}</small>`; };
    body.innerHTML = `
      <div class="grid g4">
        <div class="panel kpi"><div class="k">${R.icon('sparkle', 's')}Reclaimed</div><div class="v">${k(freed)}</div><div class="d">${cl.length} cleanup${cl.length === 1 ? '' : 's'} in this period</div></div>
        <div class="panel kpi"><div class="k">${R.icon('drive', 's')}Free now</div><div class="v">${last ? k(last.free) : '—'}</div><div class="d">${last ? `of ${R.fmt.size(last.total)}` : 'Run a scan first'}</div></div>
        <div class="panel kpi"><div class="k">${R.icon('history', 's')}Change</div><div class="v ${delta > 0 ? 'up' : delta < 0 ? 'down' : ''}">${delta ? (delta > 0 ? '+' : '−') + R.fmt.size(Math.abs(delta)) : '—'}</div><div class="d">free space over this period</div></div>
        <div class="panel kpi"><div class="k">${R.icon('broom', 's')}Average cleanup</div><div class="v">${cl.length ? k(freed / cl.length) : '—'}</div><div class="d">per cleanup</div></div>
      </div>
      <div class="panel" style="margin-top:14px"><div class="hd"><h3>Free space</h3><span class="meta">${snaps.length} measurements</span></div><div class="bd" id="hi-a"></div></div>
      <div class="grid g2" style="margin-top:14px">
        <div class="panel"><div class="hd"><h3>Space freed</h3></div><div class="bd" id="hi-b"></div></div>
        <div class="panel"><div class="hd"><h3>Activity</h3><span class="meta">${h.cleanups.length} total</span></div>
          <div style="max-height:290px;overflow-y:auto">${[...h.cleanups].reverse().slice(0, 100).map(c => { const [ic, l, col] = K[c.kind] || K.cleanup;
            return `<div class="li" style="grid-template-columns:24px minmax(0,1fr) 80px" data-tip="${R.esc(c.items.join(', '))}">${R.ico(ic, col, 's')}
              <div class="col"><span class="t">${l} · ${c.count} item${c.count === 1 ? '' : 's'}</span><span class="s2 ell">${R.fmt.dateTime(c.t)} · ${R.esc(c.items.slice(0, 3).join(', '))}</span></div><span class="sz">${R.fmt.size(c.freed)}</span></div>`; }).join('')
            || '<div class="empty" style="padding:40px"><p>Nothing cleaned yet.</p></div>'}</div></div>
      </div>`;
    R.charts.area(R.$('#hi-a'), snaps.map(s => ({ t: s.t, v: s.free })), { height: 240 });
    R.charts.bars(R.$('#hi-b'), cl.slice(-24).map(c => ({ v: c.freed, label: R.fmt.date(c.t), tip: `${R.fmt.dateTime(c.t)} · ${c.count} items`, color: (K[c.kind] || K.cleanup)[2] })), { height: 250 });
  },
};
