// A photo-real Gaussian head (built with LAM). It offers the parts of TalkingHead that app.js uses.
import { GaussianSplatRenderer } from "./vendor/lam/gaussian-splat-renderer-for-lam.module.js";

const both = (name, v) => ({ [`${name}Left`]: v, [`${name}Right`]: v });
// How each speech sound shapes the face, in ARKit blendshapes.
const SHAPES = {
  aa: { jawOpen: 0.36, ...both("mouthLowerDown", 0.25), ...both("mouthUpperUp", 0.12) },
  E: { jawOpen: 0.22, ...both("mouthStretch", 0.3), ...both("mouthLowerDown", 0.2), ...both("mouthSmile", 0.12) },
  I: { jawOpen: 0.15, ...both("mouthStretch", 0.32), ...both("mouthLowerDown", 0.2), ...both("mouthSmile", 0.18) },
  O: { jawOpen: 0.24, mouthFunnel: 0.32, mouthPucker: 0.16 },
  U: { jawOpen: 0.13, mouthPucker: 0.42, mouthFunnel: 0.2 },
  PP: { ...both("mouthPress", 0.32), mouthRollLower: 0.14, mouthRollUpper: 0.08 },
  FF: { jawOpen: 0.06, mouthRollLower: 0.32, ...both("mouthUpperUp", 0.16) },
  TH: { jawOpen: 0.15, ...both("mouthLowerDown", 0.25) },
  SS: { jawOpen: 0.07, ...both("mouthStretch", 0.3), ...both("mouthLowerDown", 0.24), ...both("mouthUpperUp", 0.12) },
  DD: { jawOpen: 0.16, ...both("mouthLowerDown", 0.25), ...both("mouthUpperUp", 0.12) },
  nn: { jawOpen: 0.15, ...both("mouthLowerDown", 0.2), ...both("mouthUpperUp", 0.1) },
  kk: { jawOpen: 0.17, ...both("mouthLowerDown", 0.18), ...both("mouthStretch", 0.12) },
  RR: { jawOpen: 0.16, mouthFunnel: 0.22, mouthPucker: 0.16 },
  CH: { jawOpen: 0.11, mouthFunnel: 0.28, mouthPucker: 0.12 },
};
const NAMES = ["browDown", "browOuterUp", "cheekSquint", "eyeBlink", "eyeLookDown", "eyeLookIn", "eyeLookOut", "eyeLookUp", "eyeSquint", "eyeWide",
  "mouthDimple", "mouthFrown", "mouthLowerDown", "mouthPress", "mouthSmile", "mouthStretch", "mouthUpperUp", "noseSneer"].flatMap((n) => [`${n}Left`, `${n}Right`])
  .concat(["browInnerUp", "cheekPuff", "jawForward", "jawLeft", "jawOpen", "jawRight", "mouthClose", "mouthFunnel", "mouthLeft", "mouthPucker", "mouthRight",
    "mouthRollLower", "mouthRollUpper", "mouthShrugLower", "mouthShrugUpper", "tongueOut"]);
const MOVING = [...new Set(Object.values(SHAPES).flatMap(Object.keys))];
const LEAD = 60; // milliseconds
const ease = (x) => x * x * (3 - 2 * x);
const rand = (a, b) => a + Math.random() * (b - a);

export class SplatHead {
  constructor(el, getState) {
    this.el = el;
    this.getState = getState; // Idle, Listening, Thinking or Responding: picks the body movement
    this.audioCtx = new AudioContext({ sampleRate: 24000 });
    this.clips = [];
    this.pose = {};
    this.nextBlink = 2;
    this.brow = this.browGoal = 0;
    this.gaze = { x: 0, y: 0, at: 0 };
    setInterval(() => this.captions(), 50);
  }

  async load(url, onProgress) {
    await new Promise((done, fail) => {
      GaussianSplatRenderer.getInstance(this.el, url, {
        getChatState: () => this.getState(), getExpressionData: () => this.expression(),
        downloadProgress: onProgress, loadProgress: (p) => p === 1 && done(),
      }).then((r) => {
        if (!r) return fail(new Error("the 3D head did not load"));
        this.renderer = r;
        const { viewer } = r;
        viewer.sceneRevealMode = 2; // show at once; the default fade takes half a minute on slow machines
        if (viewer.controls) viewer.controls.enabled = false;
        this.frame();
        const watch = new ResizeObserver(() => this.frame());
        for (const e of [this.el, document.querySelector("footer")]) watch.observe(e);
      }, fail);
    });
  }

  // Fill the space above the bottom buttons, so they never cover him. The menu button is off in the corner. Captions sit on his chest. Narrow screens zoom less so his hair fits.
  // Magnify rather than move the camera: seen from closer or lower, hidden parts of his hair show through his forehead.
  frame() {
    this.el.style.bottom = `${document.querySelector("footer").offsetHeight}px`;
    const { camera, controls } = this.renderer.viewer, w = this.el.clientWidth, h = this.el.clientHeight;
    if (!w || !h) return;
    camera.position.set(0, 1.705, 0.56);
    camera.lookAt(0, 1.705, 0);
    controls?.target.set(0, 1.705, 0);
    camera.zoom = 1.4 * Math.min(1, w / h / 0.68);
    camera.setViewOffset(w, h, 0, h * 0.225, w, h); // slide the picture up
  }

  get isAudioPlaying() { return this.clips.some((c) => c.end > this.audioCtx.currentTime); }
  get isSpeaking() { return this.isAudioPlaying; }
  start() {}
  stop() {}

  speakAudio({ audio, words, wtimes, shapes = [] }, _opt, onWord) {
    const ctx = this.audioCtx, pcm = new Int16Array(audio[0]);
    if (!pcm.length) return;
    if (ctx.state === "suspended") ctx.resume();
    const buffer = ctx.createBuffer(1, pcm.length, 24000), out = buffer.getChannelData(0);
    for (let i = 0; i < pcm.length; i++) out[i] = pcm[i] / 32768;
    const node = ctx.createBufferSource();
    node.buffer = buffer; node.connect(ctx.destination);
    const start = Math.max(ctx.currentTime + 0.03, ...this.clips.map((c) => c.end));
    // Loud syllables open the mouth wider than quiet ones.
    const step = 480, loud = Array.from({ length: Math.ceil(out.length / step) }, (_, k) => Math.sqrt(out.subarray(k * step, (k + 1) * step).reduce((a, x) => a + x * x, 0) / step));
    const top = Math.max(0.02, ...loud);
    const sounds = shapes.map(([name, from, to]) => {
      const part = loud.slice(Math.max(0, Math.floor(from / 20)), Math.ceil(to / 20) + 1);
      return { name, shape: SHAPES[name], from, to, open: 0.55 + 0.45 * Math.min(1, Math.max(0, ...part) / top / 0.8) };
    });
    node.start(start);
    this.clips.push({ start, end: start + buffer.duration, node, sounds, loud, words: words.map((w, i) => ({ w, at: wtimes[i] })), onWord });
    this.browGoal = rand(0, 0.35);
  }

  stopSpeaking() {
    for (const c of this.clips) { c.node.stop(); c.node.disconnect(); }
    this.clips = [];
  }

  captions() {
    const now = this.audioCtx.currentTime;
    for (const c of [...this.clips]) while (c.words.length && (now - c.start) * 1000 >= c.words[0].at) c.onWord?.(` ${c.words.shift().w}`);
    this.clips = this.clips.filter((c) => c.end > now || c.words.length);
  }

  // Called every frame. The renderer edits what it is given, so always return a new object.
  expression() {
    const x = Object.fromEntries(NAMES.map((n) => [n, 0])), t = performance.now() / 1000;
    const heard = this.audioCtx.currentTime - (this.audioCtx.outputLatency || 0);
    const aim = {};
    let lipsShut = false;
    for (const c of this.clips) {
      const ms = (heard - c.start) * 1000 + LEAD; // lips move slightly before the sound
      // Start closing for P, B and M a little early, so the lips can meet in time without snapping shut
      const s = c.sounds.find((q) => q.name === "PP" && ms >= q.from - 45 && ms < q.to) ?? c.sounds.find((q) => ms >= q.from && ms < q.to);
      if (!s) continue;
      // Close smoothly when a held final phoneme trails into silence.
      const k0 = Math.max(0, Math.floor((ms - LEAD) / 20));
      const local = Math.max(0, ...c.loud.slice(Math.max(0, k0 - 1), k0 + 4));
      const voice = s.name === "PP" ? 1 : Math.min(1, local / 0.008);
      for (const [k, v] of Object.entries(s.shape)) aim[k] = v * voice * (k === "jawOpen" || k.startsWith("mouthLower") || k.startsWith("mouthUpper") ? s.open : 1);
      lipsShut = s.name === "PP";
    }
    // Ease towards each shape. Jaws are heavy and slow, lips are quicker, and P, B and M have to close in time.
    const dt = Math.min(0.1, t - (this.last ?? t));
    this.last = t;
    for (const k of MOVING) {
      const pace = lipsShut ? 0.03 : k === "jawOpen" ? 0.065 : 0.045;
      this.pose[k] = (this.pose[k] ?? 0) + ((aim[k] ?? 0) - (this.pose[k] ?? 0)) * (1 - Math.exp(-dt / pace));
      x[k] = this.pose[k];
    }

    if (t > this.nextBlink + 0.2) this.nextBlink = t + rand(2, 5.5);
    const b = (t - this.nextBlink) / 0.2;
    const blink = b > 0 && b < 1 ? ease(b < 0.4 ? b / 0.4 : (1 - b) / 0.6) : 0;
    if (t > this.gaze.at) Object.assign(this.gaze, { x: rand(-0.12, 0.12), y: rand(-0.08, 0.08), at: t + rand(0.8, 3) });
    if (this.getState() === "Thinking") { this.gaze.y = 0.25; this.gaze.x = 0.2; }
    if (!this.isSpeaking) this.browGoal = 0;
    this.brow += (this.browGoal - this.brow) * 0.06;
    const { x: gx, y: gy } = this.gaze;
    Object.assign(x, both("eyeBlink", blink), both("eyeLookUp", Math.max(0, gy)), both("eyeLookDown", Math.max(0, -gy)),
      { eyeLookOutLeft: Math.max(0, gx), eyeLookInRight: Math.max(0, gx), eyeLookInLeft: Math.max(0, -gx), eyeLookOutRight: Math.max(0, -gx), browInnerUp: this.brow });
    for (const s of ["mouthSmileLeft", "mouthSmileRight"]) x[s] += 0.06;
    this.mouth = x.jawOpen;
    return x;
  }
}
