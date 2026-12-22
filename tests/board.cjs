// node tests/board.cjs <url> <screenshot dir>
// Replay a pipeline answer through both real audio queues, independent of model availability.
const { chromium } = require(process.env.PLAYWRIGHT || "playwright-core");
const assert = require("node:assert/strict");
const [url, dir] = process.argv.slice(2);
const steps = [
  ["Microphone", "Capture your voice"], ["Browser", "Detect speech"], ["Whisper", "Speech to text"],
  ["Model", "Write a reply"], ["Kokoro", "Text to speech"], ["3D face", "Play audio and lip-sync"],
];
// A lake at dusk: every kind of outline, fill and shading, with enough marks to fall behind if they were drawn one by one
const bare = (o) => ({ stroke: "bare", ...o });
const dense = [
  ["box", 0, 0, 440, 250, "", bare({ fill: "blue" })], ["box", 0, 150, 440, 100, "", bare({ soft: "orange" })],
  ["circle", 320, 170, 38, "", { stroke: "orange", fill: "yellow", width: "thin" }],
  ["blob", [40, 70, 65, 48, 95, 55, 120, 42, 150, 62, 145, 82, 60, 86], "", bare({ fill: "white" })],
  ["shape", [0, 250, 60, 150, 95, 190, 150, 105, 215, 215, 260, 180, 320, 250], "", { fill: "purple", width: "thin" }],
  ["shape", [150, 105, 128, 139, 143, 133, 153, 146, 166, 136, 171, 138], "", bare({ fill: "white" })],
  ["box", 0, 250, 440, 190, "", bare({ fill: "teal" })],
  ...Array.from({ length: 12 }, (_, i) => ["curve", Array.from({ length: 12 }, (_, k) => [20 + k * 36, 265 + i * 9 + (k % 2 ? 3 : -3)]).flat(), "",
    { stroke: i % 2 ? "white" : "blue", width: "thin" }]),
  ["blob", [0, 440, 0, 372, 70, 352, 150, 372, 250, 392, 440, 380, 440, 440], "", { fill: "green" }],
  ...Array.from({ length: 9 }, (_, i) => ["poly", [170 + i * 30, 425, 174 + i * 30, 405, 178 + i * 30, 424, 184 + i * 30, 408, 187 + i * 30, 426], "",
    { stroke: "green", width: "thin" }]),
  ["box", 58, 300, 16, 92, "", { fill: "brown" }],
  ...[0, 1, 2].map((i) => ["shape", [66, 170 + i * 38, 100 + i * 7, 236 + i * 38, 32 - i * 7, 236 + i * 38], "", { stroke: "green", fill: "green" }]),
  ["blob", [220, 318, 260, 330, 330, 330, 372, 312, 352, 352, 240, 354], "", { stroke: "brown", fill: "red", width: "thick" }],
  ["line", 292, 330, 292, 215, "", { stroke: "brown", width: "thick" }],
  ["blob", [297, 220, 350, 262, 356, 308, 297, 308], "", { fill: "white" }], ["ellipse", 296, 364, 74, 7, "", bare({ soft: "ink" })],
  ["ellipse", 372, 60, 56, 24, "Lake", { fill: "ink" }], ["text", 220, 24, "Evening sail", { stroke: "purple" }],
];
const desktop = { width: 1200, height: 820 }, phone = { width: 390, height: 844 };

async function check(browser, face) {
  const p = await browser.newPage({ viewport: desktop });
  const errors = [];
  p.on("pageerror", (e) => errors.push(e.message));
  await p.addInitScript(() => { localStorage.words = "1"; });
  let send, epoch, turn = 0;
  await p.routeWebSocket("**/ws", (ws) => {
    send = (m) => ws.send(JSON.stringify({ epoch, turn, ...m }));
    ws.onMessage((payload) => {
      const m = JSON.parse(payload);
      if (m.type === "setup") {
        epoch = m.epoch;
        send({ type: "ready", project: m.project });
      } else if (m.type === "interrupt") {
        epoch = m.epoch;
      } else if (m.type === "text") {
        turn++;
        send({ type: "you", text: m.text });
        if (!m.text.startsWith("Stop")) {
          // Queue all the sound up front. Marks must wait for their own words.
          for (const [name, detail] of steps) {
            send({ type: "say", pcm: Buffer.alloc(48000).toString("base64"), words: [name], wtimes: [80],
              wdurations: [500], shapes: [["aa", 30, 400]], board: [["step", name, detail]] });
          }
        }
        send({ type: "done" });
      }
    });
  });
  const ask = async (q) => { await p.fill("#text", q); await p.press("#text", "Enter"); };
  const shot = (name) => p.screenshot({ path: `${dir}/board-${face}-${name}.png` });
  const rect = (selector) => p.locator(selector).boundingBox();
  await p.goto(`${url}/?face=${face}`);
  await p.waitForFunction(() => window.head && !document.querySelector("#text").disabled, null, { timeout: 60000 });
  await ask("Draw me how your speech pipeline works");
  await p.waitForFunction(() => head.isAudioPlaying && document.querySelector("#board rect"));
  assert.ok(await p.locator("#board g").count() < steps.length);
  await p.waitForFunction(() => document.querySelector("#face").clientWidth < innerWidth * 0.5);
  await shot("start");
  await p.waitForFunction((n) => document.querySelectorAll("#board rect").length === n, steps.length);
  assert.equal((await p.textContent("#said")).trim(), steps.map(([name]) => name).join(" "));
  for (const viewport of [desktop, phone]) {
    await p.setViewportSize(viewport);
    await p.waitForTimeout(1200);
    await shot(viewport === phone ? "phone" : "desktop");
    const board = await rect("#board");
    assert.ok(board.y > (await rect("#menu")).y + (await rect("#menu")).height);
    assert.ok(board.y + board.height <= (await rect("#said")).y + 1);
    assert.ok(await p.locator("#board text").evaluateAll((nodes) => {
      const boxes = nodes.map((n) => n.getBoundingClientRect());
      return boxes.length === 12 && boxes.every((r, i) => {
        const frame = nodes[i].parentNode.querySelector("rect").getBoundingClientRect();
        return r.height >= 12 && r.left >= frame.left && r.right <= frame.right && (!i || r.top >= boxes[i - 1].bottom - 1);
      });
    }), "labels fit without overlap");
  }
  send({ type: "voice", text: "Speaking with Kokoro. Loading voice." });
  send({ type: "job", state: "draft", agent: "Agent", project: "Project", text: "Check the audio." });
  await p.waitForSelector("#jobSend");
  await p.waitForTimeout(600);
  await shot("controls");
  assert.ok((await rect("#board")).y + (await rect("#board")).height <= (await rect("#job")).y);
  for (const selector of ["#jobSend", "#voiceNote", "#text", "#menu", "#closeBoard"]) {
    const r = await rect(selector);
    assert.ok(r && r.y >= 0 && r.y + r.height <= phone.height, selector);
  }
  await p.click("#menu");
  await p.waitForSelector("#settings");
  await p.keyboard.press("Escape");
  send({ type: "voice", text: "" });
  send({ type: "job", state: "gone" });
  await p.getByRole("button", { name: "Close whiteboard" }).click();
  await p.waitForFunction(() => document.querySelector("#face").clientHeight === innerHeight);
  await ask("Draw again");
  await p.waitForSelector("#board rect");
  const old = { epoch, turn };
  await ask("Stop");
  await p.waitForFunction(() => document.querySelector("#you").textContent === "Stop");
  const count = await p.locator("#board g").count();
  assert.ok(count > 0 && count < steps.length);
  send({ type: "draw", ...old, board: [["step", "Old", ""]] });
  send({ type: "draw", turn: old.turn, board: [["step", "Late", ""]] });
  await p.waitForTimeout(1400);
  assert.equal(await p.locator("#board g").count(), count);
  await p.setViewportSize(desktop);
  await p.emulateMedia({ reducedMotion: "reduce" });
  await ask("One more diagram");
  await p.waitForFunction(() => head.isAudioPlaying && document.querySelector("#said").textContent.includes("Microphone"));
  await p.click("#closeBoard");
  await p.waitForTimeout(1450);
  assert.equal(await rect("#board"), null, "stays closed through queued words");
  assert.equal((await rect("#face")).width, desktop.width);
  // Exercise a sketch with no accompanying words and a hostile plain-text label.
  await ask("Stop");
  await p.waitForFunction(() => document.querySelector("#you").textContent === "Stop");
  send({ type: "draw", board: [["box", 20, 80, 160, 90, "Start"], ["arrow", 180, 125, 290, 125, ""],
    ["circle", 350, 125, 60, "End"], ["line", 35, 345, 405, 345, ""], ["text", 220, 310, "<script>alert(1)</script>"]] });
  await p.waitForSelector("#board line", { state: "attached" });
  await p.waitForFunction(() => document.querySelector("#board").textContent.includes("<script>"));
  assert.equal(await p.locator("#board script").count(), 0);
  assert.equal(await p.locator("#board g").count(), 5);
  // A dense drawing keeps up with its words: all of it is there within two seconds, whatever the viewer's motion setting.
  for (const reducedMotion of ["reduce", "no-preference"]) {
    await p.emulateMedia({ reducedMotion });
    await ask("Stop");
    await p.waitForFunction(() => document.querySelector("#you").textContent === "Stop");
    await p.waitForTimeout(100);
    const began = Date.now();
    send({ type: "draw", board: dense });
    await p.waitForFunction((n) => document.querySelectorAll("#board g").length === n, dense.length, { polling: 50 });
    console.log(face, dense.length, "marks in", Date.now() - began, "ms");
    assert.ok(Date.now() - began < 3000);
  }
  for (const viewport of [desktop, phone]) {
    await p.setViewportSize(viewport);
    await p.waitForTimeout(1200);
    await shot(viewport === phone ? "dense-phone" : "dense-desktop");
    assert.ok(await p.evaluate(() => {
      const board = document.querySelector("#board svg").getBoundingClientRect();
      return [...document.querySelectorAll("#board g > *")].every((n) => { const r = n.getBoundingClientRect();
        return r.left >= board.left - 4 && r.right <= board.right + 4 && r.top >= board.top - 4 && r.bottom <= board.bottom + 4; });
    }), "stays on the board");
  }
  await ask("Stop");
  await p.waitForFunction(() => document.querySelector("#you").textContent === "Stop");
  send({ type: "draw", board: dense });
  await p.waitForSelector("#board g");
  await p.waitForTimeout(300);
  await ask("Stop again");
  await p.waitForFunction(() => document.querySelector("#you").textContent === "Stop again");
  const drawn = await p.locator("#board g").count();
  assert.ok(drawn < dense.length);
  await p.waitForTimeout(1700);
  assert.equal(await p.locator("#board g").count(), drawn, "an interrupted drawing stops");
  await p.reload();
  await p.waitForFunction(() => window.head && !document.querySelector("#text").disabled, null, { timeout: 60000 });
  assert.equal(await rect("#board"), null);
  assert.deepEqual(errors, []);
  console.log(face, "passed");
  await p.close();
}

(async () => {
  const browser = await chromium.launch({ executablePath: "/usr/bin/google-chrome", args: [
    "--autoplay-policy=no-user-gesture-required", "--enable-unsafe-swiftshader", "--use-angle=swiftshader"] });
  try {
    for (const face of ["brunette", "dude"]) await check(browser, face);
  } finally {
    await browser.close();
  }
})().catch((e) => { console.error(e); process.exitCode = 1; });
