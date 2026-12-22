// End to end check with a fake microphone. Usage: node tests/e2e.cjs <url> <speech.wav> <screenshot dir>
const { chromium } = require(process.env.PLAYWRIGHT || "playwright-core");
const [url, wav, dir] = process.argv.slice(2);
(async () => {
  const b = await chromium.launch({ executablePath: "/usr/bin/google-chrome", args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
    `--use-file-for-fake-audio-capture=${wav}%noloop`, "--autoplay-policy=no-user-gesture-required", "--enable-unsafe-swiftshader", "--use-angle=swiftshader"] });
  const p = await b.newPage({ viewport: { width: 640, height: 560 } });
  global.page = p;
  const t0 = Date.now(), at = () => ((Date.now() - t0) / 1000).toFixed(1) + "s";
  let bad = 0;
  p.on("console", (m) => { if (m.type() === "error" || m.text().startsWith("timings")) console.log(at(), m.type(), m.text()); if (m.type() === "error") bad++; });
  p.on("pageerror", (e) => { bad++; console.log(at(), "PAGEERROR", e.message); });
  await p.goto(url);
  await p.waitForFunction(() => !document.getElementById("mic").disabled, null, { timeout: 45000 });
  console.log(at(), "ready"); await p.screenshot({ path: `${dir}/ready.png` });
  await p.click("#mic");
  await p.waitForFunction(() => document.getElementById("you").textContent, null, { timeout: 30000 });
  console.log(at(), "heard:", await p.textContent("#you"));
  await p.waitForFunction(() => head.isAudioPlaying && document.getElementById("said").textContent.length > 15, null, { timeout: 30000 });
  let mouth = 0;
  for (let i = 0; i < 12; i++) { mouth = Math.max(mouth, await p.evaluate(() => Math.max(...Object.entries(head.mtAvatar).filter(([k]) => k.startsWith("viseme_") && k !== "viseme_sil").map(([, v]) => v.applied || 0)))); await p.waitForTimeout(60); }
  console.log(at(), "speaking, peak mouth movement", mouth.toFixed(2)); await p.screenshot({ path: `${dir}/speaking.png` });
  // Interrupt with a typed message, then check the reply knows it was cut off.
  await p.fill("#text", "Hold on. Were you just cut off? Start with yes or no."); await p.press("#text", "Enter");
  const quiet = await p.evaluate(() => !head.isAudioPlaying); console.log(at(), "went quiet on interrupt:", quiet);
  await p.waitForFunction(() => document.getElementById("you").textContent.startsWith("Hold on"), null, { timeout: 15000 });
  await p.waitForFunction(() => document.getElementById("status").textContent === "Listening" && document.getElementById("said").textContent, null, { timeout: 30000 });
  console.log(at(), "reply:", await p.textContent("#said"));
  await p.setViewportSize({ width: 390, height: 780 }); await p.waitForTimeout(700); await p.screenshot({ path: `${dir}/phone.png` });
  await b.close(); process.exit(bad || !quiet || mouth < 0.1 ? 1 : 0);
})().catch(async (e) => { console.log("FAIL", e.message.split("\n")[0], await page.evaluate(() => [status.textContent, document.getElementById("status").textContent, said.textContent, head.isSpeaking, head.isAudioPlaying, head.speechQueue.length]).catch(() => "")); process.exit(1); });
