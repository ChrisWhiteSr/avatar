// node tests/pieces.cjs <url> <screenshot dir>
// Ready-made pieces on the whiteboard, through the real page and speech queue but without a model: layout, zooming, motion, interruption.
const { chromium } = require(process.env.PLAYWRIGHT || "playwright-core");
const assert = require("node:assert/strict");
const [url, dir] = process.argv.slice(2);
const desktop = { width: 1200, height: 820 }, phone = { width: 390, height: 844 };
const show = (kind, label = "", more = {}) => ["show", { kind, name: kind, label, ...more }];
const zoom = (kind, label) => ["zoom", { kind, name: kind, label }, ""];

async function check(browser, face) {
  const p = await browser.newPage({ viewport: desktop }), errors = [];
  p.on("pageerror", (e) => errors.push(e.message));
  p.on("console", (m) => { if (/not available|could not draw/.test(m.text())) errors.push(m.text()); });
  let send, epoch = 0, turn = 0;
  await p.routeWebSocket("**/ws", (ws) => {
    send = (m) => ws.send(JSON.stringify({ epoch, turn, ...m }));
    ws.onMessage((payload) => {
      const m = JSON.parse(payload);
      if (m.type === "setup" || m.type === "interrupt") epoch = m.epoch;
      if (m.type === "setup") send({ type: "ready", project: m.project });
      if (m.type === "text") { turn++; send({ type: "you", text: m.text }); send({ type: "done" }); }
    });
  });
  const ask = async (q) => { await p.fill("#text", q); await p.press("#text", "Enter"); await p.waitForFunction((t) => document.querySelector("#you").textContent === t, q); };
  const say = (word, board, seconds = 1) => send({ type: "say", pcm: Buffer.alloc(48000 * seconds).toString("base64"), words: [word], wtimes: [50], wdurations: [400], shapes: [["aa", 30, 400]], board });
  // Until nothing is on its way any more. Software rendering of the face can take the page down to a few frames per second
  const settled = () => p.evaluate(() => new Promise((done) => {
    let last = "", since = 0, frames = 0;
    (function look(now) {
      const state = [...document.querySelectorAll("#board .caption")].map((n) => n.getAttribute("transform") + n.getAttribute("opacity")).join();
      if (state !== last) { last = state; since = now; frames = 0; }
      if (++frames > 8 && now - since > 500) done(); else requestAnimationFrame(look);
    })(performance.now());
  }));
  const draw = async (board, wait) => { send({ type: "draw", board }); await p.waitForTimeout(wait ?? 1200); if (wait === undefined) await settled(); };
  const shot = (name) => p.screenshot({ path: `${dir}/pieces-${face}-${name}.png` });
  const seen = () => p.locator("#board .caption text").allTextContents();
  // Every piece and label is on the board, and none covers another's label or picture
  // A guest circles or visits another piece, so it may pass in front of it
  const tidy = async (what) => assert.deepEqual(await p.evaluate(() => {
    const box = (n) => n.getBoundingClientRect(), paper = box(document.querySelector("#board svg")), bad = [], hits = (a, b) => Math.min(a.right, b.right) - Math.max(a.left, b.left) > 5 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 5;
    // Shape by shape, and along each path: the box round something that turns is larger than the thing itself
    const spots = (e) => { const m = e.getScreenCTM(), n = e.getTotalLength(); return Array.from({ length: 61 }, (_, i) => e.getPointAtLength((n * i) / 60).matrixTransform(m)).map((q) => ({ left: q.x, right: q.x, top: q.y, bottom: q.y })); };
    const around = (n) => { const all = [...n.querySelectorAll("*")].filter((e) => !e.childElementCount && !e.closest("[clip-path]") && (box(e).width || box(e).height)).flatMap((e) => (e.localName === "path" ? spots(e) : [box(e)])); return { left: Math.min(...all.map((r) => r.left)), right: Math.max(...all.map((r) => r.right)), top: Math.min(...all.map((r) => r.top)), bottom: Math.max(...all.map((r) => r.bottom)) }; };
    const arts = [...document.querySelectorAll("#board .piece:not(.guest)")].filter((n) => n.getAttribute("opacity") > 0.5).map((n) => [n.querySelector("text")?.textContent || "picture", around(n)]);
    const words = [...document.querySelectorAll("#board .caption text, #board .stage > text")].filter((n) => n.textContent && n.parentNode.getAttribute("opacity") !== "0.00").map((n) => [n.textContent, box(n)]);
    for (const [name, r] of [...arts, ...words]) if (r.left < paper.left - 3 || r.right > paper.right + 3 || r.top < paper.top - 3 || r.bottom > paper.bottom + 3) bad.push(`${name} leaves the board`);
    for (const [name, r] of words) if (r.height < 14) bad.push(`${name} is too small`);
    for (const list of [arts, words]) list.forEach(([a, r], i) => list.slice(i + 1).forEach(([b, s]) => { if (hits(r, s)) bad.push(`${a} covers ${b}`); }));
    for (const [a, r] of words) for (const [b, s] of arts) if (hits(r, s)) bad.push(`${a} is on ${b}`);
    return bad;
  }), [], what);

  await p.goto(`${url}/?face=${face}`);
  await p.waitForFunction(() => window.head && !document.querySelector("#text").disabled, null, { timeout: 60000 });

  await p.evaluate(() => { if (head.renderer) head.renderer.render = () => {}; }); // drawing the 3D face in software takes nearly all the time

  // The dive keeps to the words: each step waits for its own sentence
  await ask("Explain strings");
  say("Apple", [show("apple", "Apple")], 2);
  say("Atom", [zoom("atom", "Atom")], 2);
  say("String", [zoom("string", "String")], 2);
  await p.waitForFunction(() => document.querySelector("#board .caption")?.textContent === "Apple");
  assert.equal(await p.locator("#board .piece").count(), 1);
  await p.waitForFunction(() => document.querySelector("#board .stage > text")?.textContent === "Apple \u203a Atom \u203a String", null, { timeout: 30000 });
  await settled();
  assert.deepEqual(await seen(), ["String"], "what was zoomed past is gone");
  await tidy("zoom");
  const shape = () => p.locator("#board .piece .ink").first().getAttribute("d");
  const before = await shape();
  await p.waitForFunction((d) => document.querySelector("#board .piece .ink").getAttribute("d") !== d, before, { timeout: 5000 }); // strings vibrate
  await draw([["zoom", "out"], ["zoom", "out"]]);
  assert.deepEqual(await seen(), ["Apple"], "back where it started");

  // Several pieces at once, on both screens
  const scenes = {
    strings: [show("string", "Photon", { numbers: [1], name: "a" }), show("string", "Electron", { numbers: [2], name: "b" }), show("loop", "Graviton"), ["title", "One string, many notes"]],
    links: [show("phone", "Phone"), show("cloud", "Cloud"), show("database", "A rather long database name"), ["link", "phone", "cloud", "asks"], ["link", "cloud", "database", "looks up"]],
    orbit: [show("sun", "Sun"), show("earth", "Earth"), ["orbit", "earth", "sun", ""], show("dimension", "Curled-up dimension")],
    moons: [show("sun", "Sun"), show("earth", "Earth"), show("moon", "Moon"), ["orbit", "earth", "sun", ""], ["orbit", "moon", "earth", ""]],
    eclipse: [["title", "Solar eclipse"], show("sun", "Sun"), show("moon", "Moon", { size: "small" }), show("earth", "Earth")],
    charts: [show("bars", "Sales: May, June, July", { numbers: [4, 7, 9] }), show("pie", "Budget: Rent, Food, Fun", { numbers: [5, 3, 2] })],
    sketch: [["box", 60, 80, 200, 120, "Hut"], ["circle", 340, 140, 50, "Sun"], show("person", "You"), ["sketch", { name: "fish", label: "Fish" }], ["blob", [100, 200, 200, 150, 300, 200, 200, 260], "", { fill: "teal" }]],
  };
  for (const [name, marks] of Object.entries(scenes)) {
    if (face === "dude" && name !== "links") continue; // the same board, so once is enough
    await ask(`Show ${name}`);
    await draw(marks);
    for (const viewport of [desktop, phone]) {
      await p.setViewportSize(viewport);
      await p.waitForTimeout(400);
      await shot(`${name}-${viewport === phone ? "phone" : "desktop"}`);
      await tidy(`${name} at ${viewport.width}`);
      if (name === "moons") assert.equal(await p.locator("#board .guest").count(), 2, "the moon circles the earth, which circles the sun");
      if (name === "eclipse") assert.equal(await p.evaluate(() => { const all = [...document.querySelectorAll("#board .piece")].map((n) => n.transform.baseVal[0].matrix); return new Set(all.map((m) => Math.round(m.f))).size === 1 || new Set(all.map((m) => Math.round(m.e))).size === 1; }), true, "three stand in line");
    }
    await p.setViewportSize(desktop);
  }
  await draw([["morph", "bars", { numbers: [9, 1] }], ["pulse", "nothing"], ["orbit", "a", "b", ""], ["constructor", "x"]], 300);

  // Interrupting freezes everything where it is, and nothing late gets through
  await ask("Show more");
  await draw([show("atom", "<script>alert(1)</script>"), show("gear", "Gear")], 900);
  const old = { epoch, turn };
  await ask("Stop");
  const still = () => p.evaluate(() => document.querySelector("#board svg").innerHTML);
  const frozen = await still();
  send({ type: "draw", ...old, board: [show("sun", "Late")] });
  await p.waitForTimeout(700);
  assert.equal(await still(), frozen, "an interrupted drawing stops");
  assert.equal(await p.locator("#board script").count(), 0);
  await p.click("#closeBoard");
  await p.waitForTimeout(400);
  assert.equal(await p.locator("#board").boundingBox(), null);

  // With reduced motion everything is simply there
  await p.emulateMedia({ reducedMotion: "reduce" });
  await ask("Calmly");
  await draw([show("apple", "Apple"), zoom("atom", "Atom"), ["morph", "atom", { kind: "heart", name: "heart", label: "Heart" }], show("string", "String")], 200);
  assert.deepEqual((await seen()).sort(), ["Heart", "String"]);
  const calm = await still();
  await p.waitForTimeout(400);
  assert.equal(await still(), calm, "nothing moves");
  await tidy("reduced motion");
  await p.emulateMedia({ reducedMotion: "no-preference" });

  // Steps still have the board to themselves afterwards
  await ask("Steps");
  await draw([["step", "One", ""], ["step", "Two", ""]], 900);
  assert.equal(await p.locator("#board svg > g").count(), 2);
  assert.deepEqual(errors, []);
  console.log(face, "passed");
  await p.close();
}

(async () => {
  const browser = await chromium.launch({ executablePath: "/usr/bin/google-chrome", args: ["--autoplay-policy=no-user-gesture-required", "--enable-unsafe-swiftshader", "--use-angle=swiftshader"] });
  try { await Promise.all(["brunette", "dude"].map((face) => check(browser, face))); }
  finally { await browser.close(); }
})().catch((e) => { console.error(e); process.exitCode = 1; });
