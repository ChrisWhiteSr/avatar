import asyncio
import os
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

import panel
import server
import transcripts
from brain import Brain

ROLES = [dict(name=n, personality="test") for n in ("Ava", "Blair")]


class Panel(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.object(server, "PANEL", ROLES))
        self.enterContext(patch.object(server, "brains", {}))
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, AVATAR_TRANSCRIPTS=folder))
        self.t = t = server.Talk(Mock(headers={}))
        t.duo, t.name = True, ("test", 0)
        self.a, self.b = [Brain(dict(panel=True), []) for _ in ROLES]
        server.brains.update({t.session: self.a, t.partner: self.b})
        self.record = self.a.transcript = self.b.transcript = transcripts.Transcript(transcripts.Several([]), "test", "User", "Ava")
        self.prompts, self.audio = [], []
        self.events = asyncio.Queue()
        self.reply = "A long reply. Never repeat the unspoken tail."
        async def ask(text, valid):
            if valid():
                self.prompts.append(text)
                yield "text", self.reply
        async def speak(turn, text, role):
            self.audio.append(text)
            yield dict(pcm=b"xx", words=[text])
        async def send(**msg):
            if msg["type"] == "drain":
                self.events.put_nowait(msg)
        self.a.ask = self.b.ask = ask
        t.send, t._speak = send, speak

    async def start_round(self):
        self.task = asyncio.create_task(self.t.round(0, "Discuss this", 0, 0, False))
        await asyncio.wait_for(self.events.get(), 2)

    async def test_address(self):
        for text in ("Blair, what now?", "Hey Blair can you explain?"):
            self.assertEqual(panel.order(text, ROLES), [1, 0])
        for text in ("I agree with Blair", "Blair said that", "Blair's idea"):
            self.assertEqual(panel.order(text, ROLES), [0, 1, 0, 1])

    async def test_echo(self):
        heard = "Wait a minute. That would cost ten dollars a day."
        self.assertTrue(panel.echo("Try again.", "Try again!"))
        self.assertTrue(panel.echo("that would cost ten dollars a day", heard))
        self.assertTrue(panel.echo("That would cost ten dollars per day", heard))
        for text in ("wait", "stop", "ten dollars a day", "stop that would cost ten dollars a day"):
            self.assertFalse(panel.echo(text, heard))
        # While the speakers are on, a piece of the very same words is more likely echo than a quote
        self.assertTrue(panel.echo("ten dollars a day", heard, True))
        self.assertTrue(panel.echo("Wait a minute", heard, True))
        for text in ("wait", "stop", "no, ten dollars a day is fine", "ten dollars"):
            self.assertFalse(panel.echo(text, heard, True))

    async def test_permission(self):
        for text in ("yes", "Yeah, go ahead and send that.", "Ava, yes please", "Okay, send it.", "Sure."):
            self.assertTrue(panel.permission(text, True, "Ava"), text)
        for text in ("Yes, but wait", "What does Blair think?", "No", "Blair says yes", "Yes, don’t send it"):
            self.assertFalse(panel.permission(text, True, "Ava"), text)
        for text in ("Have Astra look at the login page", "I'd like you to build that", "Send a job to Claude"):
            self.assertTrue(panel.permission(text, False, "Ava"), text)
        self.assertFalse(panel.permission("What do you two think of the price?", False, "Ava"))

    async def test_a_pause_loses_no_words(self):
        self.t.send, self.t.scope = AsyncMock(), 0
        with patch.object(server, "speech", Mock(hear=lambda *a: "the second half")):
            self.t.turn = 5
            await self.t.heard(3, b"xx")
        self.t.send.assert_awaited_with(type="candidate", text="the second half")

    async def test_round(self):
        await self.start_round()
        for n in range(4):
            if n:
                await asyncio.wait_for(self.events.get(), 2)
                self.assertIn("line " + str(n-1), self.prompts[n])
            await self.t.control(dict(type="played", turn=0, step=n, heard=f"line {n}"))
        await self.task
        self.assertEqual(len(self.prompts), 4)
        text = self.record.path.read_text()
        self.assertEqual(text.count("## Ava"), 2)
        self.assertEqual(text.count("## Blair"), 2)
        self.assertNotIn("tail", text)

    async def test_pass(self):
        self.reply = "PASS"
        await self.start_round()
        self.t.finish_floor("")
        await self.task
        self.assertFalse(self.audio)
        self.assertEqual(len(self.prompts), 1)

    async def cut(self, first, heard):
        await self.start_round()
        if first:
            self.t.finish_floor("already spoken")
            await asyncio.wait_for(self.events.get(), 2)
        await self.t.control(dict(type="interrupt", heard=heard))
        await self.task
        for b in (self.a, self.b):
            notes = " ".join(b.notes)
            self.assertNotIn("tail", notes)
            self.assertIn(heard, notes)
        self.assertNotIn("tail", self.record.path.read_text())
        self.assertEqual(len(self.prompts), 2 if first else 1)

    async def test_first(self):
        await self.cut(False, "a long")

    async def test_between(self):
        await self.cut(True, "")
        self.assertNotIn("## Blair", self.record.path.read_text())

    async def test_second(self):
        await self.cut(True, "a long")

    async def test_job(self):
        b = self.a
        b.builders = Mock(agents={"test": {"label": "Test"}}, send=AsyncMock())
        b.notify, b.may_build = AsyncMock(), lambda: True
        draft, send, _ = b.job_tools()
        job = dict(request="edit", title="edit", target="avatar")
        b.asked = "What does Blair think?"
        await draft.handler(job)
        self.assertIsNone(b.draft)
        b.asked = "Please fix the button"
        await draft.handler(job)
        self.assertIsNotNone(b.draft)
        b.user_turn, b.asked = True, "yes"
        await send.handler({})
        b.turns += 1
        b.asked = "Blair says yes"
        await send.handler({})
        b.builders.send.assert_not_awaited()
        b.asked = "yes"
        await send.handler({})
        b.builders.send.assert_awaited_once()

    async def test_microphone_does_not_cancel_playback_for_echo(self):
        await self.start_round()
        self.t.send = AsyncMock()
        spoken = "One two three four five six"
        for text, kind in ((spoken, "ignored"), ("stop", "accepted"), ("three four five", "ignored"), ("three four", "accepted")):
            await self.t.control(dict(type="candidate", heard=spoken, text=text))
            self.assertEqual(self.t.send.await_args.kwargs["type"], kind)
            self.assertIsNotNone(self.t.floor)
        self.t.finish_floor(spoken)
        self.t.recent = spoken
        await self.t.control(dict(type="candidate", heard="", text=spoken))
        self.t.send.assert_awaited_with(type="ignored")
        await self.t.stop()
        await self.task

    async def test_stop_yields_the_floor(self):
        await self.t.round(0, "Stop!", 0, 0, False)
        self.assertFalse(self.prompts)
        self.assertTrue(all("Stop!" in b.notes[-1] for b in (self.a, self.b)))

    async def test_removal_closes_both(self):
        project = Mock(id="one", label="One", source="Code")
        self.t.hot = [project]
        for b in (self.a, self.b):
            b.hot = [project]
        with patch.object(server, "open_projects", return_value=([], [])):
            await self.t.choose([])
            await asyncio.gather(*self.t.tasks)
        self.assertEqual(self.a.hot, [])
        self.assertEqual(self.b.hot, [])
