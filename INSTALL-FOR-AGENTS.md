# Install Dictator (instructions for an AI agent)

Person: "install Dictator from this repo" (https://github.com/Jabu-codes21/dictator) or "from this file". You are the
agent. Do the steps in order, run each check, and stop and tell the person if a check fails. Use short messages.
Windows 10 or 11 only. If nothing is on the PC yet, step 1 sends you to step 3 to get the code. Nothing here uses the author's
accounts or keys: the free online engines run on the person's OWN free account, the local ones need nothing. The person's guide
is `SETUP.md`; send them to it if they want to read along.

Dictator is a hold-to-talk dictation app: hold Right Alt, speak, let go, and the words are typed into the app in front.

## Rules for you

1. Never pay, never enter card or bank details, never create a paid account. Step 8 asks the person to choose.
2. Never print or repeat the person's key. `set-key` (step 9) reads it from the clipboard; say only "saved".
   Never create an account for the person: they sign in or sign up themselves; you do everything else.
3. Ask the person before you install anything (Python, packages). One yes for the whole plan is enough.
4. Do not edit Dictator's code. Do not start the app twice.
5. Work in PowerShell. `FOLDER` below means the folder this file is in (the one holding `dictator.py`).

## Steps

### 1. Check Windows and find the folder
Run: `[Environment]::OSVersion.Version` (Major must be 10 or higher) and `Test-Path "$FOLDER\dictator.py"`.
Check: the second command prints `True`. If the folder is missing, do step 3 first, then come back.

### 2. Check Python 3.12
Run: `py -3.12 --version` ; if that fails, `python --version`.
Check: output says `Python 3.12.x` (3.13 also works). Then get its full path:
`py -3.12 -c "import sys; print(sys.executable)"` (or `python -c ...`). Call that full path to `python.exe` `PY` below,
and use it in quotes everywhere (`& "C:\...\python.exe" ...` in PowerShell). A full path keeps working even when this
shell's PATH is out of date.
If Python is missing or is not 3.12:
- Ask: "May I install Python 3.12?" On yes run `winget install --id Python.Python.3.12 -e --accept-package-agreements --accept-source-agreements`.
- No winget: download the installer from https://www.python.org/downloads/windows/ (Python 3.12, 64-bit), run it with
  `/quiet InstallAllUsers=0 PrependPath=1 Include_pip=1`.
- Your shell keeps its old PATH after the install. Refresh it in place, then repeat the check:
  `$env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')`
  (or use the full path: `"$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"`).
- Check also: `PY -m pip --version` works. If "Python not found" appears with only a Microsoft Store message, switch off
  Settings > Apps > Advanced app settings > App execution aliases > python.exe and python3.exe, then retry.

### 3. Get the folder (skip if it exists)
The code is at **https://github.com/Jabu-codes21/dictator** (public, MIT licence). Put it in `$HOME\Dictator` (not inside OneDrive or Program Files). Use the
first way that works:
- GitHub CLI: `gh repo clone Jabu-codes21/dictator "$HOME\Dictator"`. If `gh auth status` says not logged in, ask the
  person to run `gh auth login` themselves; never type their password.
- Git: `git clone https://github.com/Jabu-codes21/dictator.git "$HOME\Dictator"` (Windows asks them to sign in to GitHub).
- No git: ask the person to open the repo page in their browser (signed in), click **Code > Download ZIP** and tell you
  where it saved. Extract it; the zip holds one folder `dictator-main`: move its contents into `$HOME\Dictator`.
- A zip of the repo someone sent them: use it only if it was made by GitHub's **Download ZIP** or `git archive`
  (a copy of someone's working folder can hold their private files). Extract it the same way.
Then `FOLDER` is `$HOME\Dictator`. To update later: `PY "$FOLDER\dictator.py" update` (stops the app, gets the
newest code, starts it again).
Check: `Test-Path "$FOLDER\dictator.py"` is `True` and `Test-Path "$FOLDER\vendor\onnx_asr"` is `True`.

### 4. Install packages
Run: `PY -m pip install -r "$FOLDER\requirements.txt"`
Check: `PY -c "import numpy, sounddevice, PIL, onnxruntime, av, faster_whisper; print('ok')"` prints `ok`.
If pip fails on one package, show the last 5 lines of its error to the person and stop.
ARM PC (`$env:PROCESSOR_ARCHITECTURE` is `ARM64`, e.g. Snapdragon laptops; not tested): if `faster-whisper` will not
install, install the rest without it (`numpy sounddevice Pillow onnxruntime huggingface_hub av`), and later offer only
A or B (the PC check does this by itself).

### 5. Install shortcuts and start
Run: `cd "$FOLDER"; .\install.cmd "PY"` (the full path from step 2, in quotes).
It makes a Start-menu and a desktop shortcut called Dictator, and starts the app. It finds Python by itself too (usual
install folders, the `py` launcher, the registry, PATH), so plain `.\install.cmd` also works. If it says "Python 3.12 or
newer was not found", redo step 2. Use `PY "$FOLDER\dictator.py" <command>` for every command below.

### 6. Check it is running
Run: `PY "$FOLDER\dictator.py" open`
Check: the Dictator window opens (on a new install it shows the **Setup** page; later, Home). Ask the person: "Do you see a small round Dictator icon in the tray (near
the clock, maybe under the ^ arrow) and a thin bar at the bottom of the screen?" Both should be yes.
If the app is not running: `PY "$FOLDER\dictator.py" run` and read the last lines of `%APPDATA%\dictator\dictator.log`.

### 7. Microphone
Run: `PY "$FOLDER\dictator.py" mic-test 3` and ask the person to say a sentence.
Check: it reports a level above silence. If silent: Settings > Privacy & security > Microphone: switch on "Let desktop apps
access your microphone"; also check the right mic is the Windows default. Then rerun.

### 8. Choose the engine: in the app (default) or here with you
The choice of engine is always the person's. Two ways to do it; ask which they prefer:
- **In the app (default, easiest):** run `PY "$FOLDER\dictator.py" open setup`. (On a brand-new install the app opens
  this page by itself.) The Setup page checks the PC, shows a suggestion with its reason and every option with its
  caution, and walks the person through it: Groq key box, "Set up on my Cloudflare" button (installs Node.js, opens the
  Cloudflare sign-in), "Use this" for local, GPU caution tick-box and library install, then a test dictation. Keys are
  typed into the app, never into this chat. Your job: tell them it is open, answer questions, and when they say it
  works, go to step 10. Skip the rest of step 8 and step 9.
- **Here, with you:** follow the rest of step 8 and step 9 below (same checks, same options, from the command line).

1. Ask one question: "Will you dictate only in English, or also in Hindi/Hinglish?" (`--lang=en` or `--lang=hi`;
   pass the same `--lang` to `set-engine` in step 9 so it is saved).
2. Wait until your own installs and downloads have finished (they make the PC look busy), then run:
   `PY "$FOLDER\dictator.py" hwcheck --lang=en` (or `--lang=hi`; add `--json` to parse it).
   It measures the processor, memory, graphics card and its memory, laptop or desktop, charger or battery, how busy and
   how hot the PC is right now, and prints **SUGGESTED FOR THIS PC** with the reason. The rule it follows:
   - strong and calm PC (12+ threads, 16 GB+, not busy; a laptop only on the charger with 16+ threads) and English ->
     **C, local on the processor**: free, offline, no limits, nothing leaves the PC;
   - a desktop with an idle NVIDIA card of 8 GB+ (or Hindi) when the processor is weaker -> **D, local on the GPU**;
   - anything else (light PC, busy or hot PC, laptop on battery, Hindi without a big GPU) -> **A, Groq**: online keeps
     the PC cool, and Groq has fewer steps than Cloudflare (one key, nothing to install or keep running, biggest free
     allowance). **B, own Cloudflare** stays an option for people who want the audio in their own account.
   - an ARM processor -> **A**; C and D are not offered.
3. If it says the PC is busy, ask: "Is something heavy running right now, or is it always this busy?" If it was a
   one-off (a download, an update), run hwcheck again a minute later.
4. Tell the person, in plain words: what the check found, the suggestion and why (from the reason), then every option
   below in one or two lines with its caution (always read D's caution if D fits). Make clear it is a suggestion and
   the choice is theirs.
5. Wait for their answer. Never pick for them, never treat silence, "ok" or "whatever" as a choice, and set nothing up
   until they name one (A, B, C or D). If they ask "what would you do?", repeat the suggestion and its reason, and
   still let them say which.

The options:

> How should Dictator turn your voice into text? (my check of your PC is above)
> A. Free online with Groq. About 1 second per sentence, works on any PC. You make a free Groq account and
>    copy one key; I do the rest. Your audio goes to Groq to be transcribed.
> B. Free online on your own Cloudflare. The most accurate model for about 15-20 minutes of talking a day, then a
>    lighter one, all free. You sign in to a free Cloudflare account; I install Node.js and set up the rest.
> C. Local on your processor. Free, offline, nothing leaves your PC. A few seconds per sentence; 650 MB download.
> D. Local on your graphics card (only if the check says "possible": NVIDIA, 4 GB+). Offline and fast, but read the
>    caution: it uses the card's memory and heats it on every dictation, and fights with games and video editing.

- A: step 9A. B: step 9B. C: step 9C. D: step 9D. They can switch later (Settings > Engine).
- Never pay, never add a card, never pick a paid plan. If a site asks for a card, stop and offer C instead.

All engines: every later command is `PY "$FOLDER\dictator.py" <command>`. Keys are read from the clipboard by
`set-key`, so ask the person to COPY the key (not paste it into the chat). If they paste a key into the chat anyway, do
not repeat it; put it on the clipboard with `Set-Clipboard` in a command you do not echo, then run `set-key`.

### 9A. Groq (free online)
1. Ask the person to open https://console.groq.com and sign in (Google, GitHub or email; free, no card). Creating the
   account is theirs to do, not yours.
2. Ask them to open https://console.groq.com/keys, click **Create API Key**, name it `Dictator`, click **Copy**, and tell you
   "copied". (The key is shown once.)
3. Run: `PY "$FOLDER\dictator.py" set-key groq` (reads the clipboard, saves `%APPDATA%\dictator\groq.env`, clears the clipboard,
   never prints the key). If it says the clipboard holds no key, ask them to click Copy again.
4. Run: `PY "$FOLDER\dictator.py" set-engine groq --lang=en` (or `--lang=hi`), then `PY "$FOLDER\dictator.py" engine-test`.
Check: engine-test prints `OK`. "key is wrong": copy the key again (step 2), rerun 3. "free limit reached": wait the
seconds it says. Free plan: up to 2,000 dictations or 8 hours of audio a day; past it Dictator waits (or uses the local
engine, only if its model is already downloaded).

### 9B. Their own Cloudflare (free online)
1. Node.js: run `node --version`. If missing, ask, then `winget install --id OpenJS.NodeJS.LTS -e --accept-package-agreements --accept-source-agreements`
   (no winget: the person installs the LTS from https://nodejs.org). Then refresh PATH as in step 2.
2. Run: `PY "$FOLDER\dictator.py" setup-cloudflare` (allow up to 10 minutes). A browser tab opens: the person signs in to
   Cloudflare (or makes a free account there) and clicks **Allow**. The command prints the Cloudflare account it
   signed in to: check with the person that it is THEIR OWN account (not an employer's). It then puts Dictator's small
   server there under its own unique name (`dictator-xxxxxx`, so it never overwrites any other Worker), makes a random
   key, saves it only in `%APPDATA%\dictator\cloud.env`, and sets the engine. Wrangler's `CLOUDFLARE_*` environment
   variables are ignored on purpose: only the browser sign-in is used.
   - "several accounts": ask which, rerun with `--account=<id>`.
   - "no workers.dev address yet": ask them to open https://dash.cloudflare.com > Workers & Pages once and accept the free
     subdomain, then rerun.
   - "already set up": a server from an earlier setup-cloudflare run exists; `--replace` sets it up again (new key)
     only if the person asks for that.
   - "did not create": a Cloudflare server set up some other way is saved on this PC. Dictator never replaces it:
     leave it, and do not delete `cloud.env` yourself.
3. If the person dictates in Hindi too: `PY "$FOLDER\dictator.py" set-engine cloudflare --lang=hi`. Then run
   `PY "$FOLDER\dictator.py" engine-test`.
Check: `OK`. Free allowance: 10,000 "neurons" a day; Dictator switches itself to the lighter model near the limit.

### 9C. Local on the processor
Run: `PY "$FOLDER\dictator.py" set-engine parakeet --lang=en`, then `PY "$FOLDER\dictator.py" engine-test` (the first run downloads
about 650 MB, one time; tell the person it can take a few minutes).
Check: `OK`.

### 9D. Local on the graphics card (NVIDIA only)
Only if `hwcheck` said "possible". Read the caution to the person again and get a yes. Then:
1. `PY -m pip install nvidia-cublas-cu12 "nvidia-cudnn-cu12>=9,<10"` (about 1.5 GB).
2. `PY "$FOLDER\dictator.py" set-engine whisper-gpu --lang=en` (or `--lang=hi`), then `PY "$FOLDER\dictator.py" engine-test` (first run downloads the
   Whisper large-v3 turbo model, about 1.6 GB).
Check: `OK`. If it fails with a CUDA or cuDNN error, update the NVIDIA driver, or use C instead (`set-engine parakeet`).

### 9E. Restart the app (every engine)
`PY "$FOLDER\dictator.py" stop`, then start it from the **Dictator** shortcut (Start menu), or
`Start-Process "<folder of PY>\pythonw.exe" -ArgumentList "\"$FOLDER\dictator.py\" run"`.

### 10. Try it with the person
Open Notepad. Tell the person:
- Hold the **Right Alt** key, say a sentence, let go. The words appear in Notepad.
- **Hands-free**: hold Right Alt, tap **Space**, let go and keep talking. Finish with Right Alt + Enter. Esc cancels.
- The **tray icon** (right-click) has: Open, Settings, Paste last dictation, Pause, Theme, Hide bar, Quit.
- **Settings** (tray > Settings, or `PY "$FOLDER\dictator.py" open settings`) changes the key, language, microphone, engine, start at login,
  and the dictionary of words to spell right.
Check: text appears in Notepad. If nothing is typed, see Troubleshooting.

### 11. Start at login (ask first)
Ask: "Should Dictator start when you sign in?" If yes: Settings > "Start when you sign in" on.

## Optional: connect it to your AI agents (MCP)
Dictator ships `mcp_server.py`. It lets any MCP client search the person's dictated notes, save notes, read stats, add words
to the dictionary and transcribe audio files locally. Ask before registering it. Use the full path to `python.exe`
(`PY -c "import sys; print(sys.executable)"`).

- Claude Code: `claude mcp add dictator -- "<python.exe>" "<FOLDER>\mcp_server.py"`
- Claude desktop (`%APPDATA%\Claude\claude_desktop_config.json`) or Cursor (`%USERPROFILE%\.cursor\mcp.json`): add inside `"mcpServers"`:
  ```json
  "dictator": { "command": "C:\\Path\\To\\python.exe", "args": ["C:\\Path\\To\\Dictator\\mcp_server.py"] }
  ```
  (use double backslashes). Restart the client.
- Any other client: stdio server, command `<python.exe> <FOLDER>\mcp_server.py`, no arguments, no environment variables.

Check: the client lists a server called `dictator` with 9 tools (search_notes, recent_notes, get_note, add_note, get_stats,
get_dictionary, add_word, add_vocabulary, transcribe_file). Words added by `add_word` / `add_vocabulary` apply after the app
restarts or a change in Settings.

## What to tell the person at the end
Short version, in this order:
1. Hold Right Alt to talk, let go to type. Right Alt + Space for hands-free; Right Alt + Enter ends it.
2. Look for the round Dictator icon near the clock. Right-click it for Settings and Quit. Closing the window does not stop Dictator.
3. If a word keeps coming out wrong, add it in Settings (dictionary).
4. Which engine was set up and how to change it (Settings > Engine).
5. Your data: every dictation's text is saved only on this PC (`%APPDATA%\dictator`, the Notes page) until you delete it.
   The voice recordings are deleted automatically after 24 hours. Dictator has no account, no tracking and no analytics.
   With a local engine (C or D) nothing ever leaves this PC; with an online engine (A or B) only the audio of each dictation
   (and its text, for the clean-up) goes to the service they picked, and it is not stored there by Dictator.
6. Where it lives (`FOLDER`) and how to remove it (below).

## Troubleshooting
- **Nothing typed after a dictation**: click into the target app first; check the tray icon is not Paused; some admin
  (elevated) windows block typing from a normal app, so run the target normally. The last dictation is kept: tray > Paste last dictation.
- **Mic silent or "mic is silent"**: Windows Settings > Privacy & security > Microphone, allow desktop apps; pick the right input in Dictator Settings.
- **Right Alt does nothing**: on some keyboards Right Alt is AltGr and another program may grab it; change the key in Settings.
- **"Python 3.12 or newer was not found"** (install.cmd or dictator.cmd): redo step 2, then `.\install.cmd "PY"`.
- **Windows SmartScreen** ("Windows protected your PC") when running a downloaded file: this build is unsigned. Only if the person trusts the source,
  choose More info > Run anyway. Dictator itself is plain Python; nothing is installed system-wide.
- **Antivirus warning**: Dictator uses a global keyboard hook (to see the Right Alt key) and pastes text, like other dictation tools, which
  some antivirus programs flag. Ask the person to allow the folder; do not turn the antivirus off yourself.
- **Online errors** (shown on the bar): "Groq key is wrong" = copy a new key (step 9A); "No internet" = check the
  connection; "free limit reached" (Groq) = wait. If the local model is already downloaded, Dictator uses it while
  online fails; otherwise the dictation is kept 24 h and the person can press **Try again** in Notes.
- **"Pick an engine first"**: no engine was chosen yet; open Setup (`open setup`).
- **Logs**: `%APPDATA%\dictator\dictator.log` (no audio text in it). Never send `cloud.env` or `groq.env` to anyone.
- **Check the PC again** any time: `PY "$FOLDER\dictator.py" hwcheck`. **Test the engine**: `engine-test`.

## Uninstall
1-3. `PY "$FOLDER\dictator.py" uninstall` stops it, deletes both `Dictator.lnk` shortcuts and the start-at-login
   entry, and prints what is left. (By hand: `stop`; delete `Dictator.lnk` in the Start menu Programs folder and on
   the Desktop; delete the `Dictator` value under `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`.)
4. Delete the folder `FOLDER`.
5. Optional (ask first, this removes the person's notes, history and keys): delete `%APPDATA%\dictator`.
6. Optional: the downloaded local models in `%USERPROFILE%\.cache\huggingface\hub` (folders with `parakeet` or
   `faster-whisper` in the name).
7. If they used Groq: they can delete the key at https://console.groq.com/keys. If they used their own Cloudflare: the
   Worker named `dictator-xxxxxx` (see `DICTATOR_WORKER` in `cloud.env` before step 5) can be deleted at
   https://dash.cloudflare.com > Workers & Pages.
8. Optional: `PY -m pip uninstall numpy sounddevice Pillow onnxruntime huggingface_hub av faster-whisper` (only if nothing else uses them).
