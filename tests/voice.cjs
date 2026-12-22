// Checks the voice page and the Dude in the Face menu. Usage: node tests/voice.cjs <url> <screenshot dir>
const { chromium } = require(process.env.PLAYWRIGHT || "playwright-core");
const [url, dir] = process.argv.slice(2);
(async () => {
  const b = await chromium.launch({ executablePath: "/usr/bin/google-chrome", args: ["--autoplay-policy=no-user-gesture-required", "--enable-unsafe-swiftshader", "--use-angle=swiftshader"] });
  const p = await b.newPage({ viewport: { width: 640, height: 1000 } });
  let bad = 0; const check = (ok, what) => { console.log(ok ? "ok  " : "FAIL", what); if (!ok) bad++; };
  const setups = [];
  p.on("console", (m) => m.type() === "error" && check(false, m.text())); p.on("pageerror", (e) => check(false, e.message));
  p.on("websocket", (w) => w.on("framesent", (f) => { try { const m = JSON.parse(f.payload); if (m.type === "setup") setups.push(m); } catch {} }));
  await p.goto(`${url}/voices.html`);
  await p.waitForSelector("li");
  const lengths = await p.evaluate(async () => Promise.all([...document.querySelectorAll("audio")].map((a) => new Promise((r) => { a.onloadedmetadata = () => r(a.duration); a.onerror = () => r(0); a.preload = "metadata"; a.load(); }))));
  check(lengths.length > 1 && lengths.every((s) => s > 5), `${lengths.length} samples load`);
  await p.click("button[value=gravel]");
  check((await p.textContent("button[aria-pressed=true]")) === "In use" && (await p.locator("button[aria-pressed=true]").count()) === 1, "one voice marked in use");
  await p.screenshot({ path: `${dir}/voices.png` });
  await p.goto(url); await p.waitForFunction(() => !document.getElementById("mic").disabled, null, { timeout: 40000 });
  check(await p.evaluate(() => faces.value) !== "dude" && setups.at(-1).voice === undefined, "other faces keep their own voice");
  await p.click("#menu"); await Promise.all([p.waitForNavigation(), p.selectOption("#faces", "dude")]);
  await p.waitForFunction(() => window.head?.renderer && !document.getElementById("mic").disabled, null, { timeout: 40000 });
  check(setups.at(-1).face === "dude" && setups.at(-1).voice === "gravel", "Face menu opens the Dude with the picked voice");
  await p.fill("#text", "Say hello in five words."); await p.press("#text", "Enter");
  await p.waitForFunction(() => head.isAudioPlaying, null, { timeout: 40000 }); check(true, "he speaks");
  await p.screenshot({ path: `${dir}/menu.png` });
  await p.click("#menu"); await Promise.all([p.waitForNavigation(), p.selectOption("#faces", "brunette")]);
  await p.waitForFunction(() => window.head?.mtAvatar && !document.getElementById("mic").disabled, null, { timeout: 40000 }); check(true, "switching back works");
  await b.close(); process.exit(bad ? 1 : 0);
})().catch((e) => { console.log("FAIL", e.message.split("\n")[0]); process.exit(1); });
