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
  // Is a face really on screen? Skin is much redder than the grey-blue page behind it.
  const shot = (await p.screenshot({ path: `${dir}/dude-ready.png` })).toString("base64");
  const warm = await p.evaluate(async (b64) => {
    const i = new Image(); i.src = `data:image/png;base64,${b64}`; await i.decode();
    const c = Object.assign(document.createElement("canvas"), { width: 100, height: 100 }).getContext("2d");
    c.drawImage(i, 270, 180, 100, 100, 0, 0, 100, 100); const d = c.getImageData(0, 0, 100, 100).data;
    let n = 0; for (let k = 0; k < d.length; k += 4) n += d[k] - d[k + 2] > 25; return n / 10000;
  }, shot);
  console.log(at(), "skin in the middle of the picture:", warm.toFixed(2)); if (warm < 0.5) fail("no face on screen");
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
    const gap = await p.evaluate(() => { const r = (q) => document.querySelector(q).getBoundingClientRect(), f = r("#face canvas"); const m = r("#menu"); return [f.width * 0.5 - (f.right - m.left) - f.height * 0.12, r("footer").top - f.bottom, f.height]; });
    if (gap[0] < -1 || gap[1] < -1 || gap[2] < 200) fail(`buttons cover the head at ${width}x${height}`, gap);
  }
  await b.close(); console.log(bad ? "FAILED" : "PASSED"); process.exit(bad ? 1 : 0);
})().catch((e) => { console.log("FAIL", e.message.split("\n")[0]); process.exit(1); });
