// A phone that is locked and unlocked, acted out in desktop Chrome: hidden page, stopped sound, ended or muted microphone, dead connection.
// Usage: node tests/phone.cjs <url> [face,face]
const { chromium } = require(process.env.PLAYWRIGHT || "playwright-core");
const assert = require("node:assert/strict");
const [url, only = "brunette,dude"] = process.argv.slice(2);

async function check(browser, face, wakeLock) {
  const c = await browser.newContext({ viewport: { width: 390, height: 780 }, permissions: ["microphone"] });
  const p = await c.newPage(), errors = [];
  let links = 0, dead = false;
  p.on("pageerror", (e) => errors.push(e.message));
  await p.routeWebSocket(/\/ws$/, (w) => {
    const mine = ++links, server = w.connectToServer();
    w.onMessage((m) => { if (!(dead && mine === dead)) server.send(m); });
    server.onMessage((m) => { if (!(dead && mine === dead)) w.send(m); });
  });
  await p.addInitScript((wakeLock) => {
    window.locks = []; window.streams = []; window.contexts = [];
    const lock = { request: async () => {
      if (wakeLock === "refused") throw new DOMException("no", "NotAllowedError");
      const l = Object.assign(new EventTarget(), { released: false, release: async () => { l.released = true; } });
      locks.push(l); return l;
    } };
    Object.defineProperty(navigator, "wakeLock", { value: wakeLock === "missing" ? undefined : lock });
    window.held = () => locks.filter((l) => !l.released).length;
    const get = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
    navigator.mediaDevices.getUserMedia = async (o) => { const s = await get(o); streams.push(s); return s; };
    window.show = (on) => {
      Object.defineProperty(document, "hidden", { value: !on, configurable: true });
      if (!on) locks.forEach((l) => { l.released = true; }); // as browsers do
      document.dispatchEvent(new Event("visibilitychange"));
    };
    window.track = () => streams.at(-1).getAudioTracks()[0];
  }, wakeLock);
  await p.goto(`${url}/?face=${face}`);
  const ready = () => p.waitForFunction(() => window.head && !document.querySelector("#text").disabled, null, { timeout: 60000 });
  const on = () => p.waitForFunction(() => document.querySelector("#mic").textContent === "Mute" && !document.querySelector("#mic").disabled && head.audioCtx.state === "running", null, { timeout: 15000 });
  const level = () => p.waitForFunction(() => document.querySelector("#level").value > 0.1, null, { timeout: 15000 }); // sound arrives
  const say = (what) => console.log(`ok   ${face}, screen lock ${wakeLock}: ${what}`);
  await ready();
  assert.equal(await p.evaluate("held()"), 0);
  await p.click("#mic"); await on(); await level();
  const held = wakeLock === "works" ? 1 : 0;
  assert.equal(await p.evaluate("held()"), held);
  say("listens, and keeps the screen on if it can");

  const lock = async (what, act) => {
    await p.evaluate("show(false)");
    await p.evaluate(act);
    await p.waitForTimeout(300);
    assert.equal(await p.evaluate("held()"), 0);
    await p.evaluate("show(true)");
    await p.waitForTimeout(2500);
    await on(); await level();
    assert.equal(await p.evaluate("held()"), held);
    say(what);
  };
  await lock("sound was stopped", () => head.audioCtx.suspend());
  let before = await p.evaluate("streams.length");
  await lock("nothing was stopped", () => {});
  assert.equal(await p.evaluate("streams.length"), before); // a healthy microphone is left alone
  if (wakeLock === "works") {
    await lock("microphone was ended", () => { const t = track(); t.stop(); t.dispatchEvent(new Event("ended")); return head.audioCtx.suspend(); });
    await lock("microphone went dead without a word", () => { track().stop(); });
    await lock("microphone was muted", () => { Object.defineProperty(track(), "muted", { value: true }); });
    dead = links;
    await p.evaluate("show(false)"); await p.evaluate("show(true)");
    await p.waitForTimeout(4500);
    await ready(); await on(); await level();
    assert.equal(links, dead + 1);
    dead = false;
    say("connection was dead");

    // Sound needs a touch first
    await p.evaluate("show(false)");
    await p.evaluate(async () => { await head.audioCtx.suspend(); head.audioCtx.resume = () => new Promise(() => {}); });
    await p.evaluate("show(true)");
    await p.waitForFunction(() => document.querySelector("#said").textContent.startsWith("Tap the screen"));
    await p.evaluate(() => { delete head.audioCtx.resume; });
    await p.mouse.click(200, 200);
    await on(); await level();
    say("a tap brings the sound back");

    await p.evaluate(() => { track().dispatchEvent(new Event("ended")); });
    await p.waitForTimeout(3100); // the real thing, long after unlocking
    if (await p.locator("#mic").textContent() === "Mute") await p.evaluate(() => track().dispatchEvent(new Event("ended")));
    await p.waitForFunction(() => document.querySelector("#mic").textContent === "Start talking" && held() === 0);
    await p.evaluate("show(false)"); await p.evaluate("show(true)"); await p.waitForTimeout(1500);
    assert.equal(await p.locator("#mic").textContent(), "Start talking");
    say("an unplugged microphone stays off");
    await p.click("#mic"); await on();
  }
  await p.click("#mic");
  await p.waitForFunction(() => document.querySelector("#mic").textContent === "Start talking" && held() === 0);
  before = await p.evaluate("streams.length");
  await p.evaluate("show(false)"); await p.evaluate("show(true)"); await p.waitForTimeout(1500);
  assert.equal(await p.evaluate("streams.length"), before);
  assert.equal(await p.evaluate("held()"), 0);
  say("muted stays muted, and the screen may go dark");
  assert.deepEqual(errors, []);
  await c.close();
}

(async () => {
  const browser = await chromium.launch({ executablePath: "/usr/bin/google-chrome", args: ["--autoplay-policy=no-user-gesture-required",
    "--enable-unsafe-swiftshader", "--use-angle=swiftshader", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] });
  try {
    for (const face of only.split(",")) await check(browser, face, "works");
    for (const how of ["missing", "refused"]) await check(browser, only.split(",")[0], how);
  } finally { await browser.close(); }
  console.log("PASSED");
})().catch((e) => { console.error(e); process.exit(1); });
