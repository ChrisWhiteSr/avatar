"""A stand-in for Google sign-in and Drive, for tests. Run it alone for the browser test: python tests/fake_google.py <port>
Then start the avatar with AVATAR_FAKE_GOOGLE=http://127.0.0.1:<port>."""
import io
import json
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

sys.path.insert(0, str(Path(__file__).parent.parent))
from drive import DOC, FOLDER, PDF, SCOPE, SHEET, SHORTCUT, SLIDES

WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def pdf(text=""):
    """A small real PDF."""
    stream = f"BT /F1 18 Tf 72 720 Td ({text}) Tj ET".encode() if text else b""
    parts = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
             b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
             b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream), b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    out, at = b"%PDF-1.4\n", []
    for i, p in enumerate(parts, 1):
        at.append(len(out))
        out += b"%d 0 obj%s\nendobj\n" % (i, p)
    xref = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % a for a in at)
    return out + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % xref


def sheet(**tabs):
    import openpyxl
    book = openpyxl.Workbook()
    book.remove(book.active)
    for name, rows in tabs.items():
        tab = book.create_sheet(name)
        for r in rows:
            tab.append(r)
    f = io.BytesIO()
    book.save(f)
    return f.getvalue()


class Google:
    def __init__(self):
        self.files, self.asked, self.expired, self.revoked, self.email, self.scope = {}, [], False, [], "friend@example.com", SCOPE
        self.add("rootfolder", "My Drive", FOLDER, None)
        self.add("clinic", "Clinic Pilot", FOLDER, "rootfolder")
        self.add("notes", "Notes", FOLDER, "clinic")
        self.add("kickoff", "Kickoff notes", DOC, "notes", b"\xef\xbb\xbfThe pilot starts on March 9 with four nurses.\r\nMaria's budget is 40 thousand dollars.")
        self.add("contract", "Contract.pdf", PDF, "clinic", pdf("The contract ends on 30 June 2027"))
        self.add("costs", "Costs", SHEET, "clinic", sheet(Plan=[["Item", "Dollars"], ["Tablets", 1200]], Actual=[["Tablets", 1350]]))
        self.add("deck", "Pitch deck", SLIDES, "clinic", b"Slide one: calmer mornings")
        self.add("plain", "todo.md", "text/markdown", "clinic", b"- call the pharmacy\nkey sk-ant-abcdefghijklmnop1234")
        self.add("word", "Old plan.docx", WORD, "clinic", b"PK")
        self.add("scan", "Scan.pdf", PDF, "clinic", pdf())
        self.add("pass", "Passwords", DOC, "clinic", b"hunter2 pilot")
        self.add("link", "Payroll link", SHORTCUT, "clinic")
        self.add("private", "Family", FOLDER, "rootfolder")
        self.add("payroll", "Payroll", DOC, "private", b"The pilot salary is a secret number")
        self.add("sales", "Sales", FOLDER, "rootfolder")
        self.add("leads", "Leads", DOC, "sales", b"Nine clinics want the pilot.")

    def add(self, id, name, mime, parent, body=b"", when="2026-12-01"):
        self.files[id] = {"id": id, "name": name, "mimeType": mime, "parents": [parent] if parent else [], "modifiedTime": f"{when}T10:00:00.000Z", "size": str(len(body)), "trashed": False, "body": body}

    def match(self, f, q):
        """Enough of Drive's query language for the queries this app makes."""
        text = f["name"] + " " + f["body"].decode("latin-1")
        def one(m):
            what, arg = m.group(1), (m.group(2) or m.group(3) or m.group(4) or "").replace("\\'", "'").replace("\\\\", "\\")
            low = arg.lower()
            return str({"fullText contains": low in text.lower(), "name contains": low in f["name"].lower(), "mimeType =": f["mimeType"] == arg,
                        "mimeType !=": f["mimeType"] != arg, "trashed =": not f["trashed"], "sharedWithMe =": False}.get(what, False))
        q = re.sub(r"'((?:[^'\\]|\\.)*)' in parents", lambda m: str((("rootfolder" if m.group(1) == "root" else m.group(1)) in f["parents"])), q)
        q = re.sub(r"(fullText contains|name contains|mimeType =|mimeType !=|trashed =|sharedWithMe =) (?:'((?:[^'\\]|\\.)*)'|(true)|(false))", one, q)
        assert re.fullmatch(r"(True|False|and|or|[() ])+", q), q
        return eval(q)

    def start(self, port=0):
        google = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def reply(self, body, code=200, **headers):
                body = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(code)
                for k, v in {"Content-Length": str(len(body)), **headers}.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                m = {k: v[0] for k, v in parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()).items()}
                google.asked.append((self.path, m))
                if self.path == "/revoke":
                    google.revoked.append(m["token"])
                    return self.reply({})
                if google.expired:
                    return self.reply({"error": "invalid_grant"}, 400)
                self.reply({"access_token": "access-1", "expires_in": 3600, "scope": google.scope, **({"refresh_token": "refresh-1"} if m["grant_type"] == "authorization_code" else {})})

            def do_GET(self):
                u = urlparse(self.path)
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                google.asked.append((u.path, q))
                if u.path == "/auth":
                    return self.reply(b"", 303, Location=q["redirect_uri"] + "?" + urlencode({"state": q["state"], "code": "code-1"}))
                if self.headers.get("Authorization") != "Bearer access-1":
                    return self.reply({"error": {"code": 401}}, 401)
                path = u.path.removeprefix("/drive/v3")
                if path == "/about":
                    return self.reply({"user": {"emailAddress": google.email}})
                if path == "/drives":
                    return self.reply({"drives": []})
                if path == "/files":
                    return self.reply({"files": [{k: v for k, v in f.items() if k != "body"} for f in google.files.values() if google.match(f, q["q"])]})
                _, _, id, *more = path.split("/")
                f = google.files.get("rootfolder" if id == "root" else id)
                if not f:
                    return self.reply({"error": {"code": 404, "errors": [{"reason": "notFound"}]}}, 404)
                if more or q.get("alt") == "media":
                    return self.reply(f["body"])
                self.reply({k: v for k, v in f.items() if k != "body"})

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        return self


if __name__ == "__main__":
    print(Google().start(int(sys.argv[1])).url, flush=True)
    threading.Event().wait()
