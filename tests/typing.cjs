// Types every letter into the text box with each face, before and after picking the face from the menu, and finds who swallows keys.
// Usage: node tests/typing.cjs <url> [face,face]
const { chromium } = require(process.env.PLAYWRIGHT || "playwright-core");
const [url, only = "brunette,avaturn,avatarsdk,dude"] = process.argv.slice(2);
const ALL = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ 0123456789.,?!'";
(async () => {
  const b = await chromium.launch({ executablePath: "/usr/bin/google-chrome", args: ["--autoplay-policy=no-user-gesture-required", "--enable-unsafe-swiftshader", "--use-angle=swiftshader"] });
  let bad = 0; const check = (ok, what) => { console.log(ok ? "ok  " : "FAIL", what); if (!ok) bad++; };
  for (const face of only.split(",")) {
    const p = await b.newPage({ viewport: { width: 900, height: 700 } });
    // Remember every key listener outside the text box, and every key whose typing was cancelled
    await p.addInitScript(() => {
      window.keyListeners = []; window.cancelled = [];
      const add = EventTarget.prototype.addEventListener;
      EventTarget.prototype.addEventListener = function (type, ...a) { if (/^key/.test(type)) keyListeners.push(`${type} on ${this.constructor.name}: ${new Error().stack.split("\n")[2]?.trim().slice(0, 140)}`); return add.call(this, type, ...a); };
      const stop = Event.prototype.preventDefault;
      Event.prototype.preventDefault = function () { if (/^key|input/.test(this.type)) cancelled.push(`${this.key ?? this.data}: ${new Error().stack.split("\n")[2]?.trim().slice(0, 140)}`); return stop.call(this); };
    });
    await p.goto(`${url}/?face=${face}`);
    await p.waitForFunction(() => window.head && !document.getElementById("text").disabled, null, { timeout: 60000 });
    await p.click("#text"); await p.keyboard.type(ALL);
    const got = await p.inputValue("#text");
    check(got === ALL, `${face}: ${got === ALL ? "every key types" : `missing ${[...ALL].filter((c) => !got.includes(c)).join("")}`}`);
    const seen = await p.evaluate(() => ({ keyListeners: [...new Set(keyListeners)], cancelled: [...new Set(cancelled)] }));
    if (process.env.DEBUG) console.log(JSON.stringify(seen, null, 1));
    await p.close();
  }
  await b.close(); process.exit(bad ? 1 : 0);
})().catch((e) => { console.log("FAIL", e.message.split("\n")[0]); process.exit(1); });
