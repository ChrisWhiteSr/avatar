// Picks each voice model in the settings menu and has a short talk with it. Usage: node tests/voice_models.cjs <url> <screenshot dir> [face] [down]
// With "down" the GPU worker must be unreachable, and Kokoro has to take over and say so.
const { chromium } = require(process.env.PLAYWRIGHT || "playwright-core");
const [url, dir, face = "brunette", down] = process.argv.slice(2);
(async () => {
  const b = await chromium.launch({ executablePath: "/usr/bin/google-chrome", args: ["--autoplay-policy=no-user-gesture-required", "--enable-unsafe-swiftshader", "--use-angle=swiftshader"] });
  const p = await b.newPage({ viewport: { width: 640, height: 900 } });
  let bad = 0, says = [], notes = [], setup; const check = (ok, what) => { console.log(ok ? "ok  " : "FAIL", what); if (!ok) bad++; };
  p.on("pageerror", (e) => check(false, e.message));
  p.on("websocket", (w) => {
    w.on("framereceived", (f) => { const m = JSON.parse(f.payload); if (m.type === "say") says.push(m); if (m.type === "voice") notes.push(m.text); });
    w.on("framesent", (f) => { try { const m = JSON.parse(f.payload); if (m.type === "setup") setup = m; } catch {} });
  });
  const isReady = () => p.waitForFunction(() => window.head && !document.getElementById("text").disabled, null, { timeout: 60000 });
  await p.goto(`${url}/?face=${face}`); await isReady();
  check((await p.inputValue("#speech")) === "kokoro", "Kokoro is the default");
  for (const model of ["kokoro", "chatterbox", "qwen"]) {
    if (model !== "kokoro") {
      await p.click("#menu"); await p.selectOption("#speech", model);
      const voices = await p.$$eval("#voice option", (o) => o.map((x) => x.value));
      check(voices.includes("willow") && voices.includes("dude") && setup.speech === model, `${model} is picked, with voices ${voices}`);
      if (model === "qwen") await p.screenshot({ path: `${dir}/voice-menu.png` });
      await p.keyboard.press("Escape"); await isReady();
      if (down) { await p.waitForSelector("#voiceNote:not([hidden])", { timeout: 15000 }); check(true, `page says: ${await p.textContent("#voiceNote")}`); await p.screenshot({ path: `${dir}/voice-note.png` }); }
      else { await p.waitForTimeout(800); await p.waitForSelector("#voiceNote", { state: "hidden", timeout: 90000 }); check(notes.length < 1 || notes.at(-1) === "", `${model} is loaded. Notes shown: ${notes.filter(Boolean)}`); }
    }
    says = []; notes = [];
    await p.fill("#text", "In one or two sentences, what is this project?"); await p.press("#text", "Enter");
    await p.waitForFunction(() => head.isAudioPlaying, null, { timeout: 60000 });
    await p.waitForFunction(() => document.getElementById("status").textContent.startsWith("Press"), null, { timeout: 90000 });
    check(says.length > 0 && says.every((m) => m.words.length && m.shapes.length && m.wtimes.length === m.words.length), `${model} spoke ${says.length} pieces`);
    check(says.every((m) => { const ms = m.pcm.length * 0.75 / 48; return m.wtimes.every((t, i) => t <= ms && (!i || t >= m.wtimes[i - 1])) && m.shapes.every((s) => s[1] <= ms + 100); }), "word and mouth times fit the sound");
    check(says.some((m) => m.part) === (model !== "kokoro" && !down), down ? "Kokoro stood in" : "the right model spoke");
    const said = (await p.textContent("#said")).trim(), all = says.flatMap((m) => m.words).join(" ");
    check(said === all, `captions match: ${said.slice(0, 70)}`);
    if (!down) check(!notes.some(Boolean), `no fallback ${notes}`);
  }
  says = [];
  await p.fill("#text", "Tell me about this project in five long sentences."); await p.press("#text", "Enter");
  await p.waitForFunction(() => head.isAudioPlaying, null, { timeout: 60000 }); await p.waitForTimeout(700);
  await p.fill("#text", "Stop. Just say okay."); await p.press("#text", "Enter");
  check(!(await p.evaluate(() => head.isAudioPlaying && head.audioPlaylist?.length)), "it stops when interrupted");
  const before = says.at(-1).turn; await p.waitForFunction(() => head.isAudioPlaying, null, { timeout: 60000 });
  check(says.at(-1).turn > before, `the next reply is spoken: ${says.at(-1).words.join(" ")}`);
  await p.reload(); await isReady();
  check((await p.inputValue("#speech")) === "qwen" && setup.speech === "qwen", "the browser remembers the model");
  await b.close(); process.exit(bad ? 1 : 0);
})().catch((e) => { console.log("FAIL", e.message.split("\n")[0]); process.exit(1); });
