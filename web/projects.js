// The projects open to the avatar, from the code folder and Google Drive, and the picker for them.
// This only asks. The server decides what is open, and says so in a "hot" message.
const $ = (id) => document.getElementById(id);
const el = (tag, text = "", cls = "") => Object.assign(document.createElement(tag), { textContent: text, className: cls });
const SEVERAL = "\u0000several";
export let hot = []; // [{ id, label, source, size, partial }]
let cfg, send, notice, waiting = [], drive = null, path = [], looked = "", request = 0;

export const hotIds = () => hot.map((p) => p.id);

export function startPicker(config, sender, tell) {
  [cfg, send, notice] = [config, sender, tell];
  const code = new Map(cfg.projects.map((p) => [p.id, { ...p, source: "code folder" }]));
  try { hot = JSON.parse(localStorage.getItem("hot")) ?? []; } catch { hot = []; }
  hot = Array.isArray(hot) ? hot.filter((p) => code.has(p?.id) || String(p?.id).startsWith("drive:")).slice(0, cfg.limit) : [];
  if (!hot.length && localStorage.getItem("hot") !== "[]") {
    const one = code.get(localStorage.getItem("project")) ?? code.get(cfg.defaultProject);
    if (one) hot = [one];
  }
  $("project").append(...cfg.projects.map((p) => new Option(p.label, p.id)));
  $("openHot").onclick = () => { $("settings").hidePopover(); $("hotFind").value = ""; paintCode(); $("hot").showModal(); loadDrive(); };
  $("hotClose").onclick = () => $("hot").close();
  $("hotFind").oninput = paintCode;
  for (const [tab, panel] of [["tabCode", "hotCode"], ["tabDrive", "hotDrive"]]) $(tab).onclick = () => {
    for (const [t, p] of [["tabCode", "hotCode"], ["tabDrive", "hotDrive"]]) { $(t).setAttribute("aria-selected", t === tab); $(p).hidden = p !== panel; }
  };
  $("tabCode").click();
  // Signing in happens in another tab, so look again on coming back
  addEventListener("focus", () => $("hot").open && loadDrive());
  paint();
}

/** One topic from the plain menu: it has a conversation of its own, as before. */
export function pickTopic(id) {
  const p = cfg.projects.find((x) => x.id === id);
  if (!p) return false;
  hot = [{ ...p, source: "code folder" }];
  remember(); paint();
  return true;
}

function remember() {
  localStorage.setItem("hot", JSON.stringify(hot.map(({ id, label, source }) => ({ id, label, source }))));
  if (hot.length === 1 && hot[0].source === "code folder") localStorage.setItem("project", hot[0].id);
}

export function showHot(m) {
  hot = m.hot;
  waiting = m.waiting;
  // Keep a Drive folder that can't be opened just now, so it comes back after signing in again
  if (!m.problems.length && !waiting.length) remember();
  const lines = m.problems.map((p) => `${nameOf(p.id)} is not open. ${p.text}`);
  if (m.error) lines.unshift(m.error);
  if (m.used > m.room * 0.85) lines.push("A lot has been added in this conversation, so new projects only get a very short introduction. New conversation clears that.");
  for (const p of hot) if (p.partial) lines.push(`${p.label} is very large. Only part of it can be searched. Pick a folder inside it for full coverage.`);
  $("hotNote").textContent = lines.join(" ");
  if (lines.length && !$("hot").open) notice(lines.join(" "));
  paint();
}

const names = new Map();
const nameOf = (id) => names.get(id) ?? cfg.projects.find((p) => p.id === id)?.label ?? "That folder";

function change(ids) {
  $("hotNote").textContent = "";
  if (!send({ type: "hot", hot: ids })) $("hotNote").textContent = "Not connected. Try again in a moment.";
}
const add = (id, label) => { names.set(id, label); change([...hotIds(), id]); };
const remove = (id) => change(hotIds().filter((x) => x !== id));

function toggle(id, label) {
  const on = hotIds().includes(id), busy = waiting.includes(id);
  const b = el("button", busy ? "Opening" : on ? "Remove" : "Add", on ? "on" : "");
  b.type = "button"; b.disabled = busy;
  b.setAttribute("aria-label", `${b.textContent} ${label}`);
  b.onclick = () => (on ? remove(id) : add(id, label));
  return b;
}

function paint() {
  for (const p of hot) names.set(p.id, p.label);
  $("hotCount").textContent = `${hot.length} of ${cfg.limit}`;
  $("openHot").textContent = hot.length === 1 ? "Projects: add more" : `Projects: ${hot.length} hot`;
  $("hotList").replaceChildren(...hot.map((p) => {
    const li = el("li"), words = el("span");
    words.append(el("b", p.label), el("small", p.source === "Google Drive" ? "Google Drive, with its subfolders" : "Code folder"));
    li.append(words, toggle(p.id, p.label));
    return li;
  }));
  if (!hot.length) $("hotList").append(el("li", "Nothing is open, so nothing can be looked up.", "none"));
  const menu = $("project"), one = hot.length === 1 && cfg.projects.some((p) => p.id === hot[0].id);
  menu.querySelector("[data-several]")?.remove();
  if (!one) {
    const o = new Option(hot.length ? hot.map((p) => p.label).join(" + ") : "None", SEVERAL);
    o.dataset.several = "1";
    menu.prepend(o);
  }
  menu.value = one ? hot[0].id : SEVERAL;
  paintCode();
  if (drive?.connected) paintFolders();
}

function paintCode() {
  const words = $("hotFind").value.trim().toLowerCase();
  const list = cfg.projects.filter((p) => p.label.toLowerCase().includes(words));
  $("hotProjects").replaceChildren(...list.map((p) => { const li = el("li"); li.append(el("span", p.label), toggle(p.id, p.label)); return li; }));
  if (!list.length) $("hotProjects").append(el("li", "No project has that name.", "none"));
}

// ---------- Google Drive ----------
async function ask(where, body) {
  const r = await fetch(where, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : { cache: "no-store" });
  const m = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(m.error ?? "That did not work. Try again.");
  return m;
}
const button = (text, act, cls = "") => { const b = el("button", text, cls); b.type = "button"; b.onclick = act; return b; };
const problem = (e) => { $("hotNote").textContent = e.message; };

async function loadDrive() {
  try {
    const now = await ask("drive/status"), same = drive && JSON.stringify(drive) === JSON.stringify(now);
    drive = now;
    if (same && $("hotDrive").childElementCount) return;
  } catch (e) { drive = null; $("hotDrive").replaceChildren(el("p", e.message)); return; }
  if (drive.connected) { path = []; paintDrive(); openFolder(); }
  else paintDrive();
}

function setupForm() {
  const form = el("form"), id = el("input"), secret = el("input"), way = el("code", drive.redirect);
  Object.assign(id, { placeholder: "Client ID", required: true, autocomplete: "off" });
  Object.assign(secret, { placeholder: "Client secret", required: true, type: "password", autocomplete: "off" });
  id.setAttribute("aria-label", "Client ID"); secret.setAttribute("aria-label", "Client secret");
  const steps = el("ol"), link = Object.assign(el("a", "console.cloud.google.com"), { href: "https://console.cloud.google.com/", target: "_blank", rel: "noreferrer" });
  const first = el("li", "Open "), last = el("li", "Clients: create one of the type Web application. Under Authorized redirect URIs add this address:");
  first.append(link, ", signed in with the account whose Drive you want to use, and make a project.");
  last.append(way);
  steps.append(first, el("li", "Search for Google Drive API and press Enable."),
    el("li", "Open Google Auth Platform and press Get started. Give it any name and your email. For a work account choose Internal if it is offered, otherwise External."),
    el("li", "Only for External: under Audience, add the account whose Drive you want to use as a test user. Google then asks you to sign in again every 7 days."),
    last, el("li", "Copy the client ID and secret into the boxes below, save, then press Sign in with Google."));
  const go = el("button", "Save");
  form.append(steps, id, secret, go);
  form.onsubmit = async (e) => {
    e.preventDefault(); go.disabled = true;
    try { await ask("drive/client", { id: id.value, secret: secret.value }); $("hotNote").textContent = ""; drive = null; await loadDrive(); }
    catch (err) { problem(err); go.disabled = false; }
  };
  return form;
}

function paintDrive() {
  const box = $("hotDrive");
  const signIn = () => window.open("drive/signin", "_blank");
  if (!drive.connected) {
    box.replaceChildren(el("p", drive.problem || "Google Drive is not connected."));
    if (drive.ready) {
      const again = el("details");
      again.append(el("summary", "Change the Google client"), setupForm());
      box.append(button("Sign in with Google", signIn, "go"),
        el("p", "You choose the account there. Google can only offer read access to your whole Drive. This app then opens just the folders you pick here, and it can't change anything.", "small"), again);
    } else box.append(el("p", "It needs a one-time setup, which is free. Google can only offer read access to your whole Drive. This app then opens just the folders you pick, and it can't change anything."), setupForm());
    return;
  }
  const who = el("div", "", "who");
  who.append(el("span", `Connected as ${drive.email}`), button("Other account", signIn), button("Sign out", async () => {
    try { if (!(await ask("drive/signout", {})).cancelled) $("hotNote").textContent = "Signed out here, but Google could not be told. You can also remove the permission in your Google account."; } catch (e) { problem(e); }
    drive = null; loadDrive();
  }));
  const find = el("form", "", "find"), words = el("input");
  Object.assign(words, { type: "search", placeholder: "Find a folder by name", autocomplete: "off" });
  words.setAttribute("aria-label", "Find a folder by name");
  find.append(words, el("button", "Find"));
  find.onsubmit = (e) => { e.preventDefault(); path = words.value.trim() ? [{ name: `“${words.value.trim()}”`, words: words.value.trim() }] : []; openFolder(); };
  box.replaceChildren(...(drive.problem ? [el("p", drive.problem), button("Sign in with Google", signIn, "go")] : []), who,
    el("p", "Adding a folder includes everything in its subfolders. Nothing is open until you add it.", "small"), find,
    Object.assign(el("nav"), { id: "crumbs", ariaLabel: "Folder" }), Object.assign(el("ul", "", "rows"), { id: "folders" }));
}

const TOP = [{ id: "", name: "My Drive" }, { id: "shared", name: "Shared with me" }, { id: "drives", name: "Shared drives" }];
let folders = null;
async function openFolder() {
  const mine = ++request;
  folders = null; looked = "Looking"; paintFolders();
  if (path.length) {
    const at = path.at(-1);
    try {
      const found = await ask(`drive/folders?${new URLSearchParams(at.words ? { words: at.words } : { parent: at.id })}`);
      if (mine !== request) return;
      folders = found; looked = "No folders here.";
    } catch (e) { if (mine !== request) return; looked = e.message; }
  }
  paintFolders();
}

function paintFolders() {
  if (!$("folders")) return;
  const go = (n) => { path = path.slice(0, n); openFolder(); };
  $("crumbs").replaceChildren(button("Google Drive", () => go(0)), ...path.map((p, i) => button(`› ${p.name}`, () => go(i + 1))));
  const row = (f, pick) => {
    const li = el("li");
    li.append(button(`${f.name} ›`, () => { path = [...path, f]; openFolder(); }, "into"), ...(pick ? [toggle(`drive:${f.id}`, f.name)] : []));
    return li;
  };
  $("folders").replaceChildren(...(path.length ? (folders ?? []).map((f) => row(f, true)) : TOP.map((f) => row(f, false))));
  if (path.length && !folders?.length) $("folders").append(el("li", looked, "none"));
}
