/* Core runtime: bridge, state, formatting, and desktop-style UI primitives. */
window.R = window.R || {};
window.__errs = [];
window.addEventListener('error', e => window.__errs.push(`${e.message} @ ${(e.filename || '').split('/').pop()}:${e.lineno} ${e.error && e.error.stack ? e.error.stack.split('\n')[0] : ''}`));
window.addEventListener('unhandledrejection', e => window.__errs.push('promise: ' + (e.reason && e.reason.message || e.reason)));

/* ---- behave like an app, not a page ------------------------------------------------- */
(() => {
  const editable = t => t && (t.closest('input, textarea, [contenteditable]'));
  document.addEventListener('selectstart', e => { if (!editable(e.target)) e.preventDefault(); });
  document.addEventListener('dragstart', e => { if (!e.target.closest('[draggable="true"]')) e.preventDefault(); });
  document.addEventListener('wheel', e => { if (e.ctrlKey) e.preventDefault(); }, { passive: false });
  document.addEventListener('auxclick', e => { if (e.button === 1) e.preventDefault(); });
  document.addEventListener('mousedown', e => { if (e.button === 1) e.preventDefault(); });
  document.addEventListener('keydown', e => {
    const k = e.key.toLowerCase();
    if ((e.ctrlKey || e.metaKey) && ['+', '-', '=', '0', 'p', 's', 'u', 'g'].includes(k)) e.preventDefault();
    if ((e.ctrlKey || e.metaKey) && k === 'a' && !editable(e.target)) e.preventDefault();
    if (e.key === 'F5' || e.key === 'F7' || e.key === 'F12' && !window.__debug) e.preventDefault();
    if (e.key === 'Backspace' && !editable(e.target)) e.preventDefault();
  }, true);
  document.addEventListener('contextmenu', e => { if (!editable(e.target)) e.preventDefault(); });
})();

/* ---- bridge ---------------------------------------------------------------------------- */
(() => {
  let next = 1;
  const pending = new Map(), listeners = new Map();
  window.__rpcReply = (id, ok, payload) => {
    const p = pending.get(id); if (!p) return;
    pending.delete(id); ok ? p.resolve(payload) : p.reject(new Error(payload));
  };
  window.__rpcEvent = (name, data) => (listeners.get(name) || []).forEach(fn => fn(data));
  R.rpc = (method, params = {}) => new Promise((resolve, reject) => {
    const h = window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.reclaim;
    if (!h) return reject(new Error('Reclaim must run inside its app window'));
    const id = next++;
    pending.set(id, { resolve, reject });
    h.postMessage(JSON.stringify({ id, method, params }));
  });
  R.on = (name, fn) => {
    if (!listeners.has(name)) listeners.set(name, []);
    listeners.get(name).push(fn);
    return () => listeners.set(name, listeners.get(name).filter(f => f !== fn));
  };
})();

R.state = { info: null, settings: null, scan: null, scanning: false, scanSteps: [], selected: new Set(),
  history: null, storage: {}, large: null, dupes: null, win: { right: ['minimize', 'maximize', 'close'], left: [] } };

/* ---- formatting ------------------------------------------------------------------------ */
R.fmt = {
  size(n, digits = 1) {
    if (n == null || isNaN(n)) return '—';
    const u = ['B', 'KB', 'MB', 'GB', 'TB', 'PB']; let i = 0; n = Number(n);
    while (Math.abs(n) >= 1000 && i < u.length - 1) { n /= 1000; i++; }
    return (i < 2 ? Math.round(n) : n.toFixed(n >= 100 ? 0 : digits)) + ' ' + u[i];
  },
  parts(n) { const [v, u] = R.fmt.size(n).split(' '); return { v, u }; },
  pct(a, b) { return b ? Math.round(a / b * 100) : 0; },
  ago(ts) {
    const d = Date.now() / 1000 - ts;
    if (d < 60) return 'just now';
    if (d < 3600) return `${Math.floor(d / 60)} min ago`;
    if (d < 86400) return `${Math.floor(d / 3600)} h ago`;
    const days = Math.floor(d / 86400);
    if (days < 60) return `${days} day${days === 1 ? '' : 's'} ago`;
    if (days < 730) return `${Math.floor(days / 30)} months ago`;
    return `${Math.floor(days / 365)} years ago`;
  },
  date(ts, o = { month: 'short', day: 'numeric' }) { return new Date(ts * 1000).toLocaleDateString(undefined, o); },
  dateTime(ts) { return new Date(ts * 1000).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }); },
  int(n) { return Number(n).toLocaleString(); },
  tilde(p) { const h = R.state.info && R.state.info.home; return h && p && (p === h || p.startsWith(h + '/')) ? '~' + p.slice(h.length) : p; },
};
R.esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
R.h = html => { const t = document.createElement('template'); t.innerHTML = html.trim(); return t.content.firstElementChild; };
R.$ = (s, r = document) => r.querySelector(s);
R.$$ = (s, r = document) => [...r.querySelectorAll(s)];
R.reducedMotion = () => document.documentElement.dataset.motion === 'reduced';
R.css = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

/* ---- categories & file types ------------------------------------------------------------ */
R.CATS = {
  'Old app versions': { key: 'apps', hex: '#7dd3fc', desc: 'Earlier versions of your snap apps. Snap keeps them after every update so it can roll back.' },
  'Unused packages': { key: 'packages', hex: '#c4b5fd', desc: 'Old kernels, packages nothing needs any more, installer files apt kept, and unused Flatpak runtimes.' },
  'Logs & crash reports': { key: 'logs', hex: '#f9a8d4', desc: 'System log history, old rotated logs and crash dumps. The newest logs are always kept for troubleshooting.' },
  'Browser & app caches': { key: 'browsers', hex: '#fda4af', desc: 'Web caches from Firefox, Chrome and friends, plus caches of desktop apps like VS Code, Slack and Spotify. Logins, history and settings stay.' },
  'Developer caches': { key: 'caches', hex: '#5eead4', desc: 'Downloads and build caches from pip, npm, Cargo, Gradle and friends. They refill on their own when needed.' },
  'Project build folders': { key: 'projects', hex: '#fcd34d', desc: 'node_modules, Rust build output and Python environments. Projects you touched recently are left unticked.' },
  'Containers': { key: 'containers', hex: '#93c5fd', desc: 'Docker build cache, stopped containers and images nothing uses. Volumes with your data are never touched.' },
  'Android emulators': { key: 'emulators', hex: '#fdba74', desc: 'Android virtual devices and their disk images. Ones you used recently are left unticked.' },
  'Trash & thumbnails': { key: 'personal', hex: '#cbd5e1', desc: 'Your Trash (on every drive), installers left in Downloads, and the preview images the file manager keeps.' },
  'Privacy': { key: 'privacy', hex: '#a5b4fc', desc: 'Browsing history, cookies and the recent files list. Never ticked for you: these are about privacy, not space.' },
};
R.cat = n => R.CATS[n] || { key: 'other', hex: '#94a3b8' };
R.TYPES = {
  video: { label: 'Videos', hex: '#f9a8d4' }, archive: { label: 'Archives', hex: '#fcd34d' }, disk: { label: 'Disk images', hex: '#7dd3fc' },
  model: { label: 'AI models', hex: '#c4b5fd' }, audio: { label: 'Audio', hex: '#5eead4' }, image: { label: 'Images', hex: '#6ee7b7' },
  document: { label: 'Documents', hex: '#fdba74' }, other: { label: 'Other', hex: '#cbd5e1' },
};
R.tint = (hex, a = .15) => { const n = parseInt(hex.slice(1), 16); return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a})`; };
R.ico = (icon, hex, cls = '') => `<div class="ico ${cls}" style="background:${R.tint(hex)};color:${hex}">${R.icon(icon)}</div>`;

R.countUp = (el, to, fmt = R.fmt.size, ms = 700) => {
  if (!el) return;
  const from = Number(el.dataset.v || 0); el.dataset.v = to;
  if (R.reducedMotion() || from === to) { el.innerHTML = fmt(to); return; }
  const t0 = performance.now();
  const step = t => { const k = Math.min(1, (t - t0) / ms), e = 1 - Math.pow(1 - k, 3); el.innerHTML = fmt(from + (to - from) * e); if (k < 1) requestAnimationFrame(step); };
  requestAnimationFrame(step);
};

/* ---- tooltips: native-like, appear after a pause ------------------------------------------ */
R.tip = (() => {
  let el, timer, cur;
  const place = (x, y) => {
    const r = el.getBoundingClientRect();
    let l = x + 12, t = y + 16;
    if (l + r.width > innerWidth - 6) l = x - r.width - 8;
    if (t + r.height > innerHeight - 6) t = y - r.height - 10;
    el.style.left = l + 'px'; el.style.top = t + 'px';
  };
  const api = {
    show(html, x, y) {
      if (!el) { el = R.h('<div class="tip"></div>'); document.body.appendChild(el); }
      el.innerHTML = html; el.classList.add('on'); place(x, y);
    },
    hide() { clearTimeout(timer); cur = null; el && el.classList.remove('on'); },
  };
  document.addEventListener('mouseover', e => {
    const t = e.target.closest('[data-tip]');
    if (t === cur) return;
    api.hide();
    if (!t) return;
    cur = t;
    const x = e.clientX, y = e.clientY;
    timer = setTimeout(() => cur === t && api.show(R.esc(t.dataset.tip), x, y), 550);
  });
  document.addEventListener('mousedown', () => api.hide(), true);
  return api;
})();

/* ---- toasts ----------------------------------------------------------------------------------- */
R.toast = (msg, kind = 'ok') => {
  let box = R.$('.toasts');
  if (!box) { box = R.h('<div class="toasts"></div>'); document.body.appendChild(box); }
  const t = R.h(`<div class="toast ${kind === 'err' ? 'err' : ''}">${R.icon(kind === 'err' ? 'warn' : 'check')}<span>${R.esc(msg)}</span></div>`);
  box.appendChild(t);
  setTimeout(() => { t.classList.add('out'); setTimeout(() => t.remove(), 220); }, kind === 'err' ? 6000 : 3200);
};

/* ---- dialogs ------------------------------------------------------------------------------------ */
R.dialog = (html, { onClose, dismissable = true } = {}) => {
  const scrim = R.h(`<div class="scrim"><div class="dlg" role="dialog">${html}</div></div>`);
  const close = () => { scrim.remove(); document.removeEventListener('keydown', key, true); onClose && onClose(); };
  const key = e => { if (e.key === 'Escape' && dismissable) { e.stopPropagation(); close(); } };
  if (dismissable) scrim.addEventListener('mousedown', e => { if (e.target === scrim) close(); });
  document.addEventListener('keydown', key, true);
  document.body.appendChild(scrim);
  return { el: scrim.firstElementChild, close };
};
R.confirm = ({ title, body = '', ok = 'Continue', danger = false, extra = '' }) => new Promise(resolve => {
  const d = R.dialog(`<div class="db"><h2>${R.esc(title)}</h2><div class="tx">${body}</div>${extra ? `<div style="margin-top:12px">${extra}</div>` : ''}</div>
    <div class="df"><button class="btn" data-r="0">Cancel</button><button class="btn ${danger ? 'danger' : 'primary'}" data-r="1">${R.esc(ok)}</button></div>`,
  { onClose: () => resolve(false) });
  R.$$('[data-r]', d.el).forEach(b => b.onclick = () => { resolve(b.dataset.r === '1'); d.close(); });
  setTimeout(() => R.$('[data-r="1"]', d.el).focus());
});

/* ---- menus: click or right-click, keyboard navigable ----------------------------------------------- */
R.menu = (at, entries) => {
  R.closeMenus();
  const m = R.h(`<div class="menu" role="menu">${entries.map((e, i) => e === '-' ? '<hr>' :
    `<button data-i="${i}" class="${e.danger ? 'danger' : ''}">${e.check !== undefined ? `<span style="width:14px;display:grid">${e.check ? R.icon('check', 's') : ''}</span>` : (e.icon ? R.icon(e.icon, 's') : '')}<span>${R.esc(e.label)}</span>${e.sc ? `<span class="sc">${R.esc(e.sc)}</span>` : ''}</button>`).join('')}</div>`);
  document.body.appendChild(m);
  const mr = m.getBoundingClientRect();
  let x, y;
  if (at instanceof Element) { const r = at.getBoundingClientRect(); x = r.left; y = r.bottom + 4; if (x + mr.width > innerWidth - 6) x = r.right - mr.width; if (y + mr.height > innerHeight - 6) y = r.top - mr.height - 4; }
  else { x = Math.min(at.x, innerWidth - mr.width - 6); y = at.y + mr.height > innerHeight - 6 ? at.y - mr.height : at.y; }
  m.style.left = x + 'px'; m.style.top = y + 'px';
  const btns = R.$$('button', m); let k = -1;
  const setK = i => { btns.forEach(b => b.classList.remove('k')); k = (i + btns.length) % btns.length; btns[k].classList.add('k'); };
  const close = () => { m.remove(); document.removeEventListener('mousedown', off, true); document.removeEventListener('keydown', key, true); };
  const off = e => { if (!m.contains(e.target)) close(); };
  const key = e => {
    if (e.key === 'Escape') { e.stopPropagation(); close(); }
    else if (e.key === 'ArrowDown') { e.preventDefault(); setK(k + 1); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setK(k - 1); }
    else if (e.key === 'Enter' && k >= 0) { e.preventDefault(); btns[k].click(); }
  };
  setTimeout(() => { document.addEventListener('mousedown', off, true); document.addEventListener('keydown', key, true); });
  btns.forEach(b => b.onclick = () => { close(); entries[b.dataset.i].run(); });
  m._close = close;
  return m;
};
R.closeMenus = () => R.$$('.menu').forEach(m => m._close ? m._close() : m.remove());
R.dropdown = (btn, options, current, onPick) => R.menu(btn, options.map(([v, l]) => ({ label: l, check: v === current, run: () => onPick(v) })));

/* ---- shared actions ---------------------------------------------------------------------------- */
R.showInFiles = p => R.rpc('show_in_files', { path: p }).catch(e => R.toast(e.message, 'err'));
R.copy = text => { navigator.clipboard && navigator.clipboard.writeText(text).then(() => R.toast('Copied to clipboard')); };

/* Keyboard list navigation: rows = () => [elements], cur index kept by caller. */
R.listKeys = (container, { rows, getCur, setCur, toggle, open }) => {
  container.tabIndex = 0;
  container.addEventListener('keydown', e => {
    const rs = rows(); if (!rs.length) return;
    let i = getCur();
    if (e.key === 'ArrowDown') { e.preventDefault(); setCur(Math.min(rs.length - 1, i + 1)); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setCur(Math.max(0, i - 1)); }
    else if (e.key === 'Home') { e.preventDefault(); setCur(0); }
    else if (e.key === 'End') { e.preventDefault(); setCur(rs.length - 1); }
    else if (e.key === ' ' && toggle) { e.preventDefault(); toggle(i); }
    else if (e.key === 'Enter' && open) { e.preventDefault(); open(i); }
    else return;
    const el = rows()[getCur()]; el && el.scrollIntoView({ block: 'nearest' });
  });
};

/* ---- share card: a 1200x630 image of what was freed, saved to ~/Pictures ------------------- */
R.shareCard = async ({ freed, cats = {} }) => {
  let allTime = 0;
  try { const h = R.state.history || await R.rpc('history'); allTime = h.cleanups.reduce((a, c) => a + c.freed, 0); } catch (e) { /* optional */ }
  const W = 1200, H = 630, c = document.createElement('canvas'); c.width = W; c.height = H;
  const x = c.getContext('2d'), font = getComputedStyle(document.body).fontFamily;
  x.fillStyle = '#05100d'; x.fillRect(0, 0, W, H);
  const g = x.createRadialGradient(930, 330, 20, 930, 330, 420); g.addColorStop(0, 'rgba(110,231,183,.35)'); g.addColorStop(1, 'rgba(110,231,183,0)');
  x.fillStyle = g; x.fillRect(0, 0, W, H);
  let seed = 7; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const list = Object.entries(cats).sort((a, b) => b[1] - a[1]);
  const total = list.reduce((a, [, v]) => a + v, 0) || 1;
  for (let i = 0; i < 2600; i++) {                       // a little dust planet, coloured by what was freed
    const t = Math.acos(1 - 2 * rnd()), p = rnd() * 6.283, r = 190, z = Math.sin(t) * Math.sin(p);
    if (z < -0.1) continue;
    let k = rnd() * total, col = '#6ee7b7';
    for (const [cat, v] of list) { if ((k -= v) <= 0) { col = R.cat(cat).hex; break; } }
    x.globalAlpha = 0.35 + 0.65 * Math.max(0, z); x.fillStyle = rnd() < .3 ? '#6ee7b7' : col;
    x.beginPath(); x.arc(930 + r * Math.sin(t) * Math.cos(p), 330 + r * Math.cos(t), 2.2, 0, 6.283); x.fill();
  }
  x.globalAlpha = 1;
  x.fillStyle = '#6ee7b7'; x.font = `700 22px ${font}`; x.fillText('I JUST RECLAIMED', 80, 150);
  const [v, u] = R.fmt.size(freed).split(' ');
  x.fillStyle = '#eef5f3'; x.font = `800 150px ${font}`; x.fillText(v, 74, 290);
  const vw = x.measureText(v).width; x.fillStyle = '#9fb3ad'; x.font = `700 64px ${font}`; x.fillText(u, 92 + vw, 290);
  x.fillStyle = '#9fb3ad'; x.font = `500 26px ${font}`; x.fillText('of disk space on my Linux machine', 80, 340);
  list.slice(0, 4).forEach(([cat, val], i) => {
    const y = 418 + i * 36;
    x.fillStyle = R.cat(cat).hex; x.beginPath(); x.arc(88, y - 8, 7, 0, 6.283); x.fill();
    x.fillStyle = '#dbe7e3'; x.font = `600 22px ${font}`; x.fillText(cat, 106, y);
    x.fillStyle = '#9fb3ad'; x.font = `600 22px ${font}`; x.fillText(R.fmt.size(val), 470, y);
  });
  x.fillStyle = 'rgba(255,255,255,.08)'; x.fillRect(0, H - 70, W, 70);
  x.fillStyle = '#6ee7b7'; x.beginPath(); x.arc(102, H - 35, 16, 0, 6.283); x.fill();
  x.fillStyle = '#eef5f3'; x.font = `700 24px ${font}`; x.fillText('Reclaim', 130, H - 27);
  x.fillStyle = '#9fb3ad'; x.font = `500 20px ${font}`;
  x.fillText('free & open-source disk cleaner for Ubuntu · github.com/viralvaghela/reclaim', 240, H - 28);
  if (allTime > freed) { x.fillStyle = '#6ee7b7'; x.font = `600 20px ${font}`; x.fillText(`${R.fmt.size(allTime)} reclaimed in total`, 80, 372); }
  const res = await R.rpc('save_card', { data: c.toDataURL('image/png') });
  R.toast('Share card saved to Pictures');
  R.showInFiles(res.path);
  return res.path;
};
