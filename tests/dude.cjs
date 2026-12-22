// Checks the Gaussian head: loads, speaks a real reply with its mouth moving, stops on interrupt. Usage: node tests/dude.cjs <url>/?face=dude <screenshot dir>
const { chromium } = require(process.env.PLAYWRIGHT || "playwright-core");
const [url, dir] = process.argv.slice(2);
(async () => {
  const b = await chromium.launch({ executablePath: "/usr/bin/google-chrome", args: ["--autoplay-policy=no-user-gesture-required", "--enable-unsafe-swiftshader", "--use-angle=swiftshader"] });
  const p = await b.newPage({ viewport: { width: 640, height: 640 } });
  let bad = 0; const t0 = Date.now(), at = () => ((Date.now() - t0) / 1000).toFixed(1) + "s";
  const fail = (...a) => { bad++; console.log(at(), "FAIL", ...a); };
  p.on("console", (m) => m.type() === "error" && fail(m.text())); p.on("pageerror", (e) => fail(e.message));
  p.on("request", (r) => /^https?:/.test(r.url()) && new URL(r.url()).host !== new URL(url).host && fail("outside request", r.url()));
  await p.goto(url);
  await p.waitForFunction(() => window.head?.renderer && !document.getElementById("mic").disabled, null, { timeout: 60000 });
  console.log(at(), "ready"); await p.waitForTimeout(1500);
  // Is a face really on screen? Skin is much redder than the sky and sea behind it.
  const shot = (await p.screenshot({ path: `${dir}/dude-ready.png` })).toString("base64");
  const warm = await p.evaluate(async (b64) => {
    const i = new Image(); i.src = `data:image/png;base64,${b64}`; await i.decode();
    const c = Object.assign(document.createElement("canvas"), { width: 100, height: 100 }).getContext("2d");
    c.drawImage(i, 270, 180, 100, 100, 0, 0, 100, 100); const d = c.getImageData(0, 0, 100, 100).data;
    let n = 0; for (let k = 0; k < d.length; k += 4) n += d[k] - d[k + 2] > 25; return n / 10000;
  }, shot);
  console.log(at(), "skin in the middle of the picture:", warm.toFixed(2)); if (warm < 0.5) fail("no face on screen");
  // Hold a wide vowel. The shadow below the teeth should be dark red, with no broad black band.
  await p.evaluate(() => {
    const pose = head.expression();
    window.savedExpression = head.expression;
    head.expression = () => ({ ...pose, jawOpen: 0.36, mouthLowerDownLeft: 0.25, mouthLowerDownRight: 0.25,
      mouthUpperUpLeft: 0.12, mouthUpperUpRight: 0.12 });
  });
  await p.waitForTimeout(1200);
  const vowel = (await p.screenshot({ path: `${dir}/dude-aa.png` })).toString("base64");
  const dark = await p.evaluate(async (b64) => {
    head.expression = window.savedExpression;
    delete window.savedExpression;
    const i = new Image(); i.src = `data:image/png;base64,${b64}`; await i.decode();
    const c = document.createElement("canvas").getContext("2d");
    c.drawImage(i, -275, -245);
    const d = c.getImageData(0, 0, 90, 90).data;
    let n = 0;
    for (let k = 0; k < d.length; k += 4) if (d[k] < 36) n++;
    return n;
  }, vowel);
  console.log(at(), "near-black mouth pixels:", dark);
  if (dark > 100) fail("black patch under the teeth");
  // He turns and tilts his head to think. The inside of his closed mouth must not show through the lower edge of the moustache.
  await p.setViewportSize({ width: 900, height: 900 });
  await p.evaluate(() => { window.savedState = head.getState; head.getState = () => "Thinking"; });
  await p.waitForFunction(() => { const a = head.renderer.mixer._actions.find((a) => a._clip.name.endsWith("think_part_2") && a.isRunning() && a.getEffectiveWeight() > 0.99); return a && a.time > 0.3; }, null, { timeout: 20000 });
  const tilted = (await p.screenshot({ path: `${dir}/dude-think.png` })).toString("base64");
  const gaps = await p.evaluate(async (b64) => {
    head.getState = window.savedState; delete window.savedState;
    const i = new Image(); i.src = `data:image/png;base64,${b64}`; await i.decode();
    const c = document.createElement("canvas").getContext("2d");
    c.drawImage(i, -350, -375);
    const d = c.getImageData(0, 0, 200, 135).data;
    let n = 0;
    for (let k = 0; k < d.length; k += 4) if (d[k] < 80) n++;
    return n;
  }, tilted);
  console.log(at(), "dark moustache pixels while thinking:", gaps);
  if (gaps > 130) fail("dark gaps between moustache and lip while thinking");
  await p.setViewportSize({ width: 640, height: 640 }); await p.waitForTimeout(500);
  await p.fill("#text", "In three sentences, what is this project about?"); await p.press("#text", "Enter");
  await p.waitForFunction(() => head.isAudioPlaying, null, { timeout: 30000 });
  let peak = 0, shots = 0;
  for (let i = 0; i < 100; i++) {
    const m = await p.evaluate(() => head.mouth); peak = Math.max(peak, m);
    if (m > 0.12 && shots < 3) await p.screenshot({ path: `${dir}/dude-talk${++shots}.png` });
    await p.waitForTimeout(50);
  }
  console.log(at(), "peak jaw", peak.toFixed(2), "caption:", (await p.textContent("#said")).slice(0, 90));
  if (peak < 0.12) fail("mouth did not move"); if ((await p.textContent("#said")).length < 5) fail("no caption");
  console.log("frames per second here (software rendering):", await p.evaluate(() => new Promise((d) => { let n = 0; const s = performance.now(); (function f() { n++; performance.now() - s > 2000 ? d((n / 2).toFixed(0)) : requestAnimationFrame(f); })(); })));
  await p.fill("#text", "Stop there, thanks."); await p.press("#text", "Enter");
  if (await p.evaluate(() => head.isAudioPlaying)) fail("still talking after interrupt");
  await p.waitForFunction(() => document.getElementById("you").textContent.startsWith("Stop"), null, { timeout: 15000 });
  await p.setViewportSize({ width: 390, height: 780 }); await p.waitForTimeout(1500); await p.screenshot({ path: `${dir}/dude-phone.png` });
  for (const [width, height] of [[390, 780], [360, 640], [768, 1024], [1366, 768], [1920, 1080]]) {
    await p.setViewportSize({ width, height }); await p.waitForTimeout(700);
    const gap = await p.evaluate(() => { const r = (q) => document.querySelector(q).getBoundingClientRect(), f = r("#face canvas"); const m = r("#menu"), room = r("footer").top; return [f.width * 0.5 - (f.right - m.left) - room * 0.12, f.bottom - innerHeight, room]; });
    // Nothing shows through him: his face and chest look the same on a black page and a white one
    const seen = [];
    await p.evaluate(() => { window.realFrame = requestAnimationFrame; window.held = []; window.requestAnimationFrame = (f) => held.push(f); }); // hold still
    await p.waitForTimeout(400);
    for (const colour of ["#000", "#fff"]) { await p.evaluate((c) => { document.body.style.background = c; for (const e of document.querySelectorAll("footer,main")) e.style.opacity = 0; }, colour); seen.push((await p.screenshot()).toString("base64")); }
    await p.evaluate(() => { document.body.style.background = ""; for (const e of document.querySelectorAll("footer,main")) e.style.opacity = ""; window.requestAnimationFrame = realFrame; held.forEach((f) => realFrame(f)); });
    const through = await p.evaluate(async (shots) => {
      const [a, b] = await Promise.all(shots.map(async (s) => { const i = new Image(); i.src = `data:image/png;base64,${s}`; await i.decode(); const c = Object.assign(document.createElement("canvas"), { width: innerWidth, height: innerHeight }).getContext("2d"); c.drawImage(i, 0, 0); return c; }));
      const room = innerHeight - document.querySelector("footer").offsetHeight;
      return [0.25, 0.55, 0.8, 0.95].map((y) => { const box = [innerWidth / 2 - 40, room * y - 10, 80, 20], [d, e] = [a, b].map((c) => c.getImageData(...box).data); let n = 0; for (let k = 0; k < d.length; k++) n += Math.abs(d[k] - e[k]); return n / d.length; });
    }, seen);
    if (Math.max(...through) > 12) fail(`the page shows through him at ${width}x${height}`, through);
    if (gap[0] < -1 || Math.abs(gap[1]) > 1 || gap[2] < 200) fail(`buttons cover the head at ${width}x${height}`, gap);
  }
  await b.close(); console.log(bad ? "FAILED" : "PASSED"); process.exit(bad ? 1 : 0);
})().catch((e) => { console.log("FAIL", e.message.split("\n")[0]); process.exit(1); });
