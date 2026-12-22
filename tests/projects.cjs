// The projects picker, against a stand-in Google. Usage: node tests/projects.cjs <url> <screenshot dir> [ask]
// First: python tests/fake_google.py 18999, and start the avatar with AVATAR_FAKE_GOOGLE=http://127.0.0.1:18999 and a spare AVATAR_GOOGLE file.
// With "ask" it also puts real questions to the model.
const { chromium } = require(process.env.PLAYWRIGHT || "playwright-core");
const assert = require("node:assert/strict");
const [url, dir, real] = process.argv.slice(2);
(async () => {
  const b = await chromium.launch({ executablePath: "/usr/bin/google-chrome", args: ["--autoplay-policy=no-user-gesture-required", "--enable-unsafe-swiftshader", "--use-angle=swiftshader"] });
  try {
    const c = await b.newContext({ viewport: { width: 1200, height: 820 } }), p = await c.newPage(), errors = [], T = Date.now();
    p.on("pageerror", (e) => errors.push(e.message));
    const got = [];
    p.on("websocket", (w) => w.on("framereceived", (f) => got.push(JSON.parse(f.payload))));
    const ready = () => p.waitForFunction(() => window.head && !document.querySelector("#text").disabled, null, { timeout: 60000 });
    const open = async () => { await p.click("#menu"); await p.click("#openHot"); };
    const hot = () => p.locator("#hotList b").allTextContents();
    const isHot = (n) => p.waitForFunction((n) => document.querySelectorAll("#hotList li button.on").length === n, n, { timeout: 15000 });
    const shot = (n) => p.screenshot({ path: `${dir}/projects-${n}.png` });
    const cfg = await (await fetch(`${url}/config`)).json(), [one, two] = cfg.projects.filter((x) => /Precision|Wyze|wyze/i.test(x.label)).concat(cfg.projects).slice(0, 2).map((x) => x.label);
    await p.goto(url); await ready();
    await p.selectOption("#project", { label: one }, { force: true }).catch(() => p.evaluate((l) => { const s = document.querySelector("#project"); s.value = [...s.options].find((o) => o.text === l).value; s.onchange(); }, one));
    await ready(); await open();
    assert.deepEqual(await hot(), [one]);
    await p.fill("#hotFind", two); await p.click(`[aria-label="Add ${two}"]`); await isHot(2);
    await shot("code");
    // Signing in, which happens in a tab of its own
    await p.click("#tabDrive");
    await p.waitForSelector("#hotDrive button");
    if (await p.locator("#hotDrive input[aria-label='Client ID']").isVisible()) {
      await shot("setup");
      await p.fill("[aria-label='Client ID']", "nonsense"); await p.fill("[aria-label='Client secret']", "nope"); await p.click("#hotDrive form button");
      await p.waitForFunction(() => /doesn't look right/.test(document.querySelector("#hotNote").textContent));
      await p.fill("[aria-label='Client ID']", "123-abc.apps.googleusercontent.com"); await p.fill("[aria-label='Client secret']", "GOCSPX-abcdefghijk"); await p.click("#hotDrive form button");
    }
    await p.waitForSelector("#hotDrive button.go"); await shot("signin");
    const [tab] = await Promise.all([c.waitForEvent("page"), p.click("#hotDrive button.go")]);
    await tab.waitForSelector("text=connected as friend@example.com"); await tab.close();
    await p.bringToFront(); await p.evaluate(() => dispatchEvent(new Event("focus")));
    await p.waitForSelector("text=Connected as friend@example.com");
    assert.equal((await hot()).length, 2, "no Drive folder is chosen by itself");
    await p.click("#folders >> text=My Drive"); await p.waitForSelector("[aria-label='Add Clinic Pilot']");
    await p.click("#folders >> text=Clinic Pilot"); await p.waitForSelector("[aria-label='Add Notes']");
    await p.click("#crumbs >> text=My Drive"); await p.click("[aria-label='Add Clinic Pilot']"); await isHot(3);
    assert.deepEqual(await hot(), [one, two, "Clinic Pilot"]);
    await shot("drive");
    await p.setViewportSize({ width: 390, height: 844 }); await p.waitForTimeout(300); await shot("phone");
    assert.ok(await p.evaluate(() => document.querySelector("#hotBody").scrollWidth <= document.querySelector("#hotBody").clientWidth), "no sideways scrolling");
    await p.setViewportSize({ width: 1200, height: 820 });
    await p.reload(); await ready(); await open(); await isHot(3); // remembered
    await p.click("#hotClose");
    const say = async (q) => {
      const from = got.length, t = Date.now();
      await p.fill("#text", q); await p.press("#text", "Enter");
      while (!got.slice(from).some((m) => m.type === "done" || m.type === "error")) { await p.waitForTimeout(100); assert.ok(Date.now() - t < 60000); }
      const mine = got.slice(from), a = mine.filter((m) => m.type === "say").map((m) => m.words.join(" ")).join(" ");
      console.log(`Q ${q}\nA ${a}\n  ${JSON.stringify(mine.find((m) => m.type === "done")?.times)} whole answer ${((Date.now() - t) / 1000).toFixed(1)} s`);
      return a;
    };
    if (real) {
      const a = await say(`When does the clinic pilot start and with how many nurses? And in one sentence, what is ${one}? Say where each comes from.`);
      assert.match(a, /March/i); assert.match(a, /four/i);
      assert.match(await say("When does the contract in the clinic folder end?"), /2027|twenty/i);
    }
    await open(); await p.click("[aria-label='Remove Clinic Pilot']"); await isHot(2); await p.click("#hotClose");
    if (real) {
      const a = await say("Look in the clinic folder again and tell me what the tablets cost.");
      assert.doesNotMatch(a, /1,?[23]\d0|thirteen|twelve/i);
    }
    // The plain menu still gives a topic its own conversation
    await p.evaluate((l) => { const s = document.querySelector("#project"); s.value = [...s.options].find((o) => o.text === l).value; s.onchange(); }, two);
    await ready(); await open(); assert.deepEqual(await hot(), [two]);
    await p.click(`[aria-label="Remove ${two}"]`); await p.waitForSelector("#hotList .none"); await shot("none");
    assert.deepEqual(errors, []);
    console.log("PASS picker", ((Date.now() - T) / 1000).toFixed(0), "s");
  } finally { await b.close(); }
})().catch((e) => { console.error(e); process.exit(1); });
