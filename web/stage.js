// Puts ready-made pieces (pieces.js) on the whiteboard: finds room for them, moves them and zooms. anime.js does the timing.
import { animate, createTimer } from "./vendor/anime/anime.js";
import { Drawing, PIECES, TONES, add, bodyOf, chartWords } from "./pieces.js";

const SIZE = 440, GAP = 16, LINE = 25, DIVE = 5, MOST = 8; // MOST pieces at once. More than that can't be read
const AWAKE = 60; // seconds without a new mark before everything comes to rest, to save power
const OWN = ["earth", "gear", "galaxy", "coin"], ROUND = ["atom", "nucleus", "proton", "loop", "star", "sun", "moon"]; // spin in a way of their own, or all the way round. The rest only sway
const reduced = matchMedia("(prefers-reduced-motion: reduce)");
const { min, max, abs, sin, cos, sqrt, hypot } = Math;

export function createStage(paper) {
  let live = [], past = [], leaving = [], links = [], running = new Set(), root, under, header, sketch, focus, title = "", made = {}, clock = 0, until = 0, stale = false;

  // ---------- time ----------
  const timer = createTimer({ autoplay: false, onUpdate: (self) => {
    const left = until - clock;
    if (left < 0.05) { timer.pause(); return; }
    clock += (min(100, self.deltaTime) / 1000) * min(1, left / 2); // slows down gently before it rests
    render();
  } });
  function wake() {
    until = clock + AWAKE;
    if (!reduced.matches && timer.paused) timer.resume();
  }
  function go(target, to, duration, ease = "inOut(3)", then) {
    if (reduced.matches) { Object.assign(target, Object.fromEntries(Object.entries(to).map(([k, v]) => [k, Array.isArray(v) ? v.at(-1) : v]))); then?.(); return; }
    const a = animate(target, { ...to, duration, ease, onComplete: () => { running.delete(a); then?.(); } });
    running.add(a);
  }

  // ---------- pieces ----------
  function find(name) { // the newest one with that name, kind or label
    const all = live.filter((p) => !p.gone).reverse();
    return name ? all.find((p) => p.name === name || p.also === name) ?? all.find((p) => p.kind === name || p.label.toLowerCase() === name) ?? (name.endsWith("s") ? find(name.slice(0, -1)) : undefined) : undefined;
  }
  function rename(p, spec) {
    if (!spec.label || p.def.card) return;
    p.label = p.def.chart ? chartWords(spec.label, p.spec.numbers?.length).title : spec.label;
    arrange();
  }

  function create(spec, sketched) {
    const def = sketched ? { w: SIZE, h: SIZE, most: 1, core: [0, 0] } : PIECES[Object.hasOwn(PIECES, spec.kind) ? spec.kind : "card"];
    const kin = spec.kind === "loop" ? "string" : spec.kind, index = made[kin] ?? 0; // each string gets a color of its own
    made[kin] = index + 1;
    const p = { kind: spec.kind, name: spec.name, spec, def, w: def.w, h: def.h, at: { x: SIZE / 2, y: SIZE / 2, s: 1, o: 1, k: 1, grow: 1, join: 0 }, numbers: {}, riders: [] };
    (spec.numbers ?? []).forEach((v, i) => { p.numbers[`n${i}`] = v; });
    p.node = add(under, "g", { class: "piece" });
    p.art = add(p.node, "g", { class: sketched ? "art hand" : "art" });
    p.caption = add(under, "g", { class: "caption" });
    p.drawing = new Drawing(p.art, spec, p.numbers, index);
    p.tick = def.build?.(p.drawing);
    p.label = def.card ? "" : def.chart ? chartWords(spec.label, spec.numbers?.length).title : spec.label ?? "";
    return p;
  }

  // Its parts arrive one after the other, lines are traced and bars grow. It first waits for the others to make room
  function enter(p, wait = 0) {
    if (reduced.matches) return;
    [...p.art.children].forEach((el, i) => { el.style.animationDelay = `${wait + min(420, i * 45)}ms`; });
    p.art.classList.add("enter");
    p.at.grow = 0;
    if (wait) { p.at.o = 0; go(p.at, { o: 1, delay: wait }, 200, "linear"); }
    go(p.at, { grow: 1, delay: wait }, 900, "out(3)", () => p.art.classList.remove("enter"));
  }

  function remove(p) {
    p.gone = true;
    p.node.remove();
    p.caption.remove();
    for (const el of p.path ?? []) el.remove();
    live = live.filter((q) => q !== p);
    links = links.filter((l) => { if (l.a !== p && l.b !== p) return true; l.node.remove(); return false; });
  }
  function leave(p, to = { o: 0, k: 0.8 }, duration = 420) {
    p.gone = true;
    for (const r of p.riders) if (!r.gone) leave(r, { o: 0 }, duration);
    if (p.host) p.host.riders = p.host.riders.filter((r) => r !== p);
    go(p.at, to, duration, "out(2)", () => remove(p));
  }

  // The words under a piece, on one or two lines, never wider than its place
  function write(p, width) {
    const key = `${p.label}|${Math.round(width)}`;
    if (p.written === key) return;
    p.written = key;
    p.caption.replaceChildren();
    p.lines = 0;
    if (!p.label) return;
    const put = (words) => {
      const el = add(p.caption, "text", { x: 0, y: LINE * p.lines++, "font-size": 20 });
      el.textContent = words;
      return el;
    };
    const el = put(p.label), words = p.label.split(" ");
    if (el.getComputedTextLength() > width && words.length > 1) {
      let cut = 1, best = Infinity;
      for (let i = 1; i < words.length; i++) { const d = abs(words.slice(0, i).join(" ").length - words.slice(i).join(" ").length); if (d < best) { best = d; cut = i; } }
      p.caption.replaceChildren();
      p.lines = 0;
      put(words.slice(0, cut).join(" "));
      put(words.slice(cut).join(" "));
    }
    for (const t of p.caption.children) if (t.getComputedTextLength() > width) { t.setAttribute("textLength", width); t.setAttribute("lengthAdjust", "spacingAndGlyphs"); }
  }

  // ---------- layout ----------
  const lead = (p) => (p.host ? lead(p.host) : p); // the piece it travels with
  const orbiting = (p) => p.riders.filter((r) => r.way === "orbit"), docked = (p) => p.riders.filter((r) => r.way === "move");
  function reach(p, i) { // half sizes of the path around it
    const m = max(p.w, p.h);
    return [p.w / 2 + m * (0.42 + 0.32 * i), (p.w / 2 + m * (0.42 + 0.32 * i)) * 0.34];
  }
  function room(p) { // its size with everything that travels with it
    const n = orbiting(p).length;
    let { w, h } = p;
    if (n) { const [rx, ry] = reach(p, n - 1), extra = 0.36 * max(p.w, p.h) * (orbiting(p).some((r) => orbiting(r).length) ? 2 : 1); w = max(w, 2 * rx + extra); h = max(h, 2 * ry + extra); }
    const [left, right] = [-1, 1].map((side) => (docked(p).some((r) => r.side === side) ? 0.62 * max(p.w, p.h) : 0));
    return { w: w + left + right, h, lean: (left - right) / 2 };
  }
  const above = (p) => (orbiting(p).some((r) => r.label || orbiting(r).some((q) => q.label)) ? LINE : 0); // room for the names of what circles it

  // Try every number of columns, and keep the one that shows the pieces largest
  function places(items, top) {
    const wide = SIZE - 2 * GAP + 16, tall = SIZE - top - 6, joined = links.length ? 34 : 0;
    const gapX = GAP + (links.some((l) => l.label) ? 58 : joined), gapY = 14 + joined;
    let best;
    for (let cols = 1; cols <= items.length; cols++) {
      if (items.length === 3 && cols === 2) continue; // three stand in line
      const cell = (wide - gapX * (cols - 1)) / cols, rows = [];
      for (let i = 0; i < items.length; i += cols) rows.push(items.slice(i, i + cols));
      let art = 0, words = 0;
      const sized = rows.map((row) => {
        const fit = row.map((p) => { const r = room(p); return { p, r, s: min((cell * 0.96) / r.w, p.def.most ?? 3) }; });
        const text = max(...row.map((p) => above(p) + (p.label ? LINE * (p.label.length * 10.5 > cell && p.label.includes(" ") ? 2 : 1) + 4 : 0)));
        const h = max(...fit.map((f) => f.r.h * f.s));
        art += h;
        words += text;
        return { fit, text, h };
      });
      const free = tall - words - gapY * (rows.length - 1), squeeze = min(1, free / art);
      if (free <= 0) continue;
      let score = 0;
      for (const row of sized) for (const f of row.fit) { f.s = min(f.s, (row.h * squeeze) / f.r.h); score += f.s * sqrt(f.p.w * f.p.h); }
      if (!best || score > best.score * 1.02) best = { score, sized, cell, squeeze, gapX, gapY, spare: free - art * squeeze };
    }
    if (!best) return new Map();
    const found = new Map(), pad = best.spare / (best.sized.length + 1);
    let y = top + pad;
    for (const row of best.sized) {
      const h = row.h * best.squeeze, n = row.fit.length;
      row.fit.forEach(({ p, r, s }, i) => {
        const size = p.spec.size === "small" ? 0.55 : p.spec.size === "big" || items.length === 1 ? 1 : 0.92;
        found.set(p, { x: SIZE / 2 + (i - (n - 1) / 2) * (best.cell + best.gapX) + r.lean * s * size, y: y + (row.fit.some((f) => above(f.p)) ? LINE : 0) + h / 2, s: s * size, width: best.cell });
      });
      y += h + row.text + best.gapY + pad;
    }
    return found;
  }

  function trail() { return past.length ? [...past.map((s) => s.name), (live.find((p) => !p.gone && !p.host)?.label ?? "")].filter(Boolean).join(" \u203a ") : ""; }
  function arrange(duration = 700) {
    const words = title || (past.length > 0 && trail());
    header.textContent = words || "";
    header.removeAttribute("textLength");
    if (words && header.getComputedTextLength() > 424) { header.setAttribute("textLength", 424); header.setAttribute("lengthAdjust", "spacingAndGlyphs"); }
    const shown = live.filter((p) => !p.gone && !p.host), items = focus && shown.includes(focus) ? [focus] : shown, found = places(items, words ? 38 : 6);
    for (const p of items) {
      const to = found.get(p);
      if (!to) continue;
      write(p, to.width);
      p.goal = to;
      const { x, y, s } = to;
      if (p.fresh || !p.at.grow) { // not seen yet, so it needn't slide
        p.fresh = false;
        Object.assign(p.at, { x, y, s });
      } else go(p.at, { x, y, s, o: 1 }, duration);
      p.drawing.fit(s);
    }
    return found;
  }

  function place(p) {
    p.fresh = true;
    live.push(p);
    const shown = live.filter((q) => !q.gone && !q.host);
    if (shown.length > MOST) leave(shown[0]);
    if (focus) { for (const q of shown) if (q !== focus && q !== p) go(q.at, { o: 1 }, 500); focus = null; }
    arrange();
    enter(p, shown.length > 1 ? 330 : 0);
  }

  // ---------- zooming ----------
  const heart = (p) => { const [x, y] = p.def.core ?? [0, 0]; return { x: p.at.x + x * p.at.s, y: p.at.y + y * p.at.s }; };
  // Everything rushes outwards from one point, as if the camera flew into it
  const rush = (from, to, all, then) => {
    for (const p of all) {
      p.before = { x: p.at.x, y: p.at.y, s: p.at.s };
      p.away = { x: to.x + (p.at.x - from.x) * DIVE, y: to.y + (p.at.y - from.y) * DIVE, s: p.at.s * DIVE };
      go(p.at, p.away, 1100);
      go(p.at, { o: 0 }, 700, "inOut(2)", () => then(p));
    }
  };
  const detach = (p) => { p.node.remove(); p.caption.remove(); for (const el of p.path ?? []) el.remove(); };

  function dive(spec, inside) {
    const from = find(inside) ?? focus ?? live.filter((p) => !p.gone && !p.host).at(-1);
    if (!from) return place(create(spec));
    const old = live.filter((p) => !p.gone), start = heart(lead(from)), scene = { pieces: old, links, name: from.label || from.name, focus, title, from };
    for (const l of links) l.node.remove();
    for (const p of old) p.gone = true;
    past.push(scene);
    live = live.filter((p) => !old.includes(p));
    leaving.push(...old);
    links = [];
    focus = sketch = null;
    title = "";
    const p = create(spec);
    live.push(p);
    p.fresh = true;
    arrange();
    const { x, y, s } = p.goal;
    Object.assign(p.at, { ...start, s: s / DIVE / 1.6, o: 0 });
    go(p.at, { x, y, s }, 1100);
    go(p.at, { o: 1 }, 600, "in(2)");
    rush(start, { x, y }, old, (q) => { if (leaving.includes(q)) { leaving = leaving.filter((r) => r !== q); detach(q); } });
  }

  function out(steps = 1) {
    if (focus) {
      focus = null;
      for (const p of live) go(p.at, { o: 1 }, 700);
      return arrange(900);
    }
    let scene;
    while (steps-- > 0 && past.length) scene = past.pop();
    if (!scene) return;
    const now = live.filter((p) => !p.gone);
    leaving = leaving.filter((p) => !scene.pieces.includes(p));
    ({ links, focus, title } = scene);
    live = [...live.filter((p) => p.gone), ...scene.pieces];
    for (const p of scene.pieces) {
      p.gone = false;
      under.append(p.node, p.caption);
      for (const el of p.path ?? []) under.append(el);
      Object.assign(p.at, p.away);
    }
    for (const l of links) under.prepend(l.node);
    live.push(...now);
    for (const p of now) p.gone = true;
    arrange(1100);
    for (const p of scene.pieces) { if (p.host) go(p.at, { ...p.before }, 1100); go(p.at, { o: focus && p !== focus ? 0 : 1 }, 800, "in(2)"); }
    const { x, y, s } = scene.from.goal ?? scene.from.before, [cx, cy] = scene.from.def.core ?? [0, 0];
    for (const p of now) { go(p.at, { x: x + cx * s, y: y + cy * s, s: p.at.s / DIVE }, 1000); go(p.at, { o: 0 }, 600, "out(2)", () => remove(p)); }
  }

  function look(p) { // one piece fills the board, the others wait outside
    focus = lead(p);
    const from = { x: focus.at.x, y: focus.at.y };
    arrange(1000);
    for (const q of live) if (!q.gone && lead(q) !== focus) go(q.at, { x: q.at.x + (q.at.x - from.x) * 1.5, y: q.at.y + (q.at.y - from.y) * 1.5, o: 0 }, 800);
  }

  // ---------- turning into something else ----------
  function morph(p, spec) {
    if (!spec.kind || spec.kind === p.kind && !p.def.card) { // the same thing with other numbers
      const to = Object.fromEntries((spec.numbers ?? []).map((v, i) => [`n${i}`, v]));
      for (const k of Object.keys(to)) if (!(k in p.numbers) && p.def.chart) delete to[k];
      if (p.spec.numbers && spec.numbers) p.spec.numbers = p.def.chart ? p.spec.numbers.map((v, i) => spec.numbers[i] ?? v) : spec.numbers;
      for (const k of Object.keys(to)) p.numbers[k] ??= p.kind === "string" ? 1 + (p.drawing.index % 5) : 3;
      go(p.numbers, to, 1000);
      return rename(p, spec);
    }
    const q = create(spec), i = live.indexOf(p);
    q.also = p.name;
    live.splice(i, 1, q);
    Object.assign(q.at, { x: p.at.x, y: p.at.y, s: p.at.s, o: 0 });
    q.riders = p.riders.filter((r) => !r.gone);
    for (const r of q.riders) r.host = q;
    p.riders = [];
    for (const l of links) { if (l.a === p) l.a = q; if (l.b === p) l.b = q; }
    if (focus === p) focus = q;
    if (sketch === p) sketch = null;
    p.gone = true;
    if (p.host) { Object.assign(q, { host: p.host, way: p.way, side: p.side, path: p.path, since: p.since, from: p.from }); q.at.join = 1; p.path = p.host = null; q.host.riders = q.host.riders.map((r) => (r === p ? q : r)); }
    arrange(900);
    live.push(p);
    const s = q.goal?.s ?? p.at.s;
    if (reduced.matches || !p.def.build) { go(q.at, { o: 1 }, 600); go(p.at, { o: 0 }, 400, "out(2)", () => remove(p)); return; }
    const skin = add(add(q.node, "g", { class: "skin" }), "path", { d: bodyOf(p.kind, p.at.s / s), fill: TONES[p.spec.color ?? p.def.tone][1] });
    q.skin = skin.parentNode;
    q.art.style.opacity = 0;
    go(q.at, { o: [1, 1] }, 1);
    go(p.at, { o: 0 }, 260, "out(2)", () => remove(p));
    const shape = add(q.skin, "path", { d: bodyOf(q.kind, 1), visibility: "hidden" }), tone = TONES[spec.color ?? q.def.tone][1];
    go(skin, { d: blend(skin, shape), fill: tone }, 800, "inOut(3)", () => {
      go(q.art, { opacity: [0, 1] }, 260, "linear", () => { q.art.style.opacity = ""; });
      go(q.skin, { opacity: [1, 0] }, 420, "linear", () => { q.skin.remove(); q.skin = null; });
    });
  }
  // Both outlines as the same number of points, starting at the top
  const blend = (a, b) => {
    const dots = (el) => { const n = 72, all = el.getTotalLength(); return "M" + Array.from({ length: n }, (_, i) => { const q = el.getPointAtLength((all * i) / n); return `${q.x.toFixed(1)} ${q.y.toFixed(1)}`; }).join("L") + "Z"; };
    return [dots(a), dots(b)];
  };

  // ---------- joining two pieces ----------
  function join(way, p, host, label) {
    while (host.host && (way === "move" || host.host.host || host.way === "move")) host = host.host; // a moon can circle a planet that circles a star, no deeper
    if (p === host || p.host === host && p.way === way || lead(host) === p) return;
    if (p.host) { // it leaves the piece it was with
      p.host.riders = p.host.riders.filter((r) => r !== p);
      for (const el of p.path ?? []) el.remove();
      p.path = p.front = null;
    }
    p.host = host;
    p.way = way;
    p.side = p.at.x > host.at.x ? 1 : -1;
    p.since = clock;
    p.from = { ...p.at };
    if (label) p.label = label;
    if (way === "move" || host.host) { for (const r of p.riders) { r.host = host; host.riders.push(r); } p.riders = []; }
    host.riders.push(p);
    p.caption.replaceChildren();
    p.written = "";
    p.node.classList.add("guest");
    if (way === "orbit") p.path = [0, 1].map(() => add(under, "path", { class: "orbit" }));
    if (focus === p) focus = host;
    p.at.join = 0;
    go(p.at, { join: 1 }, way === "orbit" ? 1000 : 1300);
    arrange(900);
  }
  function follow(p) {
    const h = p.host, q = h.at, u = p.at.join, big = p.spec.size === "big" ? 1.5 : p.spec.size === "small" ? 0.7 : 1;
    let x, y, s = (q.s * big * max(h.w, h.h) * (p.way === "orbit" ? (h.host ? 0.42 : 0.3) : 0.55)) / max(p.w, p.h), front = true;
    if (p.way === "orbit") {
      const i = orbiting(h).indexOf(p), [rx, ry] = reach(h, i).map((v) => v * q.s), a = 0.7 + i * 2 + (clock - p.since) * (1.25 - 0.25 * i) * (h.host ? 2.2 : 1);
      x = q.x + rx * cos(a);
      y = q.y + ry * sin(a);
      front = sin(a) > 0;
      const o = (u * q.o).toFixed(2);
      p.path.forEach((el, k) => { el.setAttribute("d", `M${(q.x - rx).toFixed(1)} ${q.y.toFixed(1)}A${rx.toFixed(1)} ${ry.toFixed(1)} 0 0 ${k ? 0 : 1} ${(q.x + rx).toFixed(1)} ${q.y.toFixed(1)}`); el.setAttribute("opacity", o); });
    } else {
      const same = docked(h).filter((r) => r.side === p.side).indexOf(p);
      x = q.x + p.side * q.s * (h.w / 2 + 0.3 * max(h.w, h.h));
      y = q.y + same * 0.5 * h.h * q.s;
    }
    if (front !== p.front) { // in front of its host, or behind it
      p.front = front;
      for (const r of p.riders) r.front = null; // they follow it to the other side
      if (front) h.node.after(p.node); else h.node.before(p.node);
      if (p.path) { h.node.before(p.path[0]); h.node.after(p.path[1]); }
    }
    const lift = p.way === "move" ? -46 * sin(Math.PI * u) : 0;
    return { x: p.from.x + (x - p.from.x) * u, y: p.from.y + (y - p.from.y) * u + lift, s: p.from.s + (s - p.from.s) * u, o: p.gone ? p.at.o : min(p.at.o, q.o) };
  }

  function link(a, b, label) {
    a = lead(a);
    b = lead(b);
    if (a === b || links.some((l) => l.a === a && l.b === b)) return;
    const node = document.createElementNS("http://www.w3.org/2000/svg", "g");
    under.prepend(node);
    const l = { a, b, label, node, line: add(node, "path", { class: "ink link", pathLength: 1 }), head: add(node, "path", { class: "link" }), at: { u: 0 } };
    if (label) { l.words = add(node, "text", { class: "said", "font-size": 17 }); l.words.textContent = label; }
    links.push(l);
    arrange();
    go(l.at, { u: 1 }, 700, "out(2)");
  }
  function connect(l) {
    const box = (p) => { const r = room(p); return { x: p.at.x, y: p.at.y, w: (r.w * p.at.s) / 2, h: (r.h * p.at.s) / 2, foot: (p.lines ?? 0) * LINE + 4 }; };
    const a = box(l.a), b = box(l.b), dx = b.x - a.x, dy = b.y - a.y, d = hypot(dx, dy) || 1;
    const edge = (p, sx, sy) => { const foot = sy > 0 ? p.foot : 0, k = min(p.w / (abs(dx) || 1e-6), (p.h + foot) / (abs(dy) || 1e-6)); return [p.x + sx * abs(dx) * k, p.y + sy * abs(dy) * k]; };
    const [x1, y1] = edge(a, Math.sign(dx), Math.sign(dy)), [x2, y2] = edge(b, -Math.sign(dx), -Math.sign(dy)), pad = 6;
    const ax = x1 + (dx / d) * pad, ay = y1 + (dy / d) * pad, ex = x2 - (dx / d) * pad, ey = y2 - (dy / d) * pad, bx = ax + (ex - ax) * l.at.u, by = ay + (ey - ay) * l.at.u;
    const t = Math.atan2(dy, dx), wing = (q) => `${(bx - 10 * cos(q)).toFixed(1)} ${(by - 10 * sin(q)).toFixed(1)}`;
    l.line.setAttribute("d", `M${ax.toFixed(1)} ${ay.toFixed(1)}L${bx.toFixed(1)} ${by.toFixed(1)}`);
    l.head.setAttribute("d", `M${wing(t + 0.55)}L${bx.toFixed(1)} ${by.toFixed(1)}L${wing(t - 0.55)}`);
    l.node.setAttribute("opacity", min(l.a.at.o, l.b.at.o, l.at.u * 2).toFixed(2));
    if (l.words) {
      const level = abs(dx) > abs(dy) * 1.2, width = l.words.getComputedTextLength();
      l.words.setAttribute("x", ((ax + ex) / 2 + (level ? 0 : width / 2 + 18)).toFixed(1));
      l.words.setAttribute("y", ((ay + ey) / 2 - (level ? 16 : 0)).toFixed(1));
    }
  }

  // ---------- every frame ----------
  function set(node, name, value) {
    if (node[`_${name}`] !== value) { node[`_${name}`] = value; node.setAttribute(name, value); }
  }
  function render() {
    for (const p of [...live, ...leaving]) {
      let { x, y, s, o } = p.host ? follow(p) : p.at;
      if (p.host && p.gone) ({ x, y, s } = p.last ?? p.at);
      p.last = { x, y, s };
      if (p.host) Object.assign(p.at, p.gone ? {} : { x, y, s });
      const d = p.drawing, buzz = d.shake && !["string", "loop"].includes(p.kind) ? 1.8 * d.shake : 0;
      if (o > 0.01 && p.tick) p.tick(clock, p.at.grow);
      const since = clock - p.spun, turn = d.spin && !OWN.includes(p.kind) ? ` rotate(${(ROUND.includes(p.kind) ? (since * 70) % 360 : 4 * d.spin * sin(3 * since)).toFixed(1)})` : "";
      set(p.node, "transform", `translate(${(x + buzz * sin(clock * 61)).toFixed(2)} ${(y + buzz * cos(clock * 53)).toFixed(2)}) scale(${(s * p.at.k).toFixed(4)})${turn}`);
      set(p.node, "opacity", o.toFixed(2));
      if (p.host) {
        const h = p.way === "orbit" ? lead(p) : p.host, told = orbiting(h).flatMap((r) => [r, ...orbiting(r)]).filter((r) => r.label && !r.gone);
        if (p.label && p.written !== "up") { p.written = "up"; p.caption.replaceChildren(); add(p.caption, "text", { "font-size": 18 }).textContent = p.label; }
        const i = told.indexOf(p), r = room(h);
        if (p.way === "move") set(p.caption, "transform", `translate(${x.toFixed(1)} ${(y + (p.h / 2) * s + 14).toFixed(1)})`);
        else set(p.caption, "transform", `translate(${(h.at.x + (i - (told.length - 1) / 2) * ((h.goal?.width ?? 200) / max(1, told.length))).toFixed(1)} ${(h.at.y - (r.h / 2) * h.at.s - 15).toFixed(1)})`);
      } else set(p.caption, "transform", `translate(${x.toFixed(2)} ${(y + (room(p).h / 2) * s + LINE / 2 + 3).toFixed(2)})`);
      set(p.caption, "opacity", (p.host ? o * p.at.join : o ** 3).toFixed(2));
    }
    for (const l of links) connect(l);
  }

  // ---------- marks ----------
  const acts = {
    show: (spec) => place(create(spec)),
    title: (words) => { title = words; arrange(); },
    clear() { stale = true; past = []; title = ""; header.textContent = ""; }, // the old pieces stay until there is something new to look at
    sketch({ name, label }) { sketch = create({ kind: "sketch", name, label }, true); sketch.w = sketch.h = 0; },
    zoom(spec, inside) {
      if (spec === "out") return out();
      const here = !inside && find(spec.name), back = past.findLastIndex((s) => !inside && s.pieces.some((p) => p.name === spec.name));
      if (here && live.filter((p) => !p.gone && !p.host).length > 1 && here !== focus) look(here);
      else if (here && here.kind === spec.kind) { rename(here, spec); go(here.at, { k: [1, 1.08, 1] }, 900); }
      else if (back >= 0) out(past.length - back);
      else dive(spec, inside);
    },
    morph(name, spec) { const p = find(name); if (p) morph(p, spec); else if (spec.kind) place(create(spec)); },
    orbit(a, b, label) { a = find(a); b = find(b); if (a && b) join("orbit", a, b, label); },
    move(a, b, label) { a = find(a); b = find(b); if (a && b) join("move", a, b, label); },
    link(a, b, label) { a = find(a); b = find(b); if (a && b) link(a, b, label); },
    vibrate(name) { const p = find(name); if (p) go(p.drawing, { shake: 1 }, 500); },
    spin(name) { const p = find(name); if (p) { p.spun = clock; go(p.drawing, { spin: 1 }, 800); } },
    pulse(name) { const p = find(name); if (p) go(p.at, { k: [1, 1.14, 1, 1.1, 1] }, 1100, "inOut(2)"); },
    fade(name) { const p = find(name); if (!p) return; if (focus === p) out(); leave(p); arrange(); },
  };

  function sweep() {
    if (!stale) return;
    stale = false;
    for (const p of live) if (!p.gone) leave(p, { o: 0 }, 350);
    for (const l of links) l.node.remove();
    links = [];
    past = [];
    focus = sketch = null;
    made = {};
  }
  function begin() { // the first piece on this board. What was drawn by hand so far becomes a piece as well
    if (root) return;
    const drawn = [...paper.children];
    root = add(paper, "g", { class: "stage" });
    under = add(root, "g", {});
    header = add(root, "text", { x: SIZE / 2, y: 18, "font-size": 21 });
    if (drawn.length) {
      const p = create({ kind: "sketch", name: "sketch" }, true);
      const inner = add(p.art, "g", { transform: `translate(${-SIZE / 2} ${-SIZE / 2})` });
      inner.append(...drawn);
      p.inner = inner;
      live.push(p);
      measure(p);
      Object.assign(p.at, { x: p.mid[0], y: p.mid[1], s: 1 });
    }
  }
  function measure(p) { // a sketch is as big as what is on it
    const r = p.inner.getBBox();
    p.w = max(60, r.width + 6);
    p.h = max(40, r.height + 6);
    p.mid = [r.x + r.width / 2, r.y + r.height / 2];
    p.inner.setAttribute("transform", `translate(${-p.mid[0]} ${-p.mid[1]})`);
  }

  return {
    get active() { return Boolean(root); },
    // How long to wait before the next mark, so that two big moves don't run into each other
    act([kind, ...rest]) {
      begin();
      if (!Object.hasOwn(acts, kind)) return 0;
      if (["show", "zoom", "sketch"].includes(kind)) sweep();
      acts[kind](...rest);
      wake();
      render();
      return reduced.matches ? 0 : { zoom: 900, morph: 600 }[kind] ?? 0;
    },
    // Where marks drawn by hand go once there are pieces
    sketch(draw) {
      sweep();
      if (!sketch) acts.sketch({ name: "sketch", label: "" });
      const p = sketch, first = !p.inner;
      p.inner ??= add(p.art, "g", {});
      draw(p.inner);
      measure(p);
      if (first) { p.fresh = true; live.push(p); }
      arrange(400);
      wake();
      render();
    },
    pause() { timer.pause(); for (const a of running) a.pause(); },
    reset() {
      timer.pause();
      for (const a of running) a.cancel();
      running = new Set();
      live = []; past = []; links = []; leaving = [];
      root?.remove();
      root = focus = sketch = null;
      title = ""; made = {}; stale = false;
    },
  };
}
