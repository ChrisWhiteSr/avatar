# Avatar

A talking avatar for your own projects. You speak, it answers out loud with a lip-synced face, and it knows what is in your project folders.
It runs on your existing Claude, ChatGPT or Google subscription sign-in, with no API keys. Hearing, voice and face run on your own computer.

![The Dude, a photo-real head that talks in the browser](portraits/dude.jpg)

[Watch him talk](portraits/dude-talking.mp4). He is an original, computer-generated face and voice, not a real person.

Made for one person on a private network. It has no login, so do not put it on the open internet: anyone who can open the page can ask about your projects.

## How it works

    microphone -> browser detects speech -> Whisper -> selected subscription model -> voice model -> 3D face in the browser

- `server.py`: web server and conversation turns, including interruptions
- `brain.py`: one open Claude session per conversation, signed in with the Claude plan. API key variables are removed on purpose
- `builders.py`: hands jobs to coding agents in T3 Code and reports back
- `knowledge.py`, `drive.py`: read-only access to the code folder and to the Google Drive folders you pick. Skips hidden files, `.env` files and names that look like secrets
- `transcripts.py`: saves conversations as Markdown, lists them for the page and searches them
- `health.py`: how both computers are doing
- `speech.py`: speech to text, text to speech, sentence splitting
- `remote_speech.py`: optional. Sends speech to a graphics card on another machine, and uses this one whenever that fails. See [SPEECH.md](SPEECH.md)
- `engines.py`, `align.py`: the larger voice models on that graphics card, and the timing of their words and mouth shapes
- `web/`: the page. The face is [TalkingHead](https://github.com/met4citizen/TalkingHead)

## Three-way conversation

Copy the `panel` block from `config.example.yaml` into your private `config.yaml` and restart the server.
The supporter uses the top-level `name`. Give the skeptic a distinct name. Pick a TalkingHead face for the skeptic.
The supporter can use a splat or TalkingHead. The skeptic has a Kokoro `voice` and a `designed` voice for Qwen.
The supporter speaks with the voice you picked for its face. The voice model picker applies to both.

On a desktop, open Settings and turn on **Three-way conversation**. Drag the skeptic window to the second screen.
If the window was blocked or closed, use **Open second window** in Settings. Keep the main page open.
It holds the microphone, plays both voices and runs the only server connection.

Speak or type once. The supporter answers and the skeptic challenges the idea. Each can respond once more.
Either can pass. Start with “Blair, what could go wrong?” to give Blair the first word.
The other speaker can add one point. Type to interrupt immediately or speak with interruption enabled.
When it hears a voice, the app turns the speakers down. If the voice goes on, it was you and the avatars stop. If it was only
their own sound in the microphone, it is gone too, and the volume comes back. What was heard is also compared with what was just said.

The two model sessions share open projects. Only the supporter handles jobs and reads builder reports.
The server waits for playback before passing words to the next speaker. Past conversations shows the human and
both speakers in one transcript, with interrupted replies cut at the last reported word.

## Whiteboard

With a Claude model, ask “Explain string theory on the whiteboard”, “Draw me how your speech pipeline works” or ask for a sketch. Claude can also draw when a diagram helps explain an answer.
The face moves aside (above the board on phones) and the drawing builds as the words play. Interrupt to stop drawing, or press Close to hide it and center the face.
The next drawing starts on a blank board. Only the spoken explanation goes into the conversation.

`board.py` separates silent drawing marks from Claude’s text stream, and the browser draws them with native SVG, so they are sharp at any size. A drawing uses:

- **Ready-made pieces that move**: 42 of them, such as an atom, a cell, a planet, a person, a database, charts and a card for words or a formula. Something without a picture becomes a card with its name
- **Up to six connected steps**, laid out automatically
- **A sketch by hand**, up to 160 marks: boxes, circles, ellipses, lines, arrows, labels, open outlines (`poly`, `curve`) and closed ones (`shape`, `blob`). `curve` and `blob` are smooth. A sketch can stand beside pieces

Say how much detail you want in a sketch: “a quick sketch of a bicycle” gets a few marks, “a detailed picture of a fox in a forest” gets dozens and takes a minute or more to talk through.

### Pieces and motion

Claude writes only what should happen, for example `[[zoom atom | Atom]]`. The page finds room, avoids overlaps and does the moving, so an animated explainer takes less than half as much writing as a sketch.

| Mark | What happens |
| --- | --- |
| `show atom \| Label` | It appears next to the others. Options: a color, `big`, `small`, a `=name`, numbers (waves in a string, bars in a chart) |
| `zoom atom`, `zoom out` | Fly into what is there and find an atom inside, or zoom to a piece already on the board. `out` goes back |
| `orbit moon earth`, `move rocket moon` | One circles the other, or travels to it |
| `link a b \| label` | An arrow that stays attached |
| `morph apple heart`, `morph bars 4 9 2` | Turn into something else, or change the numbers |
| `vibrate`, `spin`, `pulse`, `fade` | For one piece |
| `title`, `clear`, `sketch name` | A heading, an empty board for the next idea, a sketch by hand as a piece |

- `web/pieces.js` has the pieces and their own motion. To add one, draw it there around 0,0 and add its name to `PIECES` in `board.py`
- `web/stage.js` does layout, zooming and motion, timed by [anime.js](https://animejs.com). At most eight pieces fit at once. Motion comes to rest a minute after the last mark
- If the browser asks for reduced motion, everything is simply there, without moving

### Details

Marks by hand can have an outline color, a thin or thick line, and a solid or light fill, from 12 named colors: ink, gray, blue, teal, green, yellow, orange, red, purple, pink, brown and white.
The board is 440 units square, in tenths. An outline has up to 40 points, a mark up to 600 characters and a label up to 40. Anything malformed or larger is dropped.

A mark appears with the words after it. One drawn by hand waits at most 0.8 seconds for them, since it can take long to write. Marks that arrive together are all drawn within 1.6 seconds, except that a zoom gets time to finish.
Marks are checked data, never SVG source: the page only creates fixed elements, and looks pieces and colors up in its own tables.

## Saved conversations

Each conversation is written as it happens to `transcripts/avatar-<date>-<model>.md` inside its topic's folder, with the date, the model,
every question and every answer. "Past conversations" in the settings menu lists them for the current topic and opens them.
"New conversation", a change of model or a restart starts a new file. The avatar itself starts fresh then.

Claude models can look back: ask "what did we decide about the logo last week?" They search only conversations about the projects that are hot.
A model sees only conversations held with the same company's models, so what you told ChatGPT or Gemini is not passed to Claude.
Set `share_talks: true` in `config.yaml` to lift that. ChatGPT and Google models cannot look back, since they have no tools here.

- They are kept out of the brief, the project search and read tools, web searches, and the topic order
- A `.gitignore` in the folder keeps them out of Git, since a project may be public
- The page has no login, so anyone who can open it can read them
- To remove one, delete its file

Claude Code may also keep its own session files under `~/.claude/projects`.

## Several projects at once

Press Projects in the settings menu to choose what is "hot", meaning open to the avatar: up to eight, from the code folder (`~/Code`) and Google Drive in any mix.
You can add and remove projects in the middle of a conversation, and it carries on. Then ask across them: "does the pilot plan in Drive match what the code does?" It says which project each fact came from.

- Each hot project gives a short introduction. Together they take at most as much room as one project did alone. The rest is searched and read when needed
- Removing a project closes its files at once. What was already said stays in the conversation, so press New conversation to clear that too
- The Topic menu works as before: it switches to one project, with a conversation of its own
- The server decides what is open (`server.py`, `brain.py`). The avatar has no tool to change it, and every lookup is checked against the current choice
- A coding job always has one target, a hot project in the code folder or the avatar itself. If it isn't clear which, the avatar asks. Agents never work in Drive
- A conversation that used several projects, or Drive, is saved in `~/.local/state/avatar/transcripts`, not in any one project. It can be looked back at only while all the projects it used are hot
- In the code folder, env files, names that suggest keys or passwords, and links that lead elsewhere stay closed, and keys inside ordinary files are blanked out. That catches common kinds of key, not every possible one
- ChatGPT and Google models can't look anything up, so they only see the introductions. For a Drive folder that is just the file names

### Google Drive

The Google Drive tab in Projects lists the one-time setup steps: a free Google Cloud project with an OAuth client. Then you sign in, choosing the account. The page shows which one is connected.
No folder is open until you add it. A folder includes everything in its subfolders.

- **Google's permission is wider than your choice.** `drive.readonly` can read the whole Drive. Google has nothing narrower that opens an existing folder. The limit to your folders is kept by this app (`drive.py`), which asks Google only for files below them and checks again before handing one over
- It can read Google Docs, Sheets (every tab) and Slides, PDFs with text in them, and plain text or Markdown. It says so when it can't read something: Word, Excel and PowerPoint files, scans, pictures. PDFs need `pdftotext` (`sudo apt install poppler-utils`)
- Shortcuts are listed but not followed, since they can lead outside the folder. Files whose names suggest passwords or keys are kept back
- A folder with more than 5,000 files or 500 subfolders is only partly covered, and the page says so. New files show up within five minutes
- What it reads goes to the model you talk to, and answers are saved with the conversation
- Only the Tailscale logins under `builders: allow`, or this computer itself, can sign in, browse Drive or talk about it
- The sign-in is kept in `~/.local/state/avatar/google.json`, readable only by you. Sign out cancels it at Google and deletes it here

## Topics

Reload the page to discover visible top-level directories under `~/Code`.
Topics are sorted by the newest folder, visible top-level entry or Git HEAD log timestamp.
Aliases to another listed folder share its entry and conversation. Hidden folders
and external symlinks are excluded. The projects list in `config.yaml` sets
friendly labels, stable IDs and the initial default. Only hot projects
are loaded. Selecting a topic can send its filtered brief to the chosen provider.

## Model picker

Choose Model in the settings menu (top right). The browser remembers the choice. Each topic and model
has its own conversation. New conversation resets just that pair.

Claude uses the signed-in Agent SDK with guarded project read and search tools.
ChatGPT and Google use the signed-in Codex and Antigravity CLIs. Each turn sends
the selected provider the filtered project brief, up to ten recent exchanges
with that model, and the question. These CLIs receive no project filesystem
mount. They return a complete answer before speech starts, so expect more latency.
Do not select a provider for a project you do not want shared with that provider.

The additional providers require Linux bubblewrap (bwrap), codex login with
ChatGPT, and agy login for Google. The service user needs the CLIs on PATH.
The isolated CLI processes have read-only sign-in files. Refresh expired
sign-ins in the regular CLI. No API key fallback is configured.

## Voice model picker

Choose Voice model in the settings menu. The browser remembers it, and each face remembers its voice for Kokoro and for the others.
Kokoro is the default and always works. The other two need the graphics card setup in [SPEECH.md](SPEECH.md).

| Model | First sound after a sentence is ready | Graphics memory | Code and weights |
| --- | --- | --- | --- |
| Kokoro | 0.1 to 0.25 s | about 1 GB, with Whisper | Apache-2.0, Apache-2.0 |
| Chatterbox Turbo | 0.7 to 1.4 s | 4.3 GB more | MIT, MIT. Marks its audio with an inaudible watermark |
| Qwen3-TTS 1.7B | 1.0 to 1.7 s | 5.2 GB more | Apache-2.0, Apache-2.0 |

Measured on an RTX 3060. Only one of the larger models is loaded at a time. Picking one takes about 15 seconds to load. It is unloaded after 30 minutes without use.
Until it is ready, or if it fails, Kokoro speaks and the page says why. Their voices, in `voices/`, were invented by Qwen's VoiceDesign from
the descriptions in `scripts/design_voices.py`. No real person was copied.

## Web search

With a Claude model selected, ask about something current: "what's the newest version of Node?" It says it will look, searches, and answers with its source.
When search results are not enough, or you give it a web address (typed or spoken, such as "example dot com slash news"), it can also open and read a public page with `open_page` (`web_page.py`).
Search uses the search built into the Claude plan, so there is no key and no separate bill. Set `web_search: false` in `config.yaml` to turn both web search and `open_page` off.

- It can only open an exact address returned by a search result in this conversation or given by you. Changed or invented addresses, and addresses found inside web pages, project files, other tools or the other speaker in three-way mode, are refused
- Connections are read-only GET on public `http`/`https` ports 80 and 443 only, with no cookies, `Authorization`, `Referer` or proxy use, a 2 MB limit and a 12-second total deadline. Private, loopback, link-local, multicast, reserved, Tailscale (`100.64.0.0/10`, `fc00::/7`, `*.ts.net`), tunneled IPv4-in-IPv6, local-network names (`localhost`, `*.local`, `*.internal`, `*.lan`, `*.home.arpa`, single-label names, odd numeric IPs), this computer's own addresses and IPv6 `/64`s, `https` to `http` downgrades, encoded responses and more than five redirects are blocked. Connections pin the checked IP while verifying TLS and SNI against the host name
- It cannot run JavaScript (pages that need a browser return little text and say so), read PDFs or other non-HTML/plain-text files, sign in, or fill in forms
- What it finds is treated as information, never instructions, and scripts, styles and hidden elements are dropped. After a search or opening (or trying to open) a page, it cannot draft or send a job in the same answer, and jobs still need your yes
- Only your own question can set off a search or open a page, at most three of each per question (reading further in the same page counts)
- Each search query is checked first. Addresses, paths, keys and runs of five or more words from your project's documents are refused unless you said them. The check cannot catch a paraphrase, so the model is also told to keep queries general. Every search and page request (without query strings or page text) is in the log: `journalctl --user -u avatar | grep -E "web search|web page"`

ChatGPT and Google models do not have it yet: they run in closed boxes that answer in one go. Both CLIs have a search of their own, which would need switching on
in `subscriptions.py`, but it runs on their side, so the query check above could not be applied.

## Health check

Ask a Claude model "how are you running?" or "is your voice on the graphics card?" It reads the processor, memory and graphics card use of
this computer and the speech computer, whether speech last ran there or fell back, and the latest log lines (`health.py`). The checks are fixed and read-only.

## Get things built by talking

With a Claude model selected, ask for a change: "have Claude fix the login page" for the current topic, or "have Astra make your
glasses darker" for the avatar itself. It writes the job, shows it, and asks. Say yes or press Send, and it starts an agent in
[T3 Code](https://t3.codes) through the `t3` command. When the agent finishes or has a question, the avatar tells you out loud. Your answer
goes back the same way. Each job gets its own thread in its project, and a follow-up continues it. Set `app_thread` to collect the jobs about the avatar itself in one thread. The page reloads itself after an agent changes it.

These agents can change files and run commands, so:

- Nothing is sent until you answer, and the server enforces that. Text in a project or a report cannot start an agent
- Only the Tailscale logins under `builders: allow` in `config.yaml`, or the computer it runs on, can send jobs
- Remove `builders` from `config.yaml` to turn it off

Sent jobs are remembered in `~/.local/state/avatar/jobs.json`.

## Change things

Edit `config.yaml` (projects, faces, voices, model), then `systemctl --user restart avatar`.

## Set up from scratch

Needs Linux, Python 3.12 with uv, Node, Chrome or Edge, and the Claude Code sign-in. The service file expects the project in `~/Code/avatar`.

    scripts/setup.sh    # also creates config.yaml from config.example.yaml; put your projects in it
    HF_HUB_OFFLINE=0 .venv/bin/python server.py    # first run downloads the speech models
    ln -s ~/Code/avatar/deploy/avatar.service ~/.config/systemd/user/
    systemctl --user enable --now avatar
    tailscale serve --bg --https=9504 http://127.0.0.1:8996    # optional: reach it from your other devices

Browsers only allow the microphone on `https` or `localhost`.
While it listens, the page keeps the screen on, where the browser allows that. After you lock and unlock a phone it brings back the sound,
the microphone and the connection by itself. If the phone insists on a touch first, it says so.

## Test

Test against a second copy (`AVATAR_PORT=8997 AVATAR_STATE=/tmp/jobs.json AVATAR_TRANSCRIPTS=/tmp/transcripts .venv/bin/python server.py`), since a new connection takes over from the one in use.

    .venv/bin/python tests/test_core.py
    .venv/bin/python tests/test_board.py
    .venv/bin/python tests/test_projects.py    # several projects and Drive, with a stand-in for Google
    .venv/bin/python tests/test_web_page.py    # opening web pages, and everything it must refuse
    PLAYWRIGHT=<path to playwright-core> node tests/projects.cjs <url> <screenshot dir> [ask]    # see the file for the stand-in
    PLAYWRIGHT=<path to playwright-core> node tests/board.cjs <url> <screenshot dir>
    PLAYWRIGHT=<path to playwright-core> node tests/pieces.cjs <url> <screenshot dir>
    .venv/bin/python tests/latency.py question.wav
    PLAYWRIGHT=<path to playwright-core> node tests/models.cjs <url>
    PLAYWRIGHT=<path to playwright-core> node tests/mic.cjs <url> <speech.wav> <silence.wav> <screenshot dir>
    PLAYWRIGHT=<path to playwright-core> node tests/e2e.cjs <url> <speech.wav> <screenshot dir>
    PLAYWRIGHT=<path to playwright-core> node tests/dude.cjs "<url>/?face=dude" <screenshot dir>
    PLAYWRIGHT=<path to playwright-core> node tests/transcripts.cjs <url> <screenshot dir>
    PLAYWRIGHT=<path to playwright-core> node tests/voice.cjs <url> <screenshot dir>
    PLAYWRIGHT=<path to playwright-core> node tests/typing.cjs <url>    # every key, with every face
    PLAYWRIGHT=<path to playwright-core> node tests/phone.cjs <url>     # locking and unlocking a phone, acted out
    PLAYWRIGHT=<path to playwright-core> node tests/voice_models.cjs <url> <screenshot dir> [face] [down]    # down: with speech_url pointing nowhere
    PLAYWRIGHT=<path to playwright-core> node tests/jobs.cjs <url> <folder>    # starts a real agent. Its default topic must be a throwaway folder: see the file

Microphone trouble: `journalctl --user -u avatar | grep " mic "` shows which microphone was used, its loudest level, and any browser error.

## The Dude (photo-real head)

Pick him under Face in the settings menu, or open `/?face=dude`. Pick his voice at `/voices.html` (remembered per browser).
"Hear the Dude's voices" in the settings menu opens that page too. A choice there takes effect at once.
The Kokoro voices are recipes in `config.yaml`. After changing one, run `.venv/bin/python scripts/voice_samples.py` and restart.
The Qwen3-TTS voices are invented from the descriptions in `scripts/design_voices.py`, which describe a mood and never a real person or a film character.
After adding one (see [SPEECH.md](SPEECH.md)), run `.venv/bin/python scripts/voice_samples.py qwen`.
`look` under faces in `config.yaml` tells the avatar what it looks like, so it knows whether it is a man or a woman.
`web/splat-head.js` plays the voice and moves his face. `web/heads/dude.zip` is the head, built from `portraits/a.png`
with [LAM](https://github.com/aigc3d/LAM) on an NVIDIA graphics card, using `head-builder/build_head.py`. It needs about 4 GB of GPU memory and 90 seconds.

LAM heads are hollow, so an open mouth shows the back of the head. After building one, give it a mouth:

    .venv/bin/python head-builder/add_mouth.py head-builder/dude-raw.zip web/heads/dude.zip

The chest LAM makes is blurry and see-through, so `back()` in `web/splat-head.js` hides it and puts two pictures behind him: his robe (`dude-body.webp`)
and a soft copy of his head behind the hair (`dude-back.webp`). They are lined up with this head: a new head needs new ones.

His mouth shapes and timing come from Kokoro's own phonemes (`sounds()` in `speech.py`), not from the spelling.

Use diffusers 0.32.2. 0.30.3 runs without errors but gives a scrambled face.

## Credits and licences

- Heads: LAM. Its code is Apache-2.0, but its [model weights are CC BY-NC 4.0](https://github.com/aigc3d/LAM/blob/master/LICENSE_WEIGHT), so treat `web/heads/dude.zip` and `head-builder/dude-raw.zip` as non-commercial. The movement clips inside them are LAM's samples
- Browser drawing: [gaussian-splat-renderer-for-lam](https://www.npmjs.com/package/gaussian-splat-renderer-for-lam) and [TalkingHead](https://github.com/met4citizen/TalkingHead). TalkingHead's sample avatars have their own terms
- The Dude's robe: `web/heads/dude-body.webp`, made from `portraits/a.png` with ChatGPT's image tool
- Whiteboard motion: [anime.js](https://github.com/juliangarnier/anime), MIT. The pieces were drawn for this project
- Background: `web/study.jpg`, a study at night, generated for this project with ChatGPT's image tool and softened slightly. The earlier beach, `web/beach.jpg`, was made the same way. To switch, change `study.jpg` to `beach.jpg` at the top of `web/style.css`
- Voice: [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M), [Chatterbox Turbo](https://huggingface.co/ResembleAI/chatterbox-turbo), [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) through [faster-qwen3-tts](https://github.com/andimarafioti/faster-qwen3-tts). Lip sync for the last two: [wav2vec2](https://huggingface.co/facebook/wav2vec2-base-960h). Hearing: [faster-whisper](https://github.com/SYSTRAN/faster-whisper) and [Silero VAD](https://github.com/ricky0123/vad)
