"""Keep each conversation as a Markdown file in the topic's own transcripts folder, written while it happens."""
import datetime
import logging
import os
import re
from pathlib import Path

FOLDER = "transcripts"
NAME = re.compile(r"avatar-[\w.-]+\.md")  # only files with this name are ours. A project may keep other things in the folder
MINE = "avatar-*.md"
log = logging.getLogger("avatar")


def is_transcript(parts):
    """Is this path, relative to the topic, one of our files?"""
    return len(parts) == 2 and parts[0] == FOLDER and bool(NAME.fullmatch(parts[1]))


def folder(project):
    """Where a topic's conversations go. A test copy sets AVATAR_TRANSCRIPTS to stay out of the real projects."""
    if elsewhere := os.environ.get("AVATAR_TRANSCRIPTS"):
        return Path(elsewhere).resolve() / re.sub(r"[^\w.-]+", "_", project.id)
    return project.root / FOLDER


def prepare(d):
    d.mkdir(parents=True, exist_ok=True)
    if d.resolve() != d:
        raise OSError(f"{d} leads somewhere else")
    # These are private talks and some projects are public, so keep them out of Git
    ignore = d / ".gitignore"
    if not ignore.exists():
        ignore.write_text(f"# Private conversations with the avatar\n{MINE}\n.gitignore\n")
    elif not {MINE, "*"} & set(ignore.read_text().split()):
        with ignore.open("a") as f:
            f.write(f"\n{MINE}\n")


class Transcript:
    """One conversation. The file appears with the first words, and every later piece is added right away."""

    def __init__(self, project, model, user, avatar):
        self.project, self.model, self.user, self.avatar = project, model, user, avatar
        self.path = None
        self.failed = False
        self.answering = False

    def _add(self, text):
        try:
            if not self.path:
                d, now = folder(self.project), datetime.datetime.now()
                prepare(d)
                slug = re.sub(r"[^\w.]+", "-", self.model)
                for n in range(1, 100):
                    p = d / f"avatar-{now:%Y-%m-%d-%H%M%S}-{slug}{f'-{n}' if n > 1 else ''}.md"
                    try:
                        os.close(os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
                        break
                    except FileExistsError:
                        continue
                self.path = p
                text = f"# Conversation about {self.project.label}\n\n- Date: {now:%Y-%m-%d %H:%M}\n- Model: {self.model}\n{text}"
            fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as f:
                f.write(text)
            self.failed = False
        except OSError as e:  # talking matters more than the notes, but say so
            if not self.failed:
                log.error("could not save the conversation: %s", e)
            self.failed = True

    def _head(self, who):
        self._add(f"\n## {who}, {datetime.datetime.now():%H:%M}\n\n")

    def question(self, text):
        self._head(self.user)
        self._add(text.strip() + "\n")

    def answer(self, piece):
        if not self.answering:
            piece = piece.lstrip()
            if not piece:
                return
            self._head(self.avatar)
            self.answering = True
        self._add(piece)

    def pause(self):
        """The model stopped to look something up."""
        if self.answering:
            self._add("\n\n")

    def end(self, note=""):
        if note and not self.answering:
            self._head(self.avatar)
        if note or self.answering:
            self._add((f"\n\n*({note})*" if note and self.answering else f"*({note})*" if note else "") + "\n")
        self.answering = False


def listing(project):
    """Saved conversations, newest first."""
    found = []
    try:
        paths = sorted((p for p in folder(project).iterdir() if NAME.fullmatch(p.name) and p.is_file() and not p.is_symlink()), key=lambda p: p.name, reverse=True)
    except OSError:
        return found
    for p in paths:
        try:
            with p.open(encoding="utf-8", errors="replace") as f:
                rows = f.read(4000).splitlines()
        except OSError:
            continue
        fields = dict(r[2:].split(": ", 1) for r in rows[:6] if r.startswith("- ") and ": " in r)
        at = next((i for i, r in enumerate(rows) if r.startswith("## ")), len(rows))
        first = next((r for r in rows[at + 1:] if r.strip()), "")
        found.append({"name": p.name, "date": fields.get("Date", ""), "model": fields.get("Model", ""), "first": first[:140]})
    return found


def read(project, name):
    """One conversation's text, or None."""
    if not NAME.fullmatch(name):
        return None
    try:
        fd = os.open(folder(project) / name, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return None
