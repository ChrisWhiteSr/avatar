// Has a short conversation, then opens it from the page. Use a spare copy with AVATAR_TRANSCRIPTS set. Usage: node tests/transcripts.cjs <url> <screenshot dir>
const { chromium } = require(process.env.PLAYWRIGHT || "playwright-core");
const assert = require("node:assert/strict");
const [url, dir] = process.argv.slice(2);
(async () => {
  const b = await chromium.launch({ executablePath: "/usr/bin/google-chrome", args: ["--autoplay-policy=no-user-gesture-required"] });
  try {
    const p = await b.newPage({ viewport: { width: 390, height: 780 } }), errors = [];
    p.on("pageerror", (e) => errors.push(e.message));
    const ready = () => p.waitForFunction(() => !document.querySelector("#text").disabled, null, { timeout: 40000 });
    const open = async () => { await p.click("#menu"); await p.click("#past"); await p.waitForSelector("#talksBody > *"); };
    await p.goto(url); await ready();
    await p.fill("#text", "Say only the word pineapple <b>now</b>."); await p.press("#text", "Enter");
    await p.waitForFunction(() => /pineapple/i.test(document.querySelector("#said").textContent), null, { timeout: 40000 });
    await p.waitForTimeout(1500);
    await open();
    await p.screenshot({ path: `${dir}/talks-list.png` });
    assert.match(await p.textContent(".talk >> nth=0"), /Say only the word pineapple/);
    await p.click(".talk >> nth=0"); await p.waitForSelector("#talksBody section");
    await p.screenshot({ path: `${dir}/talks-open.png` });
    const parts = await p.locator("#talksBody section").allTextContents();
    assert.equal(parts.length, 2); assert.match(parts[0], /<b>now<\/b>/); assert.match(parts[1], /pineapple/i);
    assert.equal(await p.locator("#talksBody b").count(), 0);
    await p.click("#talksBack"); await p.waitForSelector(".talk"); await p.click("#talksClose");
    const other = await p.locator("#project option").evaluateAll((all) => all.at(-1).value);
    await p.evaluate((v) => { const s = document.querySelector("#project"); s.value = v; s.onchange(); }, other); await ready();
    await open();
    assert.match(await p.textContent("#talksBody"), /Nothing saved/);
    assert.deepEqual(errors, []);
    console.log("PASS saved, listed, opened, and kept to its own topic");
  } finally { await b.close(); }
})().catch((e) => { console.error(e); process.exit(1); });
