"""Several projects at once: what may be opened, what is refused, and what happens when the choice changes. Google is a stand-in."""
import asyncio
import json
import os
import re
import stat
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

sys.path[:0] = [str(Path(__file__).parent.parent), str(Path(__file__).parent)]
from claude_agent_sdk import tool

import transcripts
from brain import Brain, logged
from drive import Drive, DriveError
from fake_google import Google
from knowledge import Project, redact

CFG = {"name": "Ava", "user_name": "Friend", "model": "claude-x"}
text = lambda r: r["content"][0]["text"]


class Base(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        for name, words in (("alpha", "Alpha ships the tutor in May.\npilot of six schools"), ("beta", "Beta is a billing tool.\npilot with two shops")):
            (self.dir / name).mkdir()
            (self.dir / name / "README.md").write_text(words)
        self.alpha, self.beta = Project("a", "Alpha", self.dir / "alpha"), Project("b", "Beta", self.dir / "beta")
        self.google = Google().start()
        self.addCleanup(self.google.server.server_close)
        self.addCleanup(self.google.server.shutdown)
        env = patch.dict(os.environ, {"AVATAR_FAKE_GOOGLE": self.google.url, "AVATAR_TRANSCRIPTS": str(self.dir / "talks")})
        env.start()
        self.addCleanup(env.stop)
        self.drive = Drive(self.dir / "state/google.json")

    def sign_in(self):
        self.drive.set_client("123-abc.apps.googleusercontent.com", "GOCSPX-abcdefghijk")
        _, state = self.drive.begin("http://localhost/drive/callback")
        self.drive.finish(state, "code-1")

    async def brain(self, *projects):
        b = Brain(CFG, list(projects))
        b.look = "a man in a robe"  # as the server sets it
        made = {}
        async def connect(_path, search, read):
            made.update(search=search.handler, read=read.handler)
        with patch.object(b, "_connect", connect):
            await b.start()
        self.addAsyncCleanup(b.close)
        made |= {t.name: t.handler for t in b.checks}
        async def use(_tool, **a):
            return text(await made[_tool](a))
        return b, use


class CodeProjects(Base):
    async def test_search_and_read_name_the_project(self):
        b, use = await self.brain(self.alpha, self.beta)
        found = await use("search", query="pilot")
        self.assertRegex(found, r"(?s)\[Alpha \(code folder\)\].*six schools.*\[Beta \(code folder\)\].*two shops")
        self.assertNotIn("six schools", await use("search", query="pilot", project="Beta"))
        self.assertIn("Say which project", await use("read", path="README.md"))
        self.assertIn("[Alpha (code folder)]", await use("read", path="README.md", project="alpha"))
        for path in ("../beta/README.md", str(self.dir / "beta/README.md")):
            self.assertIn("No readable file", await use("read", path=path, project="Alpha"))

    async def test_a_failing_tool_leaves_a_traceback(self):
        @tool("search", "", {})
        async def broken(a):
            raise TypeError("'str' object is not callable")
        with self.assertLogs("avatar", "ERROR") as log, self.assertRaises(TypeError):
            await logged(broken).handler({"query": "private words"})
        self.assertIn("search failed: TypeError", log.output[0].splitlines()[0])  # the line the health check shows
        self.assertIn("in broken", log.output[0])
        self.assertNotIn("private words", log.output[0])

    async def test_one_project_works_as_before(self):
        b, use = await self.brain(self.alpha)
        self.assertIn("six schools", await use("read", path="README.md"))
        self.assertIn(self.alpha.brief(), b.private)
        self.assertIsInstance(transcripts.home(b.known), Project)

    async def test_a_project_that_is_not_hot_is_refused(self):
        b, use = await self.brain(self.alpha)
        self.assertIn("not hot", await use("read", path="README.md", project="Beta"))
        self.assertIn("not hot", await use("search", query="pilot", project="Beta"))
        self.assertNotIn("shops", await use("search", query="pilot"))

    async def test_changes_while_talking(self):
        b, use = await self.brain(self.alpha)
        await b.introduce(b.set_hot([self.alpha, self.beta]))
        self.assertIn("two shops", await use("read", path="README.md", project="Beta"))
        self.assertIn("Added: Beta", b.notes[0])
        self.assertIn("billing tool", b.notes[1])
        b.notes.clear()
        b.set_hot([self.beta])
        self.assertIn("Removed, files closed: Alpha", b.notes[0])
        self.assertIn("not hot", await use("read", path="README.md", project="Alpha"))
        self.assertNotIn("six schools", await use("search", query="pilot"))
        b.set_hot([])
        self.assertIn("No project is hot", await use("search", query="pilot"))

    async def test_a_lookup_under_way_is_dropped_when_its_project_is_removed(self):
        slow = Project("s", "Slow", self.dir / "alpha")
        slow.search = lambda *a, **k: time.sleep(0.2) or "hidden words"
        b, use = await self.brain(slow, self.beta)
        task = asyncio.create_task(use("search", query="pilot"))
        await asyncio.sleep(0.05)
        b.set_hot([self.beta])
        self.assertNotIn("hidden words", await task)
        self.assertNotIn("hidden words", b.private)

    async def test_introductions_share_one_budget(self):
        import brain
        many = []
        for i in range(brain.LIMIT):
            (self.dir / f"p{i}").mkdir()
            (self.dir / f"p{i}/README.md").write_text(f"Project {i} " + "words " * 5000)
            many.append(Project(f"p{i}", f"P{i}", self.dir / f"p{i}"))
        b, _ = await self.brain(*many)
        self.assertLessEqual(b.used, brain.ROOM)
        self.assertTrue(all(f"Project {i} words" in b.private for i in range(brain.LIMIT)))
        for _ in range(12):
            b.set_hot(many[:1])
            await b.introduce(b.set_hot(many))
        self.assertLess(b.used, brain.TOTAL * 2.5)  # what is added later shrinks to a sentence or two

    def test_secrets_and_links_stay_closed(self):
        root = self.dir / "alpha"
        for name in (".env", "prod.env.txt", "id_rsa.txt", "service-account.md", "aws-credentials.md"):
            (root / name).write_text("pilot hidden")
        os.symlink(self.dir / "beta", root / "link")
        os.symlink(self.dir / "beta/README.md", root / "link.md")
        (root / "setup.md").write_text("pilot\nkey sk-ant-abcdefghijklmnop\n-----BEGIN PRIVATE KEY-----\nMIIabc\n-----END PRIVATE KEY-----\nend")
        everything = self.alpha.search("pilot hidden") + self.alpha.brief() + self.alpha.overview() + self.alpha.read("setup.md")
        for leak in ("pilot hidden", "shops", "sk-ant", "MIIabc"):
            self.assertNotIn(leak, everything)
        for path in ("link/README.md", "link.md", ".env", "id_rsa.txt"):
            self.assertIn("No readable file", self.alpha.read(path), path)
        self.assertEqual(redact("a risk-averse task-list and AKIAABCDEFGHIJKLMNOP"), "a risk-averse task-list and [key removed]")

    async def test_a_job_names_one_code_project(self):
        self.sign_in()
        b, _ = await self.brain(self.alpha, self.beta)
        b.builders, b.may_build, b.notify = Mock(agents={"claude": {"label": "Claude"}}), lambda: True, AsyncMock()
        draft = next(t for t in b.job_tools() if t.name == "draft_job").handler
        job = lambda target: draft({"request": "Do it", "title": "x", "target": target})
        for target in ("topic", "Gamma", "code folder"):
            self.assertIn("Not drafted", text(await job(target)), target)
            self.assertIsNone(b.draft)
        await job("beta")
        self.assertEqual((b.draft["root"], b.draft["project"]), (str(self.beta.root), "Beta"))
        b.set_hot([self.alpha, self.drive.folder("clinic")])
        self.assertIsNone(b.draft)  # its project was closed
        self.assertIn("not in Google Drive", text(await job("Clinic Pilot")))
        await job("topic")  # only one code project is left
        self.assertEqual(b.draft["root"], str(self.alpha.root))

    async def test_past_talks_need_all_their_projects(self):
        def talk(projects, words):
            t = transcripts.Transcript(transcripts.home(projects), "claude-x", "Friend", "Ava")
            t.question(words)
            return t
        talk([self.alpha], "purple alone")
        both = talk([self.alpha, self.beta], "purple together")
        self.assertIn("several", str(both.path))
        b, use = await self.brain(self.alpha)
        self.assertNotIn("together", await use("find_talks", words="purple"))
        self.assertEqual(await use("read_talk", name=both.path.name), "No such conversation.")
        b.set_hot([self.beta, self.alpha])
        found = await use("find_talks", words="purple")
        self.assertIn("alone", found)
        self.assertIn("about Alpha and Beta", found)
        self.assertIn("together", await use("read_talk", name=both.path.name))

    async def test_a_conversation_that_grows_moves_to_a_shared_file(self):
        b, _ = await self.brain(self.alpha)
        b.transcript = t = transcripts.Transcript(transcripts.home(b.known), "claude-x", "Friend", "Ava")
        t.question("Hi")
        t.answer("Hello")
        first = t.path
        b.set_hot([self.alpha, self.beta])
        t.answer(" both of you")
        self.assertNotIn("both", first.read_text())
        self.assertIn(f"Continues: {first.name}", t.path.read_text())
        shared = t.path
        b.set_hot([self.alpha])
        t.end()
        self.assertEqual(t.path, shared)  # it still holds what Beta's files said


class DriveFolders(Base):
    def test_signing_in(self):
        with self.assertRaises(DriveError):
            self.drive.set_client("nonsense", "x")
        self.drive.set_client("123-abc.apps.googleusercontent.com", "GOCSPX-abcdefghijk")
        url, state = self.drive.begin("https://x/drive/callback")
        self.assertIn("drive.readonly", url)
        self.assertNotIn("GOCSPX", url)
        with self.assertRaises(DriveError):
            self.drive.finish("made up", "code-1")
        self.drive.finish(state, "code-1")
        self.assertEqual(self.drive.status()["email"], "friend@example.com")
        self.assertNotIn("refresh", json.dumps(self.drive.status()))
        self.assertEqual(stat.S_IMODE(self.drive.store.stat().st_mode), 0o600)
        self.assertTrue(Drive(self.drive.store).connected)  # survives a restart
        with self.assertRaises(DriveError):
            self.drive.finish(state, "code-1")  # once only

    def test_without_the_permission_it_is_not_connected(self):
        self.google.scope = "openid"
        with self.assertRaises(DriveError):
            self.sign_in()
        self.assertFalse(self.drive.connected)

    def test_reads_each_kind(self):
        self.sign_in()
        p = self.drive.folder("clinic")
        self.assertIn("four nurses", p.read("Notes/Kickoff notes"))
        self.assertIn("30 June 2027", p.read("Contract.pdf"))
        costs = p.read("Costs")
        self.assertIn("Tablets, 1200", costs)
        self.assertIn("[tab Actual]\nTablets, 1350", costs)
        self.assertIn("calmer", p.read("Pitch deck"))
        self.assertIn("pharmacy", p.read("todo.md"))
        self.assertNotIn("sk-ant", p.read("todo.md"))
        self.assertIn("I can't read a Word file", p.read("Old plan.docx"))
        self.assertIn("only pictures", p.read("Scan.pdf"))
        self.assertIn("passwords", p.read("Passwords"))
        self.assertIn("shortcut", p.read("Payroll link"))

    def test_search_finds_words_inside_and_names(self):
        self.sign_in()
        p = self.drive.folder("clinic")
        found = p.search("nurses budget Maria's")
        self.assertIn("Notes/Kickoff notes (Google Doc", found)
        self.assertIn("40 thousand", found)
        self.assertIn("30 June", p.search("contract"))
        self.assertIn("Old plan.docx", p.search("plan"))
        self.assertNotIn("hunter2", p.search("pilot hunter2"))

    def test_nothing_outside_the_folder(self):
        self.sign_in()
        p = self.drive.folder("clinic")
        self.assertNotIn("salary", p.search("pilot salary"))
        self.assertNotIn("Nine clinics", p.search("pilot"))
        self.assertNotIn("Payroll (", p.overview())
        for path in ("payroll", "Payroll", "../Family/Payroll", "Family/Payroll", "https://docs.google.com/document/d/payroll/edit", "' or name contains '"):
            self.assertIn("No file called", p.read(path), path)
        p.search("x') or ('rootfolder' in parents) or (name contains 'a")
        for path, q in self.google.asked:  # Google itself is never asked for anything outside
            if path.endswith("/files") and "q" in q:
                self.assertRegex(q["q"], r"'(clinic|notes)' in parents")
            self.assertNotIn("payroll", path)

    def test_a_file_moved_out_is_closed_even_before_the_next_listing(self):
        self.sign_in()
        p = self.drive.folder("clinic")
        self.assertIn("four nurses", p.read("Notes/Kickoff notes"))
        p.checked.clear()
        self.google.files["notes"]["parents"] = ["private"]
        self.assertIn("No file called", p.read("Notes/Kickoff notes"))
        p.checked.clear()
        self.assertNotIn("four nurses", p.search("nurses"))

    def test_only_real_folders_can_be_picked(self):
        self.sign_in()
        for id in ("rootfolder", "root", "kickoff", "link", "missing", "a/../b", "x' or '"):
            with self.assertRaises(DriveError, msg=id):
                self.drive.folder(id)
        self.google.files["sales"]["trashed"] = True
        with self.assertRaises(DriveError):
            self.drive.folder("sales")

    def test_signing_out_closes_everything(self):
        self.sign_in()
        p = self.drive.folder("clinic")
        p.read("Notes/Kickoff notes")
        self.drive.sign_out()
        self.assertEqual(self.google.revoked, ["refresh-1"])
        self.assertNotIn("nurses", p.read("Notes/Kickoff notes") + p.search("nurses"))
        self.sign_in()  # perhaps as someone else
        self.assertIn("picked again", p.read("Notes/Kickoff notes"))
        self.assertNotIn("refresh-1", Path(self.drive.store).with_suffix(".tmp").name)

    def test_an_expired_sign_in_is_explained(self):
        self.sign_in()
        p = self.drive.folder("clinic")
        self.google.expired, self.drive.access = True, None
        self.assertIn("Sign in again", p.search("pilot"))
        self.assertIn("expired", self.drive.status()["problem"])

    async def test_mixed_with_code(self):
        self.sign_in()
        b, use = await self.brain(self.alpha, self.drive.folder("clinic"))
        self.assertIn("Kickoff notes", b.private)
        self.assertNotIn("four nurses", b.private)  # only the names, until it is looked up
        found = await use("search", query="pilot")
        self.assertIn("[Alpha (code folder)]", found)
        self.assertIn("[Clinic Pilot (Google Drive)]", found)
        b.set_hot([self.alpha])
        self.assertIn("not hot", await use("read", path="Contract.pdf", project="Clinic Pilot"))
        b.asked, b.user_turn = "What is new?", True
        r = await b.check_search({"tool_input": {"query": "pilot starts on march 9 with four nurses"}}, None, None)
        self.assertIn("deny", json.dumps(r))  # what was read stays out of web searches

    async def test_models_without_tools_get_only_what_is_hot(self):
        import subscriptions
        self.sign_in()
        with patch.object(subscriptions, "command", return_value=["true"]):
            b = subscriptions.SubscriptionBrain({**CFG, "model": "chatgpt/x"}, [self.alpha, self.drive.folder("clinic")])
            await b.start()
        self.assertIn("Kickoff notes", b.prompt)
        b.set_hot([self.beta])
        sent = []
        async def run(*a, **k):
            return Mock(returncode=0, communicate=AsyncMock(side_effect=lambda p: sent.append(p.decode()) or (b"Fine.", b"")))
        with patch("asyncio.create_subprocess_exec", run):
            [e async for e in b.ask("Hello", lambda: True)]
        self.assertNotIn("Kickoff notes", sent[0])
        self.assertNotIn("six schools", sent[0])
        self.assertIn("billing", sent[0])


class Server(Base):
    def setUp(self):
        super().setUp()
        import server
        self.server = server
        for name, value in (("drive", self.drive), ("projects", lambda: {"a": self.alpha, "b": self.beta}), ("brains", {}), ("current", None)):
            p = patch.object(server, name, value)
            p.start()
            self.addCleanup(p.stop)
        p = patch.object(Brain, "_connect", AsyncMock())
        p.start()
        self.addCleanup(p.stop)

    async def talk(self, **headers):
        t = self.server.Talk(Mock(headers=headers or {"host": "localhost"}, send_text=AsyncMock()))
        t.said = lambda kind: [m for m in (json.loads(c.args[0]) for c in t.ws.send_text.call_args_list) if m["type"] == kind]
        async def tell(**m):
            await t.control(m)
            while t.tasks:
                await asyncio.gather(*t.tasks)
        t.tell = tell
        self.addAsyncCleanup(self.close)
        return t

    async def close(self):
        for b in self.server.brains.values():
            await b.close()

    async def test_the_choice_changes_without_a_new_conversation(self):
        self.sign_in()
        t = await self.talk()
        await t.tell(type="setup", hot=["a"])
        b = self.server.brains[t.session]
        b.transcript.question("Hi")
        await t.tell(type="hot", hot=["a", "b", "drive:clinic"])
        self.assertIs(self.server.brains[t.session], b)
        self.assertEqual([p.label for p in b.hot], ["Alpha", "Beta", "Clinic Pilot"])
        self.assertEqual([p["source"] for p in t.said("hot")[-1]["hot"]], ["code folder", "code folder", "Google Drive"])
        await t.tell(type="setup", hot=["b", "a", "drive:clinic"])  # the page was reloaded
        self.assertIs(self.server.brains[t.session], b)
        await t.tell(type="hot", hot=["b"])
        self.assertEqual([p.id for p in b.hot], ["b"])
        await t.tell(type="setup", project="a")  # a topic from the plain menu has its own conversation
        self.assertIsNot(self.server.brains[t.session], b)
        await t.tell(type="setup", hot=["b"], fresh=True)
        self.assertNotIn(b, self.server.brains.values())

    async def test_removing_is_immediate_even_while_adding_is_slow(self):
        t = await self.talk()
        await t.tell(type="setup", hot=["a"])
        b, real = self.server.brains[t.session], self.server.open_projects
        def slow(*a):
            time.sleep(0.2)
            return real(*a)
        with patch.object(self.server, "open_projects", slow):
            await t.control({"type": "hot", "hot": ["b"]})
            self.assertEqual(b.hot, [])
            await t.control({"type": "hot", "hot": []})  # changed their mind
            while t.tasks:
                await asyncio.gather(*t.tasks)
        self.assertEqual(b.hot, [])

    async def test_bad_choices(self):
        t = await self.talk()
        await t.tell(type="setup", hot=["a"])
        for ids in ([f"x{i}" for i in range(9)], ["a", "a"], "a", [1], None):
            await t.tell(type="hot", hot=ids)
            self.assertTrue(t.said("hot")[-1]["error"], ids)
            self.assertEqual([p.id for p in t.hot], ["a"])
        await t.tell(type="hot", hot=["a", "/etc", "../x", "drive:clinic"])  # not signed in
        self.assertEqual([p.id for p in t.hot], ["a"])
        self.assertEqual(len(t.said("hot")[-1]["problems"]), 3)

    async def test_other_people_get_no_drive(self):
        self.sign_in()
        t = await self.talk()
        await t.tell(type="setup", hot=["a", "drive:clinic"])
        await t.tell(type="hot", hot=["a"])
        mine = self.server.brains[t.session]
        other = await self.talk(host="x.ts.net", **{"tailscale-user-login": "eve@github"})
        await other.tell(type="setup", hot=["a", "drive:clinic"])
        self.assertEqual([p.id for p in other.hot], ["a"])
        self.assertIsNot(self.server.brains[other.session], mine)  # nor a conversation that has read it

    async def test_signing_out_closes_open_conversations(self):
        self.sign_in()
        t = await self.talk()
        await t.tell(type="setup", hot=["a", "drive:clinic"])
        self.drive.sign_out()
        with patch.object(self.server, "current", t):
            await self.server.drive_gone()
        self.assertEqual([p.id for p in self.server.brains[t.session].hot], ["a"])

    async def test_it_knows_its_face(self):
        t = await self.talk()
        with patch.object(self.server, "FACES", {"x": {"voice": "v", "look": "a man in a robe"}, "y": {"voice": "v", "look": "a woman in a suit"}}):
            await t.tell(type="setup", hot=["a"], face="x")
            b = self.server.brains[t.session]
            self.assertIn("a man in a robe", Path(b.prompt_file).read_text())
            self.assertEqual(b.notes, [])
            await t.tell(type="setup", hot=["a"], face="y")
            self.assertIs(self.server.brains[t.session], b)
            self.assertIn("you are now a woman in a suit", b.notes[0])

    async def test_nothing_hot_then_something(self):
        t = await self.talk()
        await t.tell(type="setup", hot=[])
        self.assertTrue(t.said("ready"))
        await t.tell(type="hot", hot=["a"])
        self.assertEqual([p.id for p in self.server.brains[t.session].hot], ["a"])

    def test_the_drive_pages(self):
        from starlette.testclient import TestClient
        web = lambda host="localhost", **h: TestClient(self.server.app, base_url=f"http://{host}", headers=h, follow_redirects=False)
        mine, origin = web(), {"origin": "http://localhost"}
        for path in ("/drive/status", "/drive/folders", "/drive/signin", "/drive/callback?state=a&code=b"):
            self.assertEqual(web("evil.example").get(path).status_code, 403, path)
            self.assertEqual(web(**{"tailscale-user-login": "eve@github"}).get(path).status_code, 403, path)
        client = {"id": "123-abc.apps.googleusercontent.com", "secret": "GOCSPX-abcdefghijk"}
        self.assertEqual(mine.post("/drive/client", json=client).status_code, 403)
        self.assertEqual(mine.post("/drive/client", json=client, headers={"origin": "http://evil.example"}).status_code, 403)
        self.assertEqual(mine.post("/drive/client", json=client, headers=origin).status_code, 200)
        self.assertNotIn("GOCSPX", mine.get("/drive/status").text)
        go = mine.get("/drive/signin")
        state = re.search(r"state=([\w-]+)", go.headers["location"])[1]
        self.assertEqual(web().get(f"/drive/callback?state={state}&code=code-1").status_code, 400)  # another browser
        self.assertIn("friend@example.com", mine.get(f"/drive/callback?state={state}&code=code-1").text)
        self.assertEqual([f["name"] for f in mine.get("/drive/folders").json()], ["Clinic Pilot", "Family", "Sales"])
        self.assertEqual([f["name"] for f in mine.get("/drive/folders?words=note").json()], ["Notes"])
        self.assertEqual(mine.post("/drive/signout", json={}, headers=origin).json(), {"cancelled": True})


if __name__ == "__main__":
    unittest.main()
