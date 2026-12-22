// Microphone failure checks. Usage: node tests/mic.cjs <url> <speech.wav> <silence.wav> <screenshot dir>
const { chromium } = require(process.env.PLAYWRIGHT || "playwright-core");
const [url, wav, silence, dir] = process.argv.slice(2);
let bad = 0;
const check = (name, ok, got) => { if (!ok) bad++; console.log(ok ? "ok  " : "FAIL", name, "|", got); };
async function open(file) {
  const b = await chromium.launch({ executablePath: "/usr/bin/google-chrome", args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
    `--use-file-for-fake-audio-capture=${file}`, "--autoplay-policy=document-user-activation-required", "--enable-unsafe-swiftshader", "--use-angle=swiftshader"] });
  const p = await b.newPage({ viewport: { width: 360, height: 560 } });
  p.on("pageerror", (e) => check("no page errors", false, e.message));
  await p.goto(url); await p.waitForFunction(() => !document.getElementById("mic").disabled, null, { timeout: 40000 });
  return [b, p];
}
(async () => {
  let [b, p] = await open(silence);
  await p.click("#mic");
  await p.waitForFunction(() => document.getElementById("status").textContent.startsWith("No sound"), null, { timeout: 12000 }).catch(() => {});
  check("silent mic is reported", (await p.textContent("#status")).startsWith("No sound"), await p.textContent("#status"));
  await p.screenshot({ path: `${dir}/silent.png` }); await b.close();

  [b, p] = await open(wav);
  await p.evaluate(() => { const m = navigator.mediaDevices, real = m.getUserMedia.bind(m); let n = 0;
    m.getUserMedia = (c) => n++ ? real(c) : Promise.reject(new DOMException("Permission denied", "NotAllowedError")); });
  await p.click("#mic"); await p.waitForTimeout(500);
  check("refusal is explained", (await p.textContent("#said")).includes("blocked") && (await p.textContent("#mic")) === "Start talking", await p.textContent("#said"));
  await p.click("#mic");
  await p.waitForFunction(() => document.getElementById("you").textContent, null, { timeout: 20000 }).catch(() => {});
  check("works after an earlier refusal", Boolean(await p.textContent("#you")), await p.textContent("#you"));
  await p.click("#mic"); await p.waitForTimeout(400); await p.click("#mic"); await p.waitForTimeout(800);
  check("mute then unmute", await p.evaluate(() => document.getElementById("mic").textContent === "Mute"), await p.textContent("#mic"));
  await p.click("#mic");
  await p.evaluate(() => document.getElementById("mics").onchange());
  check("changing device while muted stays muted", (await p.textContent("#mic")) === "Start talking", await p.textContent("#mic"));
  await b.close(); process.exit(bad ? 1 : 0);
})().catch((e) => { console.log("FAIL", e.message); process.exit(1); });
