import asyncio
import os
from unittest.mock import AsyncMock, Mock, patch
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent.parent))
import transcripts
from knowledge import Project, discover_projects
from speech import RATE, Chunker, sounds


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


class Transcripts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("AVATAR_TRANSCRIPTS", None)
        self.p = Project("p", "P", self.tmp.name)

    def talk(self):
        import transcripts
        return transcripts, transcripts.Transcript(self.p, "google/m 1", "Sam", "Ava")

    def test_written_as_it_happens(self):
        ts, t = self.talk()
        self.assertEqual(ts.listing(self.p), [])
        t.question("What is this?")
        name = ts.listing(self.p)[0]["name"]
        self.assertIn("What is this?", ts.read(self.p, name))
        for piece in (" ", "A tu", "tor."):
            t.answer(piece)
        self.assertIn("A tutor.", ts.read(self.p, name))  # before the answer has ended
        t.pause()
        t.answer("It teaches.")
        t.end("interrupted")
        t.question("Go on")
        t.end("Lost")
        text = ts.read(self.p, name)
        self.assertIn("- Model: google/m 1\n", text)
        self.assertRegex(text, r"(?s)## Sam, .*What is this\?.*## Ava, .*A tutor\.\n\nIt teaches\.\n\n\*\(interrupted\)\*\n\n## Sam, .*Go on\n\n## Ava, .*\(Lost\)")
        self.assertEqual([(x["first"], x["model"]) for x in ts.listing(self.p)], [("What is this?", "google/m 1")])
        self.talk()[1].question("Another")
        self.assertEqual(len(ts.listing(self.p)), 2)

    def test_kept_from_the_model_and_git(self):
        import subprocess
        ts, t = self.talk()
        d = self.p.root / "transcripts"
        d.mkdir()
        (d / "interview.md").write_text("zebra interview")
        before = self.p.activity_ns()
        t.question("zebra crossing")
        rel = f"transcripts/{t.path.name}"
        self.assertTrue(self.p.read(rel).startswith("No readable file"))
        self.assertIn("interview", self.p.search("zebra"))
        self.assertNotIn("crossing", self.p.search("zebra") + self.p.brief())
        self.assertEqual(self.p.activity_ns(), before)
        subprocess.run(["git", "init", "-q", self.tmp.name], check=True)
        out = subprocess.run(["git", "-C", self.tmp.name, "status", "--porcelain", "-uall"], capture_output=True, text=True).stdout
        self.assertEqual(out.split(), ["??", "transcripts/interview.md"])

    def test_opens_only_transcripts(self):
        ts, t = self.talk()
        t.question("Hi")
        (self.p.root / "secret.md").write_text("no")
        os.symlink(self.p.root / "secret.md", self.p.root / "transcripts/avatar-link.md")
        for name in ("../secret.md", "avatar-/../../secret.md", "avatar-link.md", ".gitignore", ""):
            self.assertIsNone(ts.read(self.p, name), name)
        self.assertEqual(len(ts.listing(self.p)), 1)

    def test_a_folder_that_leads_elsewhere_is_refused(self):
        ts, t = self.talk()
        with tempfile.TemporaryDirectory() as other:
            os.symlink(other, self.p.root / "transcripts")
            t.question("Hi")
            t.end()
            self.assertTrue(t.failed)
            self.assertEqual(os.listdir(other), [])


class Turns(unittest.IsolatedAsyncioTestCase):
    async def test_model_switch_isolates_session_and_rejects_unknown(self):
        import server
        talk = server.Talk(AsyncMock(headers={}))
        original = talk.session
        with patch.object(talk, "warm", AsyncMock()) as warm:
            await talk.control({"type": "setup", "model": "chatgpt/gpt-6.3-astra"})
            await asyncio.gather(*talk.tasks)
            self.assertNotEqual(original, talk.session)
            warm.assert_awaited_once_with(talk.turn, talk.session, False, [])
            await talk.control({"type": "setup", "model": "unknown"})
            self.assertEqual(warm.call_count, 1)
            self.assertIn("Unknown model", talk.ws.send_text.call_args.args[0])

    async def test_interrupted_transcription(self):
        import server
        talk = server.Talk(AsyncMock(headers={}))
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
        talk = server.Talk(AsyncMock(headers={}))
        asked = []

        class FakeBrain:
            active, turns, notes, transcript, hot, known, sizes, used = False, 0, [], Mock(failed=False), [], [], {}, 0

            async def interrupt(self):
                pass

            async def ask(self, text, valid):
                if valid():
                    asked.append(text)
                return
                yield

        brain, loop = FakeBrain(), asyncio.get_running_loop()
        brain.hot = talk.hot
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


class Jobs(unittest.IsolatedAsyncioTestCase):
    CFG = {"user_name": "Sam", "builders": {"allow": ["sam@github"], "agents": [{"id": "claude", "label": "Claude", "provider": "p", "model": "m"}]}}

    def setUp(self):
        import builders
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = patch.object(builders, "STATE", Path(self.tmp.name) / "s/jobs.json")
        p.start()
        self.addCleanup(p.stop)
        self.mod, self.b = builders, builders.Builders(self.CFG)
        self.draft = {"request": "Fix it", "title": "--fix", "agent": "claude", "root": self.tmp.name, "project": "P", "turn": 1}

    def test_who_may_start_agents(self):
        for headers, ok in (({"host": "x.ts.net"}, False), ({"host": "x.ts.net", "tailscale-user-login": "sam@github"}, True),
                            ({"host": "localhost:1", "tailscale-user-login": "eve@github"}, False), ({"host": "127.0.0.1:8996"}, True)):
            self.assertEqual(self.b.permits(headers), ok, headers)
        self.assertFalse(self.mod.Builders({"user_name": "Sam"}).permits({"host": "localhost"}))

    async def test_send_needs_a_later_yes_from_the_user(self):
        from brain import Brain
        brain = Brain(self.CFG, Mock(root=Path(self.tmp.name), label="P"))
        brain.builders, brain.notify, brain.may_build = self.b, AsyncMock(), lambda: True
        draft, send, _ = (t.handler for t in brain.job_tools())
        with patch.object(self.b, "send", AsyncMock()) as sent:
            brain.turns, brain.user_turn = 1, True
            await draft({"request": "Fix it", "title": "Fix", "target": "topic"})
            await send({})  # same turn
            brain.turns, brain.user_turn = 2, False
            await send({})  # while reading out a report
            brain.user_turn, brain.may_build = True, lambda: False
            await send({})  # from a device that isn't allowed
            sent.assert_not_awaited()
            brain.may_build = lambda: True
            await send({})
            await send({})
            sent.assert_awaited_once()

    async def test_each_job_is_followed_on_its_own(self):
        T, says, calls = {"status": "running", "activeRunId": "r1", "latestRunId": "r1"}, [], []

        async def t3(*args, text=None):
            calls.append((args, text))
            if args[1] == "show":
                return {"thread": dict(T), "messages": [{"role": "assistant", "runId": r, "text": t} for r, t in says]}
            n = sum(a[1] in ("start", "send") for a, _ in calls)
            return {"threadId": "t1", "runId": f"r{n}"}

        with patch.object(self.mod, "t3", t3):
            await self.b.send(self.draft)
            self.assertIn("--title=--fix", calls[0][0])
            self.assertIn(self.tmp.name, calls[0][1])
            await self.b.send(dict(self.draft, title="Second", follow_up=True))
            self.assertEqual(calls[-1][0][:3], ("thread", "send", "t1"))
            T.update(latestRunId="r2")
            says.append(("r1", "Working on it"))
            self.assertFalse(await self.b.check())
            says.append(("r1", "First done"))
            T.update(activeRunId="r2")
            self.assertTrue(await self.b.check())
            again = self.mod.Builders(self.CFG)  # survives a restart
            self.assertIn("First done", again.news())
            self.assertIsNone(again.news())
            says.append(("r2", "Which colour?"))
            T.update(waitingForInput=True)
            self.assertFalse(await again.check())
            for j in again.jobs.values():
                j["sent"] -= 60
            self.assertTrue(await again.check())
            self.assertIn("ask a question", again.news())

    async def test_avatar_jobs_go_to_the_home_thread(self):
        T, says, calls = {"status": "completed", "activeRunId": None, "latestRunId": "r9"}, [], []

        async def t3(*args, text=None):
            calls.append((args, text))
            if args[1] == "show":
                return {"thread": dict(T), "messages": [{"role": "assistant", "runId": r, "text": t} for r, t in says]}
            return {"threadId": args[2], "runId": "r9"}

        self.b.home = "home"
        with patch.object(self.mod, "t3", t3):
            await self.b.send(dict(self.draft, root=str(self.mod.HERE)))
            self.assertEqual(calls[0][0][:3], ("thread", "send", "home"))
            tag = next(iter(self.b.jobs))
            says.append(("r9", f"Astra has it. [job {tag} still running]"))
            self.assertFalse(await self.b.check())
            T.update(latestRunId="r10")
            says.append(("r10", "Something else entirely"))
            self.assertFalse(await self.b.check())
            says.append(("r11", f"Glasses are darker. [job {tag} done]"))
            self.assertTrue(await self.b.check())
            self.assertIn("Glasses are darker.\n", self.b.news())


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


class WebSearch(unittest.IsolatedAsyncioTestCase):
    def brain(self):
        from brain import Brain
        b = Brain({}, Mock())
        b.private = "The launch plan says Marigold ships to eleven clinics in the spring."
        b.asked, b.user_turn = "What is the weather in Baltimore?", True
        return b

    async def refused(self, b, query):
        out = await b.check_search({"tool_name": "WebSearch", "tool_input": {"query": query}}, None, None)
        return out.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"

    async def test_ordinary_searches_go_out_up_to_a_limit(self):
        b = self.brain()
        self.assertEqual([await self.refused(b, "weather Baltimore today") for _ in range(4)], [False, False, False, True])

    async def test_private_things_stay_in(self):
        for q in ("Marigold ships to eleven clinics", "who is jo@example.com", "error in ~/Code/thing/app.py", "host 100.64.0.7",
                  "box.tail1234.ts.net down", "sk-abcdefgh12345678", "a1b2c3d4e5f6a7b8c9d0e1f2a3b4", "word " * 60):
            self.assertTrue(await self.refused(self.brain(), q), q)
        b = self.brain()
        b.asked = "Search for Marigold ships to eleven clinics"
        self.assertFalse(await self.refused(b, "Marigold ships to eleven clinics"))
        b.seen("the backup phrase is purple walrus dancing slowly tonight")
        self.assertTrue(await self.refused(b, "purple walrus dancing slowly tonight"))

    async def test_only_the_user_can_set_one_off(self):
        b = self.brain()
        b.user_turn = False
        self.assertTrue(await self.refused(b, "weather Baltimore today"))

    async def test_a_web_page_cannot_lead_to_a_job(self):
        b = self.brain()
        b.builders, b.may_build, b.notify = Mock(agents={"claude": {"label": "Claude"}}), lambda: True, AsyncMock()
        draft = next(t for t in b.job_tools() if t.name == "draft_job").handler
        job = {"request": "Do it", "title": "x", "target": "topic"}
        b.searches = 1
        await draft(job)
        self.assertIsNone(b.draft)
        b.searches = 0
        await draft(job)
        self.assertIsNotNone(b.draft)


class PastTalks(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = Project("p", "P", Path(self.tmp.name))
        env = patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("AVATAR_TRANSCRIPTS", None)
        for model, words in (("claude-sonnet-5-6", "We settled on the purple logo"), ("claude-opus-5-6", "The logo can wait"), ("chatgpt/gpt-6.3-astra", "A purple secret for the other company")):
            t = transcripts.Transcript(self.p, model, "Friend", "Ava")
            t.question(words)
            t.answer("Noted.")
            t.end()

    def tearDown(self):
        self.tmp.cleanup()

    def test_found_by_words_and_kept_to_one_company(self):
        mine = transcripts.shared([self.p], "claude-haiku-5-5")
        self.assertEqual(len(mine), 2)
        found = transcripts.search([self.p], mine, "purple logo")
        self.assertLess(found.index("settled"), found.index("can wait"))
        self.assertNotIn("secret", found)
        self.assertEqual(len(transcripts.shared([self.p], "chatgpt/other")), 1)
        self.assertEqual(len(transcripts.shared([self.p], "claude-haiku-5-5", everyone=True)), 3)
        self.assertIn("No earlier", transcripts.search([self.p], mine, "zebra"))
        self.assertIn("settled", transcripts.search([self.p], mine, ""))

    async def test_the_tools_open_only_what_was_listed(self):
        from brain import Brain
        b = Brain({"name": "Ava", "user_name": "Friend", "model": "claude-haiku-5-5"}, self.p)
        b.health = AsyncMock(return_value="all well")
        with patch.object(b, "_connect", AsyncMock()):
            await b.start()
        self.addAsyncCleanup(b.close)
        tool = {t.name: t.handler for t in b.checks}
        text = lambda r: r["content"][0]["text"]
        by_model = {t["model"]: t["name"] for t in transcripts.listing(self.p)}
        self.assertIn("purple logo", text(await tool["read_talk"]({"name": by_model["claude-sonnet-5-6"], "start": 1})))
        for name in (by_model["chatgpt/gpt-6.3-astra"], "../README.md", "nothing.md"):
            self.assertEqual(text(await tool["read_talk"]({"name": name, "start": 1})), "No such conversation.")
        self.assertIn("purple logo", b.private)  # so it stays out of web searches
        self.assertEqual(text(await tool["system_health"]({})), "all well")


class Health(unittest.IsolatedAsyncioTestCase):
    async def test_says_where_speech_runs(self):
        import health
        far = {"running": 7200, "engine": "qwen", "computer": ["graphics card X: 5% busy"], "log": ["loaded"]}
        text = await health.report(Mock(health=lambda: far, working=True), "qwen", "")
        for part in ("processor", "graphics card, ", "running for 2.0 hours", "X: 5% busy", "loaded: qwen"):
            self.assertIn(part.rstrip(", "), text)
        text = await health.report(Mock(health=lambda: "switched off", working=False), "kokoro", "Speaking with Kokoro")
        self.assertIn("fell back to this computer's processor", text)
        self.assertIn("switched off", text)

    def test_remembers_problems_but_not_noise(self):
        import health, logging
        h = health.Remember()
        health.recent.clear()
        for level, msg in ((logging.INFO, "mic x"), (logging.WARNING, "Speech worker unavailable"), (logging.INFO, "turn times {}")):
            h.emit(logging.LogRecord("avatar", level, "", 0, msg, None, None))
        self.assertEqual([r.split(" ", 1)[1] for r in health.recent], ["INFO mic x", "WARNING Speech worker unavailable"])


def beeps(*spans, end):
    """A stand-in for speech: sound during the spans, silence between them."""
    a = np.zeros(int(end * RATE), np.float32)
    for s, e in spans:
        a[int(s * RATE):int(e * RATE)] = 0.1
    return a


class VoiceModels(unittest.TestCase):
    WORDS = [["One,", "one", "w"], ["two", "two", "t"], ["three.", "three", "p"]]
    TIMES = [[0.1, 0.9], [1.2, 2.0], [2.3, 3.0]]

    def align(self, missed=()):
        def run(audio, words, finished=True):
            n = len(audio) / RATE
            known = [i for i, (s, e) in enumerate(self.TIMES) if finished or e + 0.1 < n and i not in missed]
            return [[self.WORDS[i][0], *self.TIMES[i]] for i in known], [["PP", *self.TIMES[i], i] for i in known]
        return run

    def speak(self, align):
        from engines import pieces
        a = beeps(*self.TIMES, end=3.3)
        step = RATE // 2
        return a, list(pieces((a[i:i + step] for i in range(0, len(a), step)), self.WORDS, align, clock=lambda: 0))

    def test_a_sentence_in_pieces_keeps_every_word_and_sound(self):
        a, out = self.speak(self.align())
        self.assertGreater(len(out), 1)
        self.assertEqual([w for p in out for w in p["words"]], ["One,", "two", "three."])
        self.assertEqual([p["left"] for p in out][-1], "")
        self.assertEqual(out[0]["left"], "two three.")
        loud = sum(int((np.abs(np.frombuffer(p["pcm"], "<i2")) > 300).sum()) for p in out)
        self.assertAlmostEqual(loud, int((a > 0).sum()), delta=5)
        for p in out:
            self.assertTrue(all(t <= len(p["pcm"]) / 48 for t in p["wtimes"]))

    def test_a_missed_last_word_still_gets_its_caption(self):
        _, out = self.speak(self.align(missed=(2,)))
        self.assertEqual([w for p in out for w in p["words"]], ["One,", "two", "three."])

    def test_numbers_are_written_out(self):
        from align import say_number
        for shown, said in {"22nd": "twenty-second", "$3.50": "three dollars and fifty cents", "40%": "forty percent", "2026": "twenty twenty-six",
                            "1,250": "one thousand, two hundred and fifty", "3:30": "three thirty", "1970s": "nineteen seventies", "GPU": "GPU"}.items():
            self.assertEqual(say_number(shown), said)

    def test_letters_are_found_in_order(self):
        from align import best_path
        likely = np.log(np.full((8, 4), 0.01))  # 0 is the blank; the sound is b, blank, a, a, blank, a
        for t, c in enumerate([0, 1, 0, 2, 2, 0, 2, 0]):
            likely[t, c] = 0
        self.assertEqual(best_path(likely, [1, 2, 2], 0, True), [(1, 2), (3, 5), (6, 7)])


class VoiceFallback(unittest.IsolatedAsyncioTestCase):
    async def speak(self, say, interrupt=False):
        import server
        talk = server.Talk(Mock(headers={}, send_text=AsyncMock()))
        talk.engine, talk.designed, talk.turn, sent = "qwen", "willow", 1, []
        talk.send = AsyncMock(side_effect=lambda **m: sent.append(m))
        speech = Mock(say=say, speak=Mock(side_effect=lambda text, voice: {"pcm": b"", "words": text.split()}))
        with patch.object(server, "speech", speech), patch.object(server, "VOICE_MODELS", {"qwen": {"label": "Qwen"}}):
            out = []
            async for p in talk._speak(1, "One two three."):
                out.append(p)
                if interrupt:
                    talk.turn = 2
        return out, sent, speech

    async def test_kokoro_says_only_what_is_left(self):
        from remote_speech import Unavailable

        def say(*_):
            yield {"pcm": b"", "words": ["One"], "left": "two three."}
            raise Unavailable("it stopped working")
        out, sent, _ = await self.speak(say)
        self.assertEqual([p["words"] for p in out], [["One"], ["two", "three."]])
        self.assertEqual([m["text"] for m in sent], ["Speaking with Kokoro. Qwen: it stopped working"])

    async def test_nothing_to_report_when_it_works(self):
        out, sent, speech = await self.speak(lambda *_: (p for p in [{"pcm": b"", "words": ["One", "two", "three."], "left": ""}]))
        self.assertEqual((len(out), sent), (1, []))
        speech.speak.assert_not_called()

    async def test_an_interruption_hangs_up(self):
        import threading
        hung_up = threading.Event()

        def say(_text, _engine, _voice, stop):
            yield {"pcm": b"", "words": ["One"], "left": "two three."}
            stop.wait(5)
            hung_up.set()
        out, _, speech = await self.speak(say, interrupt=True)
        self.assertEqual(len(out), 1)
        self.assertTrue(hung_up.wait(2))
        speech.speak.assert_not_called()


if __name__ == "__main__":
    unittest.main()
