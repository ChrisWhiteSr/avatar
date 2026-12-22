// Run against a separate avatar instance. Switching models sends no user turns.
const { chromium } = require(process.env.PLAYWRIGHT || "playwright-core");
const assert = require("node:assert/strict");
(async () => {
  const browser = await chromium.launch({ executablePath: "/usr/bin/google-chrome",
    args: ["--enable-unsafe-swiftshader", "--use-angle=swiftshader"] });
  try {
    const page = await browser.newPage({ viewport: {width: 390, height: 780} });
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));
    await page.goto(process.argv[2]);
    const ready = () => page.waitForFunction(() => !document.querySelector("#text").disabled);
    await ready();
    await page.click("#menu");
    assert.equal(await page.locator("#model optgroup").count(), 3);
    for (const model of ["chatgpt/gpt-6.3-astra", "google/gemini-4-carbon-low"]) {
      await page.selectOption("#model", model);
      await ready();
      assert.equal(await page.textContent("#said"), "");
      assert.equal(await page.evaluate(() => localStorage.avatarModel), model);
    }
    const words = () => page.evaluate(() => { $said = document.querySelector("#said"); $said.className = "speech"; $said.textContent = "Hi"; const shown = getComputedStyle($said).display !== "none"; $said.textContent = ""; return shown; });
    assert.equal(await words(), false);
    await page.check("#words");
    assert.equal(await words(), true);
    await page.uncheck("#words");
    console.log("PASS words are hidden unless asked for");
    await page.selectOption("#voice", "gravel");
    await ready();
    assert.equal(await page.evaluate(() => localStorage["voice:brunette"]), "gravel");
    const options = await page.locator("#project option").allTextContents();
    const cfg = await (await page.request.get(new URL("config", process.argv[2]).href)).json();
    assert.deepEqual(options, cfg.projects.map(p => p.label));
    assert.equal(await page.inputValue("#project"), cfg.defaultProject);
    const other = await page.locator("#project option").evaluateAll((all) => all.find((o) => !o.selected).value);
    await page.selectOption("#project", other);
    await ready();
    assert.equal(await page.textContent("#said"), "");
    console.log("PASS sorted topics", options.length);
    await page.reload();
    await ready();
    assert.equal(await page.inputValue("#project"), other);
    assert.equal(await page.inputValue("#model"), "google/gemini-4-carbon-low");
    assert.equal(await page.textContent("#said"), "");
    assert.deepEqual(errors, []);
    console.log("PASS model groups, switching, persistence and reload");
  } finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode = 1; });
