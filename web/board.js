// A mark is data, never SVG source. Only these fixed elements and attributes are drawn.
const panel = document.getElementById("board");
const paper = panel.querySelector("svg");
const close = document.getElementById("closeBoard");
const reduced = matchMedia("(prefers-reduced-motion: reduce)");
// The only colors there are. Outlines are dark enough to see on the board, fills light enough to read a label on.
const INK = { ink: "#1d303a", gray: "#66737c", blue: "#1f6fb2", teal: "#0f7c7c", green: "#2f7d32", yellow: "#a67c00", orange: "#b8560f",
  red: "#b3302a", purple: "#6c4ab0", pink: "#b83b78", brown: "#7a5230", white: "#ffffff", bare: "none" };
const FILL = { ink: "#33454f", gray: "#c9d0d4", blue: "#9fcdf0", teal: "#9adbd3", green: "#a6d9a0", yellow: "#ffdf6b", orange: "#ffbb7a",
  red: "#f2968f", purple: "#c9b5ee", pink: "#f7b3cf", brown: "#c9a27e", white: "#ffffff" };
const WIDTH = { thin: 1.2, thick: 5 };
const CATCH_UP = 1600; // ms. However many marks come with some words, they are all drawn in this time
// Ready-made pieces and their motions. Without them, for instance before scripts/setup.sh has run again, the rest still works
const stage = await import("./stage.js").then((m) => m.createStage(paper)).catch((e) => console.warn("pieces are not available:", e.message));
const BY_HAND = ["step", "box", "circle", "ellipse", "line", "arrow", "text", "poly", "curve", "shape", "blob"];
let fresh = true, dismissed = false, timer, pending = [];

// On a phone the board sits above the captions. Use the space left above it
// to frame the face, even as the microphone or a job card changes height.
const frame = new ResizeObserver(() => {
  if (panel.hidden) return;
  const face = document.getElementById("face");
  face.style.setProperty("--room", panel.getBoundingClientRect().top + "px");
  face.style.setProperty("--controls", document.querySelector("footer").offsetHeight + "px");
});
for (const el of [panel, panel.parentElement, document.querySelector("footer")]) frame.observe(el);

function add(parent, name, attrs = {}) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", name);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  parent.append(node);
  return node;
}

function label(group, x, y, text, width, size = 22) {
  if (!text) return;
  const el = add(group, "text", { x, y, "font-size": size });
  el.textContent = text;
  // Measure actual glyphs, including wide capitals and non-Latin scripts.
  if (el.getComputedTextLength() > width) {
    el.setAttribute("textLength", width);
    el.setAttribute("lengthAdjust", "spacingAndGlyphs");
  }
}

function arrow(group, x, y, endX, endY) {
  const angle = Math.atan2(endY - y, endX - x);
  const wing = (a) => [endX - 9 * Math.cos(a), endY - 9 * Math.sin(a)];
  add(group, "path", { class: "arrow", d: `M${x},${y}L${endX},${endY}M${wing(angle + 0.6)}L${endX},${endY} ${wing(angle - 0.6)}`, pathLength: 1 });
}

// Lines through points. Smooth ones are bent at each point along its neighbours (Catmull-Rom), and never leave the board.
function outline(p, smooth, closed) {
  const n = p.length / 2, at = (i) => { const k = closed ? (i + n) % n : Math.max(0, Math.min(n - 1, i)); return [p[2 * k], p[2 * k + 1]]; };
  const keep = (v) => Math.round(10 * Math.max(0, Math.min(440, v))) / 10;
  let d = `M${at(0)}`;
  for (let i = 0; i < (closed ? n : n - 1); i++) {
    const [o, a, b, c] = [at(i - 1), at(i), at(i + 1), at(i + 2)];
    d += smooth ? `C${[0, 1].map((k) => keep(a[k] + (b[k] - o[k]) / 6))} ${[0, 1].map((k) => keep(b[k] - (c[k] - a[k]) / 6))} ${b}` : `L${b}`;
  }
  return closed ? d + "Z" : d;
}

function paintStyle(group, { stroke, fill, soft, width } = {}) {
  for (const el of group.children) {
    if (el.localName === "text") {
      if (fill === "ink") el.style.fill = FILL.white;
      continue;
    }
    if (INK[stroke]) el.style.stroke = INK[stroke];
    if (WIDTH[width]) el.style.strokeWidth = WIDTH[width];
    if (FILL[fill ?? soft]) {
      el.style.fill = FILL[fill ?? soft];
      el.style.fillOpacity = fill ? 1 : 0.5;
      el.classList.add("filled");
    }
  }
}

function draw(mark) {
  if (!BY_HAND.includes(mark[0])) return stage?.act(mark);
  if (stage?.active && mark[0] !== "step") return stage.sketch((parent) => byHand(mark, parent));
  if (stage?.active) stage.reset(); // steps have the board to themselves
  byHand(mark, paper);
}

function byHand(mark, parent) {
  const style = mark.at(-1)?.constructor === Object ? mark.at(-1) : undefined;
  const [kind, x, y, a, b, text] = style ? mark.slice(0, -1) : mark;
  const group = add(parent, "g");
  if (kind === "step") {
    const top = 5 + (parent.childElementCount - 1) * 75;
    if (top > 5) arrow(group, 220, top - 19, 220, top - 3);
    add(group, "rect", { x: 20, y: top, width: 400, height: 56, rx: 9, pathLength: 1 });
    label(group, 220, top + (y ? 15.5 : 29), x, 380, 20);
    label(group, 220, top + 42, y, 380, 18);
  } else if (kind === "box") {
    add(group, "rect", { x, y, width: a, height: b, rx: 5, pathLength: 1 });
    label(group, x + a / 2, y + b / 2, text, Math.max(1, a - 10), Math.min(22, b * 0.7));
  } else if (kind === "circle") {
    add(group, "circle", { cx: x, cy: y, r: a, pathLength: 1 });
    label(group, x, y, b, a * 1.7, Math.min(22, a));
  } else if (kind === "ellipse") {
    add(group, "ellipse", { cx: x, cy: y, rx: a, ry: b, pathLength: 1 });
    label(group, x, y, text, a * 1.7, Math.min(22, b));
  } else if (["poly", "curve", "shape", "blob"].includes(kind)) {
    const closed = kind === "shape" || kind === "blob";
    const el = add(group, "path", { class: "outline", d: outline(x, kind === "curve" || kind === "blob", closed), pathLength: 1 });
    if (y) {
      const r = el.getBBox();
      label(group, r.x + r.width / 2, r.y + r.height / 2, y, r.width * 0.8, Math.min(22, r.height * 0.5));
    }
  } else if (kind === "line") {
    add(group, "line", { x1: x, y1: y, x2: a, y2: b, pathLength: 1 });
  } else if (kind === "arrow") {
    arrow(group, x, y, a, b);
  } else if (kind === "text") {
    label(group, x, y, a, Math.max(1, 2 * Math.min(x, 440 - x)));
    if (INK[style?.stroke]) group.firstChild.style.fill = INK[style.stroke];
  }
  if (style && kind !== "text") paintStyle(group, style);
}

function next() {
  timer = null;
  // Each mark has a time it is due, so a dense drawing can't fall further and further behind the words
  while (pending.length && pending[0].due <= performance.now()) {
    let wait = 0;
    try { wait = draw(pending.shift().mark) ?? 0; } catch (e) { console.error("could not draw a mark:", e); } // the rest still comes
    if (wait) for (const p of pending) p.due = Math.max(p.due, performance.now() + wait);
  }
  if (pending.length) timer = setTimeout(next, Math.max(16, pending[0].due - performance.now()));
}

export function paint(marks) {
  if (dismissed || !marks?.length) return;
  if (fresh) {
    stage?.reset();
    paper.replaceChildren();
    panel.hidden = false;
    fresh = false;
  }
  const now = performance.now(), gap = reduced.matches ? 0 : Math.min(380, CATCH_UP / marks.length);
  marks.forEach((mark, i) => pending.push({ mark, due: now + i * gap }));
  if (!timer) next();
}

export function stopDrawing() {
  clearTimeout(timer);
  timer = null;
  pending = [];
  stage?.pause();
  for (const animation of paper.getAnimations({ subtree: true })) animation.pause();
  dismissed = true;
}

export function newAnswer() {
  stopDrawing();
  fresh = true;
  dismissed = false;
}

export function hideBoard() {
  stopDrawing();
  panel.hidden = true;
  stage?.reset();
  paper.replaceChildren();
}
close.onclick = hideBoard;
