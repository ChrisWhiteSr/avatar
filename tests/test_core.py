import asyncio
import os
from unittest.mock import AsyncMock, Mock, patch
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from knowledge import Project, discover_projects
from speech import Chunker, sounds


class Knowledge(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        (base / "p/docs").mkdir(parents=True)
        (base / "p/README.md").write_text("The tutor engine picks lessons")
        (base / "p/.env").write_text("KEY=tutor")
        (base / "p/laptop.env").write_text("KEY=tutor")
        (base / "p/my-secrets.md").write_text("tutor")
        (base / "outside.md").write_text("tutor outside")
        os.symlink(base / "outside.md", base / "p/link.md")
        self.p = Project("p", "P", base / "p")

    def tearDown(self):
        self.tmp.cleanup()

    def test_activity_order(self):
        import server
        from unittest.mock import patch
        root = self.p.root.parent
        for name in ("Alpha", "Zulu", "Beta"):
            folder = root / name
            folder.mkdir()
            os.utime(folder, (100, 100))
        items = discover_projects(root, [])
        del items["code:p"]
        path = root / "Zulu/notes.md"
        path.touch()
        os.utime(path, (300, 300))
        os.utime(path.parent, (100, 100))
        with patch.object(server, "projects", return_value=items):
            self.assertEqual([p["label"] for p in server.config()["projects"]], ["Zulu", "Alpha", "Beta"])

    def test_discovery(self):
        root = self.p.root.parent
        (root / ".hidden").mkdir()
        (root / "alias").symlink_to(root / "p")
        (root / "external").symlink_to(root.parent)
        labels = [{"id": "p", "path": str(root / "p"), "label": "Pinned"}]
        items = discover_projects(root, labels)
        self.assertEqual(list(items), ["p"])
        self.assertEqual(items["p"].label, "Pinned (alias)")
        (root / "New project").mkdir()
        self.assertIn("code:New project", discover_projects(root, labels))

    def test_only_safe_files(self):
        self.assertEqual([self.p.rel(f) for f in self.p.files()], ["README.md"])

    def test_read_refuses_everything_else(self):
        for rel in ("../outside.md", "/etc/passwd", ".env", "laptop.env", "link.md", "my-secrets.md", "docs"):
            self.assertTrue(self.p.read(rel).startswith("No readable file"), rel)
        self.assertIn("tutor engine", self.p.read("README.md"))

    def test_guard(self):
        root = self.p.root
        (root / "credentials").mkdir()
        (root / "credentials/data.md").write_text("restricted")
        (root / "api-key.md").write_text("restricted")
        (root / "huge.md").write_text("x" * 400001)
        (root / "alias").symlink_to(root / "docs")
        (root / "docs/file.md").write_text("OK")
        for path in ("credentials/data.md", "api-key.md", "huge.md", "alias/file.md"):
            self.assertTrue(self.p.read(path).startswith("No readable file"), path)
        self.assertNotIn("restricted", self.p.brief())
        self.assertEqual(self.p.search("restricted"), "Nothing found.")

    def test_search(self):
        self.assertIn("README.md", self.p.search("tutor engine"))
        self.assertNotIn("KEY", self.p.search("tutor"))


class Turns(unittest.IsolatedAsyncioTestCase):
    async def test_model_switch_isolates_session_and_rejects_unknown(self):
        import server
        talk = server.Talk(AsyncMock())
        original = talk.session
        with patch.object(talk, "warm", AsyncMock()) as warm:
            await talk.control({"type": "setup", "model": "chatgpt/gpt-6.3-astra"})
            await asyncio.gather(*talk.tasks)
            self.assertNotEqual(original, talk.session)
            warm.assert_awaited_once_with(talk.turn, talk.session, False)
            await talk.control({"type": "setup", "model": "unknown"})
            self.assertEqual(warm.call_count, 1)
            self.assertIn("Unknown model", talk.ws.send_text.call_args.args[0])

    async def test_interrupted_transcription(self):
        import server
        talk = server.Talk(AsyncMock())
        loop = asyncio.get_running_loop()
        result = loop.create_future()
        with patch.object(server, "speech", Mock()), patch.object(loop, "run_in_executor", return_value=result):
            task = asyncio.create_task(talk.heard(0, bytes(10)))
            await asyncio.sleep(0)
            await talk.stop()
            result.set_result("old question")
            await task
        talk.ws.send_text.assert_not_awaited()

    async def _pause_then(self, before_second):
        """First half is interrupted during transcription, then a second half arrives."""
        import server
        talk = server.Talk(AsyncMock())
        asked = []

        class FakeBrain:
            active = False

            async def interrupt(self):
                pass

            async def ask(self, text, valid):
                if valid():
                    asked.append(text)
                return
                yield

        brain, loop = FakeBrain(), asyncio.get_running_loop()
        results = [loop.create_future(), loop.create_future()]
        with (patch.object(server, "speech", Mock()), patch.dict(server.brains, {talk.session: brain}),
              patch.object(server, "get_brain", AsyncMock(return_value=brain)), patch.object(server, "current", talk),
              patch.object(loop, "run_in_executor", side_effect=results)):
            await talk.begin(bytes(10))
            await asyncio.sleep(0)
            await before_second(talk)
            await talk.begin(bytes(10))
            results[0].set_result("I think we should")
            await asyncio.sleep(0)
            results[1].set_result("launch in March")
            while talk.tasks:
                await asyncio.sleep(0)
        return asked

    async def test_pause_mid_sentence_keeps_both_halves(self):
        self.assertEqual(await self._pause_then(lambda t: t.stop()), ["I think we should launch in March"])

    async def test_topic_change_drops_the_old_half(self):
        import server
        with patch.object(server.Talk, "warm", AsyncMock()):
            asked = await self._pause_then(lambda t: t.control({"type": "setup"}))
        self.assertEqual(asked, ["launch in March"])

    async def test_stale_question_waiting_for_session(self):
        from brain import Brain
        brain = Brain({}, None)
        brain.client = AsyncMock()
        async with brain.lock:
            pending = asyncio.create_task(anext(brain.ask("old", lambda: False), None))
            await asyncio.sleep(0)
        self.assertIsNone(await pending)
        brain.client.query.assert_not_awaited()


class Chunks(unittest.TestCase):
    def run_words(self, s):
        c = Chunker()
        return [x for w in s.split(" ") for x in c.feed(w + " ")] + c.flush()

    def test_sentences(self):
        self.assertEqual(self.run_words("Yeah. So Dr. Smith said 3.5 is fine. OK?"), ["Yeah.", "So Dr. Smith said 3.5 is fine.", "OK?"])

    def test_long_opening_starts_on_a_clause(self):
        self.assertEqual(self.run_words("The part that decides what comes next, mostly, is the tutor.")[0], "The part that decides what comes next,")
        self.assertEqual(self.run_words("Lesson Lab is a tutor that works out what you know.")[0], "Lesson Lab is a tutor that works out what you know.")
        self.assertEqual(self.run_words("Lesson Lab is a kind of tutor that works out what you know.")[0], "Lesson Lab is a kind of tutor")

    def test_mouth_shapes_have_no_gaps_inside_a_phrase(self):
        out = sounds("mˈAbi wi", [18, 2, 2, 2, 2, 2, 2, 2, 2, 1])
        self.assertEqual([s[0] for s in out], ["PP", "E", "I", "PP", "I", "U", "I"])
        self.assertAlmostEqual(out[0][1], 0.45)
        for a, b in zip(out, out[1:]):
            self.assertAlmostEqual(a[2], b[1])


if __name__ == "__main__":
    unittest.main()
