// node tests/panel.cjs <spare server URL> <screenshot folder> [question]
const { chromium } = require(process.env.PLAYWRIGHT || "playwright-core");
const assert = require("node:assert/strict");
const [url, dir, question = "Should we drop all free trials and charge from day one? Each speaker gets ten words per reply."] = process.argv.slice(2);
(async () => {
  const browser = await chromium.launch({ executablePath: "/usr/bin/google-chrome", args: [
    "--autoplay-policy=no-user-gesture-required", "--enable-unsafe-swiftshader", "--use-angle=swiftshader"] });
  try {
    const p = await browser.newPage({ viewport: { width: 800, height: 700 } });
    const errors = [], played = [];
    let start, last, first = true;
    p.context().on("page", page => page.on("pageerror", e => { errors.push(e.message); console.error(e); }));
    p.on("pageerror", e => { errors.push(e.message); console.error(e); });
    p.on("console", m => {
      if (/^(speaker|played|timings)/.test(m.text())) console.log(Date.now() - start, m.text());
      if (m.text().startsWith("played")) { played.push(m.text()); last = Date.now(); }
    });
    p.on("websocket", w => w.on("framereceived", f => {
      const m = JSON.parse(f.payload);
      if (m.type === "error") errors.push(m.text);
      if (m.type === "speaker") first = true;
      if (m.type === "say" && first) {
        console.log(last ? "gap" : "first audio", Date.now() - (last || start));
        first = false;
      }
    }));
    await p.goto(url);
    const ready = () => p.waitForFunction(() => window.head && !document.querySelector("#text").disabled, null, { timeout: 60000 });
    await ready();
    await p.click("#menu");
    const popup = p.waitForEvent("popup");
    await p.click("#duo");
    const q = await popup;
    console.log("popup", q.url());
    await ready();
    await p.waitForFunction(() => window.partner?.armature, null, { timeout: 45000 });
    assert(await p.evaluate(() => partner.audioCtx === head.audioCtx));
    await p.screenshot({ path: dir + "/supporter.png" });
    await q.screenshot({ path: dir + "/skeptic.png" });
    await p.fill("#text", question);
    start = Date.now();
    await p.press("#text", "Enter");
    await q.bringToFront();
    await p.waitForFunction(() => partner.isAudioPlaying, null, { timeout: 70000 });
    await p.waitForFunction(() => Object.entries(partner.mtAvatar).some(([k,v]) => k.startsWith("viseme_") && k !== "viseme_sil" && v.applied > .1));
    await p.waitForFunction(() => document.querySelector("#status").textContent.startsWith("Press Start"), null, { timeout: 100000 });
    assert(played.length >= 2 && played.length <= 4);
    await q.close();
    await p.click("#menu");
    const again = p.waitForEvent("popup");
    await p.click("#second");
    await (await again).waitForSelector("canvas");
    assert.deepEqual(errors, []);
  } finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode = 1; });
