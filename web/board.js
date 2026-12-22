// A mark is data, never SVG source. Only these fixed elements and attributes are drawn.
const panel = document.getElementById("board");
const paper = panel.querySelector("svg");
const close = document.getElementById("closeBoard");
const reduced = matchMedia("(prefers-reduced-motion: reduce)");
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
  add(group, "path", { d: `M${x},${y}L${endX},${endY}M${wing(angle + 0.6)}L${endX},${endY} ${wing(angle - 0.6)}`, pathLength: 1 });
}

function draw([kind, x, y, a, b, text]) {
  const group = add(paper, "g");
  if (kind === "step") {
    const top = 5 + (paper.childElementCount - 1) * 75;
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
  } else if (kind === "line") {
    add(group, "line", { x1: x, y1: y, x2: a, y2: b, pathLength: 1 });
  } else if (kind === "arrow") {
    arrow(group, x, y, a, b);
  } else if (kind === "text") {
    label(group, x, y, a, Math.max(1, 2 * Math.min(x, 440 - x)));
  }
}

function next() {
  timer = null;
  if (!pending.length) return;
  draw(pending.shift());
  timer = setTimeout(next, reduced.matches ? 0 : Math.min(380, 1800 / (pending.length + 1)));
}

export function paint(marks) {
  if (dismissed || !marks?.length) return;
  if (fresh) {
    paper.replaceChildren();
    panel.hidden = false;
    fresh = false;
  }
  pending.push(...marks);
  if (!timer) next();
}

export function stopDrawing() {
  clearTimeout(timer);
  timer = null;
  pending = [];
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
  paper.replaceChildren();
}
close.onclick = hideBoard;
