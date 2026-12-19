/* SVG charts: sunburst, area, bars, scatter. */
window.R = window.R || {};
R.charts = {};

const PALETTE = ['#7dd3fc', '#c4b5fd', '#5eead4', '#fcd34d', '#f9a8d4', '#93c5fd', '#fdba74', '#6ee7b7', '#fca5a5', '#a5b4fc', '#99f6e4', '#f0abfc'];
R.PALETTE = PALETTE;

function arcPath(cx, cy, r0, r1, a0, a1) {
  const large = a1 - a0 > Math.PI ? 1 : 0;
  if (a1 - a0 >= Math.PI * 2 - 1e-6) a1 = a0 + Math.PI * 2 - 1e-4;
  const p = (r, a) => `${(cx + r * Math.cos(a)).toFixed(2)},${(cy + r * Math.sin(a)).toFixed(2)}`;
  return `M${p(r1, a0)} A${r1},${r1} 0 ${large} 1 ${p(r1, a1)} L${p(r0, a1)} A${r0},${r0} 0 ${large} 0 ${p(r0, a0)} Z`;
}
function mix(hex, k) {  // k>1 lighter, <1 darker
  const n = parseInt(hex.slice(1), 16);
  const f = v => Math.round(k >= 1 ? v + (255 - v) * (k - 1) : v * k);
  return `rgb(${f(n >> 16)}, ${f((n >> 8) & 255)}, ${f(n & 255)})`;
}

/* ---- sunburst ------------------------------------------------------------------------ */
/* node: {name, path, size, files, children}. Calls onEnter(node) on click, onHover(node|null). */
R.charts.sunburst = (container, root, { onEnter, onHover, onUp } = {}) => {
  const S = 560, cx = S / 2, cy = S / 2;
  const rings = [[92, 160], [164, 214], [218, 254]];
  const parts = [];
  const nodes = [];
  const walk = (node, depth, a0, a1, color) => {
    if (depth >= rings.length || node.size <= 0) return;
    const kids = (node.children || []).filter(c => c.size > 0);
    const total = node.size || 1;
    let a = a0;
    kids.forEach((c, i) => {
      const sweep = (c.size / total) * (a1 - a0);
      if (sweep < 0.006) { a += sweep; return; }
      const col = depth === 0 ? PALETTE[i % PALETTE.length] : color;
      const k = depth === 0 ? 1 : 1 + depth * 0.16 - (i % 3) * 0.06;
      const fill = c.other ? 'var(--l3)' : mix(col, k);
      const id = nodes.length;
      nodes.push(c);
      parts.push(`<path data-n="${id}" d="${arcPath(cx, cy, rings[depth][0], rings[depth][1], a + 0.004, a + sweep - 0.004)}" fill="${fill}" stroke="var(--canvas)" stroke-width="1.5"/>`);
      walk(c, depth + 1, a, a + sweep, col);
      a += sweep;
    });
    // files directly in this folder
    if (node.files > 0 && depth === 0) {
      const sweep = (node.files / total) * (a1 - a0);
      if (sweep > 0.006) {
        const id = nodes.length;
        nodes.push({ name: 'Files in this folder', size: node.files, files_only: true });
        parts.push(`<path data-n="${id}" d="${arcPath(cx, cy, rings[0][0], rings[0][1], a + 0.004, a + sweep - 0.004)}" fill="var(--l3)" stroke="var(--canvas)" stroke-width="1.5"/>`);
      }
    }
  };
  walk(root, 0, -Math.PI / 2, Math.PI * 1.5, PALETTE[0]);
  container.classList.add('sun');
  container.innerHTML = `
    <svg viewBox="0 0 ${S} ${S}"><g class="sb">${parts.join('')}</g>
      <circle cx="${cx}" cy="${cy}" r="86" fill="var(--l1)" stroke="var(--stroke)" class="sb-hole" style="cursor:${onUp ? 'pointer' : 'default'}"/></svg>
    <div class="sun-c"><div class="n num">${R.fmt.size(root.size)}</div><div class="l ell">${R.esc(root.name)}</div>
    <div class="h">${onUp ? 'Click the centre to go up' : 'Click a ring to open'}</div></div>`;
  const g = R.$('.sb', container);
  const center = R.$('.sun-c', container);
  const setCenter = (n) => {
    R.$('.n', center).textContent = R.fmt.size(n ? n.size : root.size);
    R.$('.l', center).textContent = n ? n.name : root.name;
    R.$('.h', center).textContent = n ? `${R.fmt.pct(n.size, root.size)}% of ${root.name}` : (onUp ? 'Click the centre to go up' : 'Click a ring to open');
  };
  g.addEventListener('mousemove', e => {
    const p = e.target.closest('path'); if (!p) return;
    const n = nodes[p.dataset.n];
    R.$$('path.hl', g).forEach(x => x.classList.remove('hl'));
    p.classList.add('hl'); g.parentNode.classList.add('dim');
    setCenter(n); onHover && onHover(n);
  });
  g.addEventListener('mouseleave', () => {
    g.parentNode.classList.remove('dim'); R.$$('path.hl', g).forEach(x => x.classList.remove('hl'));
    setCenter(null); onHover && onHover(null);
  });
  g.addEventListener('click', e => {
    const p = e.target.closest('path'); if (!p) return;
    const n = nodes[p.dataset.n];
    if (n.path && !n.other && !n.files_only) onEnter && onEnter(n);
  });
  R.$('.sb-hole', container).addEventListener('click', () => onUp && onUp());
  return { highlight(path) {
    R.$$('path', g).forEach(p => { const n = nodes[p.dataset.n]; p.classList.toggle('hl', !!path && n.path === path); });
    g.parentNode.classList.toggle('dim', !!path);
  } };
};

/* ---- axis helpers ------------------------------------------------------------------- */
function niceMax(v) {
  if (v <= 0) return 1;
  const p = Math.pow(10, Math.floor(Math.log10(v)));
  for (const m of [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10]) if (m * p >= v) return m * p;
  return 10 * p;
}

/* ---- area chart (time series) ------------------------------------------------------- */
/* points: [{t, v}] ; fmt for values */
R.charts.area = (container, points, { height = 220, color = 'var(--accent)', fmt = R.fmt.size, label = 'Free space', minZero = false } = {}) => {
  const W = Math.max(320, container.clientWidth || 600), H = height, pl = 58, pr = 14, pt = 14, pb = 26;
  if (points.length < 2) {
    container.innerHTML = `<div class="empty" style="padding:50px 10px;height:${height}px"><p style="margin:0">Not enough history yet. Each scan adds a point, and the chart fills in over time.</p></div>`;
    return;
  }
  const ts = points.map(p => p.t), vs = points.map(p => p.v);
  const t0 = Math.min(...ts), t1 = Math.max(...ts);
  let lo = Math.min(...vs), hi = Math.max(...vs);
  const pad = (hi - lo) * 0.25 || hi * 0.1 || 1;
  lo = minZero ? 0 : Math.max(0, lo - pad); hi = hi + pad;
  const x = t => pl + (W - pl - pr) * ((t - t0) / ((t1 - t0) || 1));
  const y = v => pt + (H - pt - pb) * (1 - (v - lo) / ((hi - lo) || 1));
  const line = points.map((p, i) => `${i ? 'L' : 'M'}${x(p.t).toFixed(1)},${y(p.v).toFixed(1)}`).join('');
  const area = `${line}L${x(t1)},${H - pb}L${x(t0)},${H - pb}Z`;
  const ticks = [0, 1, 2, 3].map(i => lo + (hi - lo) * i / 3);
  const xt = [0, 1, 2, 3, 4].map(i => t0 + (t1 - t0) * i / 4);
  const gid = 'ag' + Math.random().toString(36).slice(2, 7);
  container.innerHTML = `<div class="chart"><svg viewBox="0 0 ${W} ${H}" style="height:${H}px">
    <defs><linearGradient id="${gid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${color}" stop-opacity=".38"/><stop offset="1" stop-color="${color}" stop-opacity="0"/></linearGradient></defs>
    <g class="gr">${ticks.map(v => `<line x1="${pl}" x2="${W - pr}" y1="${y(v)}" y2="${y(v)}"/>`).join('')}</g>
    <g class="ax">${ticks.map(v => `<text x="${pl - 10}" y="${y(v) + 4}" text-anchor="end">${fmt(v)}</text>`).join('')}
      ${xt.map(t => `<text x="${x(t)}" y="${H - 6}" text-anchor="middle">${R.fmt.date(t)}</text>`).join('')}</g>
    <path d="${area}" fill="url(#${gid})"/>
    <path d="${line}" fill="none" stroke="${color}" stroke-width="2.4" stroke-linejoin="round" class="ln"/>
    <line class="xh" y1="${pt}" y2="${H - pb}" x1="-10" x2="-10"/>
    <circle class="dot" r="5" cx="-10" cy="-10" opacity="0" fill="${color}" stroke="var(--l1)" stroke-width="2.5"/>
    <rect x="${pl}" y="0" width="${W - pl - pr}" height="${H}" fill="transparent" class="hit"/>
  </svg></div>`;
  const svg = R.$('svg', container), ln = R.$('.ln', container);
  if (!R.reducedMotion()) {
    const L = ln.getTotalLength();
    ln.style.strokeDasharray = L; ln.style.strokeDashoffset = L;
    ln.animate([{ strokeDashoffset: L }, { strokeDashoffset: 0 }], { duration: 1100, easing: 'cubic-bezier(.2,.8,.2,1)', fill: 'forwards' });
  }
  R.$('.hit', container).addEventListener('mousemove', e => {
    const r = svg.getBoundingClientRect();
    const mx = (e.clientX - r.left) * (W / r.width);
    let best = points[0];
    for (const p of points) if (Math.abs(x(p.t) - mx) < Math.abs(x(best.t) - mx)) best = p;
    R.$('.xh', container).setAttribute('x1', x(best.t)); R.$('.xh', container).setAttribute('x2', x(best.t));
    const d = R.$('.dot', container); d.setAttribute('cx', x(best.t)); d.setAttribute('cy', y(best.v)); d.setAttribute('opacity', 1);
    R.tip.show(`<div class="tt">${fmt(best.v)}</div><div class="tv">${label} · ${R.fmt.dateTime(best.t)}</div>`, e.clientX, e.clientY);
  });
  R.$('.hit', container).addEventListener('mouseleave', () => { R.tip.hide(); R.$('.dot', container).setAttribute('opacity', 0); R.$('.xh', container).setAttribute('x1', -10); R.$('.xh', container).setAttribute('x2', -10); });
};

/* ---- bars ------------------------------------------------------------------------------ */
R.charts.bars = (container, data, { height = 200, fmt = R.fmt.size, color = 'var(--accent)' } = {}) => {
  const W = Math.max(320, container.clientWidth || 600), H = height, pl = 58, pr = 10, pt = 12, pb = 26;
  if (!data.length) { container.innerHTML = `<div class="empty" style="padding:40px 10px"><p style="margin:0">No cleanups yet.</p></div>`; return; }
  const max = niceMax(Math.max(...data.map(d => d.v)));
  const bw = Math.min(34, (W - pl - pr) / data.length * 0.62), step = (W - pl - pr) / data.length;
  const y = v => pt + (H - pt - pb) * (1 - v / max);
  const ticks = [0, 1, 2, 3].map(i => max * i / 3);
  container.innerHTML = `<div class="chart"><svg viewBox="0 0 ${W} ${H}" style="height:${H}px">
    <g class="gr">${ticks.map(v => `<line x1="${pl}" x2="${W - pr}" y1="${y(v)}" y2="${y(v)}"/>`).join('')}</g>
    <g class="ax">${ticks.map(v => `<text x="${pl - 10}" y="${y(v) + 4}" text-anchor="end">${fmt(v)}</text>`).join('')}
    ${data.map((d, i) => (data.length <= 12 || i % Math.ceil(data.length / 10) === 0) ? `<text x="${pl + step * i + step / 2}" y="${H - 6}" text-anchor="middle">${R.esc(d.label)}</text>` : '').join('')}</g>
    ${data.map((d, i) => `<rect class="b" data-i="${i}" x="${pl + step * i + (step - bw) / 2}" y="${y(d.v)}" width="${bw}" height="${Math.max(2, H - pb - y(d.v))}" rx="6" fill="${d.color || color}">
      ${R.reducedMotion() ? '' : `<animate attributeName="height" from="0" to="${Math.max(2, H - pb - y(d.v))}" dur=".7s" fill="freeze" calcMode="spline" keySplines=".2 .8 .2 1"/><animate attributeName="y" from="${H - pb}" to="${y(d.v)}" dur=".7s" fill="freeze" calcMode="spline" keySplines=".2 .8 .2 1"/>`}</rect>`).join('')}
  </svg></div>`;
  R.$$('.b', container).forEach(b => {
    b.addEventListener('mousemove', e => { const d = data[b.dataset.i]; R.tip.show(`<div class="tt">${fmt(d.v)}</div><div class="tv">${R.esc(d.tip || d.label)}</div>`, e.clientX, e.clientY); });
    b.addEventListener('mouseleave', () => R.tip.hide());
  });
};

/* ---- scatter (log-log) -------------------------------------------------------------- */
/* points: [{x: days, y: bytes, color, label, id}] */
R.charts.scatter = (container, points, { onClick, onHover } = {}) => {
  const W = Math.max(360, container.clientWidth || 700), H = container.clientHeight || 300, pl = 64, pr = 18, pt = 16, pb = 34;
  if (!points.length) { container.innerHTML = ''; return; }
  const lx = v => Math.log10(Math.max(1, v)), ly = v => Math.log10(Math.max(1, v));
  const xs = points.map(p => lx(p.x)), ys = points.map(p => ly(p.y));
  const x0 = 0, x1 = Math.max(3.1, Math.max(...xs) + 0.1);
  const y0 = Math.min(...ys) - 0.15, y1 = Math.max(...ys) + 0.15;
  const X = v => pl + (W - pl - pr) * ((lx(v) - x0) / (x1 - x0));
  const Y = v => pt + (H - pt - pb) * (1 - (ly(v) - y0) / (y1 - y0));
  const maxY = Math.max(...points.map(p => p.y));
  const rad = v => 4 + 12 * Math.sqrt(v / maxY);
  const xTicks = [[1, 'today'], [7, '1 week'], [30, '1 month'], [182, '6 months'], [365, '1 year'], [1095, '3 years']].filter(([d]) => lx(d) <= x1);
  const yTicks = [];
  const mult = (y1 - y0) < 2.5 ? [1, 2, 5] : [1];
  for (let e = Math.floor(y0); e <= Math.ceil(y1); e++) mult.forEach(m => { const v = m * Math.pow(10, e); if (ly(v) >= y0 && ly(v) <= y1) yTicks.push(v); });
  const sx = X(182);
  container.innerHTML = `<svg viewBox="0 0 ${W} ${H}" class="chart">
    <rect x="${sx}" y="${pt}" width="${Math.max(0, W - pr - sx)}" height="${(H - pt - pb) / 2}" rx="10" fill="rgba(var(--accent-rgb), .07)" stroke="rgba(var(--accent-rgb), .25)" stroke-dasharray="4 4"/>
    <text x="${W - pr - 10}" y="${pt + 18}" text-anchor="end" fill="var(--accent)" font-size="11" font-weight="700" font-family="var(--font)">BIG &amp; FORGOTTEN</text>
    <g><g class="gr">${xTicks.map(([d]) => `<line x1="${X(d)}" x2="${X(d)}" y1="${pt}" y2="${H - pb}"/>`).join('')}
      ${yTicks.map(v => `<line x1="${pl}" x2="${W - pr}" y1="${Y(v)}" y2="${Y(v)}"/>`).join('')}</g>
    <g class="ax">${xTicks.map(([d, l]) => `<text x="${X(d)}" y="${H - 12}" text-anchor="middle">${l}</text>`).join('')}
      ${yTicks.map(v => `<text x="${pl - 10}" y="${Y(v) + 4}" text-anchor="end">${R.fmt.size(v, 0)}</text>`).join('')}</g></g>
    <g class="pts">${points.map((p, i) => `<circle data-i="${i}" cx="${X(p.x)}" cy="${Y(p.y)}" r="${rad(p.y)}" fill="${p.color}" fill-opacity=".75" stroke="${p.color}" stroke-width="1.5"/>`).join('')}</g>
  </svg>`;
  R.$$('circle', container).forEach(c => {
    const p = points[c.dataset.i];
    c.addEventListener('mousemove', e => { R.tip.show(`<div class="tt">${R.esc(p.label)}</div><div class="tv">${R.fmt.size(p.y)} · opened ${R.fmt.ago(Date.now() / 1000 - p.x * 86400)}</div>`, e.clientX, e.clientY); onHover && onHover(p); });
    c.addEventListener('mouseleave', () => { R.tip.hide(); onHover && onHover(null); });
    c.addEventListener('click', () => onClick && onClick(p));
  });
  return { highlight(id) { R.$$('circle', container).forEach(c => { const on = points[c.dataset.i].id === id; c.setAttribute('fill-opacity', id ? (on ? 1 : .2) : .75); }); } };
};

/* ---- treemap (squarified) ----------------------------------------------------------- */
R.squarify = (values, x, y, w, h) => {
  const total = values.reduce((a, v) => a + v.value, 0) || 1;
  const area = w * h, items = values.map(v => ({ ...v, a: v.value / total * area })).filter(v => v.a > 0);
  const out = [];
  const worst = (row, side) => {
    const s = row.reduce((a, r) => a + r.a, 0), mx = Math.max(...row.map(r => r.a)), mn = Math.min(...row.map(r => r.a));
    return Math.max(side * side * mx / (s * s), (s * s) / (side * side * mn));
  };
  let rect = { x, y, w, h }, row = [];
  const layout = (row, rect) => {
    const s = row.reduce((a, r) => a + r.a, 0);
    if (rect.w >= rect.h) {
      const cw = s / rect.h; let cy = rect.y;
      row.forEach(r => { const ch = r.a / cw; out.push({ ...r, x: rect.x, y: cy, w: cw, h: ch }); cy += ch; });
      return { x: rect.x + cw, y: rect.y, w: rect.w - cw, h: rect.h };
    }
    const ch = s / rect.w; let cx = rect.x;
    row.forEach(r => { const cw = r.a / ch; out.push({ ...r, x: cx, y: rect.y, w: cw, h: ch }); cx += cw; });
    return { x: rect.x, y: rect.y + ch, w: rect.w, h: rect.h - ch };
  };
  items.sort((a, b) => b.a - a.a).forEach(it => {
    const side = Math.min(rect.w, rect.h);
    if (!row.length || worst([...row, it], side) <= worst(row, side)) row.push(it);
    else { rect = layout(row, rect); row = [it]; }
  });
  if (row.length) layout(row, rect);
  return out;
};

/* items: [{id, label, sub, value, hex, off}] */
R.charts.treemap = (container, items, { onClick, onHover, gap = 3 } = {}) => {
  const w = container.clientWidth, h = container.clientHeight;
  const rects = R.squarify(items, 0, 0, w, h);
  container.innerHTML = rects.map((r, i) => {
    const big = r.w > 90 && r.h > 44, mid = r.w > 54 && r.h > 26;
    return `<div class="tm ${r.off ? 'off' : ''}" data-i="${i}" style="left:${r.x + gap / 2}px;top:${r.y + gap / 2}px;width:${Math.max(0, r.w - gap)}px;height:${Math.max(0, r.h - gap)}px;background:${r.off ? 'var(--s2)' : r.hex}">
      ${mid ? `<div class="n ell">${R.esc(r.label)}</div>` : ''}${big ? `<div class="s">${R.esc(r.sub || R.fmt.size(r.value))}</div>` : ''}</div>`;
  }).join('');
  R.$$('.tm', container).forEach(el => {
    const r = rects[+el.dataset.i];
    el.onclick = () => onClick && onClick(r);
    el.onmousemove = e => { R.tip.show(`<div class="tt">${R.esc(r.label)}</div><div class="tv">${R.fmt.size(r.value)}${r.off ? ' · not selected' : ''}</div>`, e.clientX, e.clientY); onHover && onHover(r); };
    el.onmouseleave = () => { R.tip.hide(); onHover && onHover(null); };
  });
  return { highlight(id) { R.$$('.tm', container).forEach(el => el.classList.toggle('hl', rects[+el.dataset.i].id === id)); } };
};
