/* The planet: a sphere of dust whose colours are what fills your disk.
 * Scanning assembles it; cleaning pulls the coloured dust into the core.
 * Canvas 2D, no libraries. */
window.R = window.R || {};

(() => {
  const TAU = Math.PI * 2;
  const GOLD = Math.PI * (3 - Math.sqrt(5));
  const hex = h => { const n = parseInt(h.slice(1), 16); return [n >> 16, (n >> 8) & 255, n & 255]; };
  const easeOut = t => 1 - Math.pow(1 - t, 3);
  const easeIn = t => t * t * t;
  const rnd = (a, b) => a + Math.random() * (b - a);

  R.Planet = class {
    constructor(canvas, { cx = 0.66, cy = 0.45, onHover = () => {}, onClick = () => {} } = {}) {
      this.c = canvas; this.onHover = onHover; this.onClick = onClick; this.fx = cx; this.fy = cy;
      this.parts = []; this.debris = []; this.cats = {}; this.hover = null; this.hoverAmt = {};
      this.rot = 0; this.vel = 0; this.mx = 0; this.my = 0; this.tmx = 0; this.tmy = 0; this.t = 0;
      this.progress = 1; this.cleaning = null; this.pulse = 0; this.alive = true;
      this.neutral = hex(R.css('--accent').startsWith('#') ? R.css('--accent') : '#6ee7b7');
      this.light = document.documentElement.dataset.theme === 'light';
      this._resize();
      this._build();
      this.ro = new ResizeObserver(() => this._resize()); this.ro.observe(canvas);
      this._events();
      this._loop = this._loop.bind(this);
      requestAnimationFrame(this._loop);
    }

    /* ---- public ------------------------------------------------------------------ */
    /** cats: [{key, hex, size, selected}] */
    setData(cats) {
      const total = cats.reduce((a, c) => a + c.size, 0);
      this.cats = {};
      cats.forEach(c => { const rgb = hex(c.hex); this.cats[c.key] = { ...c, rgb: this.light ? rgb.map(v => Math.round(v * .62)) : rgb }; });
      const N = this.parts.length, neutralShare = total ? 0.3 : 1;
      const colored = Math.round(N * (1 - neutralShare));
      // continents: order particles by a smooth field, then hand out contiguous runs
      const order = [...this.parts].sort((a, b) => a.field - b.field);
      const sorted = [...cats].filter(c => c.size > 0).sort((a, b) => b.size - a.size);
      let counts = sorted.map(c => Math.max(28, Math.round(colored * c.size / (total || 1))));
      const over = counts.reduce((a, b) => a + b, 0) - colored;
      if (over > 0 && counts.length) counts[0] = Math.max(28, counts[0] - over);
      const runs = [];
      sorted.forEach((c, i) => runs.push(...Array(counts[i]).fill(c.key)));
      // continents: each category is a contiguous region of the field; the rest is neutral ocean.
      // Interleave a little at region borders so edges look like dust, not hard lines.
      const keys = new Array(N).fill(null);
      const start = Math.floor((N - runs.length) / 2);
      runs.forEach((k, i) => { keys[start + i] = k; });
      for (let i = 1; i < N - 1; i++) if (keys[i] !== keys[i + 1] && Math.random() < .5) [keys[i], keys[i + 1]] = [keys[i + 1], keys[i]];
      order.forEach((p, i) => { p.cat = keys[i]; p.dead = false; p.suck = 0; });
      this.debris.forEach(d => { d.cat = Math.random() < 0.35 && sorted.length ? sorted[Math.floor(Math.random() * sorted.length)].key : null; d.dead = false; d.suck = 0; });
      this._retarget();
    }
    setSelected(sel) { Object.keys(this.cats).forEach(k => { this.cats[k].selected = !!sel[k]; }); this._retarget(); }
    setHover(key) { this.hover = key; }
    setProgress(p) { this.progress = p; }
    /** Pull dust into the core. fractions: {catKey: share of that category being cleaned (0..1)} */
    clean(fractions, onDone) {
      const now = this.t;
      [...this.parts, ...this.debris].forEach(p => {
        const f = p.cat ? fractions[p.cat] : 0;
        if (f && Math.random() < f) { p.suckStart = now + rnd(0, 0.9); p.sucking = true; }
      });
      this.cleaning = { onDone, until: now + 2.6 };
    }
    destroy() {
      this.alive = false; this.ro.disconnect();
      if (this.cleaning) { const done = this.cleaning.onDone; this.cleaning = null; done && done(); }  // never leave a cleanup waiting
    }

    /* ---- setup ----------------------------------------------------------------------- */
    _resize() {
      const dpr = window.devicePixelRatio || 1, r = this.c.getBoundingClientRect();
      this.w = r.width; this.h = r.height;
      this.c.width = Math.max(1, r.width * dpr); this.c.height = Math.max(1, r.height * dpr);
      this.ctx = this.c.getContext('2d');
      this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      this.cx = this.w * this.fx; this.cy = this.h * this.fy;
      this.R = Math.min(this.w * 0.235, this.h * 0.31);
    }
    _build() {
      const N = Math.round(Math.min(4200, Math.max(2200, this.w * this.h / 300)));
      for (let i = 0; i < N; i++) {
        const y = 1 - 2 * (i + 0.5) / N, r = Math.sqrt(1 - y * y), th = i * GOLD;
        const x = Math.cos(th) * r, z = Math.sin(th) * r;
        const field = Math.sin(2.2 * x + 1.1 * y) + Math.sin(1.8 * y - 2.1 * z + 0.4) + Math.sin(1.4 * z + 1.9 * x + 1.1) + rnd(-.25, .25);
        const dir = [rnd(-1, 1), rnd(-1, 1), rnd(-1, 1)], dl = Math.hypot(...dir) || 1;
        this.parts.push({
          x, y, z, field, rr: rnd(.988, 1.015), s: rnd(1, 2.1), tw: rnd(0, TAU), appear: Math.random(), fly: 0,
          from: dir.map(v => v / dl * rnd(2.6, 4.2)), cat: null, col: [...this.neutral], tgt: [...this.neutral], a: .8, ta: .8,
        });
      }
      for (let i = 0; i < 420; i++) {
        const rr = 1.22 + Math.pow(Math.random(), 1.7) * 0.62;
        this.debris.push({ th: rnd(0, TAU), rr, h: rnd(-.035, .035) * rr, w: 0.0026 / Math.pow(rr, 1.5) * rnd(.8, 1.2), s: rnd(.8, 1.8), appear: Math.random(), cat: null, col: [...this.neutral], tgt: [...this.neutral], a: .5, ta: .5 });
      }
    }
    _retarget() {
      const grey = this.light ? [120, 135, 130] : [150, 165, 160];
      const apply = p => {
        const c = p.cat && this.cats[p.cat];
        if (!c) { p.tgt = this.neutral.map(v => Math.round(v * .28 + (this.light ? 60 : 205) * .72)); p.ta = .4; return; }
        p.tgt = c.selected ? c.rgb : c.rgb.map((v, i) => Math.round(v * .35 + grey[i] * .65));
        p.ta = c.selected ? 1 : .55;
      };
      this.parts.forEach(apply); this.debris.forEach(apply);
    }
    _events() {
      const c = this.c;
      let drag = false, lx = 0, moved = 0;
      c.addEventListener('pointerdown', e => { drag = true; lx = e.clientX; moved = 0; c.setPointerCapture(e.pointerId); });
      c.addEventListener('pointerup', () => { drag = false; if (moved < 4 && this._lastPick) this.onClick(this._lastPick); });
      c.addEventListener('pointermove', e => {
        const r = c.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
        this.tmx = (x / this.w - .5); this.tmy = (y / this.h - .5);
        if (drag) { const dx = e.clientX - lx; lx = e.clientX; moved += Math.abs(dx); this.rot += dx * 0.006; this.vel = dx * 0.006; }
        const key = this._pick(x, y);
        if (key !== this._lastPick) { this._lastPick = key; this.onHover(key, e); }
        else if (key) this.onHover(key, e);
        c.style.cursor = drag ? 'grabbing' : key ? 'pointer' : 'grab';
      });
      c.addEventListener('pointerleave', () => { this.tmx = this.tmy = 0; this._lastPick = null; this.onHover(null); });
    }
    _pick(x, y) {
      if (!this.proj) return null;
      let best = null, bd = 64;
      for (const p of this.proj) {
        if (p.z < 0 || !p.cat) continue;
        const d = (p.sx - x) ** 2 + (p.sy - y) ** 2;
        if (d < bd) { bd = d; best = p.cat; }
      }
      return best;
    }

    /* ---- frame ----------------------------------------------------------------------- */
    _loop() {
      if (!this.alive) return;
      if (!document.body.contains(this.c)) { this.destroy(); return; }
      const reduced = R.reducedMotion();
      this.t += 1 / 60;
      this.mx += (this.tmx - this.mx) * .05; this.my += (this.tmy - this.my) * .05;
      if (Math.abs(this.vel) > .0002) { this.rot += this.vel; this.vel *= .95; } else if (!reduced) this.rot += .0018;
      Object.keys(this.cats).forEach(k => { const t = this.hover === k ? 1 : 0; this.hoverAmt[k] = (this.hoverAmt[k] || 0) + (t - (this.hoverAmt[k] || 0)) * .15; });
      if (this.cleaning) {
        this.pulse = Math.min(1, this.pulse + .05);
        if (this.t > this.cleaning.until) {
          const done = this.cleaning.onDone; this.cleaning = null;
          [...this.parts, ...this.debris].forEach(p => { if (p.sucking) { p.cat = null; p.sucking = false; p.dead = false; p.suck = 0; p.fly = 0; p.appear = Math.random(); p.reborn = this.t + rnd(.4, 2.2); } });
          this._retarget(); done && done();
        }
      } else this.pulse *= .96;
      this._draw(reduced);
      requestAnimationFrame(this._loop);
    }

    _draw(reduced) {
      const { ctx, w, h, cx, cy, R: RR } = this;
      ctx.clearRect(0, 0, w, h);
      const yaw = this.rot + this.mx * .5, tilt = .38 + this.my * .25;
      const cyw = Math.cos(yaw), syw = Math.sin(yaw), ct = Math.cos(tilt), st = Math.sin(tilt);
      const acc = this.neutral;

      // core glow
      const g = ctx.createRadialGradient(cx, cy, RR * .1, cx, cy, RR * 1.9);
      g.addColorStop(0, `rgba(${acc},${.10 + this.pulse * .18})`); g.addColorStop(.55, `rgba(${acc},${.035 + this.pulse * .05})`); g.addColorStop(1, `rgba(${acc},0)`);
      ctx.fillStyle = g; ctx.fillRect(0, 0, w, h);
      const atm = ctx.createRadialGradient(cx, cy, RR * .92, cx, cy, RR * 1.28);
      atm.addColorStop(0, `rgba(${acc},${.13 + this.pulse * .2})`); atm.addColorStop(1, `rgba(${acc},0)`);
      ctx.fillStyle = atm; ctx.beginPath(); ctx.arc(cx, cy, RR * 1.28, 0, TAU); ctx.fill();

      // orbit ring of dots (flat, slow)
      ctx.save(); ctx.translate(cx, cy); ctx.rotate(this.t * .02);
      ctx.fillStyle = this.light ? 'rgba(20,60,50,.35)' : 'rgba(200,240,228,.34)';
      const ringR = RR * 1.5;
      for (let i = 0; i < 220; i++) { const a = i / 220 * TAU; if (i % 44 > 40) continue; ctx.beginPath(); ctx.arc(Math.cos(a) * ringR, Math.sin(a) * ringR, .9, 0, TAU); ctx.fill(); }
      ctx.strokeStyle = this.light ? 'rgba(20,60,50,.06)' : 'rgba(200,240,228,.05)'; ctx.lineWidth = 1; ctx.beginPath(); ctx.arc(0, 0, RR * 1.3, 0, TAU); ctx.stroke();
      ctx.restore();

      const proj = [];
      const project = (x, y, z) => {
        const x1 = x * cyw + z * syw, z1 = -x * syw + z * cyw;
        const y2 = y * ct - z1 * st, z2 = y * st + z1 * ct;
        const f = 1 + z2 * .14;
        return [cx + x1 * RR * f, cy - y2 * RR * f, z2, f];
      };
      const prog = this.progress;
      const step = (p, base) => {
        // fly-in while scanning
        if (prog < 1 && p.appear > prog && !p.fly) return null;
        if (p.reborn && this.t < p.reborn) return null;
        p.fly = Math.min(1, p.fly + (reduced ? 1 : .022));
        let [x, y, z] = base;
        if (p.fly < 1 && p.from) { const k = easeOut(p.fly); x = p.from[0] + (x - p.from[0]) * k; y = p.from[1] + (y - p.from[1]) * k; z = p.from[2] + (z - p.from[2]) * k; }
        // pulled into the core
        let alphaBoost = 1;
        if (p.sucking) {
          const k = Math.max(0, Math.min(1, (this.t - p.suckStart) / 1.25));
          p.suck = k;
          const s = 1 - easeIn(k), sw = k * 3.2, cs = Math.cos(sw), sn = Math.sin(sw);
          const nx = x * cs - z * sn, nz = x * sn + z * cs;
          x = nx * s; y *= s; z = nz * s;
          alphaBoost = k < 1 ? 1 + Math.sin(k * Math.PI) * 1.6 : 0;
          if (k >= 1) return null;
        }
        // hover lifts a continent
        const ha = p.cat ? (this.hoverAmt[p.cat] || 0) : 0;
        const lift = 1 + ha * .07;
        const [sx, sy, sz, f] = project(x * lift, y * lift, z * lift);
        p.col[0] += (p.tgt[0] - p.col[0]) * .06; p.col[1] += (p.tgt[1] - p.col[1]) * .06; p.col[2] += (p.tgt[2] - p.col[2]) * .06;
        p.a += (p.ta - p.a) * .06;
        const dimOthers = this.hover && p.cat !== this.hover ? .45 : 1;
        return { sx, sy, z: sz, f, ha, boost: alphaBoost, dim: dimOthers };
      };

      // debris belt (inclined)
      const bi = .42, cbi = Math.cos(bi), sbi = Math.sin(bi);
      const debrisPts = [];
      for (const d of this.debris) {
        if (!reduced) d.th += d.w * (this.cleaning ? 3 : 1);
        const x = Math.cos(d.th) * d.rr, z0 = Math.sin(d.th) * d.rr, y0 = d.h;
        const y = y0 * cbi - z0 * sbi, z = y0 * sbi + z0 * cbi;
        const r = step(d, [x, y, z]); if (!r) continue;
        debrisPts.push([d, r]);
      }
      const dot = (p, r, sizeMul, alphaMul) => {
        const depth = (r.z + 1) / 2;
        const tw = .85 + .15 * Math.sin(this.t * 2 + p.tw * 3);
        let a = (.16 + .84 * Math.pow(Math.max(0, depth), 1.25)) * p.a * alphaMul * r.dim * r.boost * tw;
        a = Math.min(1, a + r.ha * .4);
        if (a < .02) return;
        const s = p.s * sizeMul * r.f * (1 + r.ha * .6);
        ctx.fillStyle = `rgba(${p.col[0] | 0},${p.col[1] | 0},${p.col[2] | 0},${a})`;
        ctx.fillRect(r.sx - s / 2, r.sy - s / 2, s, s);
      };
      // back debris, back hemisphere, core shade, front hemisphere, front debris
      debrisPts.forEach(([d, r]) => { if (r.z < 0) dot(d, r, 1, .55); });
      const front = [];
      for (const p of this.parts) {
        const r = step(p, [p.x * p.rr, p.y * p.rr, p.z * p.rr]); if (!r) continue;
        proj.push({ sx: r.sx, sy: r.sy, z: r.z, cat: p.cat });
        if (r.z < 0) dot(p, r, 1, .8); else front.push([p, r]);
      }
      const shade = ctx.createRadialGradient(cx - RR * .25, cy - RR * .3, RR * .1, cx, cy, RR * 1.02);
      const bg = this.light ? '243,246,245' : '7,12,11';
      shade.addColorStop(0, `rgba(${bg},.18)`); shade.addColorStop(.85, `rgba(${bg},.38)`); shade.addColorStop(1, `rgba(${bg},0)`);
      ctx.fillStyle = shade; ctx.beginPath(); ctx.arc(cx, cy, RR * 1.02, 0, TAU); ctx.fill();
      front.forEach(([p, r]) => dot(p, r, 1.15, 1));
      debrisPts.forEach(([d, r]) => { if (r.z >= 0) dot(d, r, 1.1, .8); });
      // rim light
      ctx.strokeStyle = `rgba(${acc},${.10 + this.pulse * .25})`; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.arc(cx, cy, RR * 1.03, Math.PI * 1.05, Math.PI * 1.75); ctx.stroke();
      this.proj = proj;
    }
  };
})();
