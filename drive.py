"""Read-only access to the Google Drive folders the user picked.

Google has no permission for "just these folders", so the sign-in can read the whole Drive and the limit is kept here:
a DriveFolder only ever asks for files whose parents lead up to the picked folder, and checks that again before handing any over."""
import base64
import datetime
import hashlib
import http.client
import io
import json
import logging
import os
import re
import secrets
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from knowledge import matching, page, query_words, redact

SCOPE = "https://www.googleapis.com/auth/drive.readonly"
FOLDER = "application/vnd.google-apps.folder"
SHORTCUT = "application/vnd.google-apps.shortcut"
DOC, SHEET, SLIDES, PDF = ("application/vnd.google-apps.document", "application/vnd.google-apps.spreadsheet",
                           "application/vnd.google-apps.presentation", "application/pdf")
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PLAIN = {"text/plain", "text/markdown", "text/x-markdown", "text/csv"}
KINDS = {DOC: "Google Doc", SHEET: "Google Sheet", SLIDES: "Google Slides", PDF: "PDF", SHORTCUT: "shortcut",
         "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "Word file", "application/msword": "Word file",
         XLSX: "Excel file", "application/vnd.openxmlformats-officedocument.presentationml.presentation": "PowerPoint file",
         "application/vnd.google-apps.form": "Google Form", "application/vnd.google-apps.drawing": "Google Drawing"}
SECRET = re.compile(r"secret|credential|password|api[ _-]?key|private[ _-]?key|\.env\b|service[ _-]?account|id_rsa|id_ed25519|netrc|htpasswd", re.I)
MAX_FILES, MAX_FOLDERS = 5_000, 500  # in one picked folder. The page says so when there are more
MAX_BYTES = 20_000_000
FRESH = 300  # seconds before the list of files is fetched again
log = logging.getLogger("avatar")
workers = ThreadPoolExecutor(8, "drive")


class Stay(urllib.request.HTTPRedirectHandler):
    """Never carry a token to another address."""
    def redirect_request(self, *_):
        return None


opener = urllib.request.build_opener(Stay)


class DriveError(RuntimeError):
    """Worded for the user. Never holds a token or an address."""


def quoted(s):
    return "'" + s.replace("\\", "\\\\").replace("'", "\\'") + "'"


def valid_id(s):
    return isinstance(s, str) and bool(re.fullmatch(r"[\w-]{4,120}", s))


class Drive:
    """One signed-in Google account."""

    def __init__(self, store=None):
        self.store = Path(store or os.environ.get("AVATAR_GOOGLE") or "~/.local/state/avatar/google.json").expanduser()
        self.auth, self.token, self.api, self.revoke = ("https://accounts.google.com/o/oauth2/v2/auth", "https://oauth2.googleapis.com/token",
                                                        "https://www.googleapis.com/drive/v3", "https://oauth2.googleapis.com/revoke")
        if fake := os.environ.get("AVATAR_FAKE_GOOGLE"):  # tests only, and only on this computer
            if not re.fullmatch(r"http://127\.0\.0\.1:\d+", fake):
                raise ValueError("AVATAR_FAKE_GOOGLE must be on 127.0.0.1")
            self.auth, self.token, self.api, self.revoke = (fake + p for p in ("/auth", "/token", "/drive/v3", "/revoke"))
        self.lock = threading.RLock()
        self.access, self.until = None, 0
        self.problem = ""
        self.account = 0  # changes when the account does, so folders of the old one stop working
        self.waiting = {}  # sign-ins under way
        self.texts = OrderedDict()  # file texts, in memory only
        try:
            self.saved = json.loads(self.store.read_text())
        except (OSError, ValueError):
            self.saved = {}

    # ---------- signing in ----------
    def save(self):
        self.store.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.store.with_suffix(".tmp")
        tmp.unlink(missing_ok=True)
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            json.dump(self.saved, f)
        tmp.replace(self.store)

    @property
    def connected(self):
        return bool(self.saved.get("refresh"))

    def status(self):
        return {"ready": bool(self.saved.get("id")), "connected": self.connected, "email": self.saved.get("email", ""), "problem": self.problem}

    def forget(self):
        """Drop the sign-in. Every picked folder stops working at once."""
        with self.lock:
            self.account += 1
            self.access, self.until, self.problem = None, 0, ""
            self.texts.clear()
            self.saved.pop("refresh", None)
            self.saved.pop("email", None)
            self.save()

    def set_client(self, id, secret):
        id, secret = str(id).strip(), str(secret).strip()
        if not re.fullmatch(r"[\w-]+\.apps\.googleusercontent\.com", id) or not re.fullmatch(r"[\w-]{10,100}", secret):
            raise DriveError("That doesn't look right. The client ID ends in .apps.googleusercontent.com, and the secret usually starts with GOCSPX.")
        self.sign_out()
        with self.lock:
            self.saved = {"id": id, "secret": secret}
            self.save()

    def begin(self, redirect):
        """Where to send the browser, and the word it has to come back with."""
        if not self.saved.get("id"):
            raise DriveError("Set up the Google sign-in first.")
        state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
        self.waiting = {k: v for k, v in self.waiting.items() if time.time() - v[2] < 900}
        self.waiting[state] = verifier, redirect, time.time()
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        return self.auth + "?" + urllib.parse.urlencode({
            "client_id": self.saved["id"], "redirect_uri": redirect, "response_type": "code", "scope": SCOPE, "access_type": "offline",
            "prompt": "select_account consent", "state": state, "code_challenge": challenge, "code_challenge_method": "S256"}), state

    def finish(self, state, code):
        verifier, redirect, at = self.waiting.pop(state, (None, None, 0))
        if not verifier or time.time() - at > 900:
            raise DriveError("That sign-in is no longer waiting. Start it again.")
        r = self._token({"grant_type": "authorization_code", "code": code, "redirect_uri": redirect, "code_verifier": verifier})
        if SCOPE not in r.get("scope", "").split():
            raise DriveError("Google Drive was not ticked on the consent page. Sign in again and allow it.")
        if not r.get("refresh_token"):
            raise DriveError("Google did not give a lasting sign-in. Try again.")
        with self.lock:
            self.forget()
            self.access, self.until = r["access_token"], time.time() + r.get("expires_in", 3600) - 60
            self.saved["refresh"] = r["refresh_token"]
            try:
                self.saved["email"] = self.get("/about", fields="user(emailAddress)")["user"]["emailAddress"]
            except DriveError:
                self.forget()
                raise
            self.save()
        log.info("google drive connected")

    def sign_out(self):
        """Also tells Google to cancel the permission. Returns whether that worked."""
        old = self.saved.get("refresh")
        self.forget()
        if not old:
            return True
        try:
            self._open(urllib.request.Request(self.revoke, urllib.parse.urlencode({"token": old}).encode()))
            return True
        except DriveError:
            return False

    def _token(self, fields):
        body = urllib.parse.urlencode({**fields, "client_id": self.saved["id"], "client_secret": self.saved["secret"]}).encode()
        return json.loads(self._open(urllib.request.Request(self.token, body)))

    def _bearer(self):
        with self.lock:
            if not self.connected:
                raise DriveError("Google Drive is not signed in. It can be connected under Projects in the settings menu.")
            if not self.access or time.time() > self.until:
                r = self._token({"grant_type": "refresh_token", "refresh_token": self.saved["refresh"]})
                self.access, self.until, self.problem = r["access_token"], time.time() + r.get("expires_in", 3600) - 60, ""
            return self.access

    # ---------- asking ----------
    def _open(self, request, limit=MAX_BYTES):
        """The body of a reply. Google's own words are kept out of errors, since they can repeat what was sent."""
        for wait in (0.5, 1.5, None):
            try:
                with opener.open(request, timeout=20) as r:
                    data = r.read(limit + 1)
                    if len(data) > limit:
                        raise DriveError("That file is too big to read.")
                    return data
            except urllib.error.HTTPError as e:
                try:
                    why = json.loads(e.read(10_000)).get("error")
                except (ValueError, AttributeError):
                    why = None
                reasons = {x.get("reason") for x in why.get("errors", [])} if isinstance(why, dict) else {why}
                if (e.code in (429, 500, 502, 503) or reasons & {"rateLimitExceeded", "userRateLimitExceeded"}) and wait:
                    time.sleep(wait)
                    continue
                if "invalid_grant" in reasons:
                    self.problem = "The Google sign-in has expired. Sign in again."
                    raise DriveError(self.problem) from None
                if "invalid_client" in reasons:
                    raise DriveError("Google does not know that client ID and secret.") from None
                if "accessNotConfigured" in reasons:
                    self.problem = "The Google Drive API is not switched on in your Google Cloud project."
                    raise DriveError(self.problem) from None
                if "exportSizeLimitExceeded" in reasons:
                    raise DriveError("That file is too big for Google to turn into text.") from None
                if e.code == 401:
                    self.access = None
                raise DriveError({404: "Google Drive no longer has that, or this account can't open it.", 401: "Google refused the sign-in. Try once more.",
                                  403: "Google won't let this account read that."}.get(e.code, f"Google answered with error {e.code}.")) from None
            except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException):
                if not wait:
                    raise DriveError("Google Drive could not be reached.") from None
                time.sleep(wait)

    def get(self, path, raw=False, **params):
        url = f"{self.api}{path}?{urllib.parse.urlencode(params)}"
        data = self._open(urllib.request.Request(url, headers={"Authorization": "Bearer " + self._bearer()}))
        return data if raw else json.loads(data)

    def files(self, q, fields="id,name,mimeType,parents,modifiedTime,size", most=1000, drive=None):
        where = {"corpora": "drive", "driveId": drive} if drive else {"corpora": "user"} if drive == "" else {"corpora": "allDrives"}
        out, token = [], None
        while len(out) < most:
            r = self.get("/files", q=q, fields=f"nextPageToken,files({fields})", pageSize=min(1000, most - len(out)), supportsAllDrives="true",
                         includeItemsFromAllDrives="true", **where, **({"pageToken": token} if token else {}))
            out += r.get("files", [])
            token = r.get("nextPageToken")
            if not token:
                break
        return out

    def meta(self, id):
        if not valid_id(id):
            raise DriveError("There is no such file.")
        return self.get(f"/files/{id}", fields="id,name,mimeType,parents,trashed,driveId", supportsAllDrives="true")

    def browse(self, parent="", words=""):
        """Folders for the picker. Only the page sees these, never the model."""
        only = f"mimeType = {quoted(FOLDER)} and trashed = false"
        if words:
            found = self.files(f"{only} and name contains {quoted(words[:100])}", "id,name", 100)
        elif parent == "shared":
            found = self.files(f"{only} and sharedWithMe = true", "id,name", 300)
        elif parent == "drives":
            found = self.get("/drives", pageSize=100, fields="drives(id,name)").get("drives", [])
        else:
            if parent and not valid_id(parent):
                raise DriveError("There is no such folder.")
            found = self.files(f"{only} and {quoted(parent or 'root')} in parents", "id,name", 1000)
        return sorted(({"id": f["id"], "name": f["name"]} for f in found), key=lambda f: f["name"].casefold())

    def folder(self, id):
        """A picked folder, once Google confirms that it is one."""
        m = self.meta(id)
        if m["mimeType"] != FOLDER or m.get("trashed"):
            raise DriveError("That is not a folder, or it is in the trash.")
        if m["id"] != id or id == self.get("/files/root", fields="id")["id"]:
            raise DriveError("Pick a folder inside My Drive, not all of it.")
        name = m["name"]
        if m.get("driveId") == id:
            name = self.get(f"/drives/{id}", fields="name")["name"]
        return DriveFolder(self, id, name, m.get("driveId", ""))


def pdf_text(data):
    try:
        out = subprocess.run(["pdftotext", "-q", "-enc", "UTF-8", "-", "-"], input=data, capture_output=True, timeout=30)
    except FileNotFoundError:
        raise DriveError("PDFs can't be read here: pdftotext is not installed.") from None
    except subprocess.TimeoutExpired:
        raise DriveError("That PDF took too long to read.") from None
    if out.returncode:
        raise DriveError("That PDF could not be opened. It may be damaged or need a password.")
    pages = out.stdout.decode(errors="replace").split("\f")
    if not "".join(pages).strip():
        raise DriveError("That PDF has no text in it, only pictures of pages, so I can't read it.")
    return "\n".join(f"[page {i}]\n{t.strip()}" for i, t in enumerate(pages, 1) if t.strip())


def sheet_text(data):
    """Every tab. Google's own text export only gives the first."""
    import openpyxl
    out = []
    book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        for tab in book:
            out.append(f"[tab {tab.title}]")
            for row in tab.iter_rows(values_only=True):
                cells = ["" if c is None else str(c.date() if isinstance(c, datetime.datetime) and not (c.hour or c.minute) else c) for c in row]
                if any(cells):
                    out.append(", ".join(cells).rstrip(", "))
                if len(out) > 20_000:
                    return "\n".join([*out, "(the rest of this sheet was left out)"])
    finally:
        book.close()
    return "\n".join(out)


class DriveFolder:
    """A picked folder and everything below it, with the same tools as a code project."""
    source = "Google Drive"
    root = None  # nothing here for a coding agent to work in

    def __init__(self, drive, fid, name, shared=""):
        self.drive, self.fid, self.account, self.shared = drive, fid, drive.account, shared  # shared: the shared drive it is on
        self.id, self.label = "drive:" + fid, " ".join(name.split())[:80] or "Untitled folder"
        self.lock = threading.Lock()
        self.paths, self.folders, self.partial, self.at = {}, {}, False, 0
        self.checked = {}  # id: (parents, trashed, when)

    def _mine(self):
        if self.account != self.drive.account:
            raise DriveError("The Google account was signed out or changed, so this folder has to be picked again.")

    def index(self):
        """Path to file, for everything below the folder. Shortcuts are listed but never followed: they can lead anywhere."""
        self._mine()
        with self.lock:
            if self.at and time.time() - self.at < FRESH:
                return self.paths
            paths, folders, level, partial = {}, {self.fid: ""}, [self.fid], False
            while level and not partial:
                groups = [level[i:i + 40] for i in range(0, len(level), 40)]
                ask = lambda ids: self.drive.files(f"trashed = false and ({' or '.join(f'{quoted(i)} in parents' for i in ids)})", most=MAX_FILES + 1, drive=self.shared)
                level = []
                for f in sorted((f for g in workers.map(ask, groups) for f in g), key=lambda f: (f["name"].casefold(), f["id"])):
                    home = next((p for p in f.get("parents", []) if p in folders), None)
                    if home is None or f["id"] in folders:
                        continue
                    name = " ".join(f["name"].replace("/", "-").split()) or "Untitled"
                    path = folders[home] + name
                    if f["mimeType"] == FOLDER:
                        if len(folders) >= MAX_FOLDERS:
                            partial = True
                            continue
                        folders[f["id"]] = path + "/"
                        level.append(f["id"])
                    elif len(paths) >= MAX_FILES:
                        partial = True
                    else:
                        n = 1
                        while path in paths:  # Drive allows the same name twice
                            n += 1
                            path = f"{folders[home]}{name} ({n})"
                        paths[path] = f
            self.paths, self.folders, self.partial, self.at = paths, folders, partial, time.time()
            return paths

    def inside(self, id):
        """Ask Google whether a file is still below this folder. It may have moved since it was listed."""
        for _ in range(60):
            parents, trashed, at = self.checked.get(id, (None, None, 0))
            if time.time() - at > 20:
                m = self.drive.meta(id)
                parents, trashed = m.get("parents", []), m.get("trashed", False)
                self.checked[id] = parents, trashed, time.time()
            if trashed:
                return False
            if id == self.fid:
                return True
            if not parents:
                return False
            id = parents[0]
        return False

    def why_not(self, path, f):
        """Why a file can't be read, or None."""
        kind = f["mimeType"]
        if SECRET.search(path):
            return "its name suggests passwords or keys, so it is kept back"
        if kind == SHORTCUT:
            return "it is a shortcut to something that may be outside the picked folder, so I don't follow it"
        if kind in (DOC, SHEET, SLIDES, PDF) or kind in PLAIN or kind == "application/octet-stream" and path.lower().endswith((".md", ".txt")):
            return "it is too big" if int(f.get("size") or 0) > MAX_BYTES and kind not in (DOC, SHEET, SLIDES) else None
        what = KINDS.get(kind) or {"image": "picture", "video": "video", "audio": "recording"}.get(kind.split("/")[0], "kind of file")
        return f"I can't read a {what}. I can read Google Docs, Sheets and Slides, PDFs and plain text"

    def text(self, path, f):
        """A file's words. The caller has checked that it is inside."""
        key = f["id"], f.get("modifiedTime")
        with self.drive.lock:
            if key in self.drive.texts:
                self.drive.texts.move_to_end(key)
                return self.drive.texts[key]
        kind, at = f["mimeType"], f"/files/{f['id']}"
        if kind in (DOC, SLIDES):
            text = self.drive.get(at + "/export", raw=True, mimeType="text/plain").decode("utf-8-sig", "replace")
        elif kind == SHEET:
            text = sheet_text(self.drive.get(at + "/export", raw=True, mimeType=XLSX))
        else:
            data = self.drive.get(at, raw=True, alt="media", supportsAllDrives="true")
            text = pdf_text(data) if kind == PDF else data.decode("utf-8-sig", "replace")
        # A paragraph is one line in a Google Doc, so break up the longest
        text = redact("\n".join(part for row in text.splitlines() for part in ([row[i:i + 1500] for i in range(0, len(row), 1500)] or [""])))
        with self.drive.lock:
            if self.account == self.drive.account:
                self.drive.texts[key] = text
                while len(self.drive.texts) > 40 or sum(map(len, self.drive.texts.values())) > 20_000_000 and len(self.drive.texts) > 1:
                    self.drive.texts.popitem(last=False)
        return text

    def read(self, path, start=1, lines=200):
        try:
            path = str(path).strip().lstrip("/")
            f = self.index().get(path)
            if not f or not self.inside(f["id"]):
                return f"No file called {path} in this folder. Use a path exactly as search gives it"
            if why := self.why_not(path, f):
                return f"{path} can't be read: {why}."
            out = page(path, self.text(path, f), start, lines)
            self._mine()
            return out
        except DriveError as e:
            return f"Could not read it: {e}"

    def search(self, query, limit=12):
        """Google finds the files, by name or content, among those in this folder. The best few are opened to show the lines."""
        try:
            paths = self.index()
            words = query_words(query)[:8]
            by_id = {f["id"]: (p, f) for p, f in paths.items()}
            ids = list(self.folders)
            any_word = " or ".join(f"fullText contains {quoted(w)}" for w in words)
            groups = [f"trashed = false and mimeType != {quoted(FOLDER)} and ({any_word}) and ({' or '.join(f'{quoted(i)} in parents' for i in ids[n:n + 40])})"
                      for n in range(0, len(ids), 40)]
            found = [f["id"] for g in workers.map(lambda q: self.drive.files(q, "id", 30, self.shared), groups) for f in g]
            named = lambda i: sum(w in by_id[i][0].lower() for w in words)
            order = {i: n for n, i in reversed(list(enumerate(found)))}
            hits = [i for i in dict.fromkeys([*found, *(f["id"] for p, f in paths.items() if any(w in p.lower() for w in words))]) if i in by_id]
            hits.sort(key=lambda i: (-named(i), order.get(i, 999)))
            hits = [i for i, ok in zip(hits[:30], workers.map(self._still, hits[:30])) if ok]

            def look(i):
                path, f = by_id[i]
                if why := self.why_not(path, f):
                    return 0, [f"  (can't be read: {why})"]
                try:
                    text = self.text(path, f)
                except DriveError as e:
                    return 0, [f"  ({e})"]
                return sum(w in text.lower() for w in words), matching(words, text)
            opened = list(workers.map(look, hits[:6]))
            best = sorted(zip(hits, opened), key=lambda x: -(x[1][0] + named(x[0])))
            out = [f"{by_id[i][0]} ({KINDS.get(by_id[i][1]['mimeType'], 'file')}, changed {by_id[i][1].get('modifiedTime', '')[:10]})\n" + "\n".join(rows) for i, (_, rows) in best]
            out += [f"{by_id[i][0]} (not opened)" for i in hits[6:limit]]
            self._mine()
            if self.partial:
                out.append(f"(This folder is too big to search completely. Only the first {MAX_FILES} files or {MAX_FOLDERS} folders are covered.)")
            return "\n".join(out) or "Nothing found."
        except DriveError as e:
            return f"Could not search: {e}"

    def _still(self, id):
        try:
            return self.inside(id)
        except DriveError:
            return False

    def overview(self, budget=6_000):
        """What is there, by name. The documents themselves are looked up when needed."""
        try:
            paths = self.index()
        except DriveError as e:
            return f"The list of files is not available: {e}"
        newest = sorted(paths, key=lambda p: paths[p].get("modifiedTime", ""), reverse=True)
        out = f"{len(paths)} files in {len(self.folders)} folders{', and more that are not covered' if self.partial else ''}, newest first:"
        for p in newest:
            row = f"\n- {p} ({KINDS.get(paths[p]['mimeType'], 'file')}, {paths[p].get('modifiedTime', '')[:10]})"
            if len(out) + len(row) > budget - 20:
                return out + "\n(and more)"
            out += row
        return out

    def brief(self, budget=12_000):
        return f"# Project: {self.label} (Google Drive folder)\n\n{self.overview(budget)}"
