# Dictator: hold-to-talk dictation for Windows

Hold **Right Alt**, speak, let go: clean text is typed into whatever app you are in. Free, open source (MIT),
Windows 10 and 11. Runs on your own free Groq or Cloudflare account, or fully offline on your PC.

![The Dictator bar: resting, listening while you hold Right Alt, transcribing, done](design/demo.gif)

## Quick start

**With an AI agent (easiest):** point Claude Code, Codex, Cursor or any agent that runs PowerShell at this repo and
say "install Dictator from this repo". It follows [INSTALL-FOR-AGENTS.md](INSTALL-FOR-AGENTS.md).

**By hand:**

1. Install **Python 3.12** from [python.org](https://www.python.org/downloads/windows/) (keep "tcl/tk and IDLE"
   ticked, and tick "Add python.exe to PATH").
2. Get Dictator: **Code > Download ZIP** on this page and extract it, or
   `git clone https://github.com/Jabu-codes21/dictator.git` (a clone can update itself with `dictator.cmd update`).
3. Double-click **`install.cmd`** in the folder. Say **Y** when it offers to install the Python packages (a few
   hundred MB, once). It makes Start-menu and desktop shortcuts and starts Dictator.
4. The **Setup page** opens: it checks your PC, suggests one of the four free ways below, and you pick.

[SETUP.md](SETUP.md) walks through the same steps in more detail.

## What it does

Hold **Right Alt**, speak, let go: the words are typed into whatever app has focus, cleaned up the way you would have
typed them (fillers out, "Tuesday, no wait, Wednesday" applied, spoken lists become numbered lists). While holding Right Alt,
tap **Space** to go hands-free (finish with Right Alt + Enter, **Esc** cancels). On a keyboard that types with AltGr
(German, French, Polish, UK, US-International ...) a new install uses **Right Ctrl** instead, so AltGr keeps working.
If you speak into one window and switch to another before the text arrives, it goes on the clipboard instead.

**You choose how your voice becomes text.** On first start Dictator checks your PC (processor, memory, graphics card,
how busy it is) and suggests one of four free ways; nothing is used until you pick:

- **A. Groq, online**, with your own free Groq account (you sign in and copy one key).
- **B. Your own Cloudflare, online**: Dictator puts its small server on your own free Cloudflare account.
- **C. On this PC's processor** (Parakeet, offline): nothing leaves the PC, a one-time 650 MB download.
- **D. On an NVIDIA graphics card** (Whisper, offline), with a caution about heat and other apps using the card.

Everything is free; the agent never pays, never adds a card, and never sees your key. The text of your dictations is
saved only on your PC, recordings are deleted after 24 hours, and the local ways send nothing out. With an online way,
only the audio of each dictation goes to the service you picked (with its text for the clean-up, the name of the app
you are typing into and your "Words to spell right" list); nothing is kept there by Dictator.

## Use

After the [Quick start](#quick-start): the **Dictator** shortcut (or `dictator.cmd`) starts it; starting it again
while it runs opens the window. `install.cmd "C:\path\to\python.exe"` picks a Python if it cannot find one.

| Do | How |
|---|---|
| Dictate | hold Right Alt, speak, release |
| Hands-free | hold Right Alt, tap Space, release; end with Right Alt + Enter; Esc cancels |
| Meeting notes | click the round button on the bar (hover it), or tray menu → Start meeting notes, or Meetings → Take meeting notes; stop with the bar's ■. When a call app starts using the mic, the bar asks first |
| Dictate a note | hold your **note key** (Settings → Shortcuts → Dictate a note; none by default), speak, release: the words are saved to Notes with a "Note" tag and **not pasted** (the bar says "Saved to notes") |
| Open the window | click the tray icon, or `dictator.cmd open [home/notes/transcribe/settings]` |
| Stop the app | tray menu → Quit Dictator, or `dictator.cmd stop` |
| Last dictations | `dictator.cmd notes 20` |
| Re-run a failed one | `dictator.cmd retry` (text goes to the clipboard) |
| Word count (and your rank) | `dictator.cmd stats` |
| Look at the bar in every state | `dictator.cmd pill-demo` (add `--plain` for the plain theme) |
| Transcribe a file | `dictator.cmd transcribe file.m4a [--srt / --json]` (local Parakeet, CPU) |
| Is the mic live? | `dictator.cmd mic-test 3` |

Settings live in the window (Settings page) and in `%APPDATA%\dictator\config.json`; the window edits the file
live. History, `dictator.log` and 24 h of audio are in the same folder.

## Tray icon and window

The Dictator icon sits in the tray. A small dot shows the state: red while you dictate, gold while it transcribes,
coral for 10 s after a failed one, hollow while paused. Left-click opens the window; right-click (or right-click the
bar) gives: Open Dictator, Settings, Paste last dictation (back into the app you were in), Pause dictation, Theme,
Hide bar for 1 hour, Reset bar position, Send feedback, Quit Dictator.

The window (`window.py` + `ui\`) is a local page on 127.0.0.1 (random port, random token, only this PC) shown in an
Edge app window with the Dictator icon. Closing it leaves Dictator running in the tray.

- **Home**: words, time saved against typing at 40 wpm, words per minute, day streak, your rank, top apps, recent.
- **Notes**: every dictation and quick note by day, search, a filter (All / Notes / Dictations / Flagged), copy,
  "Try again" on failed ones, **Play** (while the recording is kept), **Flag** (came out wrong: the row and a copy of
  its recording are kept in `recordingslagged` and `flags.json` to check later), and a small line under each saying
  which engine heard it, which model cleaned it up and how long it took.
- **Transcribe**: drop a recording, get TXT / SRT / JSON (Parakeet on this PC, nothing uploaded).
- **Settings**:
  - shortcuts (hold, note, hands-free), period/capitals/fillers, paste or type, language, bar, theme, engine, start
    when you sign in (HKCU Run key), data folder.
  - microphone, with **Quiet voice boost**: Off / Auto up to +20 dB / Strong up to +32 dB for talking from across the room.
  - **Words to spell right**: up to 40 names and terms, sent to the speech-to-text and the clean-up; keep it short, a
    long list hurts accuracy.
  - **Learn from my corrections** (on by default): when you fix a name Dictator got wrong in the box it just pasted
    into, within 45 s, the name is added to Words to spell right with a heard-as rule in the Dictionary, and
    "Learned: Kalmora" shows on the bar. It reads that box through Windows UI Automation (`uia.py`, read-only, never a
    password box, nothing leaves the PC), learns only names and terms (a capital or a digit, up to 3 words, close in
    spelling or sound), lets the oldest learned word go when the 40-word list is full (never one you added), and each
    learned word has Undo.
  - **Quick inserts**: say a phrase such as "insert my email" and the saved text goes in, alone or mid-sentence; up to
    100, phrase 60 / text 4,000 characters; works on every engine, a lone phrase skips the clean-up call.
  - **Tone per app** (Chats / Work chat / Email / Everything else): Formal, Casual = no full stop at the end, or Very
    casual = lower-case starts too. The app group comes from the app, or the tab title in a browser, which is never
    stored. The casing rules run on every engine, the online clean-up also gets one tone line; Email puts a greeting
    and sign-off on their own lines.

## Meeting notes

Both sides of a call, with no bot joining: "You" is your microphone (opened again by itself if it is unplugged or
switches), "Them" is what every active speaker, headset or monitor plays (`loopback.py`, Windows WASAPI loopback,
read-only), so a call app set to its own speaker is heard too. Each side is cut at pauses into pieces (4-15 s on your
own Cloudflare and on Parakeet, 10-30 s on Groq, which bills 10 s a clip); silent pieces are skipped; the rest are
transcribed while the call runs on the engine you picked (own Groq; own Cloudflare with Whisper turbo, ~47 neurons a
minute; or Parakeet on this PC). Starting notes opens the live page: a sound meter for each side, the lines about
5-10 s after they are said, and a box for your own notes, which the summary covers in your words. If one side stays
silent while the other talks, the bar says so. At Stop, a "You" line that only repeats the other side (speaker echo)
is dropped, and one clean-up-model call writes the title, a TL;DR, topics, decisions, next steps by person and open
questions, in the notes style you pick (Auto, 1:1, Sales or parent call, Stand-up, Interview, or your own words);
"Write again as" changes it later. If that call fails, your other online engine tries, then Dictator tries again every
30 minutes. Saved in `%APPDATA%\dictator\meetings\<id>.json` and as a row on the Meetings page, with a page per
meeting where lines can be fixed or deleted, next steps ticked, the meeting resumed or deleted.

When Zoom, Teams, Webex, Slack, WhatsApp, Discord, or a browser tab titled Meet / Zoom / Teams starts using the mic
(Windows' privacy record, read every 3 s), the bar asks "take notes?". It never starts on its own. Notes started that
way stop when the call ends, after 15 minutes of silence, or after 3 hours, and always with a "Notes stop in 30 s"
card first that has Keep going. Tell the people on the call that you are taking notes: in some places everyone has to
agree first. Headphones give the cleanest You / Them split.

Privacy: on Parakeet nothing leaves the PC. On an online engine, each piece of audio is sent to your own account,
answered and forgotten (the Worker stores nothing), and the transcript text once for the summary. Pieces that could
not be sent are kept for "Try again" and deleted after 24 hours; the notes stay.

## The bar

A small bar always sits at the bottom of the screen, just above the taskbar. Hover it
for the shortcut. **Drag it to one of three docks**: bottom centre, or the left or right edge of any monitor, where it
turns into a vertical strip and its words open in a card beside it. While you drag, three landing slots show and the
nearest lights up; let go and it springs in (Esc puts it back). The dock is remembered (`bar_dock`, `bar_screen`; tray
→ Reset bar position, or Settings → Position, puts it back at the bottom). While you
hold Right Alt it grows into white level bars; in hands-free it adds **✕** (cancel) and **■** (stop), both
clickable; while the words are transcribed it shows a little rocket (plain theme: a shimmer). It never takes focus.
With more than one monitor it moves to the screen you are working on (the one with the active window) when you switch
screens or start dictating, and it finds its place again when a monitor is plugged in or pulled out (Settings → Bar →
Follow my screen; off keeps it where you drag it).
`"pill_always": false` hides it when idle; `"show_pill": false` turns it off.

## Theme: the dictator gag

A playful mock-dictator theme, on by default; `"theme": "plain"` in `config.json` switches every bit of it off.

- Status word **Aladeen!** (it means both good and bad): a short gold "Aladeen!" after a paste, and in
  front of every error ("Aladeen! Mic is silent: muted?").
- While transcribing, a rocket appears with a round nose (the engineers built it round; the leader wanted
  it pointy). A gold glint sharpens it to a point, then it flies off as your words land. A failed one stays round.
- Say "Aladeen" in a dictation and the bar salutes: gold edge, gold dot pulse, "Aladeen! Aladeen!".
- About one dictation in 25 gets a rare line instead ("Aladeen! The keyboard has been overthrown.").
- `dictator.cmd stats` gives a rank by words dictated: Citizen, Clerk of Decrees (500), Captain (2,000),
  Colonel (5,000), General (15,000), Supreme Leader (40,000), Admiral General (100,000).
- Logo: a white-gloved hand, index finger raised (`design\`), AI-generated (Gemini) and cleaned up: no likeness of any real person, no stills, no logos.

## Files

- `dictator.py`: the app (keyboard hook, recorder, bar, clipboard paste, engines, CLI). `bar.py` draws the bar,
  `tray.py` the tray icon and menu, `window.py` + `ui\` the main window and the Setup page, `icons.py` every icon
  size, `setup_tools.py` the PC check and engine setup, `install.cmd` / `dictator.cmd` / `find_python.cmd` the
  shortcuts and launcher. `vendor\onnx_asr` (MIT) runs the local Parakeet model.
- `cloud\worker.js`: the small server that `dictator.py setup-cloudflare` puts on YOUR own Cloudflare account (option
  B), under its own name (`dictator-xxxxxx`), with a random key stored only in `%APPDATA%\dictator\cloud.env`.
- `tests\`: `check_groq.py` and `check_notes_vocab.py` (no network, temporary data folder), `setup_preview.py` (the
  Setup page in a sandbox), `e2e.py` (drives the real app with synthetic keys into a test window).
- `design\`: the logo, icons and the bar's design notes.

## Agents (MCP)

`mcp_server.py` is an MCP server (stdio, JSON-RPC, protocol 2025-06-18, no extra packages) so any MCP client can use
Dictator: Claude Code, Claude desktop, Cursor, other agents. It reads `%APPDATA%\dictator\history.jsonl` and `config.json`.
Times are in the PC's own time zone. Nothing is uploaded: `transcribe_file` runs the local Parakeet model.

| Tool | What it does |
|---|---|
| `search_notes(query, limit=20)` | Find notes and dictations containing all the words; newest first, with an id |
| `recent_notes(limit=20, kind="all"\|"note"\|"dictation")` | Latest items |
| `get_note(id)` | One item in full (id = line index in history.jsonl) |
| `add_note(text)` | Append a note (shows in Notes, app "mcp"); never edits or deletes |
| `get_stats(range="7"\|"30"\|"90"\|"all")` | Words, dictations, minutes saved vs 40 wpm, wpm, day streak, rank |
| `get_dictionary` / `add_word(say, write)` / `add_vocabulary(word)` | Read and extend the dictionary and spelling hints |
| `transcribe_file(path, format="txt"\|"srt"\|"json")` | Local transcription of an audio or video file |

The running app reads `config.json` when it starts (or when Settings changes it), so `add_word` and `add_vocabulary`
apply after an app restart or a change in Settings.

Register it (use the full path to `python.exe` and to this folder):

```
claude mcp add dictator -- "C:\path\to\python.exe" "C:\path\to\Dictator\mcp_server.py"
```

Claude desktop (`%APPDATA%\Claude\claude_desktop_config.json`) or Cursor (`%USERPROFILE%\.cursor\mcp.json`):

```json
{ "mcpServers": { "dictator": { "command": "C:\\path\\to\\python.exe", "args": ["C:\\path\\to\\Dictator\\mcp_server.py"] } } }
```

Any other client: a stdio server, command `<python.exe> <Dictator folder>\mcp_server.py`, no arguments.

## Licence

MIT (`LICENSE`): use it, change it, share it. The work by others that Dictator includes or downloads, and
the licence of each, is listed in `NOTICES.md`.

## Feedback and contributing

Found a bug or want something? Tray menu → **Send feedback** (or Settings → Send feedback) opens a new
[issue](https://github.com/Jabu-codes21/dictator/issues) with your Dictator and Windows version filled in. Pull
requests are welcome too. The offline checks are `python tests\check_*.py` (no network, temporary
data folder); `tests\e2e.py` drives the real app with synthetic keys, so run it on a PC you leave alone for a minute.

## Install with an AI agent

Point your agent (Claude Code, Codex, Cursor, anything that can run PowerShell) at this repo and say "install Dictator
from this repo". It follows `INSTALL-FOR-AGENTS.md`: checks Python 3.12, installs the packages, runs `install.cmd`,
checks the tray icon and the microphone, then the Setup page (or the agent, if you prefer) checks your PC, suggests a
way and lets you choose. It never pays, never enters payment details and never prints your key.
