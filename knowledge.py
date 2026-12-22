"""Read-only access to discovered project folders."""
import os
import stat
from pathlib import Path

from transcripts import FOLDER, is_transcript

TEXT = {".md", ".txt", ".py", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".html", ".css", ".yaml", ".yml", ".toml", ".csv", ".sql", ".sh"}
SKIP = {"node_modules", ".git", ".venv", "venv", "__pycache__", "dist", "build", "vendor", ".next"}
SECRET = ("secret", "credential", "password", "token", "apikey", "api_key", "private_key")
MAX_FILE = 400_000


class Project:
    def __init__(self, id, label, path):
        self.id, self.label = id, label
        self.root = Path(path).expanduser().resolve()

    def activity_ns(self):
        """Cheap activity estimate without walking every project on page load."""
        latest = 0
        try:
            latest = self.root.lstat().st_mtime_ns
            with os.scandir(self.root) as entries:
                for entry in entries:
                    if entry.name.startswith(".") or entry.name in SKIP or entry.name == FOLDER or entry.is_symlink():
                        continue
                    try:
                        latest = max(latest, entry.stat(follow_symlinks=False).st_mtime_ns)
                    except OSError:
                        continue
            log = self.root / ".git/logs/HEAD"
            if log.resolve() == log:
                latest = max(latest, log.stat().st_mtime_ns)
        except (OSError, RuntimeError):
            pass
        return latest

    def allowed(self, p: Path) -> bool:
        """True for ordinary text files that really live inside the project."""
        if not p.is_relative_to(self.root) or p.suffix.lower() not in TEXT:
            return False
        if is_transcript(p.relative_to(self.root).parts):
            return False  # our own past talks would crowd out the project
        for part in p.relative_to(self.root).parts:
            name = part.lower().replace("-", "_")
            if (part in SKIP or part.startswith(".") or "\x00" in part
                    or ".env" in name or any(key in name for key in SECRET)):
                return False
        try:
            return p.resolve() == p
        except (RuntimeError, OSError):
            return False

    def _load(self, p):
        # Pin each directory while opening the next. A concurrent rename or
        # symlink swap must never redirect a read outside the project.
        if not self.allowed(p):
            return None
        flags = os.O_RDONLY | os.O_NOFOLLOW
        try:
            fd = os.open(self.root, flags | os.O_DIRECTORY)
            try:
                *dirs, name = p.relative_to(self.root).parts
                for part in dirs:
                    child = os.open(part, flags | os.O_DIRECTORY, dir_fd=fd)
                    os.close(fd)
                    fd = child
                file_fd = os.open(name, flags | os.O_NONBLOCK, dir_fd=fd)
            finally:
                os.close(fd)
            with os.fdopen(file_fd, "rb") as f:
                info = os.fstat(f.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE:
                    return None
                data = f.read(MAX_FILE + 1)
                if len(data) <= MAX_FILE:
                    return data.decode(errors="replace")
        except OSError:
            return None

    def files(self):
        for d, dirs, names in os.walk(self.root):
            dirs[:] = sorted(x for x in dirs if x not in SKIP and not x.startswith("."))
            for n in sorted(names):
                p = Path(d) / n
                if self.allowed(p) and p.is_file() and p.stat().st_size <= MAX_FILE:
                    yield p

    def rel(self, p):
        return str(p.relative_to(self.root))

    def read(self, rel, start=1, lines=200):
        p = self.root / rel
        text = self._load(p)
        if text is None:
            return f"No readable file at {rel}"
        rows = text.splitlines()
        start = max(1, start)
        body = "\n".join(rows[start - 1 : start - 1 + min(lines, 400)])[:24_000]
        return f"{rel} (from line {start} of {len(rows)})\n{body}"

    def search(self, query, limit=25):
        """Rank files by how many of the words they contain, then show matching lines."""
        words = [w for w in query.lower().split() if len(w) > 2] or [query.lower()]
        hits = []
        for p in self.files():
            text = self._load(p) or ""
            low = (self.rel(p) + "\n" + text).lower()
            found = [w for w in words if w in low]
            if not found:
                continue
            rows = sorted(
                ((sum(w in r.lower() for w in words), i, r) for i, r in enumerate(text.splitlines(), 1)),
                key=lambda x: (-x[0], x[1]),
            )[:3]
            doc = p.suffix.lower() in {".md", ".txt"}
            hits.append((len(found), doc, self.rel(p), [f"  {i}: {r.strip()[:240]}" for n, i, r in rows if n]))
        hits.sort(key=lambda h: (-h[0], not h[1], h[2]))
        return "\n".join("\n".join([h[2], *h[3]]) for h in hits[:limit]) or "Nothing found."

    def brief(self, budget=45_000):
        """Main documents, loaded up front so most answers need no lookup."""
        files = list(self.files())
        docs = [p for p in files if p.suffix.lower() == ".md"]

        def rank(p):
            n = p.name.lower()
            first = 0 if n.startswith(("readme", "executive", "mission", "ai_context")) else 1
            return (len(p.relative_to(self.root).parts) > 1, first, -p.stat().st_mtime)

        out, used = [], 0
        for p in sorted(docs, key=rank):
            text = (self._load(p) or "")[:9_000]
            if used + len(text) > budget:
                continue
            out.append(f'<file path="{self.rel(p)}">\n{text}\n</file>')
            used += len(text)
        listing = "\n".join(self.rel(p) for p in files[:250])
        more = f"\n(and {len(files) - 250} more)" if len(files) > 250 else ""
        return f"# Project: {self.label}\n\n" + "\n".join(out) + f"\n\n## Files you can look up\n{listing}{more}"


def discover_projects(directory, configured):
    """Enumerate direct children only. Aliases never grant additional access."""
    root = Path(directory).expanduser().resolve()
    entries = [p for p in root.iterdir() if not p.name.startswith(".")]
    folders = {p for p in entries if not p.is_symlink() and p.is_dir()}
    aliases = {}
    for entry in entries:
        if entry.is_symlink():
            try:
                target = entry.resolve(strict=True)
            except (OSError, RuntimeError):
                continue
            if target in folders:
                aliases.setdefault(target, []).append(entry.name)

    overrides = {Path(c["path"]).expanduser(): c for c in configured}
    projects = {}
    for folder in folders:
        item = overrides.get(folder, {})
        label = item.get("label", folder.name)
        if folder in aliases:
            label += " (" + ", ".join(sorted(aliases[folder])) + ")"
        project = Project(item.get("id", "code:" + folder.name), label, folder)
        if project.root == folder:
            projects[project.id] = project
    return projects
