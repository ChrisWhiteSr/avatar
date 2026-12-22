"""Subscription CLI adapters. Expose only a filtered brief and recent dialogue."""
import asyncio
import datetime
import json
import shutil
from pathlib import Path

from brain import Brain, STYLE


def command(provider, model):
    home = Path.home()
    # Private filesystem, process list and environment. No project or user config mounts.
    args = ["bwrap", "--die-with-parent", "--unshare-pid", "--unshare-ipc",
            "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--dir", "/work",
            "--dir", "/home/avatar", "--chdir", "/work"]
    for path in ("/usr", "/bin", "/lib", "/lib64", "/etc/ssl", "/etc/resolv.conf",
                 "/etc/hosts", "/etc/nsswitch.conf"):
        if Path(path).exists():
            args.extend(["--ro-bind", path, path])
    if provider == "chatgpt":
        auth = ".codex/auth.json"
        if json.loads((home / auth).read_text()).get("auth_mode") != "chatgpt":
            raise ValueError("Sign in with ChatGPT using codex login.")
        binary = Path(shutil.which("codex")).resolve()
        if binary.suffix == ".js":
            binary = next(binary.parents[1].glob("node_modules/@openai/codex-linux-*/vendor/*/bin/codex"))
        flags = ["exec", "--ignore-user-config", "--ephemeral", "--skip-git-repo-check",
                 "--sandbox", "read-only", "--disable", "shell_tool", "--disable", "unified_exec",
                 "--no-subagents", "-c", 'web_search="disabled"', "-m", model, "-"]
    elif provider == "google":
        auth = ".gemini/antigravity-cli/antigravity-oauth-token"
        binary = Path(shutil.which("agy"))
        flags = ["--no-server", "--disable-slash-commands",
                 "--settings", json.dumps({"allowNonWorkspaceAccess": False,
                 "permissions": {"deny": ["command(*)", "read(*)", "write(*)"]}}),
                 "--model", model, "--input-format", "stream-json", "--output-format", "stream-json", "-p", ""]
    else:
        raise ValueError("Unknown provider")
    return args + ["--ro-bind", str(home / auth), "/home/avatar/" + auth,
                   "--ro-bind", str(binary), "/agent", "/agent", *flags]


class SubscriptionBrain(Brain):
    async def start(self):
        self.provider, self.model = self.cfg["model"].split("/", 1)
        self.args = command(self.provider, self.model)
        self.history = []
        self.process = None
        self.style = STYLE.format(name=self.cfg["name"], user=self.cfg["user_name"],
                             today=datetime.date.today().strftime("%B %-d, %Y"))
        self.style = self.style.replace('say a few words such as "let me check", then use your search and read tools.',
                                            'say what is missing. Never use tools.')
        await self.introduce()

    async def introduce(self, added=()):
        """These models can't look anything up. They get the introductions to whatever is hot with every question."""
        for _ in range(3):
            hot = list(self.hot)
            text = await self.introductions()
            if hot == self.hot:  # else it changed meanwhile, so start again
                self.prompt, self.told = self.style + self.looks() + text, {p.id for p in hot}
                return

    async def ask(self, text, valid):
        async with self.lock:
            if not valid():
                return
            if self.told != {p.id for p in self.hot}:  # never send a project that was just removed
                await self.introduce()
            prompt = self.prompt + "\nConversation (answer the last user message only):\n" + json.dumps(
                [*self.history, {"user": text}], ensure_ascii=False)
            if self.provider == "google":
                prompt = json.dumps({"event": "user", "message": {"role": "user", "content": [
                    {"type": "text", "text": prompt}]}}) + "\n"
            try:
                self.process = await asyncio.create_subprocess_exec(
                    *self.args, env={"HOME": "/home/avatar", "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"},
                    stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
                if not valid():
                    return
                out, _ = await asyncio.wait_for(self.process.communicate(prompt.encode()), 90)
                if not valid():
                    return
                answer = out.decode().strip()
                if self.provider == "google":
                    result = next((msg["result"] for line in reversed(answer.splitlines())
                                   if (msg := json.loads(line)).get("event") == "result"), {})
                    answer = result.get("response", "").strip() if result.get("status") == "SUCCESS" else ""
                if self.process.returncode or not answer:
                    yield "error", f"{self.model} unavailable. Check subscription sign-in or quota, or select another model."
                    return
                self.history = (self.history + [{"user": text, "assistant": answer[:4000]}])[-10:]
                yield "text", answer
            finally:
                await self.interrupt()
                self.process = None

    async def interrupt(self):
        proc = self.process
        if proc and proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            await proc.wait()
