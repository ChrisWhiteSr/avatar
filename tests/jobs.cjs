// Starts one real, tiny job in T3 Code. Run against a spare copy whose default topic is a throwaway folder: node jobs.cjs <url> <folder>
const { chromium } = require(process.env.PLAYWRIGHT || "playwright-core");
const assert = require("node:assert/strict"), fs = require("fs"), path = require("path");
(async () => {
  const [url, folder, shots] = process.argv.slice(2);
  const cfg = await (await fetch(new URL("config", url))).json();
  assert.equal(cfg.projects.length, 1, "Refusing to run: this copy can reach real projects. Point discover_projects in server.py at an empty folder first");
  const browser = await chromium.launch({ executablePath: "/usr/bin/google-chrome", args: ["--autoplay-policy=no-user-gesture-required"] });
  try {
    const page = await browser.newPage({ viewport: { width: 390, height: 780 } });
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(url);
    const ready = () => page.waitForFunction(() => !document.querySelector("#text").disabled, null, { timeout: 60000 });
    const say = async (t) => { await page.fill("#text", t); await page.press("#text", "Enter"); };
    const card = (re) => page.waitForFunction((s) => !document.querySelector("#job").hidden && new RegExp(s).test(document.querySelector("#jobTitle").textContent), re, { timeout: 60000 });
    await ready();
    await say("Have Claude create a file called cancelled.txt in this project.");
    await card("^Send this to Claude");
    await page.click("#jobCancel");
    await page.waitForSelector("#job", { state: "hidden" });
    await say("Okay, instead have Claude create a file called hello.txt in this project with just the word hello in it. Nothing else.");
    await card("^Send this to Claude");
    if (shots) await page.screenshot({ path: path.join(shots, "job.png") });
    assert.ok(!fs.existsSync(path.join(folder, "hello.txt")), "nothing may start before the yes");
    await page.waitForTimeout(6000);
    await say("Yes, send it.");
    await card("^Sent to Claude");
    console.log("PASS drafted, cancelled, approved, sent");
    await page.reload();
    await ready();
    await page.waitForFunction(() => /hello|done|finished|created/i.test(document.querySelector("#said").textContent), null, { timeout: 150000 });
    await page.waitForTimeout(4000);
    console.log("SAID", await page.textContent("#said"));
    assert.equal(fs.readFileSync(path.join(folder, "hello.txt"), "utf8").trim(), "hello");
    assert.ok(!fs.existsSync(path.join(folder, "cancelled.txt")));
    assert.deepEqual(errors, []);
    console.log("PASS the job ran and was reported after a reload");
  } finally { await browser.close(); }
})().catch((e) => { console.error(e); process.exit(1); });
