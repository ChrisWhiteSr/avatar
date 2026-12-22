// Ready-made pieces for the whiteboard. Each is drawn around 0,0, about 100 units across, from fixed elements only.
// build(d) draws and may return a function that is called with the time in seconds for every frame.
const NS = "http://www.w3.org/2000/svg", TAU = 2 * Math.PI, { sin, cos, round, max, min, abs } = Math;
// light, middle and dark of every color name
export const TONES = { ink: ["#7d919d", "#33454f", "#14222a"], gray: ["#f0f3f5", "#aeb8be", "#66737c"], blue: ["#d3ebff", "#3f94dc", "#144f86"],
  teal: ["#cdf5ef", "#26a69a", "#0a5c5c"], green: ["#dcf5cf", "#56b04c", "#22622a"], yellow: ["#fff8cf", "#ffc933", "#c07f00"], orange: ["#ffe6c7", "#f98e2f", "#a8480a"],
  red: ["#ffd2ca", "#e2453a", "#8f1b17"], purple: ["#eadfff", "#8c66d9", "#4b2f8d"], pink: ["#ffe1ee", "#ea6fa7", "#a02a66"], brown: ["#ecd3b6", "#a4713f", "#5b3a1e"], white: ["#ffffff", "#f1f4f5", "#c3cdd2"] };
const CYCLE = ["teal", "purple", "orange", "red", "blue", "green", "pink"];
export const cycle = (i) => CYCLE[i % CYCLE.length];

export function add(parent, name, attrs = {}) {
  const node = document.createElementNS(NS, name);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  parent.append(node);
  return node;
}

// Shading, shared by all pieces: a ball lit from the upper left, a surface lit from above, and a glow
const host = document.createElementNS(NS, "svg");
host.setAttribute("class", "tones");
host.setAttribute("aria-hidden", "true");
document.body.append(host);
const defs = add(host, "defs"), clips = add(host, "defs");
function gradient(name, id, attrs, stops) {
  const g = add(defs, name, { id, ...attrs });
  for (const [offset, color, opacity = 1] of stops) add(g, "stop", { offset, "stop-color": color, "stop-opacity": opacity });
}
for (const [c, [light, mid, dark]] of Object.entries(TONES)) {
  gradient("radialGradient", `ball-${c}`, { cx: 0.5, cy: 0.5, r: 0.56, fx: 0.32, fy: 0.27 }, [[0, light], [0.45, mid], [1, dark]]);
  gradient("linearGradient", `flat-${c}`, { x1: 0.2, y1: 0, x2: 0.5, y2: 1 }, [[0, light], [0.4, mid], [1, dark]]);
  gradient("radialGradient", `glow-${c}`, {}, [[0, mid, 0.55], [0.55, mid, 0.2], [1, mid, 0]]);
  gradient("radialGradient", `veil-${c}`, { fx: 0.35, fy: 0.3 }, [[0, light, 0.35], [0.75, mid, 0.3], [1, dark, 0.6]]);
}
gradient("radialGradient", "shadow", {}, [[0, "#14222a", 0.3], [1, "#14222a", 0]]);
gradient("linearGradient", "side", { x1: 0, y1: 0, x2: 0, y2: 1 }, [[0, "#14222a", 0.25], [0.3, "#ffffff", 0.35], [0.6, "#14222a", 0.05], [1, "#14222a", 0.45]]);
let clipped = 0;

const r1 = (v) => round(v * 10) / 10;
const at = (node, x, y, more = "") => node.setAttribute("transform", `translate(${r1(x)} ${r1(y)})${more}`);
const path = (points) => "M" + points.map(([x, y]) => `${r1(x)} ${r1(y)}`).join("L");
const span = (n, f) => Array.from({ length: n + 1 }, (_, i) => f(i / n));

// What a piece draws with. `spec` is the checked data from the server, `values` the numbers in it, which may change smoothly.
export class Drawing {
  constructor(art, spec, values, index) {
    Object.assign(this, { art, spec, values, index, texts: [], shake: 0, spin: 0, scale: 1, phase: 0, last: 0 });
  }
  // How far a motion has got, for one whose speed may change on the way
  run(t, speed) { this.phase += (t - this.last) * speed; this.last = t; return this.phase; }
  color(usual) { return this.spec.color ?? usual; }
  n(usual, least = 1, most = 8) { return min(most, max(least, this.values.n0 ?? usual)); }
  group(attrs, parent = this.art) { return add(parent, "g", attrs); }
  fill(d, paint, attrs, parent = this.art) { return add(parent, "path", { d, fill: `url(#${paint})`, ...attrs }); }
  plain(d, color, attrs, parent = this.art) { return add(parent, "path", { d, fill: color, ...attrs }); }
  // A line that is traced when the piece appears
  ink(d, color, width = 2, attrs, parent = this.art) { return add(parent, "path", { d, class: "ink", pathLength: 1, stroke: color, "stroke-width": width, ...attrs }); }
  ball(x, y, r, color, parent = this.art) { return add(parent, "circle", { cx: x, cy: y, r, fill: `url(#ball-${color})` }); }
  glow(x, y, r, color, parent = this.art) { return add(parent, "circle", { cx: x, cy: y, r, fill: `url(#glow-${color})` }); }
  shadow(y, r) { return add(this.art, "ellipse", { cx: 0, cy: y, rx: r, ry: r * 0.14, fill: "url(#shadow)" }); }
  oval(rx, ry, color, width = 1, attrs, parent = this.art) { return this.ink(`M${-rx},0A${rx},${ry} 0 1 1 ${rx},0A${rx},${ry} 0 1 1 ${-rx},0Z`, color, width, attrs, parent); }
  // Words inside a piece keep a readable size however small the piece is
  text(x, y, words, size, width, attrs) {
    const node = add(this.art, "text", { x, y, ...attrs });
    node.textContent = words;
    this.texts.push({ node, size, width });
    this.fit();
    return node;
  }
  fit(scale = this.scale) {
    this.scale = scale;
    for (const { node, size, width } of this.texts) {
      node.style.fontSize = `${max(size, 14 / scale)}px`;
      node.removeAttribute("textLength");
      if (node.getComputedTextLength() > width) { node.setAttribute("textLength", width); node.setAttribute("lengthAdjust", "spacingAndGlyphs"); }
    }
  }
  clip(d) {
    const id = `clip-${clipped++}`;
    if (clips.childElementCount > 40) clips.firstChild.remove();
    add(add(clips, "clipPath", { id }), "path", { d });
    return `url(#${id})`;
  }
}

const disc = (r) => `M${-r},0A${r},${r} 0 1 1 ${r},0A${r},${r} 0 1 1 ${-r},0Z`;
const CLUSTER = [[-8, -5], [7, -8], [-3, 8], [9, 5], [-1, -12], [-12, 4], [2, -1]];
function cluster(d, k, parent) {
  const balls = CLUSTER.map(([x, y], i) => d.ball(0, 0, 7.5 * k, i % 2 ? "blue" : "red", parent));
  return (t) => balls.forEach((b, i) => at(b, k * (CLUSTER[i][0] + 0.7 * sin(5 * t + i * 2)), k * (CLUSTER[i][1] + 0.7 * cos(4 * t + i * 3))));
}

// A string glows: a wide faint line, the line itself and a thin highlight, all with one shape
function strand(d, color) {
  const [light, mid] = TONES[color];
  const lines = [[9, mid, 0.18], [4.4, mid, 1], [1, light, 0.6]].map(([w, c, o]) => d.ink("M0 0", c, w, { "stroke-opacity": o }));
  return (shape) => { for (const line of lines) line.setAttribute("d", shape); };
}

function spokes(d, count, near, far, color, width) {
  return d.ink(span(count - 1, (k) => { const a = k * (count - 1) / count * TAU; return `M${r1(near * cos(a))} ${r1(near * sin(a))}L${r1(far * cos(a))} ${r1(far * sin(a))}`; }).join(""), color, width);
}

function person(d, x, y, k, color) {
  const g = d.group({ transform: `translate(${x} ${y}) scale(${k})` });
  d.fill("M-26 46C-28 12 -20 -2 0 -2C20 -2 28 12 26 46C12 50 -12 50 -26 46Z", `flat-${color}`, {}, g);
  d.plain("M-6 -8H6V2C4 7 -4 7 -6 2Z", "#d9a47c", {}, g);
  add(g, "circle", { cx: 0, cy: -24, r: 17, fill: "#f2c49f" });
  d.plain("M-18 -23C-20 -44 -8 -47 2 -45C15 -45 20 -36 18 -22C15 -30 8 -33 0 -33C-8 -33 -15 -31 -18 -23Z", "#4a3122", {}, g);
  for (const s of [-1, 1]) add(g, "circle", { cx: 6 * s, cy: -23, r: 1.8, fill: "#2b2320" });
  d.ink("M-5 -15C-2 -12 2 -12 5 -15", "#8a4b3a", 1.6, {}, g);
}

// The words of a chart: "Title: one, two, three", or just the names when there is one for each number
export function chartWords(label = "", count = 0) {
  const [head, tail] = label.includes(":") ? label.split(/:(.*)/s) : ["", label];
  const names = tail.split(",").map((s) => s.trim());
  return count > 0 && names.length === count ? { title: head.trim(), names } : { title: label, names: [] };
}
const numbers = (d, usual) => {
  const keys = Object.keys(d.values);
  if (!keys.length) usual.forEach((v, i) => { d.values[`n${i}`] = v; });
  return () => Object.values(d.values);
};

const APPLE = "M0 -26C-14 -40 -48 -38 -48 -2C-48 28 -24 49 -9 46C-3 44.5 3 44.5 9 46C24 49 48 28 48 -2C48 -38 14 -40 0 -26Z";
const HEART = "M0 44C-20 26 -50 8 -48 -18C-46 -42 -14 -46 0 -22C14 -46 46 -42 48 -18C50 8 20 26 0 44Z";

// w, h: size. core: where zooming finds the next thing. most: the largest it is drawn. body: points for turning into something else
export const PIECES = {
  apple: { w: 104, h: 116, core: [0, 8], tone: "red", build(d) {
    d.shadow(50, 44);
    d.fill(APPLE, `ball-${d.color("red")}`, { transform: "translate(0 4)" });
    d.plain("M-34 -14C-32 -26 -22 -30 -15 -28C-24 -22 -28 -12 -28 0C-32 -2 -35 -8 -34 -14Z", "#fff", { "fill-opacity": 0.5 });
    d.ink("M0 -20C-1 -34 3 -44 9 -52", "#6b4423", 4.5);
    d.fill("M4 -36C12 -56 32 -56 42 -48C34 -34 18 -30 4 -36Z", "flat-green");
    d.ink("M6 -37C18 -40 28 -44 38 -47", "#22622a", 1.2);
  } },
  atom: { w: 112, h: 112, tone: "blue", build(d) {
    const color = d.color("blue"), rings = [0, 60, 120];
    d.glow(0, 0, 54, color);
    for (const a of rings) d.oval(54, 18, TONES[color][1], 1.4, { transform: `rotate(${a})` });
    const core = cluster(d, 0.85, d.group());
    const electrons = Array.from({ length: round(d.n(3)) }, () => d.group());
    for (const e of electrons) { d.glow(0, 0, 9, color, e); d.ball(0, 0, 4.2, color, e); }
    return (t) => {
      core(t);
      electrons.forEach((e, i) => {
        const tilt = (rings[i % 3] * TAU) / 360, q = 2.2 * t + i * 2.1 + (i > 2 ? 3.1 : 0), x = 54 * cos(q), y = 18 * sin(q);
        at(e, x * cos(tilt) - y * sin(tilt), x * sin(tilt) + y * cos(tilt));
      });
    };
  } },
  nucleus: { w: 100, h: 100, core: [-10, -10], tone: "red", build(d) { d.glow(0, 0, 54, "orange"); return cluster(d, 2.3, d.group()); } },
  proton: { w: 100, h: 100, core: [0, -20], tone: "gray", build(d) {
    const color = d.color("gray");
    d.fill(disc(48), `veil-${color}`);
    d.oval(48, 48, TONES[color][2], 1.4);
    const quarks = ["red", "green", "blue"], springs = quarks.map(() => d.ink("M0 0", "#a07a28", 1.8)), balls = quarks.map((c) => d.ball(0, 0, 12, c));
    return (t) => {
      const p = quarks.map((_, i) => { const a = (i / 3) * TAU - TAU / 4; return [22 * cos(a) + 2.4 * sin(3 * t + i * 2), 22 * sin(a) + 2.4 * cos(2.6 * t + i)]; });
      balls.forEach((b, i) => at(b, ...p[i]));
      springs.forEach((s, i) => {
        const [a, b] = [p[i], p[(i + 1) % 3]], dx = b[0] - a[0], dy = b[1] - a[1], l = Math.hypot(dx, dy) || 1;
        s.setAttribute("d", path(span(24, (u) => { const w = 3 * sin(u * 5 * TAU + 5 * t) * sin(u * TAU / 2); return [a[0] + dx * u - (dy / l) * w, a[1] + dy * u + (dx / l) * w]; })));
      });
    };
  } },
  quark: { w: 84, h: 84, tone: "purple", build(d) {
    const color = d.color(d.index ? cycle(d.index) : "purple"), glow = d.glow(0, 0, 42, color);
    d.ball(0, 0, 25, color);
    return (t) => glow.setAttribute("r", r1(39 + 3 * sin(3 * t)));
  } },
  electron: { w: 76, h: 76, tone: "blue", build(d) {
    const glow = d.glow(0, 0, 38, d.color("blue"));
    d.ball(0, 0, 22, d.color("blue"));
    d.ink("M-9 0H9", "#fff", 4);
    return (t) => glow.setAttribute("r", r1(35 + 3 * sin(4 * t)));
  } },
  string: { w: 132, h: 50, tone: "teal", most: 2.9, build(d) {
    const line = strand(d, d.color(cycle(d.index))), usual = 1 + (d.index % 5);
    for (const x of [-62, 62]) add(d.art, "circle", { cx: x, cy: 0, r: 2.6, fill: "#33454f" });
    return (t) => {
      const n = d.n(usual), swing = (15 + 5 * d.shake) * cos(d.run(t, (3.2 + 0.9 * n) * (1 + d.shake))) + 1.5 * sin(9 * t);
      line(path(span(56, (u) => [-62 + 124 * u, swing * sin(n * u * TAU / 2)])));
    };
  } },
  loop: { w: 88, h: 88, tone: "purple", build(d) {
    const line = strand(d, d.color(cycle(d.index))), usual = 3 + (d.index % 4);
    return (t) => {
      const n = round(d.n(usual)), swing = (7 + 2 * d.shake) * cos(d.run(t, (2.6 + 0.6 * n) * (1 + d.shake)));
      line(path(span(72, (u) => { const a = u * TAU, r = 32 + swing * sin(n * a + 0.5 * t); return [r * cos(a), r * sin(a)]; })) + "Z");
    };
  } },
  dimension: { w: 156, h: 104, core: [0, 0], tone: "purple", most: 2.8, build(d) {
    const color = d.color("purple"), spot = (i, j) => { const k = 0.6 + 0.2 * j; return [i * 26 * k, -62 + 78 * k]; }; // a floor seen from above, j rows deep
    const [, near] = spot(0, 2.3), far = spot(0, -0.5)[1];
    for (const j of [-0.5, 0, 0.5, 1, 1.5, 2, 2.3]) d.ink(path([spot(-2.8, j), spot(2.8, j)]), "#7fa6bd", 1);
    for (const i of [-2.8, -2, -1, 0, 1, 2, 2.8]) d.ink(path([[spot(i, -0.5)[0], far], [spot(i, 2.3)[0], near]]), "#7fa6bd", 1);
    // At every crossing a small direction that closes on itself, with something going around it
    const riders = [];
    for (let j = 0; j < 3; j++) for (let i = -2; i <= 2; i++) {
      const [x, y] = spot(i, j), k = 0.6 + 0.2 * j, g = d.group({ transform: `translate(${r1(x)} ${r1(y - 11 * k)}) scale(${r1(k * 100) / 100})` });
      d.oval(7, 11, TONES[color][1], 3, {}, g);
      d.oval(7, 11, TONES[color][0], 1, {}, g);
      riders.push([d.ball(0, 0, 2.8, "orange", g), i + 2 * j]);
    }
    return (t) => { for (const [b, k] of riders) at(b, 7 * cos(2.4 * t + k), 11 * sin(2.4 * t + k)); };
  } },
  tube: { w: 150, h: 62, tone: "teal", core: [0, 0], most: 2.8, build(d) {
    const color = d.color("teal"), [, mid, dark] = TONES[color];
    d.shadow(30, 70);
    const back = d.group();
    d.plain("M-62 -24H62A9 24 0 0 1 62 24H-62A9 24 0 0 1 -62 -24Z", mid, { "fill-opacity": 0.45 });
    d.plain("M-62 -24H62A9 24 0 0 1 62 24H-62A9 24 0 0 1 -62 -24Z", "url(#side)");
    add(d.art, "ellipse", { cx: 62, cy: 0, rx: 9, ry: 24, fill: dark, "fill-opacity": 0.45 });
    d.ink("M-62 -24H62M-62 24H62", dark, 1.4);
    d.oval(9, 24, dark, 1.4, { transform: "translate(62 0)" });
    for (const x of [-40, -18, 4, 26]) d.ink(`M${x} -24A9 24 0 0 0 ${x} 24`, dark, 0.9, { "stroke-opacity": 0.5 });
    const front = d.group(), ball = d.group();
    d.glow(0, 0, 9, "orange", ball);
    d.ball(0, 0, 4.6, "orange", ball);
    let behind;
    return (t) => { // around, while drifting along
      const a = 2.2 * t, hidden = cos(a) > 0;
      if (hidden !== behind) { behind = hidden; (hidden ? back : front).append(ball); }
      at(ball, 40 * sin(0.45 * t) + (hidden ? 8 : -8) * abs(cos(a)), 23 * sin(a));
    };
  } },
  wave: { w: 140, h: 56, tone: "blue", most: 2.8, build(d) {
    const line = strand(d, d.color("blue"));
    d.ink("M-66 0H66", "#aeb8be", 1);
    return (t) => { const n = d.n(3); line(path(span(70, (u) => [-64 + 128 * u, 17 * sin(n * u * TAU - 3 * t)]))); };
  } },
  molecule: { w: 112, h: 84, tone: "red", build(d) {
    const g = d.group();
    for (const s of [-1, 1]) { d.ink(`M0 -8L${36 * s} 20`, "#66737c", 7, {}, g); d.ink(`M0 -8L${36 * s} 20`, "#dfe5e8", 3, {}, g); }
    for (const s of [-1, 1]) d.ball(36 * s, 20, 15, "gray", g);
    d.ball(0, -10, 25, d.color("red"), g);
    return (t) => at(g, 0, 1.5 * sin(2 * t), ` rotate(${r1(7 * sin(1.1 * t))})`);
  } },
  dna: { w: 150, h: 52, tone: "blue", most: 2.8, build(d) {
    const rungs = span(17, (u) => [u, ...["red", "yellow", "green", "blue"].slice((round(u * 17) % 2) * 2).map((c) => d.ink("M0 0", TONES[c][1], 2.6))]);
    const back = d.ink("M0 0", TONES.ink[1], 4), front = d.ink("M0 0", TONES[d.color("blue")][1], 4);
    const y = (u, t) => 21 * sin(u * 2.2 * TAU + 1.3 * t);
    return (t) => {
      back.setAttribute("d", path(span(60, (u) => [-70 + 140 * u, -y(u, t)])));
      front.setAttribute("d", path(span(60, (u) => [-70 + 140 * u, y(u, t)])));
      for (const [u, a, b] of rungs) { const x = -68 + 136 * u, v = y(u, t); a.setAttribute("d", path([[x, v], [x, 0]])); b.setAttribute("d", path([[x, 0], [x, -v]])); }
    };
  } },
  cell: { w: 112, h: 100, core: [-6, 0], tone: "green", build(d) {
    const color = d.color("green"), skin = d.fill("", `veil-${color}`), edge = d.ink("M0 0", TONES[color][1], 3.4);
    for (const [x, y, a] of [[30, -20, 30], [28, 22, -35], [-32, 26, 15]]) {
      const g = d.group({ transform: `translate(${x} ${y}) rotate(${a})` });
      add(g, "ellipse", { rx: 11, ry: 6, fill: "url(#flat-orange)" });
      d.ink("M-7 0L-4 -3L-1 3L2 -3L5 3L7 0", TONES.orange[2], 1, {}, g);
    }
    for (const [x, y] of [[-36, -12], [10, -34], [2, 36], [42, 2], [-14, -36]]) d.ball(x, y, 2.8, "teal");
    d.ball(-6, 0, 19, "purple");
    d.ball(-2, 3, 6.5, "pink");
    return (t) => {
      const shape = path(span(48, (u) => { const a = u * TAU, k = 1 + 0.03 * sin(3 * a + 1.4 * t) + 0.02 * sin(5 * a - t); return [54 * k * cos(a), 47 * k * sin(a)]; })) + "Z";
      skin.setAttribute("d", shape);
      edge.setAttribute("d", shape);
    };
  } },
  sun: { w: 116, h: 116, tone: "yellow", build(d) {
    const color = d.color("yellow"), glow = d.glow(0, 0, 58, "orange"), rays = spokes(d, 12, 40, 52, TONES[color][1], 4);
    d.ball(0, 0, 33, color);
    return (t) => { rays.setAttribute("transform", `rotate(${r1(9 * t)})`); glow.setAttribute("r", r1(56 + 2 * sin(2 * t))); };
  } },
  earth: { w: 100, h: 100, tone: "blue", build(d) {
    d.glow(0, 0, 50, "blue");
    d.ball(0, 0, 43, d.color("blue"));
    const map = d.group({}, d.group({ "clip-path": d.clip(disc(43)) }));
    for (const x of [0, 150]) {
      const land = d.group({ transform: `translate(${x} 0)`, fill: "#5fb158" }, map);
      for (const p of ["M-34 -30C-20 -40 -2 -34 0 -24C-6 -20 -10 -10 -18 -8C-22 -2 -30 -10 -34 -18Z", "M-16 0C-4 -2 6 8 2 16C-2 26 -8 38 -13 36C-18 26 -24 8 -16 0Z",
        "M30 -34C44 -42 74 -40 86 -28C90 -18 76 -12 70 -4C62 2 54 -8 46 -12C36 -14 26 -22 30 -34Z", "M34 -8C46 -14 58 -4 56 6C52 18 48 30 42 28C38 16 28 6 34 -8Z", "M76 14C84 8 98 14 96 22C90 30 78 28 76 14Z"]) add(land, "path", { d: p });
    }
    d.fill(disc(43), "veil-ink", { opacity: 0.55 });
    return (t) => at(map, -(d.run(t, 7 + 25 * d.spin) % 150) + 20, 0);
  } },
  moon: { w: 84, h: 84, tone: "gray", build(d) {
    d.ball(0, 0, 38, d.color("gray"));
    for (const [x, y, r] of [[-12, -12, 8], [12, 4, 10], [-14, 16, 6], [10, -20, 4.5], [2, 24, 4], [24, -8, 3.5]]) {
      add(d.art, "circle", { cx: x, cy: y, r, fill: "#66737c", "fill-opacity": 0.35 });
      add(d.art, "circle", { cx: x + 0.8, cy: y + 1, r: r * 0.86, fill: "#dfe5e8", "fill-opacity": 0.35 });
    }
  } },
  planet: { w: 136, h: 92, tone: "orange", build(d) {
    const color = d.color("orange"), [light, , dark] = TONES[color], tilt = { transform: "rotate(-14)" };
    d.ink("M-64 0A64 17 0 0 1 64 0", dark, 7, { "stroke-opacity": 0.45, ...tilt });
    d.ball(0, 0, 38, color);
    const bands = d.group({ "clip-path": d.clip(disc(38)) });
    for (const [y, w] of [[-20, 5], [-6, 8], [10, 5], [22, 7]]) d.ink(`M-42 ${y}C-20 ${y + 7} 20 ${y + 7} 42 ${y}`, light, w, { "stroke-opacity": 0.35, ...tilt }, bands);
    d.ink("M-64 0A64 17 0 0 0 64 0", light, 7, tilt);
    d.ink("M-64 0A64 17 0 0 0 64 0", dark, 1.2, { "stroke-opacity": 0.6, ...tilt });
  } },
  star: { w: 104, h: 100, tone: "yellow", build(d) {
    const color = d.color("yellow"), glow = d.glow(0, 0, 52, color);
    d.fill(path(span(9, (u) => { const i = round(u * 9), a = (i / 10) * TAU - TAU / 4, r = i % 2 ? 19 : 42; return [r * cos(a), r * sin(a)]; })) + "Z", `ball-${color}`, { stroke: TONES[color][2], "stroke-width": 1.5 });
    return (t) => glow.setAttribute("r", r1(48 + 4 * sin(2.4 * t)));
  } },
  galaxy: { w: 150, h: 84, tone: "purple", most: 2.8, build(d) {
    const color = d.color("purple"), flat = d.group({ transform: "rotate(-12) scale(1 .5)" });
    add(flat, "circle", { r: 74, fill: `url(#glow-${color})` });
    const disk = d.group({}, flat), arm = (k, a) => { const r = 8 + 60 * k, q = a + 4.6 * k; return [r * cos(q), r * sin(q)]; };
    for (const a of [0, TAU / 2]) for (const [w, c, o] of [[17, color, 0.22], [7, color, 0.45], [2, "white", 0.8]]) d.ink(path(span(26, (u) => arm(u, a))), TONES[c][1], w, { "stroke-opacity": o }, disk);
    for (let i = 0; i < 46; i++) { const k = ((i * 37) % 46) / 46, [x, y] = arm(k, i % 2 ? 0.35 : TAU / 2 - 0.3); add(disk, "circle", { cx: r1(x + 9 * sin(i * 7)), cy: r1(y + 9 * cos(i * 5)), r: 0.9 + (i % 3) * 0.5, fill: i % 4 ? "#fff" : "#ffc933", stroke: TONES[color][1], "stroke-width": 0.3 }); }
    d.glow(0, 0, 22, "yellow");
    add(d.art, "ellipse", { rx: 9, ry: 7, fill: "url(#ball-yellow)" });
    return (t) => disk.setAttribute("transform", `rotate(${r1(-d.run(t, 9 + 40 * d.spin) % 360)})`);
  } },
  blackhole: { w: 150, h: 84, tone: "ink", most: 2.8, build(d) {
    const color = d.color("orange"), [light, mid] = TONES[color], half = (up) => `M-66 0A66 17 0 0 ${up} 66 0`;
    add(d.art, "ellipse", { rx: 74, ry: 40, fill: `url(#glow-${color})` });
    const lines = [[0, 1], [1, 0]].map(([front, up]) => {
      const g = d.group();
      d.ink(half(up), mid, 11, { "stroke-opacity": 0.8 }, g);
      const fast = add(g, "path", { d: half(up), stroke: light, "stroke-width": 4, "stroke-dasharray": "14 9 5 12" });
      if (!front) { add(d.art, "circle", { r: 27, fill: "#0c1216", stroke: light, "stroke-width": 2.5 }); }
      return [fast, front ? 1 : -1];
    });
    return (t) => { for (const [line, s] of lines) line.setAttribute("stroke-dashoffset", r1(s * 34 * t)); };
  } },
  rocket: { w: 72, h: 128, tone: "red", build(d) {
    const color = d.color("red"), flame = d.fill("M-9 34C-12 48 -4 54 0 64C4 54 12 48 9 34Z", "flat-orange");
    for (const s of [-1, 1]) d.fill(`M${14 * s} 8C${30 * s} 16 ${32 * s} 30 ${30 * s} 42C${24 * s} 36 ${18 * s} 34 ${12 * s} 34Z`, `flat-${color}`);
    d.fill("M0 -60C18 -44 20 -12 15 34H-15C-20 -12 -18 -44 0 -60Z", "flat-white", { stroke: "#66737c", "stroke-width": 1.4 });
    d.fill("M0 -60C8 -53 13 -44 15.5 -33H-15.5C-13 -44 -8 -53 0 -60Z", `flat-${color}`);
    add(d.art, "circle", { cy: -13, r: 8.5, fill: "url(#ball-blue)", stroke: "#66737c", "stroke-width": 2.4 });
    return (t) => flame.setAttribute("transform", `translate(0 34) scale(${r1(10 + sin(23 * t)) / 10} ${r1(10 + 2.5 * sin(17 * t)) / 10}) translate(0 -34)`);
  } },
  person: { w: 72, h: 104, tone: "blue", core: [0, -24], build(d) { d.shadow(48, 32); person(d, 0, 0, 1, d.color("blue")); } },
  people: { w: 128, h: 104, tone: "blue", build(d) { d.shadow(48, 60); person(d, -36, 6, 0.84, "teal"); person(d, 36, 6, 0.84, "orange"); person(d, 0, 0, 1, d.color("blue")); } },
  heart: { w: 104, h: 96, tone: "red", build(d) {
    const g = d.group();
    d.fill(HEART, `ball-${d.color("red")}`, {}, g);
    d.plain("M-36 -20C-34 -32 -24 -36 -17 -33C-26 -28 -29 -20 -28 -10C-33 -11 -37 -15 -36 -20Z", "#fff", { "fill-opacity": 0.5 }, g);
    return (t) => { const b = (t * 1.1) % 1, k = 1 + 0.07 * (Math.exp(-(((b - 0.1) / 0.06) ** 2)) + 0.6 * Math.exp(-(((b - 0.32) / 0.07) ** 2))); g.setAttribute("transform", `scale(${round(k * 1000) / 1000})`); };
  } },
  brain: { w: 112, h: 92, tone: "pink", build(d) {
    const color = d.color("pink"), dark = TONES[color][2];
    d.fill("M8 26C14 34 14 42 22 44C28 44 26 32 24 24Z", `flat-${color}`);
    d.fill("M-46 14C-58 2 -52 -16 -40 -20C-38 -36 -18 -44 -6 -36C6 -46 26 -42 32 -30C48 -30 58 -12 50 2C56 16 42 30 28 26C16 34 0 32 -6 26C-20 34 -42 30 -46 14Z", `ball-${color}`, { stroke: dark, "stroke-width": 1.5 });
    for (const p of ["M-40 -20C-32 -20 -26 -14 -28 -6", "M-6 -36C-10 -26 -4 -20 4 -20C12 -20 14 -12 10 -6", "M32 -30C26 -26 24 -20 28 -14", "M50 2C42 0 34 2 30 10", "M-46 14C-36 14 -30 8 -20 10C-12 12 -10 4 -14 -4", "M-6 26C-6 18 2 14 10 16"]) d.ink(p, dark, 1.8);
    const sparks = [[-26, 2], [-8, -26], [20, -26], [36, -8], [2, 4], [22, 14]].map(([x, y]) => d.glow(x, y, 9, "yellow"));
    return (t) => sparks.forEach((s, i) => s.setAttribute("opacity", r1(max(0, sin(2.6 * t + i * 2.3)))));
  } },
  house: { w: 112, h: 100, tone: "orange", build(d) {
    const color = d.color("orange");
    d.shadow(46, 54);
    d.fill("M-38 -6H38V46H-38Z", "flat-white", { stroke: "#66737c", "stroke-width": 1.4 });
    d.plain("M20 -42H31V-14H20Z", "#8a5a44");
    d.fill("M-52 -2L0 -48L52 -2C50 3 44 4 41 1L0 -34L-41 1C-44 4 -50 3 -52 -2Z", `flat-${color}`);
    d.fill("M-9 14H9V46H-9Z", "flat-brown");
    add(d.art, "circle", { cx: 5, cy: 31, r: 1.5, fill: "#ffc933" });
    for (const x of [-30, 16]) { d.fill(`M${x} 8H${x + 14}V22H${x}Z`, "flat-blue", { stroke: "#66737c", "stroke-width": 1.4 }); d.ink(`M${x + 7} 8V22M${x} 15H${x + 14}`, "#66737c", 1); }
  } },
  tree: { w: 100, h: 116, tone: "green", build(d) {
    const color = d.color("green");
    d.shadow(55, 34);
    d.fill("M-7 54C-4 36 -5 20 -8 6H8C5 20 4 36 8 54Z", "flat-brown");
    const top = d.group();
    for (const [x, y, r] of [[-24, -4, 21], [24, -4, 21], [-14, -26, 22], [15, -26, 22], [0, -8, 25], [0, -38, 17]]) d.ball(x, y, r, color, top);
    return (t) => top.setAttribute("transform", `rotate(${r1(1.6 * sin(1.3 * t) * 10) / 10} 0 20)`);
  } },
  computer: { w: 120, h: 100, tone: "ink", build(d) {
    d.fill("M-12 24H12L16 42H-16Z", "flat-gray");
    d.fill("M-26 40H26V46H-26Z", "flat-gray");
    d.fill("M-54 -46H54A4 4 0 0 1 58 -42V22A4 4 0 0 1 54 26H-54A4 4 0 0 1 -58 22V-42A4 4 0 0 1 -54 -46Z", "flat-ink");
    d.plain("M-52 -40H52V20H-52Z", "#12303f");
    const c = TONES[d.color("teal")][1];
    [[-44, 40, c], [-44, 62, "#d3ebff"], [-34, 34, "#ffc933"], [-34, 56, "#d3ebff"], [-44, 26, c]].forEach(([x, w, color], i) => d.ink(`M${x} ${-30 + i * 10}h${w}`, color, 3.2));
    const caret = d.plain("M-14 6h6v8h-6z", "#ffffff");
    return (t) => caret.setAttribute("opacity", t % 1 < 0.55 ? 1 : 0);
  } },
  phone: { w: 62, h: 112, tone: "ink", build(d) {
    d.fill("M-20 -54H20A8 8 0 0 1 28 -46V46A8 8 0 0 1 20 54H-20A8 8 0 0 1 -28 46V-46A8 8 0 0 1 -20 -54Z", "flat-ink");
    d.fill("M-23 -44H23V44H-23Z", `flat-${d.color("blue")}`);
    for (let i = 0; i < 9; i++) d.plain(`M${-17 + (i % 3) * 13} ${-34 + Math.floor(i / 3) * 14}h8v8h-8z`, "#fff", { "fill-opacity": 0.75 });
    d.ink("M-8 49H8", "#aeb8be", 2);
  } },
  database: { w: 88, h: 112, tone: "blue", build(d) {
    const color = d.color("blue"), dark = TONES[color][2];
    d.shadow(50, 40);
    for (const y of [26, -4, -34]) {
      d.plain(`M-38 ${y}V${y + 20}A38 11 0 0 0 38 ${y + 20}V${y}Z`, TONES[color][1]);
      d.plain(`M-38 ${y}V${y + 20}A38 11 0 0 0 38 ${y + 20}V${y}Z`, "url(#side)", { "fill-opacity": 0.6 });
      add(d.art, "ellipse", { cy: y, rx: 38, ry: 11, fill: `url(#flat-${color})`, stroke: dark, "stroke-width": 1.2 });
      add(d.art, "circle", { cx: 26, cy: y + 18, r: 2.4, fill: "#ffc933" });
    }
  } },
  cloud: { w: 124, h: 84, tone: "white", build(d) {
    const g = d.group();
    d.fill("M-40 34C-60 34 -62 8 -42 4C-44 -20 -18 -32 -4 -18C6 -40 42 -32 38 -4C60 -4 62 34 40 34Z", `flat-${d.color("white")}`, { stroke: "#7fa6bd", "stroke-width": 2 }, g);
    d.ink("M-28 8C-28 0 -22 -6 -14 -6", "#7fa6bd", 1.6, {}, g);
    return (t) => at(g, 3 * sin(0.8 * t), 0);
  } },
  gear: { w: 104, h: 104, tone: "gray", build(d) {
    const color = d.color("gray"), g = d.group(), teeth = 10;
    d.fill(path(span(teeth * 4 - 1, (u) => { const i = round(u * (teeth * 4 - 1)), a = ((i + (i % 4 < 2 ? 0.18 : -0.18) * (i % 2 ? -1 : 1)) / (teeth * 4)) * TAU, r = i % 4 < 2 ? 48 : 37; return [r * cos(a), r * sin(a)]; })) + "Z", `ball-${color}`, { stroke: TONES[color][2], "stroke-width": 1.5 }, g);
    add(g, "circle", { r: 14, fill: "#fffdf5", stroke: TONES[color][2], "stroke-width": 2 });
    return (t) => g.setAttribute("transform", `rotate(${r1(d.run(t, 18 + 70 * d.spin) % 360)})`);
  } },
  bulb: { w: 92, h: 116, tone: "yellow", build(d) {
    const color = d.color("yellow"), glow = d.glow(0, -14, 46, color);
    d.fill("M-13 26C-13 12 -32 4 -32 -20A32 32 0 0 1 32 -20C32 4 13 12 13 26Z", `ball-${color}`, { stroke: TONES[color][2], "stroke-width": 1.4 });
    d.ink("M-7 24L-10 -8L-4 -2L0 -10L4 -2L10 -8L7 24", TONES[color][2], 1.6);
    d.fill("M-13 27H13V44C10 50 -10 50 -13 44Z", "flat-gray");
    d.ink("M-13 33H13M-13 39H13", "#66737c", 1.6);
    return (t) => glow.setAttribute("opacity", r1(0.8 + 0.2 * sin(3 * t)));
  } },
  book: { w: 124, h: 84, tone: "blue", build(d) {
    d.fill("M0 -30C-20 -42 -44 -40 -58 -34V36C-44 30 -20 28 0 40C20 28 44 30 58 36V-34C44 -40 20 -42 0 -30Z", `flat-${d.color("blue")}`);
    for (const s of [-1, 1]) {
      d.fill(`M0 -28C${18 * s} -39 ${40 * s} -37 ${53 * s} -32V30C${40 * s} 25 ${18 * s} 24 0 35Z`, "flat-white", { stroke: "#aeb8be" });
      for (let i = 0; i < 4; i++) d.ink(`M${8 * s} ${-18 + i * 11}C${20 * s} ${-25 + i * 11} ${34 * s} ${-25 + i * 11} ${45 * s} ${-21 + i * 11}`, "#aeb8be", 1.8);
    }
  } },
  coin: { w: 92, h: 92, tone: "yellow", build(d) {
    const color = d.color("yellow"), g = d.group();
    d.fill(disc(42), `ball-${color}`, { stroke: TONES[color][2], "stroke-width": 2.5 }, g);
    d.oval(33, 33, TONES[color][2], 1.4, {}, g);
    d.ink("M12 -13C6 -21 -13 -20 -12 -9C-11 2 13 -2 13 10C13 21 -8 21 -13 12M0 -26V26", TONES[color][2], 4.5, {}, g);
    return (t) => g.setAttribute("transform", `scale(${r1(100 * (0.72 + 0.28 * cos(d.run(t, 1.4 + 3 * d.spin)))) / 100} 1)`);
  } },
  lock: { w: 80, h: 104, tone: "yellow", build(d) {
    const color = d.color("yellow");
    d.ink("M-20 -4V-22C-20 -54 20 -54 20 -22V-4", "#66737c", 8);
    d.fill("M-30 -6H30A6 6 0 0 1 36 0V42A6 6 0 0 1 30 48H-30A6 6 0 0 1 -36 42V0A6 6 0 0 1 -30 -6Z", `flat-${color}`, { stroke: TONES[color][2], "stroke-width": 1.4 });
    d.plain("M0 10A7 7 0 0 1 4 23L6 34H-6L-4 23A7 7 0 0 1 0 10Z", TONES[color][2]);
  } },
  bars: { w: 150, h: 104, chart: true, tone: "blue", most: 2.7, build(d) {
    const read = numbers(d, [3, 5, 4, 7]), count = read().length, wide = 132 / count, { names } = chartWords(d.spec.label, count);
    const bars = read().map((_, i) => add(d.art, "path", { fill: `url(#flat-${d.spec.color ?? cycle(i + 4)})` }));
    d.ink("M-68 34H70", "#33454f", 1.8);
    const tops = bars.map((_, i) => d.text(-66 + wide * (i + 0.5), 0, "", 7.5, wide - 2, { class: "small" }));
    names.forEach((n, i) => d.text(-66 + wide * (i + 0.5), 43, n, 7.5, wide - 3));
    return (t, grow) => {
      const v = read(), top = max(...v.map(abs), 1e-9);
      v.forEach((x, i) => {
        const h = max(0.5, (abs(x) / top) * 68 * grow), x0 = r1(-66 + wide * i + wide * 0.14), x1 = r1(x0 + wide * 0.72);
        bars[i].setAttribute("d", `M${x0} 33V${r1(35 - h)}Q${x0} ${r1(33 - h)} ${x0 + 2} ${r1(33 - h)}H${x1 - 2}Q${x1} ${r1(33 - h)} ${x1} ${r1(35 - h)}V33Z`);
        tops[i].setAttribute("y", r1(33 - h - 7));
        const said = String(Number.isInteger(d.spec.numbers?.[i] ?? 0) ? round(x) : r1(x));
        if (tops[i].textContent !== said) tops[i].textContent = d.spec.numbers ? said : "";
      });
    };
  } },
  graph: { w: 150, h: 104, chart: true, tone: "teal", most: 2.7, build(d) {
    const read = numbers(d, [1, 3, 2, 5, 4, 8]), count = read().length, { names } = chartWords(d.spec.label, count), color = d.color("teal"), x = (i) => -60 + (i * 124) / max(1, count - 1);
    d.ink("M-68 -46V36H70", "#33454f", 1.8);
    const area = d.plain("", TONES[color][1], { "fill-opacity": 0.16 }), line = d.ink("M0 0", TONES[color][1], 3.4), dots = read().map(() => d.ball(0, 0, 3.6, color));
    names.forEach((n, i) => d.text(min(56, max(-54, x(i))), 45, n, 7.5, 124 / count));
    return () => {
      const v = read(), low = min(0, ...v), high = max(...v, low + 1e-9), p = v.map((n, i) => [x(i), 32 - (72 * (n - low)) / (high - low)]);
      const shape = path(p);
      line.setAttribute("d", shape);
      area.setAttribute("d", `${shape}L${r1(p.at(-1)[0])} 35L${r1(p[0][0])} 35Z`);
      dots.forEach((b, i) => at(b, ...p[i]));
    };
  } },
  pie: { w: 164, h: 104, chart: true, tone: "orange", most: 2.7, build(d) {
    const read = numbers(d, [3, 2, 1]), { names } = chartWords(d.spec.label, read().length);
    const slices = read().map((_, i) => add(d.art, "path", { fill: `url(#flat-${cycle(i + 4)})`, stroke: "#fffdf5", "stroke-width": 1.6 }));
    const words = names.map((n) => d.text(0, 0, n, 7.5, 34));
    return (t, grow) => {
      const v = read().map((n) => max(0, n)), all = v.reduce((a, b) => a + b, 0) || 1;
      let a = -TAU / 4;
      v.forEach((n, i) => {
        const b = a + min(0.9999, n / all) * TAU * grow, m = (a + b) / 2;
        slices[i].setAttribute("d", `M0 0L${r1(42 * cos(a))} ${r1(42 * sin(a))}A42 42 0 ${b - a > TAU / 2 ? 1 : 0} 1 ${r1(42 * cos(b))} ${r1(42 * sin(b))}Z`);
        if (words[i]) { const c = cos(m); words[i].setAttribute("x", r1(46 * c)); words[i].setAttribute("y", r1(47 * sin(m))); words[i].style.textAnchor = c > 0.3 ? "start" : c < -0.3 ? "end" : "middle"; }
        a = b;
      });
    };
  } },
  ball: { w: 80, h: 80, tone: "teal", build(d) { d.shadow(38, 30); d.ball(0, 0, 36, d.color(cycle(d.index))); } },
  card: { w: 150, h: 56, tone: "white", most: 1.7, card: true, build(d) {
    const color = d.color("yellow");
    d.shadow(29, 70);
    d.plain("M-66 -26H66A8 8 0 0 1 74 -18V18A8 8 0 0 1 66 26H-66A8 8 0 0 1 -74 18V-18A8 8 0 0 1 -66 -26Z", TONES[color][0], { stroke: TONES[color][1], "stroke-width": 2 });
    d.text(0, 0.5, d.spec.label ?? "", 15, 134);
  } },
};

// Outlines that turn into each other, all from the top and clockwise
const oval = ({ w, h }) => span(23, (u) => { const a = (u * 23 / 24) * TAU - TAU / 4; return [w * 0.42 * cos(a), h * 0.42 * sin(a)]; });
const BODY = { apple: [[0, -24], [24, -34], [46, -14], [46, 14], [28, 44], [0, 46], [-28, 44], [-46, 14], [-46, -14], [-24, -34]], heart: [[0, -22], [22, -40], [48, -20], [36, 12], [0, 44], [-36, 12], [-48, -20], [-22, -40]],
  house: [[0, -48], [52, -2], [38, 2], [38, 46], [-38, 46], [-38, 2], [-52, -2]], tree: [[0, -55], [36, -28], [44, 6], [8, 20], [8, 54], [-8, 54], [-8, 20], [-44, 6], [-36, -28]], person: [[0, -45], [18, -24], [26, 12], [26, 46], [-26, 46], [-26, 12], [-18, -24]],
  rocket: [[0, -60], [18, -20], [30, 42], [-30, 42], [-18, -20]] };
for (const k of ["string", "wave", "dna", "tube"]) BODY[k] = [[0, -4], [62, -4], [62, 4], [-62, 4], [-62, -4]];
for (const k of ["card", "computer", "phone", "database", "bars", "graph", "book"]) { const { w, h } = PIECES[k]; BODY[k] = [[0, -h / 2.3], [w / 2.2, -h / 2.3], [w / 2.2, h / 2.3], [-w / 2.2, h / 2.3], [-w / 2.2, -h / 2.3]]; }
const ANGULAR = ["house", "card", "computer", "phone", "database", "bars", "graph", "book", "string", "wave", "dna", "tube", "rocket"];
export function bodyOf(kind, scale) {
  const p = (BODY[kind] ?? oval(PIECES[kind])).map(([x, y]) => [x * scale, y * scale]), n = p.length, of = (i) => p[(i + n) % n];
  if (ANGULAR.includes(kind)) return path(p) + "Z";
  return `M${p[0].map(r1).join(" ")}` + p.map((a, i) => { const [o, b, c] = [of(i - 1), of(i + 1), of(i + 2)]; return `C${[a[0] + (b[0] - o[0]) / 6, a[1] + (b[1] - o[1]) / 6, b[0] - (c[0] - a[0]) / 6, b[1] - (c[1] - a[1]) / 6, ...b].map(r1).join(" ")}`; }).join("") + "Z";
}
