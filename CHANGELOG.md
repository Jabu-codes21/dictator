# Dictator changelog

## How to release (maintainer)
1. Change `VERSION` at the top of `dictator.py` (1.2.0 -> 1.3.0 for new features, 1.2.1 for fixes only).
2. Add a section below with what changed, in plain words.
   Release gate (review item 18): the offline checks (`tests\check_*.py`) ALL PASS; for a release that touches the
   keyboard, paste, mic or bar, also `tests\e2e.py` on a quiet PC (needs the PC left untouched for ~70 s), one dictation
   from the Start-menu shortcut on each engine in use, and one drag to each dock by hand. Say in the section which
   of these were not done.
3. Commit and push to `main`, then tag and publish:
   `git tag v1.3.0` · `git push origin v1.3.0` · `gh release create v1.3.0 --notes-file <that section>`
   (an agent can do all three: "release Dictator 1.3.0").
4. Friends update with `dictator.cmd update` (git pull + restart), or by asking their agent to update Dictator.
   If `requirements.txt` changed, they run `install.cmd` once.

## 1.5.2 (5 Dec 2026)
- Send feedback: in the tray menu and on the Settings page. It opens a new GitHub issue with the Dictator version and
  Windows build filled in, nothing else. New check: `tests\check_feedback.py`.

## 1.5.1 (5 Dec 2026)
- Your own time zone. Clock times, Today / Yesterday, the day streak, meeting lines, file names, the log and the MCP
  server now follow the time zone set in Windows (daylight saving included), and numbers and dates use your Windows
  format. The Cloudflare free-limit message says when it comes back in your time ("Try again after 19:00"), not
  05:30 IST. India time is only the fallback if Windows' zone cannot be read; `"time_zone": "+05:30"` in
  config.json pins a fixed offset. New check: `tests\check_timezone.py`.
- The bar on several monitors. It moves to the screen you are working on (the one with the active window, or the
  pointer when that is the desktop or taskbar) when you switch screens or start dictating; a bar you just dragged to
  a screen stays there until you do. The monitor layout is read again every second, so a monitor plugged in or pulled
  out mid-session never leaves the bar stranded or off-screen. Settings → Bar → Follow my screen (`bar_follow`) turns
  the following off. New check: `tests\check_bar_monitors.py` (opens the real bar on this PC's monitors).
- Release gate: all offline checks pass (`check_bar_dock`'s two frame-time limits fail on a busy PC before and after
  this change). Not done: `tests\e2e.py` on a quiet PC, a drag to each dock by hand, a real monitor unplug.

## 1.5.0 (1 Dec 2026)
Meeting notes, a bigger step: hear both sides whatever the devices do, a live page worth watching, your own notes,
better summaries, and nothing stops behind your back.
- Both sides on any device. "Them" is now every active speaker, headset or monitor at once, not only the Windows
  default, so a call app set to its own speaker is still heard (the loudest device per 20 ms, so the same sound on
  two devices is not doubled). Devices are listed again every 2 s: one plugged in mid-call joins, one pulled out leaves.
- The mic comes back. A mic that sends nothing for 2 s (unplugged, a Bluetooth headset that switched, a dock) is opened
  again, the chosen one or else the Windows default; the gap is filled with silence so You lines keep their real
  time. The bar says so.
- One side silent: after 90 s, if you talk and nothing comes from the speakers, the bar says "Not hearing the other
  side. Check the speaker in the call app"; if the other side talks and the mic sends pure silence, it says so too.
  Both stay on the live page.
- The live page: a sound meter for You and for Them with "talking" / "quiet 20 s", refreshed every second; lines land
  about 5-10 s after they are said (pieces of 4-15 s on your own Cloudflare and on this PC; Groq keeps 10-30 s
  because it bills every clip as 10 s); new lines are added at the end, so a selection or your scroll position stays.
- My notes: a box on the live page (and on any saved meeting). Type points as they come up; they are saved as you type
  and the summary covers every one, in your words. They are in Copy all and Save .md.
- Better summaries: a one- or two-line TL;DR, topics in the order they came up (more topics for longer calls), next
  steps grouped by person with tick boxes that are saved, decisions, and open questions. Notes styles: Auto, 1:1,
  Sales or parent call, Stand-up, Interview, or your own instructions (Settings > Meeting notes). "Write again as"
  on a meeting's page rewrites it in another style; ticked steps stay ticked.
- The summary never just gives up. If your engine cannot write it (no internet, free limit), your other online engine
  (Groq or your own Cloudflare, if set up) writes it; if neither can, it is marked pending and Dictator tries again by
  itself every 30 minutes for 3 days, and the bar says when it is written.
- Nothing stops silently. Silence, the time limit, or the call app letting go of the mic now shows "Notes stop in 30 s"
  on the bar and the live page, with Keep going (past the time limit: 30 more minutes each time). Talk again during
  the silence countdown and it goes away by itself; re-join the call and it goes away too.
- Resume: a saved meeting has Resume, which carries on in the same notes (lines keep their clock times, your notes and
  title stay, the summary is written again at Stop).
- Edit and delete: fix the words of a transcript line or take it out (hover a line), and delete a whole meeting (its
  notes, transcript, kept audio and Notes row) with Delete on its page.
- Settings > Meeting notes: "Open the notes page when notes start" (on by default), and the notes style.
- Checked: all offline checks pass (25+ new meeting checks). A quiet tone played on each of three outputs (HDMI
  monitor, laptop speakers, headphones = the default) is heard on all three. Stress run, 1 Dec 23:12-23:37 IST, a
  made-up call played through the speakers: 8 min on own Cloudflare with the real mic: 95 % of the words, lines on
  the page a median 4.3 s after they are said (max 16 s; 10-35 s before), notes with a TL;DR, 4 topics, 5 next
  steps, 2 decisions, 2 open questions, 10 s from Stop; Cloudflare failing mid-call: 93 %, this PC took over, notes
  written; no internet: 92 %, saved, rule-picked steps, summary marked pending; 6 min on this PC only: 94 %, at most
  0.37x real time; silence: the "Notes stop" card 32 s after the talk, the stop when it ran out, none while failing
  speech went on; 10 quick start/stop cycles: clean.
- Not checked: a real Google Meet call, a real mic pulled out mid-call (only with a stand-in mic), and the bar card
  docked on a side edge. Still open: the echo filter misses garbled echoes of the speakers on laptop speakers.
- Release gate: the bar change is only the "Notes stop" card and its Keep going chip; the dictation keyboard, paste
  and mic code did not change. Not done for this release: `tests\e2e.py`, a dictation per engine from the Start-menu
  shortcut, a hand drag per dock.

## 1.4.5 (1 Dec 2026)
- Dictator is in the Start menu. A copy started with `dictator.cmd` (never `install.cmd`) had no Start-menu entry, so
  it could not be opened from Start. On its first run it now adds "Dictator" to the Start menu once (if you delete it,
  it stays deleted). Opening it while Dictator runs opens the window.
- Starting meeting notes (bar, tray, window) opens that meeting's live page at once, so you see it is hearing the call.
  `"meeting_open_window": false` in config.json turns this off.
- Stop always saves the meeting. The transcript is saved before the summary is asked for; a summary that fails (no
  internet, free limit) leaves the notes with rule-picked actions and the reason, and "Write the summary again" works
  later. Before, a summary call that could not reach the server left the meeting stuck in "Writing the notes".
- One piece that breaks the code no longer stops the whole meeting: it is logged and skipped, and Stop waits at most
  10 minutes for pieces still being heard.
- If dictation and meeting notes both fall back to Parakeet at the same moment, the model now loads once.
- New opt-in `tests\stress_meeting.py`: a made-up two-voice call is played through the speakers and heard by the real
  loopback. Results on 1 Dec 2026 (20:45-21:20 IST): 8 min call on own Cloudflare: 94 % of the words, notes with 5
  actions and 2 decisions, 7 s from Stop to notes; Cloudflare failing from 0:50 to 2:20: 90 %, Parakeet took over
  and the cloud came back; no internet at all: 91 % (Parakeet), saved with rule-picked actions; 6 min on Parakeet
  only: 94 %, Parakeet at 0.2-0.3x real time (it keeps up); silence auto-stop about 30 s after the talk, and no
  auto-stop while failing pieces still have speech; 10 quick start/stop cycles: no errors, no threads left.
- Known, not fixed yet: the echo filter misses garbled echoes of the other side on laptop speakers (the mic hears the
  speakers and the words come back different); only the Windows default speakers are heard; an unplugged or switched
  mic does not reopen.

## 1.4.4 (1 Dec 2026)
- Meeting notes no longer come back empty when your own Cloudflare is out of free neurons (or the internet drops).
  On 1 Dec a 10:14 IST call was recorded but every piece was refused ("4006: daily free allocation of 10,000
  neurons used up"), so the notes had 0 lines. Now a piece the online engine refuses is heard by Parakeet on this PC
  (when it is already downloaded and "offline fallback" is on), the online engine is left alone for 5 minutes and
  then tried again, and the bar says so once during the call ("Notes: Cloudflare free limit reached. Hearing the call
  on this PC"). Without Parakeet the pieces are kept for Try again as before, and the bar says that instead.
- A call no longer stops itself for "silence" while people are talking: a piece with speech in it now counts as
  speech even when it could not be transcribed (that morning's call stopped at 15 minutes for this reason).
- Try again on a saved meeting falls back to Parakeet too, so it works while the free limit is still used up.
- The free-limit error reads "Cloudflare free limit reached" instead of "Couldn't transcribe"; the Meetings list
  tags a call with how many pieces were heard on this PC.
- Tests: `tests\check_meeting.py` has a free-limit section (fallback, one bar line, speech-counts-as-speech, Try
  again). Real test: a 26 s spoken clip played through the speakers and caught by the real loopback gave the full
  transcript and model notes, once on Cloudflare and once with Cloudflare forced to answer 4006 (Parakeet heard it).
  check_meeting, check_review_fixes, check_features, check_groq and check_notes_vocab ALL PASS. Not done: e2e.py,
  a real Google Meet call.

## 1.4.3 (29 Nov 2026)
- Dictator is open source under the MIT licence (`LICENSE`); `NOTICES.md` lists the work by others it uses. The
  public repo starts with a fresh history, and the notes and research that were only for the owner stay off it.
- `dictator.cmd update` copes with that: a copy cloned before 29 Nov 2026 moves to the new history once, keeps its old
  commit on a local `before-<date>` branch and keeps untracked files. It refuses (and changes nothing) when a file
  Dictator tracks was changed by hand. A copy still on 1.4.2 or older fails its first update with "Not possible to
  fast-forward": in the Dictator folder run `git fetch origin` then `git reset --hard origin/main` (or clone it
  again), and `dictator.cmd update` works from then on.
- Own Cloudflare server: the Worker's key is now the secret `DICTATOR_TOKEN`. A server set up with Setup keeps
  working as it is. If you deploy `cloud\worker.js` by hand, run Setup again afterwards so the key has the new name.
- Removed two one-time moves of settings from before 1.0 (an old app-data folder name and an old hands-free key).
- Tests: `tests\check_update.py` (new; throw-away git repos), `tests\check_features.py` and
  `tests\features_preview.py` (renamed), test speech in `tests\audio` made again from neutral sentences
  (`tests\make_audio.ps1`).
- Not done for this release: `tests\e2e.py` with the new test speech (needs the PC left untouched for ~70 s), a dictation
  per engine from the shortcut, a hand drag per dock. No change to the keyboard, paste, mic or bar code.

## 1.4.2 (29 Nov 2026)
Fixes from the night review of 1.4.0, P1 9-17.
- Spoken lists ("first email Ravi, second fix the login bug ...") now come out as numbered lists: the safety check
  no longer throws the clean-up away for dropping "first / second / third". Short sentences and Hindi clean-up pass
  it too; a reply or a cut-down text is still refused.
- Filler removal keeps real words: "5 mm", "HM Revenue", "UM", names like "Ah Kow". Hmm / mm / ah go only at the
  start of a sentence or before a comma; um / uh / erm as before.
- Meeting notes in a browser call keep going while you look at another tab: the call counts as on while that
  browser still holds the mic. Notes you start by hand stop only when you stop them.
- A meeting cut off by a crash, `dictator.cmd stop` / `update`, sign-out or power loss is listed in Meetings at the
  next start ("ended unexpectedly"), with everything up to the last autosave. `stop` and `update` now ask Dictator to
  quit the way the tray does (notes saved) and force it only after 20 s.
- Notes has a Delete button on every row, and Settings > Startup and data has Save what I dictate (off = pasted and
  not kept, only counted for Home), Keep dictations for (until deleted / 30 / 7 / 1 days) and Clear all. Deleted
  rows keep their place in the history file, so nothing else moves.
- A start-up failure is no longer silent: it goes into `dictator.log` (a line with CRASH) and, from the shortcut, a
  message box says so. A thread that dies is logged too. install.cmd also checks tkinter, huggingface_hub and
  faster_whisper, offers to install missing packages itself, and says when Dictator did not start.
- `requirements.txt` now has upper bounds and leaves out the onnxruntime versions the bundled onnx-asr refuses.
- `dictator.py uninstall` removes the shortcuts and start-at-login (keeps the folder and your data). New
  `NOTICES.md` lists the third-party licences (Parakeet needs NVIDIA attribution).
- Release gate written into "How to release". Not done for this release: `tests\e2e.py` (needs the owner's
  hands-off OK), a dictation per engine from the shortcut, a hand drag per dock.

## 1.4.1 (29 Nov 2026)
Fixes from the night review of 1.4.0, P0 1-3 and P1 4-8.
- AltGr keyboards (German, French, Polish, UK, US-International ...): a new install there uses Right Ctrl to dictate,
  so AltGr keeps typing @, € and accented letters. An existing install keeps its key, and Settings > Shortcuts says
  what Right Alt costs on that keyboard. When Right Alt is the key, the hidden Left Ctrl that Windows sends in front of
  AltGr is hidden too, so apps no longer see Ctrl (AltGr+Q used to arrive as Ctrl+Q). English (India) counts as a
  normal keyboard: its AltGr only adds transliteration marks.
- Learn from my corrections: one fix now only adds the word to Words to spell right (a hint, never a rewrite). The
  same fix a second time makes the Dictionary rule, and the bar shows it ("Learned: cal mora -> Kalmora"). Days,
  months and words already in your list are never turned into rules, so changing Tuesday to Thursday once no longer
  rewrites every later Tuesday.
- The first download of a local model no longer crashes when Dictator was started from its shortcut (no console).
- The text goes where you spoke: if the focus moved to another window while it was transcribing, the text goes on
  the clipboard and the bar says "Focus moved: copied, press Ctrl+V".
- A busy clipboard (a clipboard manager, Remote Desktop) no longer pastes your OLD clipboard: Dictator types the
  words instead, and never empties the clipboard when it could not read it.
- Windows that run as administrator (an admin terminal, Task Manager, installers) refuse the paste: the text now goes
  on the clipboard with "Admin window: copied, press Ctrl+V" instead of vanishing behind an "Aladeen!".
- A key released on the lock screen, a UAC prompt, Ctrl+Alt+Del or an admin window no longer leaves the mic open:
  the dictation finishes by itself. A held key also stops after 10 minutes even with "No limit", and new installs
  stop after 5 minutes (the bar warns 10 s before).
- The first word is no longer cut: the microphone library loads at start, and after a dictation the mic stays ready
  for 20 s, so the next press starts at once with the 0.4 s just before it (Settings > Microphone > Keep the mic
  ready: Off / 20 s / 1 min).

## 1.4.0 (28 Nov 2026)
- The bar docks instead of floating anywhere: bottom centre (as before), or the left or right edge of any monitor.
  Drag it and three landing slots appear; the one nearest the pointer lights up and pulls the bar in a little. Let
  go and it springs into place, turning from a horizontal bar into a vertical one on the way. Esc during a drag puts
  it back.
- On a side the bar is a vertical strip: the level bars run along it, hands-free has stop on top and cancel below,
  and the rocket points up and flies off the top. Anything with words (the hint, notices, errors, "Aladeen!", the
  meeting timer, "Call in Zoom: take notes?") opens in a card beside it, so it stays readable.
- The dock and monitor are remembered (`bar_dock`, `bar_screen`); an old free position moves once to its nearest
  dock. Tray > Reset bar position and Settings > Position put it back at the bottom; Settings shows which edge it is on.
- The meeting timer no longer flickers its stop button every second.

## 1.3.1 (28 Nov 2026)
- Meetings has its own page in the sidebar, between Notes and Transcribe: every call newest first (title, IST time,
  app, length, action items, pieces not heard, first summary line), search, and the live banner (Take meeting notes /
  Taking notes with the running time, lines so far, Open and Stop). A meeting's page sits under Meetings and its
  back link goes there.
- Notes is back to dictations and quick notes only: no Meetings filter, no meeting rows, no meeting banner.
- The bar's open click on the notes capsule, and the first-time "tell the others" notice, open Meetings.
- Fix: leaving a live meeting's page no longer lets its refresh redraw the window as an empty "Meeting" page.

## 1.3.0 (28 Nov 2026)
- Meeting notes: Dictator hears both sides of a call (your mic, and what your speakers play) with no bot joining.
  Start and stop from the bar's new round button, the tray menu, or Notes. While notes are on, the bar shows a red
  dot and the running time, even if the bar is set to hide.
- When Zoom, Teams, Meet, WhatsApp or another call app starts using the mic, the bar asks "Call in Zoom: take
  notes?" with Take notes / not now. It never starts by itself (Settings > Meeting notes to switch the question off).
  Notes started that way stop 30 s after the call ends.
- Each side is cut at pauses into 10-30 s pieces and transcribed during the call on the engine you picked (your own
  Cloudflare uses Whisper turbo for meetings: about 2,800 of the 10,000 free neurons per hour of talk). Silent
  pieces are skipped. At Stop: a You / Them transcript (speaker echo removed), and one call writes a title, summary,
  decisions and action items. Heard on this PC: rule-picked possible actions, and "Summarise online" (text only,
  after a click) if an online engine is set up.
- Notes: a Meetings filter and a page per meeting: summary, action items (Copy), decisions, transcript with IST
  times, rename the title and the other side, Copy all, Save .md / .txt, Try again for pieces that could not be sent.
- Privacy: online engines answer each piece and keep nothing; notes stay on your PC; audio kept for Try again is
  deleted after 24 hours. Meetings do not count as dictated words on Home.
- The rocket gag: the round-nosed rocket now gets its nose sharpened to a point (with a gold glint) before it flies
  off, as the leader ordered. A failed dictation leaves it round.
- Own Cloudflare users: run `wrangler deploy` in `cloud\` (or Setup again) for the summary route.

## 1.2.0 (28 Nov 2026)
- Learn from my corrections: fix a name Dictator got wrong right after it pastes, and it is added to "Words to spell
  right" with a heard-as rule ("Learned: Kalmora" on the bar). Reads only that text box, for 45 s, through Windows UI
  Automation; never a password box; nothing leaves the PC. Settings: on/off switch and Undo per learned word.
  Checked on plain Windows boxes and on Chromium text and rich-text boxes (Chrome, Edge, Gmail, WhatsApp Web, Electron).
- Version number in Settings; `dictator.cmd update` and `dictator.cmd version`.

## 1.1.0 (28 Nov 2026)
- Quick inserts: say a saved phrase ("insert my email") and its text goes in, alone or mid-sentence.
- Tone per app: Chats / Work chat / Email / Everything else, each Formal, Casual or Very casual.
- Notes: which engine heard each dictation and how long it took, Play, Flag, and a Flagged filter.

## 1.0.0 (28 Nov 2026)
- First version for friends: Setup page (the owner picks Groq, own Cloudflare, or on-this-PC), Home stats, Notes,
  Transcribe, Settings, Words to spell right, Dictionary, MCP server, hands-free and note shortcuts.
