import { hideBoard, newAnswer, paint, stopDrawing } from "./board.js";
import { hot, hotIds, pickTopic, showHot, startPicker } from "./projects.js";

const $ = (id) => document.getElementById(id);
const cfg = await (await fetch("config")).json();
const desktop = cfg.panel?.length && !matchMedia("(max-width: 580px) and (pointer: coarse)").matches;
const duo = Boolean(desktop && sessionStorage.duo);
let second, partner, speaker, step, script = "", pending = false;
$("panelRow").hidden = !desktop;
$("duo").checked = duo;
$("second").hidden = !duo;
function openSecond() {
  second = window.open("second.html", "avatarPartner", "popup,width=720,height=800");
  if (!second) notice("Allow pop-ups, then choose Open second window in Settings.");
}
$("second").onclick = openSecond;
$("duo").onchange = () => {
  sessionStorage.duo = duo ? "" : "1";
  if (duo) second?.close();
  else openSecond();
  sessionStorage.listen = micOn ? "1" : "";
  location.reload();
};
document.title = duo ? cfg.name + " · Supporter" : cfg.name;
// ?face=<id> picks a face, then gets out of the way so the menu works as usual.
const asked = new URLSearchParams(location.search).get("face");
if (cfg.faces.some((f) => f.id === asked)) { localStorage.setItem("face", asked); history.replaceState(null, "", location.pathname); }

let ws, head, vad, micOn = false, ready = false, thinking = false, turn = -1, spoken = "", retry = 500, replaced = false;
let ignoreBefore = -1, epoch = 0, lastCue;

const status = (t) => {
  const who = speaker === partner && partner ? cfg.panel[1].name : cfg.name;
  $("status").textContent = duo && speaking() ? who + " · " + t : t;
};
const busy = (h) => Boolean(h?.isSpeaking || h?.speechQueue?.length || h?.isAudioPlaying);
const speaking = () => busy(head) || busy(partner);
const send = (m) => ws?.readyState === 1 && (ws.send(JSON.stringify(m)), true);

function showState() {
  if (replaced || !ready) return;
  if (speaking()) status(micOn && $("barge").checked ? "Speaking. Talk over me to interrupt" : "Speaking");
  else if (thinking) status(thinking === "looking" ? "Looking that up" : "Thinking");
  else if (micSilent()) status(`No sound from ${micName} yet. Say something, or pick another microphone below`);
  else status(micOn ? "Listening" : "Press Start talking, or type");
}
setInterval(showState, 200);

// ---------- face ----------
const FACE_FIX = {
  avaturn: { baseline: { headRotateX: -0.05, eyeBlinkLeft: 0.15, eyeBlinkRight: 0.15 },
    retarget: { Hips: { y: 0.03 }, Spine: { y: 0.02 }, Spine1: { y: 0.02, z: 0.01 }, Spine2: { y: 0.02, z: 0.01 }, Neck: { z: 0.02, y: 0.01 }, Head: { z: 0.02 }, LeftShoulder: { rx: -0.5 }, RightShoulder: { rx: -0.5 }, scaleToHipsLevel: 1 } },
  avatarsdk: { baseline: { headRotateX: -0.04, eyeBlinkLeft: 0.05, eyeBlinkRight: 0.05 },
    retarget: { Neck: { z: -0.01, rx: -0.15 }, Neck1: { z: -0.01, rx: -0.15 }, Neck2: { z: -0.01, rx: -0.15 }, LeftShoulder: { rz: -0.3 }, RightShoulder: { rz: 0.3 }, scaleToEyesLevel: 1, origin: { y: -0.1 } } },
};

async function loadFace(id, head = window.head) {
  const f = cfg.faces.find((x) => x.id === id);
  if (f.kind === "splat") return head.load(`heads/${f.file}`, (p) => status(`Loading the face ${Math.round(100 * p)}%`));
  await head.showAvatar({ url: `vendor/avatars/${f.file}`, body: f.body, avatarMood: "neutral", lipsyncLang: "en", ...FACE_FIX[id] },
    (e) => e.lengthComputable && status(`Loading the face ${Math.round(100 * e.loaded / e.total)}%`));
}

// ---------- server ----------
let retryTimer, lastMessage = 0;
function connect() {
  clearTimeout(retryTimer);
  ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  ws.onopen = async () => { retry = 500; turn = ignoreBefore = -1; if (!(await updated())) setup(); };
  ws.onclose = () => {
    ready = false; hush(); $("text").disabled = true;
    if (replaced) return;
    status("Disconnected. Reconnecting");
    retryTimer = setTimeout(connect, retry); retry = Math.min(retry * 2, 8000);
  };
  ws.onmessage = (e) => { lastMessage = performance.now(); handle(JSON.parse(e.data)); };
}

// An agent may have changed this page. Pick that up, and carry on listening if the microphone was on.
async function updated() {
  const now = await fetch("config").then((r) => r.json()).catch(() => cfg);
  if (now.version === cfg.version) return false;
  sessionStorage.setItem("listen", wantMic ? "1" : "");
  location.reload();
  return true;
}

// Problems are always shown. The words of the conversation only if "Show the words" is on.
function notice(text) { $("said").className = ""; $("said").textContent = text; }
const showWords = () => document.body.classList.toggle("quiet", !$("words").checked);
$("words").checked = localStorage.words === "1";
$("words").onchange = () => { localStorage.words = $("words").checked ? "1" : ""; showWords(); };
showWords();

// ---------- jobs for coding agents ----------
let news = false, quietSince = 0, voiceAt = -1e9;
function showJob(m) {
  $("job").hidden = m.state === "gone";
  $("jobButtons").hidden = m.state !== "draft" && m.state !== "failed";
  $("jobTitle").textContent = { draft: `Send this to ${m.agent}? (${m.project})`, sent: `Sent to ${m.agent}. I'll tell you when it's done.`, failed: "That could not be sent" }[m.state] ?? "";
  $("jobText").textContent = m.text ?? "";
  if (m.state === "sent") setTimeout(() => { if ($("jobButtons").hidden) $("job").hidden = true; }, 6000);
}
$("jobSend").onclick = () => { $("jobButtons").hidden = true; send({ type: "job", send: true }); };
$("jobCancel").onclick = () => send({ type: "job", send: false });
// Pass on news only in a quiet moment, never over someone talking
setInterval(async () => {
  if (!ready || pending || thinking || speaking() || performance.now() - voiceAt < 1500) { quietSince = performance.now(); return; }
  if (!news || performance.now() - quietSince < 2000) return;
  news = false;
  if (!(await updated())) send({ type: "news" });
}, 500);

// Says when Kokoro is standing in for the chosen voice model
function voiceNote(text) { $("voiceNote").textContent = text; $("voiceNote").hidden = !text; }
const speechModel = () => cfg.voiceModels?.length ? $("speech").value : "kokoro";

function setup(fresh = false) {
  pending = false; ready = false; hush(); hideBoard(); voiceNote(""); $("text").disabled = true;
  status(fresh ? "Starting over" : "Reading up on the project");
  send({ type: "setup", duo, epoch: ++epoch, hot: hotIds(), model: cfg.models ? $("model").value : undefined, face: $("faces").value,
    voice: localStorage.getItem(`voice:${$("faces").value}`) ?? undefined,
    speech: speechModel(), designed: localStorage.getItem(`designed:${$("faces").value}`) ?? undefined, fresh });
}

function handle(m) {
  // Older servers omit epoch. New servers echo it even before the first audio.
  if (replaced) return;
  if (m.type !== "replaced" && m.epoch != null && m.epoch !== epoch) return;
  if (m.type === "ready") { ready = true; $("text").disabled = false; $("mic").disabled = micBusy; }
  else if (m.type === "you") { pending = false; turn = m.turn ?? turn; lastCue = null; newAnswer(); head.stopSpeaking(); $("you").textContent = m.text; $("said").textContent = spoken = ""; thinking = true; }
  else if (m.type === "candidate") send({ type: "candidate", text: m.text, heard: spoken });
  else if (m.type === "ignored") pending = false;
  else if (m.type === "accepted") {
    pending = false;
    interrupt();
    send({ type: "text", text: m.text });
    thinking = true;
  }
  else if (m.type === "speaker") {
    speaker = m.index && partner?.armature ? partner : head;
    step = m.step;
    spoken = script = "";
    $("said").textContent = "";
    console.info("speaker", m.name);
  }
  else if (m.type === "drain") {
    const check = () => {
      if (m.epoch !== epoch || m.turn !== turn || step !== m.step) return;
      if (speaking()) return setTimeout(check, 30);
      send({ type: "played", turn, step, heard: script.trim() }); // all of it: the last words may not have reached the subtitles yet
      console.info("played", step);
      spoken = "";
    };
    check();
  }
  else if (m.type === "hot") showHot(m);
  else if (m.type === "news") news = true;
  else if (m.type === "job") showJob(m);
  else if (m.type === "notice") notice(m.text);
  else if (m.type === "voice") voiceNote(m.text);
  else if (m.type === "looking") thinking = "looking";
  else if (m.type === "nothing") thinking = false;
  else if (m.type === "draw" && m.turn === turn && turn > ignoreBefore) {
    // A trailing sketch mustn't overtake the last queued sentence.
    if (lastCue) lastCue.push(...m.board);
    else paint(m.board);
  }
  else if (m.type === "say") {
    if (m.turn <= ignoreBefore || m.turn !== turn) return;
    const cue = m.board ?? [];
    if (m.words.length) lastCue = cue;
    script += m.words.map((w) => " " + w).join("");
    const audioEpoch = epoch;
    const pcm = Uint8Array.from(atob(m.pcm), (c) => c.charCodeAt(0)).buffer;
    (speaker ?? head).speakAudio({ audio: [pcm], words: m.words, wtimes: m.wtimes, wdurations: m.wdurations, shapes: m.shapes }, { isRaw: m.part }, // parts of one sentence follow each other without a pause
      (w) => {
        if (audioEpoch !== epoch || m.turn !== turn) return;
        if (lastCue === cue) lastCue = null;
        if (cue.length) paint(cue.splice(0));
        spoken += w; $("said").className = "speech";
        $("said").replaceChildren(Object.assign(document.createElement("span"), { textContent: spoken }));
      });
  }
  else if (m.type === "done") { thinking = false; console.info("timings", JSON.stringify(m.times)); }
  else if (m.type === "error") { pending = false; thinking = false; notice(m.text); ready = true; $("text").disabled = false; $("mic").disabled = micBusy; }
  else if (m.type === "replaced") { replaced = true; hush(); stopMic(); $("text").disabled = $("mic").disabled = true; status("Open in another tab. Reload to use it here"); ws.close(); }
}

function hush() {
  stopDrawing();
  ignoreBefore = Math.max(ignoreBefore, turn);
  partner?.stopSpeaking(); head?.stopSpeaking(); thinking = false;
}

// Two voices on the speakers: is that the user, or the microphone hearing an avatar? Turn the avatars
// down. Their own sound goes away with that, a person's doesn't.
let duckedAt = 0, voiceFor = 0, frameAt = 0;
function duck(on) {
  if (on === Boolean(duckedAt)) return;
  duckedAt = on ? performance.now() : 0;
  voiceFor = 0;
  for (const h of [head, partner]) h?.setMixerGain(on ? 0.05 : 1, null, on ? 0.05 : 0.2);
}
function stillTalking(p) {
  const now = performance.now(), gap = Math.min(100, now - frameAt);
  frameAt = now;
  if (!duckedAt || now - duckedAt < 350) return; // the room and the detector need a moment
  voiceFor = p > 0.6 ? voiceFor + gap : 0;
  if (voiceFor > 300) { interrupt(); duck(false); }
}

function interrupt() {
  if (!speaking() && !thinking) return;
  hush();
  send({ type: "interrupt", epoch: ++epoch, heard: spoken.trim() });
}

// ---------- microphone ----------
let micBusy = false, wantMic = false, lastFrame = 0, shownAt = 0, source = null, stream = null, meter = null, micName = "", micSince = 0, heardAny = false, peak = 0, topProb = 0;
const report = (event, extra = {}) => send({ type: "mic", event, ...extra });

const MIC_ERRORS = {
  NotAllowedError: "The browser blocked the microphone. Allow it from the icon in the address bar, then press Start talking again. If the computer itself blocks it, check its microphone privacy settings.",
  NotFoundError: "No microphone found. Plug one in or turn it on, then try again.",
  NotReadableError: "Another app is using the microphone. Close it, then try again.",
};

async function openMic() {
  if (!navigator.mediaDevices?.getUserMedia) throw new Error("this browser or window can't use a microphone here. Open the https address in Chrome or Edge.");
  const want = { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true };
  const id = localStorage.getItem("mic");
  try { return await navigator.mediaDevices.getUserMedia({ audio: id ? { ...want, deviceId: { exact: id } } : want }); }
  catch (e) {
    if (!id || !["OverconstrainedError", "NotFoundError"].includes(e.name)) throw e;
    localStorage.removeItem("mic"); // the saved microphone is gone, so use the default
    return navigator.mediaDevices.getUserMedia({ audio: want });
  }
}

async function listMics() {
  const mics = (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "audioinput" && d.deviceId);
  $("mics").replaceChildren(...mics.map((d, i) => new Option(d.label || `Microphone ${i + 1}`, d.deviceId)));
  $("mics").value = stream.getAudioTracks()[0].getSettings().deviceId ?? "";
  $("microw").hidden = false;
}

function watchLevel() {
  meter?.disconnect();
  source?.disconnect();
  source = head.audioCtx.createMediaStreamSource(stream);
  meter = head.audioCtx.createAnalyser(); meter.fftSize = 1024; source.connect(meter);
  micSince = performance.now(); heardAny = false; peak = 0;
}
const samples = new Float32Array(1024);
setInterval(() => {
  if (!micOn || !meter) { $("level").value = 0; return; }
  meter.getFloatTimeDomainData(samples);
  const loud = Math.sqrt(samples.reduce((a, x) => a + x * x, 0) / samples.length);
  peak = Math.max(peak, loud);
  if (loud > 0.0015) heardAny = true;
  $("level").value = Math.min(1, Math.sqrt(loud) * 2);
}, 80);
const micSilent = () => micOn && !heardAny && performance.now() - micSince > 6000;
setInterval(() => { if (micOn) { report("level", { peak: +peak.toFixed(4), speech: +topProb.toFixed(2), audio: head.audioCtx.state }); peak = topProb = 0; keepAwake(); } }, 10000);

async function startMic() {
  if (replaced || micBusy) return;
  micBusy = $("mics").disabled = $("mic").disabled = true;
  try {
    await head.audioCtx.resume();
    stream = await openMic();
    if (replaced) return;
    micName = stream.getAudioTracks()[0].label || "the microphone";
    stream.getAudioTracks()[0].onended = () => {
      if (!micOn) return;
      if (document.hidden || performance.now() - shownAt < 3000) { stopMic(); wake(); return; } // the phone was locked, not unplugged
      wantMic = false; stopMic(); notice(`${micName} was disconnected.`); report("ended");
    };
    if (!vad) {
      vad = await window.vad.MicVAD.new({
        model: "v5", baseAssetPath: "vendor/vad/", onnxWASMBasePath: new URL("vendor/vad/", location.href).href,
        audioContext: head.audioCtx, startOnLoad: false, redemptionMs: 650, minSpeechMs: 250, preSpeechPadMs: 300,
        getStream: async () => stream, resumeStream: async () => stream,
        onFrameProcessed: (p) => { lastFrame = performance.now(); topProb = Math.max(topProb, p.isSpeech); if (p.isSpeech > 0.5) voiceAt = performance.now(); if (duo) stillTalking(p.isSpeech); },
        onSpeechRealStart: () => { if ($("barge").checked) duo ? speaking() && duck(true) : interrupt(); },
        onVADMisfire: () => duck(false),
        onSpeechEnd: (a) => {
          duck(false);
          if (!micOn || !ready || ws?.readyState !== 1 || (speaking() && !$("barge").checked)) return;
          const out = new Int16Array(a.length);
          for (let i = 0; i < a.length; i++) out[i] = Math.max(-1, Math.min(1, a[i])) * 32767;
          if (duo) pending = true; else thinking = true;
          ws.send(out.buffer);
        },
      });
    }
    if (replaced) return;
    await vad.start();
    if (replaced) return;
    if (stream.getAudioTracks()[0].readyState === "ended") throw new Error("Microphone disconnected during startup");
    if (!vad.listening) throw new Error(vad.errored || "speech detection did not start");
    watchLevel();
    micOn = wantMic = true; $("said").textContent = ""; keepAwake();
    $("mic").textContent = "Mute"; $("mic").setAttribute("aria-pressed", "true");
    report("on", { name: micName, audio: head.audioCtx.state, rate: head.audioCtx.sampleRate });
    await listMics().catch((e) => console.warn("device list", e));
  } catch (e) {
    console.warn("microphone:", e.name, e.message);
    report("failed", { name: e.name, detail: e.message, browser: navigator.userAgent });
    await stopMic();
    vad = null; // a failed detector can't be restarted, so build a new one next time
    notice(MIC_ERRORS[e.name] || `Microphone problem: ${e.message}`);
  } finally {
    if (replaced) await stopMic();
    micBusy = $("mics").disabled = $("mic").disabled = replaced;
  }
}
async function stopMic() {
  micOn = false; keepAwake(); $("mic").textContent = "Start talking"; $("mic").setAttribute("aria-pressed", "false");
  micBusy = $("mics").disabled = $("mic").disabled = true;
  const old = stream;
  stream = null;
  source?.disconnect(); source = null;
  meter?.disconnect(); meter = null;
  old?.getTracks().forEach((t) => t.stop());
  try { await vad?.pause(); }
  catch (e) { console.warn("microphone pause", e); vad = null; }
  micBusy = $("mics").disabled = $("mic").disabled = replaced;
}
$("mics").onchange = async () => { localStorage.setItem("mic", $("mics").value); if (micOn) { await stopMic(); await startMic(); } };

// ---------- a phone that goes dark ----------
// Keep the screen on while listening. Browsers drop the lock whenever the page is hidden, and may refuse it.
let screenLock = null, lockAsked = false;
async function keepAwake() {
  if (!micOn || document.hidden) { screenLock?.release().catch(() => {}); screenLock = null; return; }
  if (lockAsked || (screenLock && !screenLock.released) || !navigator.wakeLock) return;
  lockAsked = true;
  try { screenLock = await navigator.wakeLock.request("screen"); } catch { /* no lock, for instance on low battery */ }
  lockAsked = false;
  if (!micOn) keepAwake();
}

const pause = (ms) => new Promise((r) => setTimeout(r, ms));
// Locking a phone can stop the sound, the microphone and the connection, each on its own. Bring back what stopped.
let waking = false;
async function wake() {
  if (document.hidden || replaced || waking || !head) return;
  waking = true;
  try {
    keepAwake();
    checkConnection();
    const running = () => head.audioCtx.state === "running";
    const resume = () => Promise.race([head.audioCtx.resume().catch(() => {}), pause(1000)]);
    if (!running()) await resume();
    if (!wantMic) return;
    if (!running()) { // some phones only allow sound again after a touch
      notice("Tap the screen to carry on.");
      addEventListener("pointerup", async (e) => { if (e.target.closest("#mic")) return; await resume(); if (running()) { notice(""); wake(); } }, { once: true });
      return;
    }
    const since = performance.now();
    if (micOn) await pause(1200);
    for (let i = 0; i < 3 && wantMic && !document.hidden; i++) {
      const track = stream?.getAudioTracks()[0];
      if (micOn && track?.readyState === "live" && !track.muted && lastFrame > since) return;
      while (micBusy) await pause(50);
      await stopMic();
      await startMic();
      report("recovered", { try: i + 1, on: micOn });
      await pause(1200);
    }
  } finally { waking = false; }
}
// After a long sleep the connection can look open and be dead.
async function checkConnection() {
  if (ws?.readyState === 3) return connect();
  if (ws?.readyState !== 1) return;
  const old = ws, asked = performance.now();
  send({ type: "ping" });
  await pause(4000);
  if (ws !== old || old.readyState !== 1 || lastMessage > asked || document.hidden) return;
  old.onclose = old.onmessage = null;
  old.close();
  ready = false; hush(); $("text").disabled = true;
  connect();
}

// ---------- controls ----------
// The Dude's renderer moves its camera with W, A, S and D, and would swallow them while you type
document.addEventListener("keydown", (e) => e.stopPropagation());
const fill = (el, items, key, fallback) => {
  el.append(...items.map((x) => new Option(x.label, x.id)));
  const saved = localStorage.getItem(key);
  if (items.some((x) => x.id === saved)) el.value = saved;
  else if (fallback) el.value = fallback;
};
startPicker(cfg, send, notice);
if (cfg.models) {
  const picker = $("model");
  const saved = localStorage.getItem("avatarModel");
  for (const [prefix, label] of [["claude-", "Claude"], ["chatgpt/", "ChatGPT"], ["google/", "Google"]]) {
    const group = document.createElement("optgroup");
    group.label = label;
    for (const item of cfg.models.filter(m => m.id.startsWith(prefix))) {
      group.append(new Option(item.label, item.id));
    }
    if (group.children.length) picker.append(group);
  }
  picker.value = cfg.models.some(m => m.id === saved) ? saved : cfg.defaultModel;
  $("modelRow").hidden = false;
  picker.onchange = () => {
    localStorage.setItem("avatarModel", picker.value);
    $("you").textContent = $("said").textContent = "";
    setup();
  };
}
fill($("faces"), cfg.faces, "face");
if (duo) {
  $("faces").value = cfg.panel[0].face;
  $("faces").disabled = $("voice").disabled = true;
  $("voiceRow").style.display = "none";
  $("second").textContent = "Open second window · " + cfg.panel[1].name;
  $("duo").parentElement.append(" · " + cfg.name + " here");
}

if (cfg.voiceModels?.length) {
  fill($("speech"), cfg.voiceModels, "voiceModel", "kokoro");
  $("speechRow").hidden = false;
  $("speech").onchange = () => { localStorage.setItem("voiceModel", $("speech").value); syncVoice(); setup(); };
}

// Kokoro has its own voices. The other models share a set of invented ones. Each face remembers one of both.
function syncVoice() {
  const face = cfg.faces.find((f) => f.id === $("faces").value), picker = $("voice"), kokoro = speechModel() === "kokoro";
  const voices = kokoro ? cfg.voices ?? [] : cfg.designedVoices, key = `${kokoro ? "voice" : "designed"}:${face.id}`;
  const usual = kokoro ? (face.voice === "am_michael" ? "stock" : "") : face.designed ?? voices[0]?.id;
  $("voiceRow").hidden = !voices.length;
  picker.replaceChildren();
  if (!usual) picker.add(new Option("Face default", ""));
  for (const v of voices) picker.add(Object.assign(new Option(v.id === "stock" ? "Michael" : v.label, v.id), { title: v.note }));
  const saved = localStorage.getItem(key);
  picker.value = voices.some((v) => v.id === saved) ? saved : usual;
  picker.onchange = () => {
    if (picker.value) localStorage.setItem(key, picker.value);
    else localStorage.removeItem(key);
    setup();
  };
}
syncVoice();
// A voice picked on the page with the samples, in another tab, is used from the next sentence on
addEventListener("storage", (e) => {
  if (e.key !== "voiceModel" && !/^(voice|designed):/.test(e.key ?? "")) return;
  if (cfg.voiceModels?.some((m) => m.id === localStorage.getItem("voiceModel"))) $("speech").value = localStorage.getItem("voiceModel");
  syncVoice(); setup();
});

$("mic").onclick = () => { wantMic = !micOn; micOn ? stopMic() : startMic(); };
$("form").onsubmit = (e) => {
  e.preventDefault(); head.audioCtx.resume();
  const text = $("text").value.trim();
  if (!ready || !text) return;
  interrupt();
  if (send({ type: "text", text })) { thinking = true; $("text").value = ""; }
};
$("project").onchange = () => { if (!pickTopic($("project").value)) return; $("you").textContent = $("said").textContent = ""; setup(); };
$("faces").onchange = async () => {
  localStorage.setItem("face", $("faces").value); hush(); syncVoice();
  if (kind() !== faceKind) return location.reload(); // the two kinds of face use different renderers
  await loadFace($("faces").value); setup();
};
$("fresh").onclick = () => { $("settings").hidePopover(); $("you").textContent = $("said").textContent = ""; setup(true); };

// ---------- past conversations ----------
const el = (tag, text, cls = "") => Object.assign(document.createElement(tag), { textContent: text, className: cls });
const ask = (path, q) => fetch(`${path}?${new URLSearchParams(q)}`, { cache: "no-store" }).then((r) => { if (!r.ok) throw new Error(r.status); return r; });
const modelName = (id) => cfg.models?.find((m) => m.id === id)?.label ?? id;
async function listTalks() {
  $("talksBack").hidden = true;
  $("talksTitle").textContent = `Past conversations: ${hot.map((p) => p.label).join(", ") || "no project"}`;
  $("talksBody").replaceChildren();
  try {
    const all = hotIds().length ? await (await ask("transcripts", hotIds().map((id) => ["project", id]))).json() : [];
    $("talksBody").replaceChildren(...all.map((t) => {
      const b = el("button", "", "talk");
      b.type = "button";
      b.append(el("b", t.first || "No words yet"), el("span", `${t.date}, ${modelName(t.model)}`));
      b.onclick = () => openTalk(t);
      return b;
    }));
    if (!all.length) $("talksBody").append(el("p", "Nothing saved for this choice of projects yet. Conversations appear here as soon as you start talking."));
  } catch { $("talksBody").replaceChildren(el("p", "Could not load the conversations. Try again.")); }
}
async function openTalk(t) {
  try {
    const text = await (await ask("transcript", { project: t.place, name: t.name })).text();
    $("talksBack").hidden = false;
    $("talksTitle").textContent = `${t.date}, ${modelName(t.model)}`;
    // Only plain text goes on the page, never HTML from the file
    const parts = text.split(/^## /m).slice(1).map((s) => {
      const cut = s.indexOf("\n"), box = el("section", "");
      box.append(el("h3", s.slice(0, cut)), el("p", s.slice(cut).trim()));
      return box;
    });
    $("talksBody").replaceChildren(...parts);
    $("talksBody").scrollTop = 0;
  } catch { $("talksBody").replaceChildren(el("p", "Could not open that conversation. Try again.")); }
}
$("past").onclick = () => { $("settings").hidePopover(); $("talks").showModal(); listTalks(); };
$("talksBack").onclick = listTalks;
$("talksClose").onclick = () => $("talks").close();
document.addEventListener("visibilitychange", () => {
  // TalkingHead.stop also stops the sound, and with two faces this page may be covered while both carry on
  if (document.hidden) { keepAwake(); if (!duo && !speaking()) head?.stop(); }
  else { shownAt = performance.now(); head?.start(); wake(); }
});

const kind = () => cfg.faces.find((f) => f.id === $("faces").value).kind;
const faceKind = kind();
try {
  if (faceKind === "splat") {
    const { SplatHead } = await import("./splat-head.js");
    $("face").classList.add("splat");
    head = new SplatHead($("face"), () => speaking() ? "Responding" : thinking ? "Thinking" : micOn ? "Listening" : "Idle");
  } else {
    const { TalkingHead } = await import("talkinghead");
    head = new TalkingHead($("face"), {
      ttsEndpoint: "none", lipsyncModules: ["en"], lipsyncLang: "en", pcmSampleRate: 24000, cameraView: "upper",
      cameraRotateEnable: false, modelPixelRatio: Math.min(devicePixelRatio, 2),
      avatarIdleEyeContact: 0.6, avatarSpeakingEyeContact: 0.8,
    });
  }
  window.head = head;
  if (faceKind !== "splat") {
    // Frame the face above the buttons, but draw down to the bottom of the page so the body is never cut off in mid-air
    const frame = () => {
      const w = $("face").clientWidth, full = $("face").clientHeight, h = full - 180;
      if (!w || h <= 0) return;
      head.camera.zoom = h / full;
      head.camera.setViewOffset(w, full, 0, 90, w, full);
    };
    new ResizeObserver(frame).observe($("face"));
  }
  await loadFace($("faces").value);
} catch (e) {
  console.error(e); status(`Could not load the face: ${e.message}`); throw e;
}
if (duo) {
  // Keep both players in this page. Only the canvas moves to the other screen.
  const box = document.createElement("div");
  box.style.cssText = "position:fixed;inset:0;pointer-events:none";
  const { TalkingHead } = await import("talkinghead");
  setTimeout(() => {
    if (!second || second.closed) notice("Choose Open second window in Settings and allow pop-ups.");
  }, 2000);
  window.attachFace = async (win) => {
    second = win;
    const role = cfg.panel[1], doc = win.document;
    doc.title = doc.querySelector("header").textContent = role.name + " · Skeptic";
    doc.getElementById("face").append(box);
    if (!partner) {
      partner = window.partner = new TalkingHead(box, {
        audioCtx: head.audioCtx, ttsEndpoint: "none", lipsyncModules: ["en"], lipsyncLang: "en",
        pcmSampleRate: 24000, cameraView: "upper", cameraRotateEnable: false,
      });
      try { await loadFace(role.face, partner); }
      catch { partner = null; notice("Could not load the second face. Reopen it in Settings."); return; }
    }
    partner.start();
    partner.onResize();
    // Chrome can pause animation frames in a covered opener. Drive both subtitle
    // clocks from the visible window until the main page gets frames again.
    function tick() {
      if (win.closed || win !== second || win.document !== doc) return;
      for (const h of [head, partner]) {
        if (h.animate && h.isRunning && performance.now() - h.animTimeLast > 100) {
          cancelAnimationFrame(h._raf);
          h.animate(performance.now());
        }
      }
      win.requestAnimationFrame(tick);
    }
    win.requestAnimationFrame(tick);
  };
}
connect();
if (sessionStorage.getItem("listen")) {
  sessionStorage.removeItem("listen");
  // Browsers may refuse sound until a click, so only carry on if it starts by itself
  await Promise.race([head.audioCtx.resume(), new Promise((r) => setTimeout(r, 1000))]);
  if (head.audioCtx.state === "running") startMic(); else notice("I've been updated. Press Start talking to carry on.");
}
